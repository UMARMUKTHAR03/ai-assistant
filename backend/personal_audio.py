"""Explicit independent, memory-only speech connections. No ambient credentials/fallback."""
from dataclasses import dataclass,field,replace
import base64,json,re,secrets
from threading import Lock,Timer,BoundedSemaphore
from time import monotonic
import httpx
from backend import storage
from backend.shared_free_speech import pcm_wav

BASE={"openai":"https://api.openai.com/v1","groq":"https://api.groq.com/openai/v1","gemini":"https://generativelanguage.googleapis.com/v1beta"}
DASH={"openai":"https://platform.openai.com/usage","groq":"https://console.groq.com/","gemini":"https://aistudio.google.com/usage"}
STT={"openai":("gpt-transcribe",),"groq":("whisper-large-v3","whisper-large-v3-turbo"),"gemini":("gemini-transcribe-1",)}
# OpenAI legacy speech models shut down Jan 6 2027; no new legacy TTS option.
TTS={"groq":{"canopylabs/orpheus-v1-english":("austin","daniel","troy","autumn","diana","hannah"),
             "canopylabs/orpheus-arabic-saudi":("abdullah","fahad","sultan","lulwa","noura","aisha")},
     "gemini":{"gemini-3.8-flash-tts":("Puck","Charon","Kore","Zephyr"),"gemini-3.8-flash-lite-tts":("Puck","Charon","Kore","Zephyr")}}
VERSION="audio-byok-v1"
# A direct provider credential may be reused only by a documented adapter for
# that same provider. Never forward an OAuth, OpenRouter or other provider key.
LINK_PROVIDERS={"openai":"openai","openai-typed":"openai","gemini":"gemini","gemini-typed":"gemini","groq":"groq"}

# Only models with documented free-tier availability. The user's explicit
# free account consent is required; catalog GET does not verify billing or quota.
# Groq TTS English only as default; never imply Tamil support or select Arabic
# without an explicit voice override.
AUTO_SPEECH={
    "gemini": {"stt": ("gemini-transcribe-1",), "tts": ("gemini-3.8-flash-lite-tts","gemini-3.8-flash-tts")},
    "groq": {"stt": ("whisper-large-v3-turbo","whisper-large-v3"), "tts": ("canopylabs/orpheus-v1-english",)}
}
AUTO_VOICE={"gemini":"Charon","groq":"austin"}

def auto_slots(provider):
    return list(AUTO_SPEECH.get(LINK_PROVIDERS.get(provider),{}))

def linkable_slots(provider):
    mapped=LINK_PROVIDERS.get(provider)
    return [slot for slot,allowed in (("stt",STT),("tts",TTS)) if mapped in allowed]

class AudioError(Exception):
    def __init__(self,status=503):
        self.status=status
        super().__init__({400:"Invalid speech connection or request.",403:"Own-key speech unavailable for this sign-in.",
            409:"Speech connection changed or expired; refresh before using the microphone.",429:"Speech limit reached. Check the provider usage dashboard.",
            503:"Selected speech provider unavailable. No automatic fallback."}.get(status,"Speech unavailable."))

def _fetch(method,provider,key,path,check,limit=3*1024*1024,**kw):
    if not check():raise AudioError(409)
    headers={"x-goog-api-key":key} if provider=="gemini" else {"Authorization":"Bearer "+key}
    try:
        with httpx.Client(trust_env=False,follow_redirects=False,timeout=httpx.Timeout(18,connect=6)) as client:
            with client.stream(method,BASE[provider]+path,headers=headers,**kw) as r:
                if r.status_code==429:raise AudioError(429)
                if r.status_code!=200:raise AudioError()
                kind=r.headers.get("content-type","").partition(";")[0].strip().lower()
                out=bytearray();deadline=monotonic()+22
                for part in r.iter_bytes(chunk_size=65536):
                    if not check():raise AudioError(409)
                    if monotonic()>deadline or len(out)+len(part)>limit:raise AudioError()
                    out.extend(part)
        if not check():raise AudioError(409)
        raw=bytes(out)
        if not raw or key.encode() in raw:raise AudioError()
        return kind,raw
    except AudioError:raise
    except Exception:raise AudioError() from None

