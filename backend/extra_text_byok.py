"""Fixed direct Claude and Groq text-only BYOK pilot transports.

Share DeepSeek pilot's bounded HTTP client, deadlines, sizes and concurrency
slot. No operator/guest key access, arbitrary URL, tools or fallback.
"""
import json
import re

import httpx
from backend import catalog_view

from backend import deepseek_byok as bounds
from backend.model import ModelError, ReplyCancelled

NAMES = {"anthropic":"Claude", "groq":"Groq"}
BASE = {"anthropic":"https://api.anthropic.com/v1",
        "groq":"https://api.groq.com/openai/v1"}
MAX_CATALOG_PAGES = 100  # bounded by bytes and deadline
# Capability allowlist only, never display a model absent from the caller's
# authenticated catalog. Current official Groq Docs: /docs/models.
KNOWN_GROQ_TEXT = frozenset((
    "llama-3.1-8b-instant","llama-3.3-70b-versatile","openai/gpt-oss-120b",
    "openai/gpt-oss-20b","meta-models/muse-spark-open","minimaxai/minimax-m2.7",
    "qwen/qwen3.8-27b",
))
EXCLUDED = re.compile(r"embedding|speech|audio|tts|whisper|orpheus|moderation|guard|safety|compound|rerank|tool|ocr",re.I)
# Published current Claude models think by default. Their documented low
# effort is appropriate for the already bounded current-turn text pilot.
# https://platform.claude.com/docs/en/build-with-claude/effort
CLAUDE_LOW=frozenset(("claude-fable-5-2","claude-opus-5-6","claude-sonnet-5-6","claude-haiku-5-5"))

class ProviderTextError(ModelError):
    """Only fixed app-authored diagnostics; never raw upstream content."""



def provider_name(provider):
    return NAMES[provider]


def text_only(provider):
    return provider_name(provider)+" pilot supports only the current typed text message. Disconnect for files, voice, Sky Dive, tools, Study or Plan."


def _unavailable(provider):
    return provider_name(provider)+" did not return a complete supported response. No other provider was used."


def _headers(provider,key):
    if not isinstance(provider,str) or provider not in BASE or not isinstance(key,str) or not re.fullmatch(r"[!-~]{12,512}",key):
        raise ValueError("Enter a valid provider API key.")
    if provider=="anthropic":
        return {"x-api-key":key,"anthropic-version":"2023-06-01","Accept-Encoding":"identity"}
    return {"Authorization":"Bearer "+key,"Accept-Encoding":"identity"}


def _model_id(provider,value):
    if not isinstance(value,str) or EXCLUDED.search(value):
        return False
    if provider=="anthropic":
        return bool(re.fullmatch(r"claude-[a-z0-9][a-z0-9._-]{0,100}",value))
    return provider=="groq" and bool(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._/-]{0,126}",value))


def _compatible(provider,row,key):
    if not isinstance(row,dict):
        return False
    mid=row.get("id")
    if not _model_id(provider,mid) or key in mid:
        return False
    if provider=="anthropic":
        if row.get("type")!="model" or row.get("lifecycle") not in (None,"active","deprecated"):
            return False
        limits=(("max_input_tokens",16_000),("max_tokens",bounds.MAX_TOKENS))
    else:
        if row.get("object")!="model" or row.get("active") is not True:
            return False
        known=mid in KNOWN_GROQ_TEXT
        # A new catalog entry without documented capabilities is not assumed
        # to be compatible. Never route an unknown specialty tool/model.
        for field in ("input_modalities","output_modalities"):
            values=row.get(field)
            if values is None:
                if not known:return False
            elif not isinstance(values,list) or "text" not in values:
                return False
        limits=(("context_window",16_000),("max_completion_tokens",bounds.MAX_TOKENS))
        if not known and any(row.get(name) is None for name,_ in limits):
            return False
    return all(row.get(name) is None or (type(row[name]) is int and row[name]>=minimum)
               for name,minimum in limits)


def _status(provider,response):
    if response.status_code in (401,403):
        raise ProviderTextError(provider_name(provider)+" authorization failed. Check the key and model access. No other provider was used.")
    if response.status_code==429:
        raise ProviderTextError(provider_name(provider)+" usage limit reached (HTTP 429). Check this model's provider quota. No other provider was used.")
    if response.status_code==400:
        raise ProviderTextError(provider_name(provider)+" rejected this request (HTTP 400). Check the selected model's text-chat support. No other provider was used.")
    if response.status_code==404:
        raise ProviderTextError(provider_name(provider)+" model is unavailable for this API key (HTTP 404). Choose an available model. No other provider was used.")
    if response.status_code!=200:
        raise ModelError(_unavailable(provider))


