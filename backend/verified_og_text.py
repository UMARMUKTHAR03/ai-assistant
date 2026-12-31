"""Bounded direct OpenAI/Gemini text-only BYOK; no advanced adapter/fallback."""
import json
import re
from datetime import date

import httpx
from backend import catalog_view
from backend import deepseek_byok as bounds, extra_text_byok as framing
from backend.model import ModelError, ReplyCancelled

NAMES={"openai-typed":"OpenAI","gemini-typed":"Google Gemini"}
BASE={"openai-typed":"https://api.openai.com/v1","gemini-typed":"https://generativelanguage.googleapis.com/v1beta"}
EXCLUDED=re.compile(r"embedding|audio|speech|voice|whisper|nano[-_]?banana|omni|lyria|veo|realtime|image|video|tts|transcribe|moderation|guard|computer-use|deep-research|codex|live-|search|rerank|tool|robotics",re.I)
MAX_PAGES=100  # byte, time and concurrency limits still apply
PAGE_SIZE=100
MAX_CURSOR=512
# Google documents these retired IDs as transparently redirected or unavailable.
# Do not offer a selection that can silently change its model or price:
# https://ai.google.dev/gemini-api/docs/deprecations
# https://ai.google.dev/gemini-api/docs/models/gemini-3.5-flash
RETIRED_GEMINI=frozenset((
    "gemini-2.0-flash","gemini-2.0-flash-001","gemini-2.0-flash-lite",
    "gemini-2.0-flash-lite-001","gemini-2.5-flash","gemini-2.5-pro",
    "gemini-3.5-flash","gemini-3.7-flash","gemini-4-argon",
    "gemini-3-pro-preview","gemini-3.1-flash-lite-preview",
))
# Only documented model-specific settings, not speculative defaults for new IDs.
# https://ai.google.dev/gemini-api/docs/generate-content/thinking
GEMINI_MINIMAL=frozenset(("gemini-3.1-flash-lite","gemini-3.5-flash-lite",
    "gemini-3.6-flash","gemini-3-flash-preview","gemini-helium"))
GEMINI_LOW=frozenset(("gemini-3.8-flash","gemini-3.1-pro-preview",
    "gemini-4-hydrogen","gemini-4-neon","gemini-4-carbon"))
# Published free tier exclusions; this is not a check of a specific project's
# billing state or remaining quota. https://ai.google.dev/gemini-api/docs/pricing
GEMINI_PAID_ONLY=frozenset(("gemini-4-carbon","gemini-4-neon","gemini-3.1-pro-preview"))
GEMINI_IDLE_SECONDS=15
# Official current OpenAI model pages document low reasoning effort; total
# completion-token budget is unchanged and no premium service tier is requested.
OPENAI_LOW=frozenset(("gpt-6.3-astra","gpt-6.2-sol","gpt-6.1-terra","gpt-6-luna"))


class DirectTextError(ModelError):
    pass


def _id(provider,value):
    if not isinstance(value,str) or not re.fullmatch(r"[A-Za-z0-9._-]{2,128}",value) or EXCLUDED.search(value):return False
    if provider=="openai-typed":return not re.search(r"cyber|daybreak|rosalind|^gpt-5\.(?:2|4|5)-pro(?:-|$)",value,re.I) and (value=="chat-latest" or bool(re.match(r"^(?:gpt-4o(?:[.\-]|$)|gpt-[4-9](?:[.\-]|$)|o[134](?:[.\-]|$))",value)))
    return provider=="gemini-typed" and bool(re.fullmatch(
        r"gemini-(?:[2-9](?:\.[0-9]+)?-(?:flash(?:-lite)?|pro|ultra|neon|carbon|hydrogen|helium)(?:[.-][a-z0-9]+)*|(?:flash(?:-lite)?|pro)-latest|helium)",value))


def _headers(provider,key):
    if provider not in BASE or not isinstance(key,str) or not re.fullmatch(r"[!-~]{12,512}",key):raise ValueError("Enter a valid provider API key.")
    return {("Authorization" if provider=="openai-typed" else "x-goog-api-key"):("Bearer "+key if provider=="openai-typed" else key),"Accept-Encoding":"identity"}


def _error(provider):
    return NAMES[provider]+" did not return a complete supported response. No other provider was used."


def _gemini_error(message):
    # Only fixed, application-authored descriptions. Never provider bodies,
    # prompt content, headers, IDs, or exception strings.
    return DirectTextError("Google Gemini "+message+" No other provider was used.")