def _json(kind,raw):
    if kind!="application/json":raise AudioError()
    try:
        v=json.loads(raw)
        if type(v) is not dict:raise ValueError
        return v
    except Exception:raise AudioError() from None

# Public account traffic must not fan out into unlimited model discovery.
# These slots are shared by all manual/automatic speech catalogs, separate
# from the two existing bounded live audio inference dispatch slots.
CATALOG_SLOTS=BoundedSemaphore(2)

def catalog(slot,provider,key,check):
    if not CATALOG_SLOTS.acquire(False):raise AudioError(429)
    deadline=monotonic()+35
    def bounded_check():
        if monotonic()>=deadline:raise AudioError()
        return check()
    try:return _catalog(slot,provider,key,bounded_check)
    finally:CATALOG_SLOTS.release()

def _catalog(slot,provider,key,check):
    allowed=STT if slot=="stt" else TTS if slot=="tts" else {}
    if type(provider) is not str or provider not in allowed or type(key) is not str or not re.fullmatch(r"[!-~]{12,512}",key):raise AudioError(400)
    ids=set();params={"pageSize":"100"} if provider=="gemini" else {};seen=set()
    for _ in range(8):
        if not check():raise AudioError(409)
        data=_json(*_fetch("GET",provider,key,"/models",check,limit=1024*1024,params=params))
        if not check():raise AudioError(409)
        try:
            rows=data["models"] if provider=="gemini" else data["data"]
            if not isinstance(rows,list) or len(rows)>5000:raise ValueError
            for row in rows:
                m=row["name"].removeprefix("models/") if provider=="gemini" else row["id"]
                if type(m) is str and key not in m and m in allowed[provider] and (provider!="groq" or row.get("active") is not False):ids.add(m)
            token=data.get("nextPageToken") if provider=="gemini" else None
            if not token:break
            if type(token) is not str or len(token)>1024 or token in seen:raise ValueError
            seen.add(token);params["pageToken"]=token
        except Exception:raise AudioError() from None
    else:raise AudioError()
    if not ids:raise AudioError()
    return tuple(sorted(ids))

@dataclass(frozen=True)
class SpeechConnection:
    slot:str;provider:str;key:str=field(repr=False);models:tuple=();model:str="";voice:str=""
    revision:str=field(default_factory=lambda:secrets.token_hex(16))
    # An inherited key is scoped to the original chat credential, not its
    # selected model. A separately supplied speech key is independent.
    linked_credential:str=field(default="",repr=False)
    def public(self):
        return {"provider":self.provider,"model":self.model,"models":list(self.models),"revision":self.revision,
            "preview":self.slot=="stt","voice":self.voice,"voices":{m:list(TTS[self.provider][m]) for m in self.models} if self.slot=="tts" else {},
            "usageDashboard":DASH[self.provider],"quotaKnown":False,"linked":bool(self.linked_credential)}

@dataclass
class CallContext:
    call:str
    revisions:tuple
    deadline:float
    thread:str="dot"
    recent:list=field(default_factory=list,repr=False)
    seen:set=field(default_factory=set,repr=False)
    active:str=""
    timer:object=field(default=None,repr=False)