def discover(provider,key,cancelled=None):
    headers=_headers(provider,key)
    if not bounds.SLOTS.acquire(blocking=False):
        raise ModelError("Personal text pilots are busy. Try again shortly.")
    deadline=bounds.monotonic()+bounds.DEADLINE
    remaining=bounds.MAX_CATALOG_BYTES
    ids=set()
    cursor=None
    seen=set()
    try:
        with bounds._client() as client:
            for _ in range(MAX_CATALOG_PAGES if provider=="anthropic" else 1):
                bounds._check(deadline,(lambda:cancelled(True)) if cancelled is not None else None)
                params={"limit":100} if provider=="anthropic" else {}
                if cursor:params["after_id"]=cursor
                with client.stream("GET",BASE[provider]+"/models",headers=headers,params=params) as response:
                    catalog_view.status(provider_name(provider),response.status_code)
                    raw=b"".join(bounds._chunks(response,remaining,deadline,cancelled))
                remaining-=len(raw)
                body=json.loads(raw)
                if not isinstance(body,dict) or not isinstance(body.get("data"),list) or len(body["data"])>128:
                    raise ModelError(_unavailable(provider))
                if provider=="groq" and (body.get("object")!="list" or body.get("has_more",False) is not False or body.get("nextPageToken")):
                    raise ModelError(_unavailable(provider))
                catalog_view.record(provider,body["data"],key)
                ids.update(row["id"] for row in body["data"] if _compatible(provider,row,key))
                if provider=="groq":
                    break
                more=body.get("has_more")
                if type(more) is not bool:
                    raise ModelError(_unavailable(provider))
                if not more:
                    break
                cursor=body.get("last_id")
                if (not isinstance(cursor,str) or not re.fullmatch(r"claude-[a-z0-9._-]{1,100}",cursor)
                        or key in cursor or cursor in seen or remaining<=0
                        or not body["data"] or not isinstance(body["data"][-1],dict) or body["data"][-1].get("id")!=cursor):
                    raise ModelError(_unavailable(provider))
                seen.add(cursor)
            else:
                raise ModelError(_unavailable(provider))  # incomplete catalog, no fake list
        if not ids and not catalog_view.has_rows():
            raise ModelError(_unavailable(provider))
        return tuple(sorted(ids))
    except (ReplyCancelled,catalog_view.CatalogStatusError):raise
    except (ModelError,httpx.HTTPError,ValueError,TypeError,KeyError,UnicodeError,RecursionError):
        raise ModelError("Could not list compatible "+provider_name(provider)+" models. Check your key and retry.") from None
    finally:
        bounds.SLOTS.release()


def _events(response,deadline,cancelled):
    data=[]
    name=None
    for line in bounds._lines(response,deadline,cancelled):
        bounds._check(deadline,cancelled)
        if not line:
            if data:
                yield name,b"\n".join(data)
            elif name:
                raise ValueError
            data,name=[],None
        elif line.startswith(b":"):
            continue
        elif line.startswith(b"event:"):
            if name is not None:
                raise ValueError
            name=line[6:].strip().decode("ascii")
        elif line.startswith(b"data:"):
            data.append(line[5:].lstrip(b" "))
        else:
            raise ValueError
    if data or name:
        raise ValueError


class _Answer:
    def __init__(self):self.parts=[];self.size=0
    def append(self,text):
        if not isinstance(text,str):
            raise ValueError
        self.size+=len(text.encode("utf-8"))
        if self.size>bounds.MAX_ANSWER_BYTES:
            raise ValueError
        self.parts.append(text)
    def result(self,key):
        answer="".join(self.parts).strip()
        if not answer or key in answer or re.search(r"</?think",answer,re.I):
            raise ValueError
        return answer


