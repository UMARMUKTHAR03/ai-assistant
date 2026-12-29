"""Fixed root AgentRouter endpoint for explicitly attested promotional credits.

No provider-side free balance or payment verification is asserted. No redirects,
web, tools, voice, alternate model, retry, or fallback. Never send to co host.
"""
import json
import re

import httpx

from backend import deepseek_byok as bounds
from backend.model import ModelError, ReplyCancelled

BASE = "https://agentrouter.org/v1"
ATTESTATION = "Confirm this personal AgentRouter account uses promotional credits only, has no payment method or paid funds, and will not top up. Free balance is not independently verified."
TEXT_ONLY = "AgentRouter supports only the current typed text message with an attested free-credit account. No automatic fallback, voice, tools, files, or web."
GENERATION_ERROR = "AgentRouter did not return a complete supported response. No other provider was used. Check the official dashboard."
CATALOG_ERROR = "AgentRouter did not return a valid model catalog. Check the key and access on the official dashboard. No generation was sent."


def _json(raw):
    def unique(pairs):
        values = {}
        for key, value in pairs:
            if key in values:
                raise ValueError
            values[key] = value
        return values
    return json.loads(raw, object_pairs_hook=unique)


def _model_id(name):
    # Only named text-model candidates, not generic router/auto aliases or
    # obviously non-text endpoints. Authenticated listing is still required;
    # the catalog does not prove completion protocol compatibility.
    return (isinstance(name,str)
            and bool(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._/-]{0,126}",name))
            and not re.search(r"(^|[/._-])(auto|default|router|embedding|image|video|audio|speech|tts|whisper|moderation|rerank|realtime|search|tool)([/._-]|$)",name,re.I))


def _catalog(raw, key):
    if key.encode() in raw:
        raise ValueError
    data = _json(raw)
    if not isinstance(data, dict) or "error" in data or data.get("object") not in (None, "list"):
        raise ValueError
    rows = data.get("data")
    if not isinstance(rows, list) or len(rows) > 128 or data.get("has_more", False) is not False:
        raise ValueError
    ids = set()
    for row in rows:
        if not isinstance(row, dict) or row.get("object") != "model":
            continue
        name = row.get("id")
        if _model_id(name) and key not in name:
            # A catalog entry is not an assertion about capability, price,
            # protocol compatibility or entitlement.
            ids.add(name)
    if not ids:
        raise ValueError
    return tuple(sorted(ids))


def discover(key, cancelled=None):
    if not isinstance(key, str) or not re.fullmatch(r"[!-~]{12,512}", key):
        raise ValueError("Enter a valid AgentRouter personal API key.")
    if not bounds.SLOTS.acquire(False):
        raise ModelError("Personal provider catalog checks are busy. Try again shortly.")
    deadline = bounds.monotonic() + bounds.DEADLINE
    try:
        def check():
            if cancelled is not None and cancelled(True):
                raise ReplyCancelled
            if bounds.monotonic() >= deadline:
                raise ValueError
        check()
        headers = {"Authorization": "Bearer " + key, "Accept-Encoding": "identity"}
        with bounds._client() as client, client.stream("GET", BASE + "/models", headers=headers) as response:
            if response.status_code in (401, 403):
                raise ModelError("AgentRouter catalog authorization failed. Check the key on its official dashboard. No generation was sent.")
            if response.status_code != 200 or response.headers.get("Content-Type", "").split(";", 1)[0].strip().lower() != "application/json" or response.headers.get("Content-Encoding", "identity").lower() != "identity":
                raise ValueError
            raw = bytearray()
            for chunk in response.iter_raw():
                check()
                if len(raw) + len(chunk) > bounds.MAX_CATALOG_BYTES:
                    raise ValueError
                raw.extend(chunk)
            check()
        return _catalog(raw, key)
    except (httpx.HTTPError, ValueError, TypeError, KeyError, UnicodeError, RecursionError):
        raise ModelError(CATALOG_ERROR) from None
    finally:
        bounds.SLOTS.release()


def reply(conn, message, cancelled=None):
    if not conn.free_credit_only:
        raise ModelError(ATTESTATION)
    if (not isinstance(conn.model,str) or conn.model not in conn.models or
            not _model_id(conn.model)
            or conn.search!="off" or conn.speech or not isinstance(message,str)
            or not message.strip() or len(message.encode("utf-8"))>bounds.MAX_INPUT_BYTES
            or conn.key in message):
        raise ModelError(TEXT_ONLY)
    if not bounds.SLOTS.acquire(False):
        raise ModelError("Personal text providers are busy. Try again shortly.")
    deadline = bounds.monotonic() + bounds.DEADLINE
    try:
        def check():
            if cancelled and cancelled():
                raise ReplyCancelled
            if bounds.monotonic() >= deadline:
                raise ValueError
        check()
        headers={"Authorization":"Bearer "+conn.key,"Accept-Encoding":"identity"}
        payload={"model":conn.model,"messages":[{"role":"user","content":message}],
                 "stream":False,"max_tokens":bounds.MAX_TOKENS}
        with bounds._client() as client, client.stream("POST",BASE+"/chat/completions",headers=headers,json=payload) as response:
            if response.status_code in (401,403):
                raise ModelError("AgentRouter authorization or access failed. Check the personal key and model. No other provider was used.")
            if response.status_code in (402,429):
                raise ModelError("AgentRouter credit or usage limit reached. Check the official dashboard; do not add paid credits. No other provider was used.")
            if response.status_code!=200 or response.headers.get("Content-Type","").split(";",1)[0].strip().lower()!="application/json" or response.headers.get("Content-Encoding","identity").lower()!="identity":
                raise ValueError
            raw=bytearray()
            for chunk in response.iter_raw():
                check()
                if len(raw)+len(chunk)>bounds.MAX_STREAM_BYTES:
                    raise ValueError
                raw.extend(chunk)
            check()
        if conn.key.encode() in raw:
            raise ValueError
        data=_json(raw)
        if not isinstance(data,dict) or "error" in data or data.get("model")!=conn.model:
            raise ValueError
        choices=data.get("choices")
        if not isinstance(choices,list) or len(choices)!=1:
            raise ValueError
        choice=choices[0]
        if not isinstance(choice,dict) or "error" in choice or choice.get("finish_reason")!="stop" or type(choice.get("index",0)) is not int or choice.get("index",0)!=0:
            raise ValueError
        reply=choice.get("message")
        if not isinstance(reply,dict) or reply.get("role")!="assistant" or any(reply.get(k) for k in ("tool_calls","function_call","audio","refusal")):
            raise ValueError
        answer=reply.get("content")
        if not isinstance(answer,str) or not answer.strip() or conn.key in answer or len(answer.encode("utf-8"))>bounds.MAX_ANSWER_BYTES:
            raise ValueError
        check()
        return answer
    except (httpx.HTTPError,ValueError,TypeError,KeyError,UnicodeError,RecursionError):
        raise ModelError(GENERATION_ERROR) from None
    finally:
        bounds.SLOTS.release()