class AudioConnections:
    def __init__(self):self.lock=Lock();self.entries={};self.calls={};self.dispatch=BoundedSemaphore(2)
    def _drop_call(self,index):
        item=self.calls.pop(index,None)
        if item:
            if item.timer:item.timer.cancel()
            item.recent.clear();item.seen.clear();item.active=""
    def clear_call(self,session,owner,call=None):
        with self.lock:
            item=self.calls.get((session,owner))
            if item and (call is None or item.call==call):self._drop_call((session,owner))
    def clear_before_generation(self,owner,generation):
        # Profile reset/reboot/pause invalidates all older calls for this
        # workspace, across its authenticated browser sessions. A new call
        # admitted at the new generation must not be erased by a late reset.
        with self.lock:
            for index,item in list(self.calls.items()):
                if index[1]==owner and (len(item.revisions)!=4 or item.revisions[-1]<generation):
                    self._drop_call(index)

    def thread_matches(self,session,owner,call,thread):
        with self.lock:
            item=self.calls.get((session,owner))
            return not item or item.call!=call or item.thread==thread

    def begin_turn(self,session,owner,call,turn,revisions,thread="dot"):
        index=(session,owner)
        with self.lock:
            item=self.calls.get(index)
            # A current call UUID is bound to one exact conversation. Even a
            # stale or idle call cannot carry its bounded context into another.
            if item and item.call==call and item.thread!=thread:raise AudioError(409)
            if item and (item.call!=call or item.revisions!=revisions or item.deadline<=monotonic()):
                if item.active:raise AudioError(409)
                self._drop_call(index);item=None
            if not item:
                if len(self.calls)>=64:raise AudioError(429)
                item=CallContext(call,revisions,monotonic()+600,thread=thread)
                def expiry():
                    with self.lock:
                        if self.calls.get(index) is item:self._drop_call(index)
                item.timer=Timer(600,expiry);item.timer.daemon=True;self.calls[index]=item;item.timer.start()
            if item.active or turn in item.seen or len(item.seen)>=64:raise AudioError(409)
            item.active=turn;item.seen.add(turn)
            return item,tuple(item.recent)
    def turn_current(self,session,owner,item,turn):
        with self.lock:
            return self.calls.get((session,owner)) is item and item.active==turn and item.deadline>monotonic()
    def finish_turn(self,session,owner,item,turn,pair=None):
        with self.lock:
            if self.calls.get((session,owner)) is item and item.active==turn:
                if pair and item.deadline>monotonic():
                    # Only committed text from this call, at most two pairs.
                    item.recent=(item.recent+[tuple(v.encode("utf-8")[:2048].decode("utf-8","ignore") for v in pair)])[-2:]
                item.active=""

    def _remove(self,index,rev=None):
        row=self.entries.get(index)
        if row and (rev is None or row[1].revision==rev):
            self.entries.pop(index)[2].cancel()
            if index[2] is False or index[2]=="unified-active":self._drop_call((index[0],row[0]))
    def invalidate_linked(self,session,owner,credential):
        with self.lock:
            for index,row in list(self.entries.items()):
                if index[0]==session and row[0]==owner and row[1].linked_credential==credential:
                    self._remove(index)
    def _save(self,index,owner,conn,ttl):
        if index not in self.entries and len(self.entries)>=256:raise AudioError(429)
        self._remove(index)
        def expire():
            with self.lock:self._remove(index,conn.revision)
        timer=Timer(ttl,expire);timer.daemon=True;self.entries[index]=(owner,conn,timer);timer.start()
    def get(self,session,owner,slot,*,credential=None):
        with self.lock:
            if credential:
                # Preserve independent older connections in their own slot;
                # they cannot gain authority from a newly selected chat key.
                for index in ((session,slot,"unified-active"),(session,slot,False)):
                    row=self.entries.get(index)
                    if row and row[0]==owner and row[1].linked_credential==credential:return row[1]
                return None
            row=self.entries.get((session,slot,False))
            return row[1] if row and row[0]==owner else None
    def public(self,session,owner):
        with self.lock:
            return {s:self.entries[(session,s,False)][1].public() if (session,s,False) in self.entries and self.entries[(session,s,False)][0]==owner else None for s in ("stt","tts")}
    def revoke(self,session,others_for=None):
        with self.lock:
            for index in list(self.calls):
                if (index[0]==session if others_for is None else index[1]==others_for and index[0]!=session):self._drop_call(index)
            for idx,row in list(self.entries.items()):
                if (idx[0]==session if others_for is None else row[0]==others_for and idx[0]!=session):self._remove(idx)
    def auto_setup(self,session,owner,source,current):
        """Explicit one-click speech setup; no inference or microphone activity.

        Never replace an independent override or pending manual choice. CAS
        against both speech slots and the exact active chat connection; don't
        hold the speech lock while checking the parent connection.
        """
        provider=LINK_PROVIDERS.get(source.provider)
        defaults=AUTO_SPEECH.get(provider,{})
        result={slot:"not-supported" for slot in ("stt","tts")}
        deadline=monotonic()+35
        for slot,preferred in defaults.items():
            if not current():
                result[slot]="changed";continue
            unified=bool(getattr(source,"unified_speech",False))
            a,p=(session,slot,"unified-active" if unified else False),(session,slot,"unified-pending" if unified else True)
            with self.lock:
                active,pending=self.entries.get(a),self.entries.get(p)
                if active:
                    result[slot]=("already-connected" if active[0]==owner and active[1].linked_credential==source.credential_id else "kept-override")
                    continue
                if pending:
                    result[slot]="kept-override";continue
                # A real pending marker makes disconnect/discard or a manual
                # discovery invalidate an in-flight automatic catalog setup.
                marker=SpeechConnection(slot,provider,source.key,linked_credential=source.credential_id)
                try:self._save(p,owner,marker,300)
                except AudioError:
                    result[slot]="unavailable";continue
                pending=self.entries[p]
            def still_current():
                if monotonic()>=deadline or not current():return False
                with self.lock:
                    return self.entries.get(a) is active and self.entries.get(p) is pending
            try:
                if not still_current():
                    result[slot]="changed";continue
                models=catalog(slot,provider,source.key,still_current)
                model=next((m for m in preferred if m in models),None)
                if not model:
                    result[slot]="unavailable";continue
                if not still_current():
                    result[slot]="changed";continue
                conn=SpeechConnection(slot,provider,source.key,models,model,
                    AUTO_VOICE[provider] if slot=="tts" else "",linked_credential=source.credential_id)
                with self.lock:
                    if self.entries.get(a) is not active or self.entries.get(p) is not pending:
                        result[slot]="changed";continue
                    self._save(a,owner,conn,21600)
                    self._remove(p,marker.revision)
                if not current():
                    # Delete ONLY this just-created connection, not a later
                    # manually changed override or existing other slot.
                    with self.lock:self._remove(a,conn.revision)
                    result[slot]="changed";continue
                result[slot]="connected"
            except AudioError:
                result[slot]="unavailable" if current() and still_current() else "changed"
            finally:
                with self.lock:self._remove(p,marker.revision)
        return result

    def change(self,session,owner,data,current,*,source=None,source_current=None):
        if not current():raise AudioError(403)
        if type(data) is not dict:raise AudioError(400)
        action,slot=data.get("action"),data.get("slot")
        shape={"discover":{"action","slot","activeRevision","provider","key","consent","version"},
            "discover-linked":{"action","slot","activeRevision","chatRevision","consent","version"},
            "connect":{"action","slot","activeRevision","revision","model","voice","consent","version"},
            "disconnect":{"action","slot","activeRevision"},"discard":{"action","slot","revision"}}
        if slot not in ("stt","tts") or type(action) is not str or action not in shape or set(data)!=shape[action]:raise AudioError(400)
        unified=bool(source and getattr(source,"unified_speech",False))
        # Unified flow owns its matching linked slots; do not silently
        # replace them with a separate provider or independent key.
        if unified and action not in ("discard","disconnect"):
            raise AudioError(403)
        a,p=(session,slot,"unified-active" if unified else False),(session,slot,"unified-pending" if unified else True)
        linked=action=="discover-linked"
        discovering=action in ("discover","discover-linked")
        credential=getattr(source,"credential_id",None) if source else None
        def source_live():
            # Do not take the parent-store lock while holding the audio lock.
            return bool(credential and source_current and source_current())
        if linked and (not source_live() or data["chatRevision"]!=source.revision):raise AudioError(409)
        with self.lock:
            row=self.entries.get(a)
            if row and row[0]!=owner:raise AudioError(403)
            if action!="discard" and data["activeRevision"]!=(row[1].revision if row else ""):raise AudioError(409)
            if action=="disconnect":self._remove(a);self._remove(p);self._drop_call((session,owner))
            elif action=="discard":
                prior=self.entries.get(p)
                if prior and prior[0]==owner:self._remove(p,data["revision"])
            else:
                if data.get("version")!=VERSION or data.get("consent") is not True:raise AudioError(400)
                if action=="connect":
                    pending=self.entries.get(p)
                    if not pending or pending[0]!=owner or pending[1].revision!=data["revision"]:raise AudioError(409)
                    conn=pending[1];model,voice=data["model"],data["voice"]
                    if conn.linked_credential and conn.linked_credential!=credential:raise AudioError(409)
                    if type(model) is not str or type(voice) is not str or model not in conn.models or (voice not in TTS[conn.provider][model] if slot=="tts" else voice!=""):raise AudioError(400)
                    self._save(a,owner,replace(conn,model=model,voice=voice,revision=secrets.token_hex(16)),21600);self._remove(p);self._drop_call((session,owner))
                else:
                    allowed=STT if slot=="stt" else TTS
                    provider,key=(LINK_PROVIDERS.get(source.provider),source.key) if linked else (data["provider"],data["key"])
                    if type(provider) is not str or provider not in allowed or type(key) is not str or not re.fullmatch(r"[!-~]{12,512}",key):raise AudioError(400)
                    marker=SpeechConnection(slot,provider,key,linked_credential=credential if linked else "");self._save(p,owner,marker,300)
        if not discovering:
            if action=="connect" and conn.linked_credential and not source_live():
                self.invalidate_linked(session,owner,conn.linked_credential);raise AudioError(409)
            if not current():self.revoke(session);raise AudioError(409)
            return {"personalSpeech":self.public(session,owner)}
        def still_current():
            with self.lock:
                entry=self.entries.get(p);good=entry and entry[0]==owner and entry[1] is marker
            return bool(good and current() and (not linked or source_live()))
        try:
            models=catalog(slot,provider,key,still_current)
            if not still_current():raise AudioError(409)
            pending=replace(marker,models=models)
            with self.lock:
                row=self.entries.get(p);active=self.entries.get(a)
                if not row or row[1] is not marker or data["activeRevision"]!=(active[1].revision if active else ""):raise AudioError(409)
                self._save(p,owner,pending,300)
            if not current():self.revoke(session);raise AudioError(409)
            if linked and not source_live():
                self.invalidate_linked(session,owner,credential);raise AudioError(409)
            return {"pending":pending.public(),"slot":slot}
        except Exception:
            with self.lock:self._remove(p,marker.revision)
            raise