def _gemini_status(status,model):
    tier=" This model requires the paid tier, not the Free tier." if model in GEMINI_PAID_ONLY else ""
    if status==400:
        raise _gemini_error("rejected this request (HTTP 400). Choose a supported model and check its access.")
    if status==404:
        legacy=" Gemini 2.5 Flash-Lite is restricted to projects with previous access." if model=="gemini-2.5-flash-lite" else ""
        raise _gemini_error("model is unavailable for this API key (HTTP 404)."+legacy+tier+
            " Choose another explicitly listed model or reconnect to refresh your key's catalog.")
    if status in (401,403):
        raise _gemini_error("authorization failed. Check the key, model access and free-tier eligibility."+tier)
    if status==429:
        raise _gemini_error("usage limit reached (HTTP 429)."+tier+
            " Check this model's project quota and tier in Google AI Studio. A listed model does not guarantee generation access.")
    if status in (500,502,503,504):
        raise _gemini_error("is temporarily unavailable. Check provider status before retrying.")
    if status!=200:
        raise ValueError


def _gemini_generation_config(model):
    config={"maxOutputTokens":bounds.MAX_TOKENS,"candidateCount":1,"responseModalities":["TEXT"]}
    # Thought and visible output tokens share the cap. Favor the documented
    # lowest reasoning effort for short text responses without raising the cap.
    if model in GEMINI_MINIMAL:
        config["thinkingConfig"]={"thinkingLevel":"MINIMAL","includeThoughts":False}
    elif model in GEMINI_LOW:
        config["thinkingConfig"]={"thinkingLevel":"LOW","includeThoughts":False}
    elif model=="gemini-2.5-flash-lite":
        config["thinkingConfig"]={"thinkingBudget":0,"includeThoughts":False}
    return config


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
                    catalog_view.status(NAMES[provider],response.status_code)
                    if response.headers.get("Content-Type","").split(";",1)[0].strip().lower()!="application/json":raise ValueError
                    raw=b"".join(bounds._chunks(response,remaining,deadline,cancelled))
                # Never return reflected key or unbounded provider metadata.
                if key.encode() in raw:raise ValueError
                remaining-=len(raw);data=_json(raw)
                rows=data.get("data" if openai else "models")
                if not isinstance(rows,list) or len(rows)>PAGE_SIZE or (openai and data.get("object")!="list"):raise ValueError
                catalog_view.record(provider,rows,key)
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
                        if (not _id(provider,mid) or mid in RETIRED_GEMINI or key in mid or not isinstance(methods,list) or "generateContent" not in methods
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
        if not ids and not catalog_view.has_rows():raise ValueError
        return tuple(sorted(ids))
    except (ReplyCancelled,catalog_view.CatalogStatusError):raise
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
        if reason=="length":raise DirectTextError("OpenAI reached the response limit before completing. Try a shorter prompt or a lower-effort supported model. No other provider was used.")
        if reason=="content_filter":raise DirectTextError("OpenAI stopped this response under its content policy. No other provider was used.")
        if (not isinstance(delta,dict) or type(c.get("index",0)) is not int or c.get("index",0)!=0 or delta.get("role") not in (None,"assistant")
                or delta.get("tool_calls") or delta.get("function_call") or delta.get("audio") or delta.get("refusal")
                or reason not in (None,"stop")):raise ValueError
        answer.append(delta.get("content") or "")
        stopped=reason=="stop"
    raise ValueError


def _gemini(events,answer,key):
    stopped=False
    # These are documented response-only metadata; keep none of it. A chunk
    # with an unknown shape, a tool, media, or a blocked prompt fails closed.
    metadata_fields=frozenset(("candidates","usageMetadata","modelVersion",
        "responseId","modelStatus","promptFeedback","serviceTier"))
    for name,raw in events:
        if name not in (None,"message") or key.encode() in raw:raise ValueError
        event=_json(raw)
        candidates=event.get("candidates")
        if "error" in event:raise ValueError
        feedback=event.get("promptFeedback")
        status=event.get("modelStatus")
        if feedback is not None and not isinstance(feedback,dict) or status is not None and not isinstance(status,dict):raise ValueError
        if feedback and feedback.get("blockReason"):
            raise _gemini_error("blocked this request. No reply was saved.")
        if status and status.get("modelStage")=="RETIRED":
            raise _gemini_error("reported the selected model is retired. Refresh the model list.")
        if candidates in (None,[]):
            # APIs may send metadata separately before/after candidate chunks.
            # Require some documented metadata, not an arbitrary empty event.
            if set(event)<=metadata_fields and set(event)-{"candidates"}:continue
            raise ValueError
        if stopped or not isinstance(candidates,list) or len(candidates)!=1:raise ValueError
        c=candidates[0];content=c.get("content");reason=c.get("finishReason")
        if content is None:content={}
        if not isinstance(content,dict):raise ValueError
        if type(c.get("index",0)) is not int or c.get("index",0)!=0 or content.get("role") not in (None,"model"):raise ValueError
        if reason in ("MAX_TOKENS","CONTINUATION"):
            raise _gemini_error("reached the response limit before completing. Try a shorter prompt or a lower-effort supported model.")
        if reason in ("SAFETY","RECITATION","LANGUAGE","BLOCKLIST","PROHIBITED_CONTENT","SPII","ESCALATION","PUP_LIMITED_DISABLED"):
            raise _gemini_error("stopped this response under its content or account policy. No partial reply was saved.")
        if reason not in (None,"","STOP"):raise ValueError
        parts=content.get("parts",[])
        if not isinstance(parts,list) or len(parts)>128:raise ValueError
        for part in parts:
            if type(part) is not dict or any(k not in ("text","thought","thoughtSignature","partMetadata") for k in part):raise ValueError
            text=part.get("text","")
            if (not isinstance(text,str) or "thought" in part and type(part["thought"]) is not bool
                    or "thoughtSignature" in part and not isinstance(part["thoughtSignature"],str)
                    or "partMetadata" in part and not isinstance(part["partMetadata"],dict)):raise ValueError
            if part.get("thought") is True:continue
            # Neither opaque reasoning signatures nor other metadata reach UI.
            answer.append(text)
        stopped=reason=="STOP"
    if not stopped:
        raise _gemini_error("ended the connection before completing its reply. No partial reply was saved.")
    if not "".join(answer.parts).strip():
        raise _gemini_error("completed without visible text. Select a compatible text model.")


def reply(conn,message,cancelled=None):
    provider=conn.provider
    if provider=="gemini-typed" and conn.model in RETIRED_GEMINI:
        raise _gemini_error("model is retired. Refresh the model list and select an available model; it was not silently replaced.")
    if provider not in NAMES or not _id(provider,conn.model) or conn.model not in conn.models or conn.search!="off" or conn.speech or not isinstance(message,str) or not message.strip() or len(message.encode("utf-8"))>bounds.MAX_INPUT_BYTES:
        raise ModelError("Send only a current typed message of at most 8,000 UTF-8 bytes.")
    headers=_headers(provider,conn.key)
    if not bounds.SLOTS.acquire(False):raise ModelError("Personal text pilots are busy. Try again shortly.")
    deadline=bounds.monotonic()+bounds.DEADLINE
    openai=provider=="openai-typed"
    if openai:
        url=BASE[provider]+"/chat/completions"
        body={"model":conn.model,"messages":[{"role":"user","content":message}],"stream":True,"max_completion_tokens":bounds.MAX_TOKENS,"store":False,"service_tier":"default","modalities":["text"]}
        if conn.model in OPENAI_LOW:body["reasoning_effort"]="low"
        params={}
    else:
        url=BASE[provider]+"/models/"+conn.model+":streamGenerateContent"
        body={"contents":[{"role":"user","parts":[{"text":message}]}],"generationConfig":_gemini_generation_config(conn.model)}
        params={"alt":"sse"}
    try:
        bounds._check(deadline,cancelled)
        answer=framing._Answer()
        # A modest bounded idle window accommodates documented first-token
        # reasoning latency. The existing deadline, raw byte and concurrency
        # limits remain enforced; this is never retried automatically.
        extra={} if openai else {"timeout":httpx.Timeout(GEMINI_IDLE_SECONDS,connect=5)}
        with bounds._client() as client,client.stream("POST",url,params=params,headers=headers,json=body,**extra) as response:
            if not openai:_gemini_status(response.status_code,conn.model)
            if openai and response.status_code==400:raise DirectTextError("OpenAI rejected this request (HTTP 400). Check the selected model's Chat Completions support. No other provider was used.")
            if openai and response.status_code==404:raise DirectTextError("OpenAI model is unavailable for this API key (HTTP 404). Choose an available model. No other provider was used.")
            if response.status_code in (401,403):raise DirectTextError(NAMES[provider]+" authorization failed. Check the key and model access.")
            if response.status_code==429:raise DirectTextError(NAMES[provider]+" usage limit reached. Retry later or disconnect.")
            if response.status_code!=200 or response.headers.get("Content-Type","").split(";",1)[0].strip().lower()!="text/event-stream":raise ValueError
            events=framing._events(response,deadline,cancelled)
            (_openai if openai else _gemini)(events,answer,conn.key)
        bounds._check(deadline,cancelled)
        return answer.result(conn.key)
    except (ReplyCancelled,DirectTextError):raise
    except httpx.ReadTimeout:
        if not openai:raise _gemini_error(f"reached the {GEMINI_IDLE_SECONDS}-second response idle time limit. No complete reply was saved. Check provider availability or choose another model.") from None
        raise ModelError(_error(provider)) from None
    except httpx.ConnectTimeout:
        if not openai:raise _gemini_error("connection reached the time limit before a response. Check provider availability before retrying.") from None
        raise ModelError(_error(provider)) from None
    except httpx.TimeoutException:
        if not openai:raise _gemini_error("did not respond within the time limit. Check provider availability before retrying.") from None
        raise ModelError(_error(provider)) from None
    except (ModelError,httpx.HTTPError,ValueError,TypeError,KeyError,AttributeError,UnicodeError,RecursionError):
        raise ModelError(_error(provider)) from None
    finally:bounds.SLOTS.release()