def _claude(events,answer):
    started=False
    stopped=False
    block=None
    block_kind=None
    next_block=0
    for name,raw in events:
        event=json.loads(raw)
        kind=event.get("type")
        if name!=kind:
            raise ValueError
        if kind=="ping":continue
        if kind=="message_start" and not started:
            message=event.get("message",{})
            if message.get("type")!="message" or message.get("role")!="assistant" or message.get("content")!=[]:
                raise ValueError
            started=True
        elif not started or stopped and kind!="message_stop":
            raise ValueError
        elif kind=="content_block_start":
            index=event.get("index")
            content=event.get("content_block",{})
            if block is not None or type(index) is not int or index!=next_block or not isinstance(content,dict):
                raise ValueError
            block=index
            block_kind=content.get("type")
            # Current Claude streams include reasoning blocks even when the
            # request does not ask for them. Discard only the documented
            # shapes; never expose or keep reasoning or opaque signatures.
            # https://platform.claude.com/docs/en/build-with-claude/streaming
            if block_kind=="text":answer.append(content.get("text",""))
            elif block_kind=="thinking":
                if any(k not in ("type","thinking","signature") for k in content) or not all(
                    isinstance(content.get(k,""),str) for k in ("thinking","signature")):raise ValueError
            elif block_kind=="redacted_thinking":
                if set(content)!={"type","data"} or not isinstance(content["data"],str):raise ValueError
            else:raise ValueError
        elif kind=="content_block_delta":
            delta=event.get("delta",{})
            if block is None or event.get("index")!=block or not isinstance(delta,dict):
                raise ValueError
            dtype=delta.get("type")
            if block_kind=="text" and dtype=="text_delta":answer.append(delta.get("text"))
            elif block_kind=="thinking" and dtype in ("thinking_delta","signature_delta"):
                field="thinking" if dtype=="thinking_delta" else "signature"
                if set(delta)!={"type",field} or not isinstance(delta[field],str):raise ValueError
            else:raise ValueError
        elif kind=="content_block_stop":
            if block is None or event.get("index")!=block:
                raise ValueError
            block=None
            block_kind=None
            next_block+=1
        elif kind=="message_delta":
            reason=event.get("delta",{}).get("stop_reason")
            if block is not None or next_block<1:raise ValueError
            if reason=="max_tokens":
                raise ProviderTextError("Claude reached the response limit before completing. Try a shorter prompt or a lower-effort model. No other provider was used.")
            if reason!="end_turn":raise ValueError
            stopped=True
        elif kind=="message_stop":
            if started and stopped and block is None:
                return
            raise ValueError
        else:
            raise ValueError
    raise ValueError


def _groq(events,answer):
    stopped=False
    for name,raw in events:
        if name not in (None,"message"):
            raise ValueError
        if raw==b"[DONE]":
            if stopped:return
            raise ValueError
        event=json.loads(raw)
        choices=event.get("choices")
        if "error" in event or not isinstance(choices,list) or len(choices)>1:
            raise ValueError
        if not choices:continue # usage-only chunk
        if stopped:raise ValueError
        choice=choices[0]
        delta=choice.get("delta",{})
        reason=choice.get("finish_reason")
        if (not isinstance(delta,dict) or delta.get("tool_calls") or delta.get("function_call")
                or delta.get("role") not in (None,"assistant") or reason not in (None,"stop")):
            raise ValueError
        answer.append(delta.get("content") or "")
        stopped=reason=="stop"
    raise ValueError


def reply(conn,message,cancelled=None):
    provider=conn.provider
    if not isinstance(provider,str) or provider not in BASE:
        raise ModelError("Unsupported personal text provider.")
    if (not _model_id(provider,conn.model) or conn.model not in conn.models
            or conn.search!="off" or conn.speech or not isinstance(message,str) or not message.strip()
            or len(message.encode("utf-8"))>bounds.MAX_INPUT_BYTES):
        raise ModelError(text_only(provider)+" Use up to 8,000 UTF-8 bytes.")
    headers=_headers(provider,conn.key)
    if not bounds.SLOTS.acquire(blocking=False):
        raise ModelError("Personal text pilots are busy. Try again shortly.")
    deadline=bounds.monotonic()+bounds.DEADLINE
    body={"model":conn.model,"messages":[{"role":"user","content":message}],"stream":True}
    body["max_tokens" if provider=="anthropic" else "max_completion_tokens"]=bounds.MAX_TOKENS
    if provider=="anthropic" and conn.model in CLAUDE_LOW:
        body["output_config"]={"effort":"low"}
    path="/messages" if provider=="anthropic" else "/chat/completions"
    try:
        bounds._check(deadline,cancelled)
        answer=_Answer()
        with bounds._client() as client, client.stream("POST",BASE[provider]+path,headers=headers,json=body) as response:
            _status(provider,response)
            if not response.headers.get("Content-Type","").lower().startswith("text/event-stream"):
                raise ValueError
            (_claude if provider=="anthropic" else _groq)(_events(response,deadline,cancelled),answer)
        bounds._check(deadline,cancelled)
        return answer.result(conn.key)
    except (ReplyCancelled,ProviderTextError):
        raise
    except (ModelError,httpx.HTTPError,ValueError,AttributeError,TypeError,KeyError,UnicodeError,RecursionError):
        raise ModelError(_unavailable(provider)) from None
    finally:
        bounds.SLOTS.release()