def current(h):
    if not getattr(h,"audio_enabled",False):return False
    if getattr(h.server,"oxygen_unified",None):
        broad=getattr(h,"hosted_verified_text_byok",False)
        if broad and not (getattr(h,"hosted_personal_keys",False) or getattr(h,"hosted_owner_router_key",False)):
            live=getattr(h.server,"hosted_verified_text_api",None)
            if not live or not live.authorized(h,h.server.oxygen_unified):return False
        return bool(storage.production_ready() and (h.hosted_verified_text_byok or h.hosted_personal_keys or (getattr(h,"hosted_owner_router_key",False)
            and getattr(h.server.accounts.providers.get(h.session_id,h.owner),"provider",None)!="openrouter"))
            and h.server.accounts.session_current(h.session_id,h.owner,h.server.oxygen_unified.signup_exchange.project,h.audio_verified_email))
    return h.server.accounts.session_current(h.session_id,h.owner)

def enabled(h,unified,verified_text,local_allowed):
    import os
    return bool((unified and verified_text and os.getenv("OXYGEN_HOSTED_AUDIO_BYOK")=="1" and os.getenv("OXYGEN_HOSTED_AUDIO_BYOK_REVIEWED")=="1")
        or (not unified and local_allowed and os.getenv("OXYGEN_LOCAL_AUDIO_BYOK")=="1"))

