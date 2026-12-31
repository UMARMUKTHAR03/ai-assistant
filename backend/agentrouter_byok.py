"""Fixed root AgentRouter endpoint for explicitly attested promotional credits.

No provider-side free balance or payment verification is asserted. No redirects,
web, tools, voice, alternate model, retry, or fallback. Never send to co host.
"""
import json
import re

import httpx
from backend import catalog_view

from backend import deepseek_byok as bounds
from backend.model import ModelError, ReplyCancelled

BASE = "https://agentrouter.org/v1"
ATTESTATION = "Confirm this personal AgentRouter account uses promotional credits only, has no payment method or paid funds, and will not top up. Free balance is not independently verified."
TEXT_ONLY = "AgentRouter supports only the current typed text message with an attested free-credit account. No automatic fallback, voice, tools, files, or web."
GENERATION_ERROR = "AgentRouter did not return a complete supported response. No other provider was used. Check the official dashboard."
CLIENT_ACCESS_ERROR = "AgentRouter reported that ChatTPG is not an authorized client. The key itself was not verified. Contact AgentRouter about approved web-app API access; no other provider was used."
MAX_ERROR_BYTES = 8 * 1024
# Fixed user-facing categories only: never reflect status values, URLs,
# exception messages, upstream content, headers, model lists or credentials.
_CATALOG_DIAGNOSTICS = {
    "access": "AgentRouter denied catalog access. Check this key and model-list permissions on its official dashboard.",
    "redirect": "AgentRouter returned a redirect instead of a model list. Confirm your API base on the official dashboard; the redirect was not followed.",
    "billing": "AgentRouter requires billing access for this catalog request. Check your account eligibility; do not add paid credits.",
    "rate": "AgentRouter limited the catalog request. Check your provider's request limits and wait before trying again manually.",
    "request": "AgentRouter rejected the catalog request. Confirm your API base and access on its official dashboard.",
    "unavailable": "AgentRouter's catalog service did not respond successfully. Check provider availability before trying again manually.",
    "non_json": "AgentRouter returned a non-JSON catalog response, possibly an access challenge. Check official API access; ChatTPG does not bypass challenges.",
    "encoding": "AgentRouter returned an unsupported catalog encoding. Check the provider's supported model-list response format.",
    "timeout": "AgentRouter's catalog check timed out. Check provider availability before trying again manually.",
    "transport": "ChatTPG could not reach the AgentRouter catalog over its verified connection. Check provider availability.",
    "shape": "AgentRouter returned an invalid or unsupported catalog structure. Check its official model-list API format.",
    "bounds": "AgentRouter returned a catalog outside the supported single-page size limits. Check its official model-list API format.",
    "empty": "No compatible named text models appeared in the AgentRouter catalog. Check your listed model types and access on its official dashboard.",
}
CATALOG_ERROR = "AgentRouter did not return a valid model catalog. Check the key and access on the official dashboard. No generation was sent."


def _catalog_failure(category):
    return ModelError(_CATALOG_DIAGNOSTICS[category] + " No generation was sent.")


def _json(raw):
    def unique(pairs):
        values = {}
        for key, value in pairs:
            if key in values:
                raise ValueError
            values[key] = value
        return values
    return json.loads(raw, object_pairs_hook=unique)


def _client_denied(response, key, check):
    """Recognize only the provider's fixed error code; never expose its body."""
    if (response.headers.get("Content-Type", "").split(";", 1)[0].strip().lower() != "application/json"
            or response.headers.get("Content-Encoding", "identity").lower() != "identity"):
        check()
        return False
    try:
        raw=bytearray()
        for chunk in response.iter_raw():
            check()
            if len(raw)+len(chunk)>MAX_ERROR_BYTES:return False
            raw.extend(chunk)
        check()
        if key.encode() in raw:return False
        obj=_json(raw)
        if not isinstance(obj,dict):return False
        error=obj.get("error")
        return obj.get("type")=="unauthorized_client_error" or (
            isinstance(error,dict) and error.get("type")=="unauthorized_client_error")
    except (httpx.HTTPError,ValueError,TypeError,UnicodeError,RecursionError):
        check()
        return False


def _model_id(name):
    # Only named text-model candidates, not generic router/auto aliases or
    # obviously non-text endpoints. Authenticated listing is still required;
    # the catalog does not prove completion protocol compatibility.
    return (isinstance(name,str)
            and bool(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._/-]{0,126}",name))
            and not re.search(r"(^|[/._-])(auto|default|router|embedding|image|video|audio|speech|tts|whisper|moderation|rerank|realtime|search|tool)([/._-]|$)",name,re.I))


def _catalog(raw, key):
    if key.encode() in raw:
        raise _catalog_failure("shape")
    try:
        data = _json(raw)
    except (ValueError, TypeError, KeyError, UnicodeError, RecursionError):
        raise _catalog_failure("shape") from None
    if not isinstance(data, dict) or "error" in data or data.get("object") not in (None, "list"):
        raise _catalog_failure("shape")
    rows = data.get("data")
    if not isinstance(rows, list):
        raise _catalog_failure("shape")
    if len(rows) > 128 or data.get("has_more", False) is not False:
        raise _catalog_failure("bounds")
    catalog_view.record("agentrouter",rows,key)
    ids = set()
    for row in rows:
        if not isinstance(row, dict) or row.get("object") != "model":
            continue
        name = row.get("id")
        if _model_id(name) and key not in name:
            # A catalog entry is not an assertion about capability, price,
            # protocol compatibility or entitlement.
            ids.add(name)
    if not ids and not catalog_view.has_rows():
        raise _catalog_failure("empty")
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
                raise _catalog_failure("timeout")
        check()
        headers = {"Authorization": "Bearer " + key, "Accept-Encoding": "identity"}
        with bounds._client() as client, client.stream("GET", BASE + "/models", headers=headers) as response:
            status=response.status_code
            if status in (401, 403):
                diagnosis=CLIENT_ACCESS_ERROR if _client_denied(response,key,check) else _CATALOG_DIAGNOSTICS["access"]
                raise catalog_view.CatalogStatusError(diagnosis+f" (HTTP {status}). No generation was sent.")
            if 300 <= status < 400:
                raise _catalog_failure("redirect")
            if status == 402:
                raise _catalog_failure("billing")
            if status == 429:
                raise catalog_view.CatalogStatusError(_CATALOG_DIAGNOSTICS["rate"]+" (HTTP 429). No generation was sent.")
            if 400 <= status < 500:
                raise _catalog_failure("request")
            if status != 200:
                raise _catalog_failure("unavailable")
            if response.headers.get("Content-Type", "").split(";", 1)[0].strip().lower() != "application/json":
                raise _catalog_failure("non_json")
            if response.headers.get("Content-Encoding", "identity").lower() != "identity":
                raise _catalog_failure("encoding")
            raw = bytearray()
            for chunk in response.iter_raw():
                check()
                if len(raw) + len(chunk) > bounds.MAX_CATALOG_BYTES:
                    raise _catalog_failure("bounds")
                raw.extend(chunk)
            check()
        return _catalog(raw, key)
    except httpx.TimeoutException:
        raise _catalog_failure("timeout") from None
    except httpx.HTTPError:
        raise _catalog_failure("transport") from None
    except (ValueError, TypeError, KeyError, UnicodeError, RecursionError):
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
                diagnosis=CLIENT_ACCESS_ERROR if _client_denied(response,conn.key,check) else "AgentRouter authorization or access failed. Check the personal key and model. No other provider was used."
                raise ModelError(diagnosis+f" (HTTP {response.status_code}).")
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
