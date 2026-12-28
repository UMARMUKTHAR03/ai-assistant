"""Bounded direct OpenAI/Gemini text-only BYOK; no advanced adapter/fallback."""
import json
import re
from datetime import date

import httpx
from backend import deepseek_byok as bounds, extra_text_byok as framing
from backend.model import ModelError, ReplyCancelled

NAMES={"openai-typed":"OpenAI","gemini-typed":"Google Gemini"}
BASE={"openai-typed":"https://api.openai.com/v1","gemini-typed":"https://generativelanguage.googleapis.com/v1beta"}
EXCLUDED=re.compile(r"embedding|audio|speech|voice|whisper|nano[-_]?banana|omni|lyria|veo|realtime|image|video|tts|transcribe|moderation|guard|computer-use|deep-research|codex|live-|search|rerank|tool|robotics",re.I)
MAX_PAGES=5
PAGE_SIZE=100
MAX_CURSOR=512


class DirectTextError(ModelError):
    pass


def _id(provider,value):
    if not isinstance(value,str) or not re.fullmatch(r"[A-Za-z0-9._-]{2,128}",value) or EXCLUDED.search(value):return False
    if provider=="openai-typed":return bool(re.match(r"^(?:gpt-4o(?:[.\-]|$)|gpt-[4-9](?:[.\-]|$)|o[134](?:[.\-]|$))",value))
    return provider=="gemini-typed" and bool(re.fullmatch(
        r"gemini-(?:[2-9](?:\.[0-9]+)?-(?:flash(?:-lite)?|pro|ultra|neon|carbon|hydrogen|helium)(?:[.-][a-z0-9]+)*|(?:flash(?:-lite)?|pro)-latest)",value))


def _headers(provider,key):
    if provider not in BASE or not isinstance(key,str) or not re.fullmatch(r"[!-~]{12,512}",key):raise ValueError("Enter a valid provider API key.")
    return {("Authorization" if provider=="openai-typed" else "x-goog-api-key"):("Bearer "+key if provider=="openai-typed" else key),"Accept-Encoding":"identity"}


def _error(provider):
    return NAMES[provider]+" did not return a complete supported response. No other provider was used."


def _json(raw):
    def unique(pairs):
        out={}
        for k,v in pairs:
            if k in out:raise ValueError
            out[k]=v
        return out
    data=json.loads(raw,object_pairs_hook=unique)
    if not isinstance(data,dict):raise ValueError
    return data


def discover(provider,key,cancelled=None):
    headers=_headers(provider,key)
    if not bounds.SLOTS.acquire(False):raise ModelError("Personal text pilots are busy. Try again shortly.")
    deadline=bounds.monotonic()+bounds.DEADLINE
    openai=provider=="openai-typed";cursor=None;seen=set();ids=set();remaining=bounds.MAX_CATALOG_BYTES
    try:
        with bounds._client() as client:
            for _ in range(MAX_PAGES):
                params={"limit":PAGE_SIZE} if openai else {"pageSize":PAGE_SIZE}
                if cursor:params["after" if openai else "pageToken"]=cursor
                bounds._check(deadline,(lambda:cancelled(True)) if cancelled is not None else None)
                with client.stream("GET",BASE[provider]+"/models",headers=headers,params=params) as response:
                    if response.headers.get("Content-Type","").split(";",1)[0].strip().lower()!="application/json":raise ValueError
                    raw=b"".join(bounds._chunks(response,remaining,deadline,cancelled))
                # Never return reflected key or unbounded provider metadata.
                if key.encode() in raw:raise ValueError
                remaining-=len(raw);data=_json(raw)
                rows=data.get("data" if openai else "models")
                if not isinstance(rows,list) or len(rows)>PAGE_SIZE or (openai and data.get("object")!="list"):raise ValueError
                for row in rows:
                    if not isinstance(row,dict):continue
                    if openai:
                        mid=row.get("id")
                        if row.get("object")!="model" or not _id(provider,mid) or key in mid:continue
                        shutdown=row.get("shutdown_date")
                        if shutdown is not None:
                            if not isinstance(shutdown,str) or date.fromisoformat(shutdown)<=date.today():continue
                    else:
                        name=row.get("name")
                        if not isinstance(name,str) or not name.startswith("models/"):continue
                        mid=name[7:]
                        methods=row.get("supportedGenerationMethods")
                        if (not _id(provider,mid) or key in mid or not isinstance(methods,list) or "generateContent" not in methods
                                or type(row.get("inputTokenLimit")) is not int or row["inputTokenLimit"]<8192
                                or type(row.get("outputTokenLimit")) is not int or row["outputTokenLimit"]<bounds.MAX_TOKENS):continue
                    ids.add(mid)
                if openai:
                    more=data.get("has_more",False)
                    if type(more) is not bool:raise ValueError
                    if not more:break
                    cursor=data.get("last_id")
                    if (not isinstance(cursor,str) or not rows or not isinstance(rows[-1],dict) or rows[-1].get("id")!=cursor
                            or not re.fullmatch(r"[A-Za-z0-9._:-]{1,128}",cursor)):raise ValueError
                else:
                    cursor=data.get("nextPageToken")
                    if cursor in (None,""):break
                    if not isinstance(cursor,str) or not re.fullmatch(r"[A-Za-z0-9._~+\-/=]{1,512}",cursor):raise ValueError
                if len(cursor)>MAX_CURSOR or key in cursor or cursor in seen or remaining<=0:raise ValueError
                seen.add(cursor)
            else:raise ValueError
        if not ids:raise ValueError
        return tuple(sorted(ids))
    except ReplyCancelled:raise
    except (httpx.HTTPError,ValueError,TypeError,KeyError,AttributeError,UnicodeError,RecursionError,ModelError):
        raise ModelError("Could not list compatible "+NAMES[provider]+" models. Check your key and retry.") from None
    finally:bounds.SLOTS.release()


