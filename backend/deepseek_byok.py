"""Default-off pilot transport: DeepSeek's fixed, documented text API.

No tools, images, audio, user endpoint, redirects, ambient proxies, retries,
or paid fallback. Discovery returns only compatible provider-listed identifiers.
"""
import json
import re
import threading
from time import monotonic

import httpx
from backend import catalog_view

from backend.model import ModelError, ReplyCancelled

BASE = "https://api.deepseek.com"
KNOWN_TEXT_MODELS = frozenset(("deepseek-flash", "deepseek-v4-pro"))
MAX_INPUT_BYTES = 8_000
MAX_TOKENS = 1024
MAX_ANSWER_BYTES = 16_384
MAX_CATALOG_BYTES = 512 * 1024
MAX_STREAM_BYTES = 256 * 1024
MAX_LINE_BYTES = 64 * 1024
DEADLINE = 45
SLOTS = threading.BoundedSemaphore(2)
UNAVAILABLE = "DeepSeek did not return a complete supported response. No other provider was used."
TEXT_ONLY = "DeepSeek pilot supports only the current typed text message. Disconnect for files, voice, Sky Dive, tools, Study or Plan."


def model_id(value):
    return isinstance(value, str) and bool(re.fullmatch(r"deepseek-[a-z0-9][a-z0-9-]{0,80}", value))


def _catalog(raw, key):
    document = json.loads(raw)
    if (not isinstance(document, dict) or document.get("object") != "list"
            or document.get("has_more",False) is not False or document.get("nextPageToken")
            or not isinstance(document.get("data"), list) or len(document["data"]) > 128):
        raise ModelError(UNAVAILABLE)
    catalog_view.record("deepseek", document["data"], key)
    models = set()
    for row in document["data"]:
        if not isinstance(row,dict) or row.get("object")!="model":
            continue
        name = row.get("id")
        if not model_id(name) or key in name or re.search(r"embedding|speech|audio|tts|ocr|moderation|tool|fim",name):
            continue
        # The provider documents these fields as optional. Known official chat
        # IDs may omit metadata; a new ID needs affirmative text capabilities.
        compatible = True
        for field in ("input_modalities","output_modalities"):
            values = row.get(field)
            if values is None:
                compatible &= name in KNOWN_TEXT_MODELS
            else:
                compatible &= isinstance(values,list) and "text" in values
        for field,minimum in (("context_window", 16_000),("max_output_tokens",MAX_TOKENS)):
            value = row.get(field)
            if value is None:
                compatible &= name in KNOWN_TEXT_MODELS
            else:
                compatible &= type(value) is int and value >= minimum
        if compatible:
            models.add(name)
    if not models and not catalog_view.has_rows():
        raise ModelError("DeepSeek did not list a compatible chat model for this key.")
    return tuple(sorted(models))


def _check(deadline, cancelled):
    if cancelled and cancelled():
        raise ReplyCancelled
    if monotonic() >= deadline:
        raise ModelError("DeepSeek processing time limit reached. No automatic fallback.")


def _chunks(response, maximum, deadline, cancelled=None):
    if response.status_code != 200:
        if response.status_code in (401,403):
            raise ModelError("DeepSeek authorization failed. Check key and model access.")
        if response.status_code == 429:
            raise ModelError("DeepSeek usage limit reached. Retry later or disconnect.")
        raise ModelError(UNAVAILABLE)
    if response.headers.get("Content-Encoding", "identity").lower() != "identity":
        raise ModelError(UNAVAILABLE)
    size = 0
    for chunk in response.iter_raw():
        _check(deadline,cancelled)
        size += len(chunk)
        if size > maximum:
            raise ModelError(UNAVAILABLE)
        yield chunk
    _check(deadline,cancelled)


def _client():
    # Fixed service DNS and normal TLS verification; do not inherit proxies or
    # authentication configuration. Network operations have short timeouts in
    # addition to the monotonic deadline checked before and between reads.
    return httpx.Client(timeout=httpx.Timeout(8,connect=5),follow_redirects=False,
                        trust_env=False)


def _headers(key):
    if not isinstance(key,str) or not re.fullmatch(r"[!-~]{12,512}",key):
        raise ValueError("Enter a valid DeepSeek API key.")
    return {"Authorization":"Bearer "+key,"Accept-Encoding":"identity"}