def authorize(h):
    from backend.local_images import loopback_origin
    if not getattr(h,"audio_enabled",False):return False
    origin=h.headers.get_all("Origin");unified=getattr(h.server,"oxygen_unified",None)
    return bool(origin and len(origin)==1 and (origin==[unified.origin] if unified else loopback_origin(origin[0]))
        and h.headers.get_all("X-Oxygen-Workspace-Context") is not None and h.headers.get_all("Sec-Fetch-Site") in (None,["same-origin"]) and current(h))

def _store(h):return getattr(getattr(getattr(h.server,"accounts",None),"providers",None),"audio",None)
def active_chat(h):
    accounts=getattr(getattr(h,"server",None),"accounts",None)
    return accounts.providers.get(h.session_id,h.owner) if accounts and getattr(h,"owner",None) and getattr(h,"session_id",None) else None

def get(h,slot):
    if not getattr(h,"audio_enabled",False):return None
    a=_store(h)
    parent=active_chat(h)
    credential=parent.credential_id if parent and getattr(parent,"unified_speech",False) else None
    conn=a.get(h.session_id,h.owner,slot,credential=credential) if a else None
    if conn and conn.linked_credential and (not parent or parent.credential_id!=conn.linked_credential):return None
    return conn
def public(h):
    return {slot:conn.public() if (conn:=get(h,slot)) else None for slot in ("stt","tts")}
