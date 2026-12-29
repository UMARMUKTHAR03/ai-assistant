"""Manual OpenRouter key, authenticated catalog, zero-price text only."""
import json,re
from decimal import Decimal
from backend import deepseek_byok as bounds
from backend.model import ModelError,ReplyCancelled
import httpx
BASE="https://openrouter.ai/api/v1"
ID=re.compile(r"[A-Za-z0-9][A-Za-z0-9._/-]{0,125}:free")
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
        if response.status_code in (401,403):raise ModelError("OpenRouter key or model authorization failed.")
        if response.status_code==429:raise ModelError("OpenRouter free limit reached. No paid fallback.")
        if response.status_code!=200:raise ModelError("OpenRouter free request unavailable. No fallback.")
        raw=b"".join(bounds._chunks(response,limit,deadline,cancelled))
    bounds._check(deadline,cancelled)
    if key.encode() in raw:raise ValueError
    value=json.loads(raw)
    if not isinstance(value,dict):raise ValueError
    return value
def discover(key,cancelled=None):
    if not bounds.SLOTS.acquire(blocking=False):raise ModelError("Personal text providers busy.")
    try:
        with bounds._client() as client:
            deadline=bounds.monotonic()+bounds.DEADLINE
            # /models can be public; validate actual secret first via /key.
            if cancelled is not None:bounds._check(deadline,lambda:cancelled(True))
            auth=request(client,"GET","/key",key,deadline,cancelled,32768)
            if type(auth.get("data")) is not dict:raise ValueError
            if cancelled is not None:bounds._check(deadline,lambda:cancelled(True))
            body=request(client,"GET","/models",key,deadline,cancelled,2*1024*1024,params={"output_modalities":"text"})
            rows=body["data"]
            if not isinstance(rows,list) or len(rows)>5000:raise ValueError
            ids=set()
            for row in rows:
                if not isinstance(row,dict):continue
                model=row.get("id")
                if not allowed_model(model) or key in model:continue
                if model=="openrouter/free":ids.add(model);continue
                p=row.get("pricing")
                if isinstance(p,dict) and zero(p.get("prompt")) and zero(p.get("completion")) and zero(p.get("request","0")):ids.add(model)
            if not ids:raise ValueError
            return tuple(sorted(ids))
    except ReplyCancelled:raise
    except (ValueError,KeyError,TypeError,httpx.HTTPError,ModelError,RecursionError):raise ModelError("Couldn't validate key and list OpenRouter free models.") from None
    finally:bounds.SLOTS.release()
def reply(conn,message,cancelled=None):
    if not allowed_model(conn.model) or conn.model not in conn.models or not isinstance(message,str) or not message.strip() or len(message.encode())>bounds.MAX_INPUT_BYTES or conn.key in message:
        raise ModelError("OpenRouter free supports only a bounded current typed message.")
    if not bounds.SLOTS.acquire(blocking=False):raise ModelError("Personal text providers busy.")
    try:
        with bounds._client() as client:
            body=request(client,"POST","/chat/completions",conn.key,bounds.monotonic()+bounds.DEADLINE,cancelled,128*1024,
                json={"model":conn.model,"messages":[{"role":"user","content":message}],"stream":False,"max_tokens":bounds.MAX_TOKENS,
                      "provider":{"allow_fallbacks":False,"max_price":{"prompt":0,"completion":0,"request":0}}})
        choice=body["choices"][0];text=choice["message"]["content"];cost=body.get("usage",{}).get("cost")
        if (cost is not None and not zero(cost) or choice.get("finish_reason")!="stop" or not isinstance(text,str)
                or not text.strip() or conn.key in text or len(text.encode())>bounds.MAX_ANSWER_BYTES):raise ValueError
        return text.strip()
    except ReplyCancelled:raise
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