def discover(key,cancelled=None):
    headers = _headers(key)
    if not SLOTS.acquire(blocking=False):
        raise ModelError("DeepSeek is busy. Try again shortly.")
    deadline = monotonic()+DEADLINE
    try:
        _check(deadline,(lambda:cancelled(True)) if cancelled is not None else None)
        with _client() as client, client.stream("GET",BASE+"/models",headers=headers) as response:
            catalog_view.status("DeepSeek",response.status_code)
            return _catalog(b"".join(_chunks(response,MAX_CATALOG_BYTES,deadline,cancelled)),key)
    except (httpx.HTTPError,ValueError,TypeError,KeyError,UnicodeError,RecursionError):
        raise ModelError("Could not list DeepSeek models. Check the key and try again.") from None
    finally:
        SLOTS.release()


def _lines(response, deadline, cancelled):
    pending = b""
    for chunk in _chunks(response,MAX_STREAM_BYTES,deadline,cancelled):
        pending += chunk
        while b"\n" in pending:
            line,pending = pending.split(b"\n",1)
            if len(line)>MAX_LINE_BYTES:
                raise ModelError(UNAVAILABLE)
            yield line.rstrip(b"\r")
        if len(pending)>MAX_LINE_BYTES:
            raise ModelError(UNAVAILABLE)
    if pending.strip():
        raise ModelError(UNAVAILABLE)


def reply(conn, message, cancelled=None):
    if (not model_id(conn.model) or conn.model not in conn.models or conn.search!="off" or conn.speech
            or not isinstance(message,str) or not message.strip()
            or len(message.encode("utf-8"))>MAX_INPUT_BYTES):
        raise ModelError(TEXT_ONLY+" Use up to 8,000 UTF-8 bytes.")
    headers = _headers(conn.key)
    if not SLOTS.acquire(blocking=False):
        raise ModelError("DeepSeek is busy. Try again shortly.")
    deadline=monotonic()+DEADLINE
    parts, received, stopped, done = [],0,False,False
    body={"model":conn.model,"messages":[{"role":"user","content":message}],
          "stream":True,"max_tokens":MAX_TOKENS,"thinking":{"type":"disabled"}}
    try:
        _check(deadline,cancelled)
        with _client() as client, client.stream("POST",BASE+"/chat/completions",headers=headers,json=body) as response:
            if not response.headers.get("Content-Type","").lower().startswith("text/event-stream") and response.status_code==200:
                raise ModelError(UNAVAILABLE)
            for line in _lines(response,deadline,cancelled):
                _check(deadline,cancelled)
                if not line or line.startswith(b":"):
                    continue
                if not line.startswith(b"data:"):
                    raise ModelError(UNAVAILABLE)
                payload=line[5:].strip()
                if payload==b"[DONE]":
                    done=True
                    break
                event=json.loads(payload)
                choices=event.get("choices")
                if "error" in event or not isinstance(choices,list) or len(choices)>1:
                    raise ModelError(UNAVAILABLE)
                if not choices:
                    continue    # documented optional usage chunk
                if stopped:
                    raise ModelError(UNAVAILABLE)
                choice=choices[0]
                delta=choice.get("delta",{})
                reason=choice.get("finish_reason")
                if (not isinstance(delta,dict) or delta.get("tool_calls") or delta.get("server_tool_calls")
                        or reason not in (None,"stop")):
                    raise ModelError(UNAVAILABLE)
                text=delta.get("content") or ""
                if not isinstance(text,str):
                    raise ModelError(UNAVAILABLE)
                received+=len(text.encode("utf-8"))
                if received>MAX_ANSWER_BYTES:
                    raise ModelError(UNAVAILABLE)
                parts.append(text) # do not include reasoning_content
                stopped=reason=="stop"
        _check(deadline,cancelled)
        answer="".join(parts).strip()
        if not stopped or not done or not answer or conn.key in answer or re.search(r"</?think",answer,re.I):
            raise ModelError(UNAVAILABLE)
        return answer
    except (httpx.HTTPError,ValueError,TypeError,KeyError,AttributeError,UnicodeError,RecursionError):
        raise ModelError(UNAVAILABLE) from None
    finally:
        SLOTS.release()