def check_slot(h,slot):
    conn=get(h,slot);headers=h.headers.get_all("X-Oxygen-Audio-"+slot.upper())
    if conn:
        if headers!=[conn.revision] or not authorize(h):raise AudioError(409)
    elif headers is not None:raise AudioError(409)
    elif (parent:=active_chat(h)) and getattr(parent,"unified_speech",False):
        # No host, shared, local or independently granted audio fallback.
        raise AudioError(403)
    return conn
def handle(h):
    h.close_connection=True
    if not authorize(h):return h._json(403,{"error":str(AudioError(403))})
    try:
        data=h._read_strict_provider_body()
        if data.get("action") not in ("disconnect","discard") and not h.server.accounts.allow("audio-provider:"+h.owner,6):raise AudioError(429)
        source=getattr(h,"personal",None)
        def source_current():
            conn=h.server.accounts.providers.get(h.session_id,h.owner)
            return bool(source and conn and conn.credential_id==source.credential_id)
        result=_store(h).change(h.session_id,h.owner,data,lambda:current(h),source=source,source_current=source_current)
        if not current(h):raise AudioError(409)
        if "personalSpeech" in result:result["personalSpeech"]=public(h)
        return h._json(200,result)
    except AudioError as exc:return h._json(exc.status,{"error":str(exc)})
    except Exception:return h._json(400,{"error":str(AudioError(400))})

def _interaction(conn,body,check,want):
    value=_json(*_fetch("POST","gemini",conn.key,"/interactions",check,json={"model":conn.model,"store":False,**body}))
    try:
        if value.get("status")!="completed":raise ValueError
        parts=[c for step in value["steps"] if step["type"]=="model_output" for c in step["content"] if c["type"]==want]
        if not parts:raise ValueError
        if want=="text":return "".join(p["text"] for p in parts)
        if len(parts)!=1 or parts[0].get("mime_type")!="audio/wav":raise ValueError
        return base64.b64decode(parts[0]["data"],validate=True)
    except Exception:raise AudioError() from None

