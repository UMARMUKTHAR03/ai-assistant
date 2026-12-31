"""Manual OpenRouter key, authenticated catalog, zero-price text only."""
import json,re
from decimal import Decimal
from backend import deepseek_byok as bounds
from backend.model import ModelError,ReplyCancelled
import httpx
from backend import catalog_view
BASE="https://openrouter.ai/api/v1"
ID=re.compile(r"[A-Za-z0-9][A-Za-z0-9._/-]{0,125}:free")

class FreeSafetyError(ModelError):
    """Stop before inference when account-level paid add-ons cannot be excluded."""

FREE_ACCOUNT_REQUIRED = ("OpenRouter free-only chat requires a personal Free-tier inference key. "
                         "Use an unbilled Free account with no paid defaults. No generation was sent.")
FREE_BUDGET_REQUIRED = ("Could not verify zero OpenRouter spendable credits. "
                        "Check the official account billing and plugin settings. Do not add credits or a management key. No generation was sent.")

def allowed_model(value):return isinstance(value,str) and (value=="openrouter/free" or bool(ID.fullmatch(value)))
def headers(key):
    if not isinstance(key,str) or not re.fullmatch(r"[!-~]{12,512}",key):raise ValueError("Enter an OpenRouter API key.")
    return {"Authorization":"Bearer "+key,"Accept-Encoding":"identity"}
def zero(value):
    try:return isinstance(value,(str,int,float)) and not isinstance(value,bool) and Decimal(str(value))==0
    except Exception:return False
def request(client,method,path,key,deadline,cancelled,limit,**kw):
    bounds._check(deadline,cancelled)
    with client.stream(method,BASE+path,headers=headers(key),**kw) as response:
        if path in ("/models/user","/key") and catalog_view.capturing():
            catalog_view.status("OpenRouter",response.status_code)
        if response.status_code==402:raise FreeSafetyError("OpenRouter rejected this request because of a credit or add-on limit. No paid retry or fallback.")
        if response.status_code in (401,403):raise ModelError("OpenRouter key or model authorization failed.")
        if response.status_code==429:raise ModelError("OpenRouter free limit reached. No paid fallback.")
        if response.status_code!=200:raise ModelError("OpenRouter free request unavailable. No fallback.")
        raw=b"".join(bounds._chunks(response,limit,deadline,cancelled))
    bounds._check(deadline,cancelled)
    if key.encode() in raw:raise ValueError
    def unique(pairs):
        out={}
        for k,v in pairs:
            if k in out:raise ValueError
            out[k]=v
        return out
    value=json.loads(raw,object_pairs_hook=unique)
    if not isinstance(value,dict):raise ValueError
    return value
def _ordinary_free_personal(data):
    return bool(type(data) is dict and data.get("is_free_tier") is True
                and data.get("is_management_key") is False and data.get("is_provisioning_key") is False
                and "organization_id" in data and data["organization_id"] is None)


def discover(key,cancelled=None):
    if not bounds.SLOTS.acquire(blocking=False):raise ModelError("Personal text providers busy.")
    try:
        with bounds._client() as client:
            deadline=bounds.monotonic()+bounds.DEADLINE
            # /models can be public; validate actual secret first via /key.
            if cancelled is not None:bounds._check(deadline,lambda:cancelled(True))
            auth=request(client,"GET","/key",key,deadline,cancelled,32768)
            if not _ordinary_free_personal(auth.get("data")):raise FreeSafetyError(FREE_ACCOUNT_REQUIRED)
            if cancelled is not None:bounds._check(deadline,lambda:cancelled(True))
            body=request(client,"GET","/models/user" if catalog_view.capturing() else "/models",key,deadline,cancelled,2*1024*1024,params={"output_modalities":"all" if catalog_view.capturing() else "text"})
            rows=body["data"]
            if not isinstance(rows,list) or len(rows)>5000:raise ValueError
            catalog_view.record("openrouter-free-key",rows,key)
            ids=set()
            for row in rows:
                if not isinstance(row,dict):continue
                model=row.get("id")
                if not allowed_model(model) or key in model:continue
                if model=="openrouter/free":ids.add(model);continue
                if catalog_view.capturing():
                    arch=row.get("architecture")
                    modes=arch.get("output_modalities") if isinstance(arch,dict) else None
                    if not isinstance(modes,list) or "text" not in modes:continue
                p=row.get("pricing")
                if isinstance(p,dict) and zero(p.get("prompt")) and zero(p.get("completion")) and zero(p.get("request","0")):ids.add(model)
            if not ids and not catalog_view.has_rows():raise ValueError
            return tuple(sorted(ids))
    except (ReplyCancelled,FreeSafetyError,catalog_view.CatalogStatusError):raise
    except (ValueError,KeyError,TypeError,httpx.HTTPError,ModelError,RecursionError):raise ModelError("Couldn't validate key and list OpenRouter free models.") from None
    finally:bounds.SLOTS.release()
