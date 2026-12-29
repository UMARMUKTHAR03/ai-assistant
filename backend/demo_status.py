"""Read-only app reservation snapshot. Not an upstream quota guarantee."""
from contextlib import closing
from backend import storage
from backend.shared_free_budget import _id,DurableTextBudget
from backend.shared_free_speech import SpeechBudget
from backend.shared_free_image import ImageBudget
VERSION="hosted-demo-v1"
def _window(rows,now,seconds,cap,match=lambda r:True,measure=lambda r:1,need=1):
    events=[r for r in rows if r[0]>=now-seconds and match(r)]
    used=sum(measure(r) for r in events);remaining=max(0,cap-used);delay=0
    if used+need>cap:
        for row in events:
            used-=measure(row);delay=row[0]+seconds+1-now
            if used+need<=cap:break
    return remaining,max(0,delay)
def _snapshot(path,sql,max_rows):
    if not storage.production_ready():raise ValueError
    with closing(storage.connect(path)) as db:
        now,=db.execute("SELECT CAST(strftime('%s','now') AS INTEGER)").fetchone();rows=db.execute(sql,(now-86400,)).fetchall()
    if type(now) is not int or len(rows)>max_rows or any(type(r[0]) is not int or r[0]>now for r in rows):raise ValueError
    return now,rows
def _summary(now,windows):
    wait=max(w[1] for w in windows)
    return {"available":not wait,"sharedDailyRemaining":windows[0][0],"resetAt":now+wait if wait else None,"providerQuotaKnown":False}
def text_snapshot(budget,owner,peer):
    if type(budget) is not DurableTextBudget:raise ValueError
    now,rows=_snapshot(budget.path,"SELECT at,peer,owner FROM oxygen_shared_text_reservations_v1 WHERE at>=? ORDER BY at LIMIT 25",24)
    oid=_id("owner",owner);pid=_id("peer",peer)
    w=[_window(rows,now,86400,24),_window(rows,now,60,4),_window(rows,now,3600,3,lambda r:r[1]==pid)]
    w.extend(_window(rows,now,s,c,lambda r:r[2]==oid) for s,c in ((86400,6),(60,2),(3600,2)))
    return _summary(now,w)
def speech_snapshot(budget,owner,feature):
    if type(budget) is not SpeechBudget:raise ValueError
    now,rows=_snapshot(budget.path,"SELECT at,feature,units,owner FROM oxygen_shared_voice_reservations_v1 WHERE at>=? ORDER BY at LIMIT 25",24)
    if any(r[1] not in ("stt","tts") or type(r[2]) is not int or r[2]<=0 for r in rows):raise ValueError
    oid=_id("voice-owner",owner);same=lambda r:r[1]==feature
    w=[_window(rows,now,86400,24),_window(rows,now,60,4),_window(rows,now,86400,20 if feature=="stt" else 6,same),_window(rows,now,60,3 if feature=="stt" else 2,same)]
    w.extend(_window(rows,now,s,c,lambda r:r[3]==oid) for s,c in ((86400,6),(3600,2),(60,2)))
    for s,c in (((3600,480),(86400,1200)) if feature=="stt" else ((60,600),(86400,1800))):w.append(_window(rows,now,s,c,same,lambda r:r[2],10 if feature=="stt" else 129))
    v=_summary(now,w);v["sharedDailyFeatureRemaining"]=w[2][0];return v
def image_snapshot(budget,owner,peer):
    if type(budget) is not ImageBudget or not budget.available():raise ValueError
    now,rows=_snapshot(budget.path,"SELECT at,peer,owner FROM oxygen_shared_image_reservations_v1 WHERE at>=? ORDER BY at LIMIT 9",8)
    oid=_id("image-owner",owner);pid=_id("image-peer",peer)
    w=[_window(rows,now,86400,8),_window(rows,now,60,1),_window(rows,now,3600,3,lambda r:r[1]==pid)]
    w.extend(_window(rows,now,s,c,lambda r:r[2]==oid) for s,c in ((86400,3),(3600,2)))
    return _summary(now,w)
def handle(h):
    h.close_connection=True
    if h.headers.get_all("Content-Length") not in (None,["0"]) or h.headers.get_all("Transfer-Encoding") or h.headers.get_all("Content-Encoding"):return h._json(400,{"error":"Invalid demo status request."})
    from server import bucket
    text=getattr(h.server,"shared_free_text",None);general=getattr(h.server,"general_free_text",None)
    email=text._authorize(h) if text else None
    owner=bool(email and email in text.owner_budgets)
    visitor=bool(email and getattr(text,"public_demo_enabled",False) or general and general._authorize(h))
    images=getattr(h.server,"shared_free_image",None);image_ok=bool(images and images.permitted(h))
    if not (owner or visitor or image_ok):return h._json(403,{"error":"Shared demo unavailable for this sign-in."})
    speech=getattr(h.server,"shared_free_speech",None);result={}
    def add(key,callback):
        try:result[key]=callback()
        except Exception:result[key]={"available":False,"providerQuotaKnown":False,"unknown":True}
    if owner or visitor:add("chat",lambda:text_snapshot(text.budget,h.owner,bucket(h.client_address[0])))
    if email and speech:
        add("stt",lambda:speech_snapshot(speech.budget,h.owner,"stt"))
        add("tts",lambda:speech_snapshot(speech.budget,h.owner,"tts"))
        if getattr(h.server,"shared_tod_call",None):
            result["call"]={"available":bool(result["chat"]["available"] and result["stt"]["available"]),
                "providerQuotaKnown":False,"dependsOn":["chat","stt"],"unknown":bool(result["chat"].get("unknown") or result["stt"].get("unknown"))}
    if image_ok:add("images",lambda:image_snapshot(images.budget,h.owner,bucket(h.client_address[0])))
    return h._json(200,{"version":VERSION,"sharedAcrossUsers":True,"scope":"owner" if owner else "verified-demo","appLedgerOnly":True,"features":result})