def transcribe(h,conn,audio,language,preview=False):
    check=lambda:current(h) and get(h,"stt") is conn and not h._client_disconnected()
    gate=_store(h).dispatch
    if not h.server.accounts.allow("audio-stt:"+h.owner,12) or not gate.acquire(False):raise AudioError(429)
    try:
        if conn.provider=="gemini":
            text=_interaction(conn,{"input":[{"type":"audio","mime_type":"audio/wav","data":base64.b64encode(audio).decode()}]},check,"text")
        else:
            data={"model":conn.model,"response_format":"json"}
            if type(language) is str and re.fullmatch("[a-z]{2}",language):data["languages[]" if conn.model=="gpt-transcribe" else "language"]=language
            text=_json(*_fetch("POST",conn.provider,conn.key,"/audio/transcriptions",check,limit=65536,data=data,files={"file":("recording.wav",audio,"audio/wav")})).get("text")
        if not isinstance(text,str) or len(text)>10000 or conn.key in text or any((ord(c)<32 and c not in "\r\n\t") or 0xd800<=ord(c)<=0xdfff for c in text):raise AudioError()
        if not check():raise AudioError(409)
        return text.strip()
    finally:gate.release()
def speak(h,conn,text):
    check=lambda:current(h) and get(h,"tts") is conn and not h._client_disconnected()
    if type(text) is not str or not text.strip() or len(text)>200 or conn.key in text or any(ord(c)<32 and c not in "\r\n\t" for c in text):raise AudioError(400)
    gate=_store(h).dispatch
    if not h.server.accounts.allow("audio-tts:"+h.owner,6) or not gate.acquire(False):raise AudioError(429)
    try:
        if conn.provider=="groq":
            if conn.model.endswith("english") and re.search(r"[^\x00-\x7f]",text):raise AudioError(400)
            if conn.model.endswith("saudi") and (not re.search("[\u0600-\u06ff]",text) or any(c.isalpha() and not '\u0600'<=c<='\u06ff' for c in text)):raise AudioError(400)
            if "[" in text or "]" in text:raise AudioError(400)
            kind,raw=_fetch("POST",conn.provider,conn.key,"/audio/speech",check,json={"model":conn.model,"voice":conn.voice,"input":text,"response_format":"wav"})
            if kind not in ("audio/wav","audio/x-wav"):raise AudioError()
        else:
            if "<" in text or ">" in text:raise AudioError(400)
            raw=_interaction(conn,{"input":[{"type":"user_input","content":[{"type":"text","text":text}]}],"response_format":{"type":"audio","mime_type":"audio/wav"},"generation_config":{"speech_config":[{"voice":conn.voice}]}},check,"audio")
        if conn.key.encode() in raw:raise AudioError()
        try:result=pcm_wav(raw)
        except Exception:raise AudioError() from None
        if not check():raise AudioError(409)
        return "audio/wav",result,conn.provider
    finally:gate.release()

def call_thread_allowed(db,thread,call):
    """Own-key voice is only TOD or an active ordinary saved chat of this owner.

    A persisted call UUID cannot be replayed into another conversation, even
    after its in-memory context expired or the service restarted.
    """
    if thread=="dot":
        valid=db.execute("SELECT 1 FROM conversations WHERE id='dot' AND mode='dot' AND locked=0 AND archived=0").fetchone()
    else:
        valid=db.execute("""SELECT 1 FROM conversations WHERE id=? AND mode='chat'
                            AND space='General' AND locked=0 AND archived=0 AND study=0""",(thread,)).fetchone()
    return bool(valid and not db.execute("SELECT 1 FROM messages WHERE voice_session=? AND thread_id<>? LIMIT 1",(call,thread)).fetchone()
                and not db.execute("SELECT 1 FROM call_ends WHERE session=? AND thread_id<>? LIMIT 1",(call,thread)).fetchone())

def end_thread_matches(h,call,thread):
    a=_store(h)
    return not a or not getattr(h,"session_id",None) or not getattr(h,"owner",None) or a.thread_matches(h.session_id,h.owner,call,thread)

def end_call(h,call):
    a=_store(h)
    if a and getattr(h,"session_id",None) and getattr(h,"owner",None):
        a.clear_call(h.session_id,h.owner,call)