def _openai(events,answer,key):
    stopped=False
    for name,raw in events:
        if name not in (None,"message"):raise ValueError
        if raw==b"[DONE]":
            if stopped:return
            raise ValueError
        if key.encode() in raw:raise ValueError
        event=_json(raw)
        choices=event.get("choices")
        if "error" in event or not isinstance(choices,list) or len(choices)>1:raise ValueError
        if not choices:continue
        if stopped:raise ValueError
        c=choices[0];delta=c.get("delta");reason=c.get("finish_reason")
        if (not isinstance(delta,dict) or type(c.get("index",0)) is not int or c.get("index",0)!=0 or delta.get("role") not in (None,"assistant")
                or delta.get("tool_calls") or delta.get("function_call") or delta.get("audio") or delta.get("refusal")
                or reason not in (None,"stop")):raise ValueError
        answer.append(delta.get("content") or "")
        stopped=reason=="stop"
    raise ValueError


def _gemini(events,answer,key):
    stopped=False
    for name,raw in events:
        if name not in (None,"message") or key.encode() in raw:raise ValueError
        event=_json(raw)
        candidates=event.get("candidates")
        if "error" in event or event.get("promptFeedback",{}).get("blockReason"):raise ValueError
        if candidates in (None,[]): # optional usage/metadata only
            if "usageMetadata" in event:continue
            raise ValueError
        if stopped or not isinstance(candidates,list) or len(candidates)!=1:raise ValueError
        c=candidates[0];content=c.get("content",{});reason=c.get("finishReason")
        if type(c.get("index",0)) is not int or c.get("index",0)!=0 or reason not in (None,"STOP") or content.get("role") not in (None,"model"):raise ValueError
        parts=content.get("parts",[])
        if not isinstance(parts,list) or len(parts)>128:raise ValueError
        for part in parts:
            if type(part) is not dict or any(k not in ("text","thought","thoughtSignature") for k in part):raise ValueError
            text=part.get("text","")
            if not isinstance(text,str) or "thought" in part and type(part["thought"]) is not bool:raise ValueError
            if part.get("thought") is True:continue
            answer.append(text)
        stopped=reason=="STOP"
    if not stopped:raise ValueError


def reply(conn,message,cancelled=None):
    provider=conn.provider
    if provider not in NAMES or not _id(provider,conn.model) or conn.model not in conn.models or conn.search!="off" or conn.speech or not isinstance(message,str) or not message.strip() or len(message.encode("utf-8"))>bounds.MAX_INPUT_BYTES:
        raise ModelError("Send only a current typed message of at most 8,000 UTF-8 bytes.")
    headers=_headers(provider,conn.key)
    if not bounds.SLOTS.acquire(False):raise ModelError("Personal text pilots are busy. Try again shortly.")
    deadline=bounds.monotonic()+bounds.DEADLINE
    openai=provider=="openai-typed"
    if openai:
        url=BASE[provider]+"/chat/completions"
        body={"model":conn.model,"messages":[{"role":"user","content":message}],"stream":True,"max_completion_tokens":bounds.MAX_TOKENS,"store":False,"service_tier":"default","modalities":["text"]}
        params={}
    else:
        url=BASE[provider]+"/models/"+conn.model+":streamGenerateContent"
        body={"contents":[{"role":"user","parts":[{"text":message}]}],"generationConfig":{"maxOutputTokens":bounds.MAX_TOKENS,"candidateCount":1,"responseModalities":["TEXT"]}}
        params={"alt":"sse"}
    try:
        bounds._check(deadline,cancelled)
        answer=framing._Answer()
        with bounds._client() as client,client.stream("POST",url,params=params,headers=headers,json=body) as response:
            if response.status_code in (401,403):raise DirectTextError(NAMES[provider]+" authorization failed. Check the key and model access.")
            if response.status_code==429:raise DirectTextError(NAMES[provider]+" usage limit reached. Retry later or disconnect.")
            if response.status_code!=200 or response.headers.get("Content-Type","").split(";",1)[0].strip().lower()!="text/event-stream":raise ValueError
            events=framing._events(response,deadline,cancelled)
            (_openai if openai else _gemini)(events,answer,conn.key)
        bounds._check(deadline,cancelled)
        return answer.result(conn.key)
    except (ReplyCancelled,DirectTextError):raise
    except (ModelError,httpx.HTTPError,ValueError,TypeError,KeyError,AttributeError,UnicodeError,RecursionError):
        raise ModelError(_error(provider)) from None
    finally:bounds.SLOTS.release()