def _free_preflight(client,key,deadline,cancelled):
    # OpenRouter's zero model price excludes paid account-default add-ons.
    # Verify the current key is a regular personal Free-tier key (no org,
    # no management/provisioning credentials) on each explicit send. Free
    # plan does not support OpenRouter BYOK paid-provider routing. Require
    # actual zero credits because paid default tools can exceed key limits.
    # A key cap alone cannot prove the account has no funds.
    try:
        data=request(client,"GET","/key",key,deadline,cancelled,32768)["data"]
    except ReplyCancelled:raise
    except (ModelError,httpx.HTTPError,ValueError,KeyError,TypeError,RecursionError):
        raise FreeSafetyError(FREE_ACCOUNT_REQUIRED) from None
    if not _ordinary_free_personal(data):
        raise FreeSafetyError(FREE_ACCOUNT_REQUIRED)
    try:
        credits=request(client,"GET","/credits",key,deadline,cancelled,32768)["data"]
    except ReplyCancelled:raise
    except (ModelError,httpx.HTTPError,ValueError,KeyError,TypeError,RecursionError):
        raise FreeSafetyError(FREE_BUDGET_REQUIRED) from None
    # The current API documents total_credits/total_usage plus optional
    # active-grant totals. An unrecognized/positive grant or balance is
    # ambiguous: permit only the documented zero-credit, zero-usage shape
    # (additional explicitly zero/null totals are harmless).
    if (type(credits) is not dict or not zero(credits.get("total_credits"))
            or not zero(credits.get("total_usage"))
            or any(v is not None and not zero(v) for k,v in credits.items() if k not in ("total_credits","total_usage"))):
        raise FreeSafetyError(FREE_BUDGET_REQUIRED)


def reply(conn,message,cancelled=None):
    if (conn.provider not in ("openrouter-free-key","openrouter") or not allowed_model(conn.model)
            or conn.provider=="openrouter" and conn.model!="openrouter/free" or conn.model not in conn.models
            or conn.search!="off" or conn.speech or not isinstance(message,str) or not message.strip()
            or len(message.encode())>bounds.MAX_INPUT_BYTES or conn.key in message):
        raise ModelError("OpenRouter free supports only a bounded current typed message.")
    if not bounds.SLOTS.acquire(blocking=False):raise ModelError("Personal text providers busy.")
    try:
        with bounds._client() as client:
            deadline=bounds.monotonic()+bounds.DEADLINE
            _free_preflight(client,conn.key,deadline,cancelled)
            body=request(client,"POST","/chat/completions",conn.key,deadline,cancelled,128*1024,
                json={"model":conn.model,"messages":[{"role":"user","content":message}],"stream":False,"max_tokens":bounds.MAX_TOKENS,
                      "provider":{"allow_fallbacks":False,"max_price":{"prompt":0,"completion":0,"request":0}},
                      # Explicitly turn off the optional web add-on. Do not
                      # override organization safety/moderation guardrails;
                      # zero spending causes paid defaults to fail upstream.
                      "plugins":[{"id":"web","enabled":False}]})
        choices=body.get("choices")
        if ("error" in body or not isinstance(choices,list) or len(choices)!=1 or not isinstance(choices[0],dict)
                or "error" in choices[0] or "model" in body and not allowed_model(body["model"])):raise ValueError
        choice=choices[0];message=choice.get("message")
        if not isinstance(message,dict) or message.get("role","assistant")!="assistant" or message.get("tool_calls") or message.get("function_call"):raise ValueError
        text=message.get("content");usage=body.get("usage")
        if not isinstance(usage,dict) or not zero(usage.get("cost")) or usage.get("is_byok",False) is not False:
            raise FreeSafetyError("OpenRouter did not confirm zero-cost inference on your account. Check the provider Activity dashboard; no automatic retry or fallback.")
        if (choice.get("finish_reason")!="stop" or not isinstance(text,str)
                or not text.strip() or conn.key in text or len(text.encode())>bounds.MAX_ANSWER_BYTES):raise ValueError
        return text.strip()
    except (ReplyCancelled,FreeSafetyError):raise
    except (ValueError,KeyError,IndexError,TypeError,httpx.HTTPError,ModelError,RecursionError):raise ModelError("OpenRouter free did not return a complete reply. No paid or shared fallback.") from None
    finally:bounds.SLOTS.release()

def usage(conn,cancelled=None):
    """Explicit dashboard check only; return no credential labels/metadata."""
    if conn.provider!="openrouter-free-key":raise ModelError("Use your provider usage dashboard.")
    if not bounds.SLOTS.acquire(blocking=False):raise ModelError("Provider checks busy.")
    try:
        with bounds._client() as client:
            data=request(client,"GET","/key",conn.key,bounds.monotonic()+bounds.DEADLINE,cancelled,32768)["data"]
        counters=data.get("free_model_daily_requests")
        if type(counters) is not dict:return {"quotaKnown":False,"usageDashboard":"https://openrouter.ai/activity"}
        limit,remaining,used=(counters.get(k) for k in ("limit","remaining","used"))
        if not all(type(v) is int and 0<=v<=10**9 for v in (limit,remaining,used)) or used+remaining!=limit:
            return {"quotaKnown":False,"usageDashboard":"https://openrouter.ai/activity"}
        return {"quotaKnown":True,"limit":limit,"remaining":remaining,"used":used,"usageDashboard":"https://openrouter.ai/activity"}
    except ReplyCancelled:raise
    except Exception:raise ModelError("Couldn't verify OpenRouter usage. Use the official dashboard.") from None
    finally:bounds.SLOTS.release()
