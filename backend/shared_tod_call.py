"""Default-off short foreground TOD conversation; ephemeral current-call context.

Reuse existing owner authorization and durable text/speech budgets before each
fixed-provider dispatch. No browser/tools, stored chat history, paid fallback,
cloud TTS, or automatic deployment/activation.
"""
from dataclasses import dataclass, field
from contextlib import closing
from backend.personal_audio import call_thread_allowed
import io
import hashlib
import hmac
import secrets
from uuid import UUID
import json
import re
from threading import Lock, Timer
from time import monotonic
import wave
from backend import storage
from backend.shared_free_speech import (SpeechFailure, Turn, audio_units, LANGUAGES,
                                        SharedFreeSpeech, STT_MODEL, tts_input)
from backend.transcribe import validate_audio, MIN_SIGNAL_PEAK
from backend.tts_engine import synthesize_speech

PREFIX='/api/shared-tod-call/'
MAX_SECONDS=180
MAX_TURNS=3
MAX_AUDIO_SECONDS=20
SYSTEM=("You are TOD, ChatTPG's independent conversational assistant, not ChatGPT or an OpenAI service. "
        "Respond briefly in the user's language, in one or two spoken sentences. Only the current call's "
        "recent messages are available. You have no other history, memories, files, browser, tools or "
        "ability to perform actions. Do not claim to have used those capabilities.")


def valid_id(value):return isinstance(value,str) and re.fullmatch('[0-9a-f]{32}',value) is not None


@dataclass
class Session:
    id:str
    owner:str
    login:str
    email:str
    deadline:float
    generation:int
    reply_voice:str="device"
    thread:str="dot"
    context:list=field(default_factory=list,repr=False)
    count:int=0
    active:object=None
    request:str=''
    last_request:str=''
    timer:object=None
    closed:bool=False


class CallTurn(Turn):
    # Groq text adapter's cancellation interface; the speech transport uses
    # the same turn.socket hook, never both transports concurrently.
    def break_connection(self): self.interrupt()


class SharedTODCall:
    def __init__(self,speech):
        self.speech=speech;self.text=speech.text_pilot;self.api=speech.api
        self.public_demo_enabled=False
        self.public_groq_tts_enabled=False
        self.owner_groq_tts_enabled=False
        self.lock=Lock();self.sessions={};self._history_key=secrets.token_bytes(32)

    @classmethod
    def from_env(cls,env,speech):
        if not (env.get('OXYGEN_SHARED_TOD_CALL_PILOT')=='1' and speech and storage.production_ready()):return None
        pilot=cls(speech)
        pilot.public_demo_enabled=bool(getattr(speech,"public_demo_enabled",False) and all(env.get(k)=='1' for k in
            ('OXYGEN_PUBLIC_GROQ_CALL_DEMO','OXYGEN_PUBLIC_GROQ_CALL_DEMO_REVIEWED')))
        pilot.public_groq_tts_enabled=bool(pilot.public_demo_enabled and env.get("OXYGEN_PUBLIC_GROQ_CALL_TTS_REVIEWED")=="1")
        pilot.owner_groq_tts_enabled=bool(env.get("OXYGEN_PUBLIC_GROQ_CALL_TTS_REVIEWED")=="1" or env.get("OXYGEN_SHARED_TOD_CALL_GROQ_TTS_REVIEWED")=="1")
        return pilot

    def _eligible(self,h):
        if not storage.production_ready() or self.api.state.quota is not self.text.budget:return None
        # Explicit independent personal speech selections are not permission
        # to fall back to the operator's shared voice providers.
        if getattr(h,"audio_enabled",False):
            from backend import personal_audio
            if personal_audio.get(h,"stt") or personal_audio.get(h,"tts"):return None
        return self.speech.eligible(h) if self.public_demo_enabled else self.text._authorize(h)

    def _thread_allowed(self,h,thread,sid):
        if not isinstance(thread,str):return False
        if thread!="dot":
            try:
                if str(UUID(thread))!=thread:return False
            except (ValueError,TypeError,AttributeError):return False
        try:
            with closing(storage.connect(h.chat.state.database)) as db:
                return call_thread_allowed(db,thread,str(UUID(hex=sid)))
        except Exception:return False

    def groq_tts_allowed(self,public_demo):
        return self.public_groq_tts_enabled if public_demo else self.owner_groq_tts_enabled

    def _receipt(self,owner,login,email,sid,generation,rid,transcript,reply,thread="dot"):
        # Proof of a completed provider turn, not audio or credentials. A
        # browser may save only text actually delivered for this exact login,
        # call and assistant generation. No replay into another call/account.
        payload=json.dumps([owner,login,email,sid,generation,rid,transcript,reply,thread],
                           ensure_ascii=True,separators=(',',':')).encode()
        return hmac.new(self._history_key,payload,hashlib.sha256).hexdigest()

    def verify_history(self,h,data):
        email=self._eligible(h)
        if not email:
            raise PermissionError("Shared call sign-in no longer eligible.")
        generation=data.get('generation')
        turns=data.get('sharedTurns')
        if (type(generation) is not int or generation!=h.chat.state.generation
                or type(data.get('threadId')) is not str or type(turns) is not list
                or not 1<=len(turns)<=MAX_TURNS or type(data.get('voice')) is not int
                or data['voice']!=len(turns) or data.get('typed')!=0
                or data.get('completedVoiceTurns')!=[] or data.get('interrupted') is not None):
            raise ValueError("Invalid shared call history.")
        try:
            sid=UUID(data['session']).hex
        except (ValueError,TypeError,AttributeError,KeyError):
            raise ValueError("Invalid shared call history.") from None
        thread=data["threadId"]
        if not self._thread_allowed(h,thread,sid):raise ValueError("Shared call conversation unavailable.")
        verified=[];seen=set()
        for turn in turns:
            if type(turn) is not dict or set(turn)!={'turn','transcript','reply','receipt'}:
                raise ValueError("Invalid shared call history.")
            rid=turn['turn'];transcript=turn['transcript'];reply=turn['reply'];receipt=turn['receipt']
            if (not valid_id(rid) or rid in seen or not self._safe_text(transcript)
                    or not self._safe_text(reply) or not 1<=len(reply)<=900
                    or not isinstance(receipt,str) or not re.fullmatch('[0-9a-f]{64}',receipt)):
                raise ValueError("Invalid shared call history.")
            expected=self._receipt(h.owner,h.session_id,email,sid,generation,rid,transcript,reply,thread)
            if not hmac.compare_digest(expected,receipt):
                raise ValueError("Invalid shared call history.")
            seen.add(rid);verified.append((str(UUID(hex=rid)),transcript,reply))
        return verified

    def _safe_text(self,text):
        if not self.text.safe_provider_text(text):return False
        speech_key=getattr(self.speech.transport,"_key",None)
        return not (type(speech_key) is str and speech_key and speech_key in text)

    def _detach(self,s):
        # Under lock: clear private context and linearize Stop before return.
        if self.sessions.get(s.owner) is s:self.sessions.pop(s.owner,None)
        s.context.clear();s.closed=True;s.last_request=''
        if s.timer:s.timer.cancel()
        if s.active:s.active.stopped.set()
        return s.active

    def close(self,s):
        with self.lock:active=self._detach(s)
        if active:active.interrupt()

    def revoke(self,login,others_for=None):
        interrupted=[]
        with self.lock:
            for s in list(self.sessions.values()):
                if (others_for is None and s.login==login) or (others_for==s.owner and s.login!=login):
                    active=self._detach(s)
                    if active:interrupted.append(active)
        for turn in interrupted:turn.interrupt()

    @staticmethod
    def body(h,expected,optional=()):
        from server import unique_pairs
        try:value=json.loads(SharedFreeSpeech.read(h,'application/json',4096),object_pairs_hook=unique_pairs)
        except (ValueError,TypeError,RecursionError,OSError):raise SpeechFailure(400) from None
        if type(value) is not dict or not expected<=set(value)<=expected|set(optional):raise SpeechFailure(400)
        return value

    @staticmethod
    def header(h,name):
        values=h.headers.get_all(name,[])
        if len(values)!=1 or not valid_id(values[0]):raise SpeechFailure(400)
        return values[0]

    def check_session(self,s,h,email):
        # No storage/network calls while holding the session lock.
        with self.lock:
            return (self.sessions.get(h.owner) is s and not s.closed and
                    s.login==h.session_id and s.email==email and monotonic()<s.deadline and h.chat.state.generation==s.generation)

    def handle(self,h):
        from groq_adapter import ProviderError, MODEL
        from server import rows, bucket
        h.close_connection=True
        email=self._eligible(h)
        def error(status):
            return h._json(status,{'error':{400:'Invalid shared call request.',403:'Shared call unavailable for this sign-in.',409:'Shared call ended or request stopped.',429:'Shared call limit reached. Call ended; no automatic retry.',503:'Shared call unavailable. No automatic fallback.'}[status]})
        # Auth can disappear or change while the call is idle. Clear only the
        # exact authenticated owner/login's old context, never another login.
        active=None
        with self.lock:
            prior=self.sessions.get(getattr(h,'owner',None))
            if prior and prior.login==getattr(h,'session_id',None) and (not email or prior.email!=email):
                active=self._detach(prior)
        if active:active.interrupt()
        if not email:return error(403)
        public_demo=email not in self.text.owner_budgets
        op=h.path.rsplit('/',1)[-1]
        try:
            if op=='start':
                value=self.body(h,{'session','consent'},{'replyVoice','threadId'})
                reply_voice=value.get('replyVoice','device')
                if type(reply_voice) is not str or reply_voice not in ('device','groq-en','groq-ar'):raise SpeechFailure(400)
                if reply_voice!='device' and not self.groq_tts_allowed(public_demo):return error(403)
                if value['consent'] is not True or not valid_id(value['session']):raise SpeechFailure(400)
                thread=value.get('threadId','dot')
                if not self._thread_allowed(h,thread,value['session']):return error(403)
                if public_demo and not h.server.accounts.allow('public-call-start:'+h.owner,3):return error(429)
                interrupted=None
                with self.lock:
                    prior=self.sessions.get(h.owner)
                    if prior and prior.login!=h.session_id and monotonic()<prior.deadline:return error(409)
                    if prior:interrupted=self._detach(prior)
                    if len(self.sessions)>=10 or public_demo and any(x.email not in self.text.owner_budgets for x in self.sessions.values()):return error(429)
                    s=Session(value['session'],h.owner,h.session_id,email,monotonic()+MAX_SECONDS,h.chat.state.generation,reply_voice,thread)
                    self.sessions[h.owner]=s
                    s.timer=Timer(MAX_SECONDS,self.close,args=(s,));s.timer.daemon=True;s.timer.start()
                if interrupted:interrupted.interrupt()
                return h._json(200,{'session':s.id,'seconds':MAX_SECONDS,'turns':MAX_TURNS,'maxAudioSeconds':MAX_AUDIO_SECONDS,**({'replyVoice':reply_voice} if 'replyVoice' in value else {}),**({'threadId':thread} if 'threadId' in value else {})})
            sid=self.header(h,'X-Shared-Call-Session')
            with self.lock:
                s=self.sessions.get(h.owner)
                if not s or s.id!=sid or s.login!=h.session_id or s.email!=email:return error(409)
            if not self.check_session(s,h,email) or not self._thread_allowed(h,s.thread,s.id):self.close(s);return error(409)
            if op in ('end','cancel'):
                if h.headers.get_all('Content-Length') not in (None,['0']) or h.headers.get_all('Transfer-Encoding') or h.headers.get_all('Content-Encoding'):raise SpeechFailure(400)
                if op=='end':self.close(s);return h._json(200,{'ended':True})
                rid=self.header(h,'X-Shared-Call-Request')
                with self.lock:
                    active=s.active if s.request==rid else None
                    if active:active.stopped.set()
                if active:active.interrupt()
                return h._json(200,{'stopped':bool(active)})
            rid=self.header(h,'X-Shared-Call-Request')
            if op not in ('turn','local-speech','cloud-speech'):raise SpeechFailure(400)
            if op=='cloud-speech' and not (self.groq_tts_allowed(public_demo) and s.reply_voice in ('groq-en','groq-ar')):return error(403)
            if op=='local-speech' and public_demo:return error(403)
            last_auth=[0.0,True]
            def cancelled(force=False):
                if not self.check_session(s,h,email) or h._client_disconnected() or op=="cloud-speech" and not self.groq_tts_allowed(public_demo):return True
                if force or monotonic()-last_auth[0]>.25:
                    last_auth[:]=[monotonic(),self._eligible(h)==email and self._thread_allowed(h,s.thread,s.id)]
                    # Authorization loss ends this temporary call and erases
                    # its context; an ordinary user Stop still only stops a turn.
                    if not last_auth[1]:self.close(s)
                return not last_auth[1]
            turn=CallTurn(cancelled)
            with self.lock:
                if self.sessions.get(h.owner) is not s or s.active:return error(409)
                exhausted=op=='turn' and s.count>=MAX_TURNS
                if op in ('local-speech','cloud-speech') and (s.last_request!=rid or not s.context):return error(409)
                reply_text=s.context[-1]['content'] if op in ('local-speech','cloud-speech') else None
                if op in ('local-speech','cloud-speech'):s.last_request='' # retrieve once, no repeats
                if not exhausted:s.active,s.request=turn,rid
            if exhausted:self.close(s);return error(429)
            acquired=[]
            def terminal_error(status,terminal):
                # An ended call has no retained context even if the client
                # receives its error before the HTTP worker's finally block.
                if terminal:self.close(s)
                return error(status)
            def check():
                turn.check()
                if cancelled(True):raise SpeechFailure(409)
            def publish_empty(outcome):
                check()
                with self.lock:
                    if s.active is not turn or s.closed or turn.stopped.is_set():raise SpeechFailure(409)
                    remaining=MAX_TURNS-s.count;s.active=None;s.request=''
                return h._json(200,{'outcome':outcome,'remaining':remaining})
            try:
                gates=(self.api.workers,self.speech.budget.active) if op in ('local-speech','cloud-speech') else (
                    self.api.workers,self.speech.budget.active,
                    self.text.visitor_gate if public_demo else self.text.owner_gate(email) if callable(getattr(self.text,"owner_gate",None)) else self.text.owner_budgets[email],
                    self.text.budget.active)
                for gate in gates:
                    if not gate.acquire(False):raise SpeechFailure(429)
                    acquired.append(gate)
                check()
                if op=='cloud-speech':
                    if not self.groq_tts_allowed(public_demo) or h.headers.get_all('Content-Length') not in (None,['0']) or h.headers.get_all('Transfer-Encoding') or h.headers.get_all('Content-Encoding'):raise SpeechFailure(403)
                    text,language,units=tts_input({'text':reply_text,'language':s.reply_voice[5:]})
                    voice_rid=hashlib.sha256(('call-tts:'+rid).encode('ascii')).hexdigest()[:32]
                    check();self.speech.budget.reserve('tts',units,owner=h.owner,request=voice_rid,public_demo=public_demo);check()
                    audio=self.speech.transport.tts(text,language,turn);check()
                    if type(audio) is not bytes or not 44<=len(audio)<=2*1024*1024:raise SpeechFailure(503)
                    with self.lock:
                        if s.active is not turn or s.closed or turn.stopped.is_set():raise SpeechFailure(409)
                        s.active=None;s.request=''
                    return h._send(200,audio,'audio/wav')
                if op=='local-speech':
                    if h.headers.get_all('Content-Length') not in (None,['0']) or h.headers.get_all('Transfer-Encoding') or h.headers.get_all('Content-Encoding'):raise SpeechFailure(400)
                    mime,audio,engine=synthesize_speech(reply_text,config={'tts_mode':'local'})
                    if mime!='audio/wav' or not engine.startswith('local:') or type(audio) is not bytes or len(audio)>2*1024*1024:raise SpeechFailure(503)
                    check()
                    with self.lock:
                        if s.active is not turn or s.closed or turn.stopped.is_set():raise SpeechFailure(409)
                        s.active=None;s.request=''
                    return h._send(200,audio,mime)
                raw=SharedFreeSpeech.read(h,'audio/wav',44+MAX_AUDIO_SECONDS*32000)
                signal=validate_audio(raw)
                with wave.open(io.BytesIO(raw),'rb') as f:pcm=f.readframes(f.getnframes())
                if len(raw)!=44+len(pcm) or int.from_bytes(raw[4:8],'little')!=len(raw)-8:raise SpeechFailure(400)
                units=audio_units(pcm);lang=h.headers.get_all('X-Speech-Language',[])
                if len(lang)!=1 or lang[0] not in LANGUAGES:raise SpeechFailure(400)
                # The selected language-specific voice is bound to the
                # authorized server call. Stale/mismatched supported client
                # hints cannot redirect ASR to a different language. Device
                # mode retains each explicitly chosen/automatic input code.
                speech_language=s.reply_voice[5:] if s.reply_voice in ('groq-en','groq-ar') else lang[0]
                if signal['peak']<MIN_SIGNAL_PEAK:
                    return publish_empty('no-signal')
                check();self.speech.budget.reserve('stt',units,owner=h.owner,request=rid,public_demo=public_demo)
                with self.lock:
                    if s.closed or s.active is not turn or turn.stopped.is_set():raise SpeechFailure(409)
                    s.count+=1
                check();msg=self.speech.transport.stt(pcm,speech_language,turn);check()
                if not msg:return publish_empty('no-speech')
                if not self._safe_text(msg):raise SpeechFailure(503)
                with self.lock:context=list(s.context)
                system=SYSTEM
                if s.reply_voice in ('groq-en','groq-ar'):
                    system+=" Reply in "+("English using only simple Latin letters and punctuation" if s.reply_voice=='groq-en' else "Arabic script")+"; at most 90 characters and 200 UTF-8 bytes, no brackets or formatting."
                prompt=rows(json.dumps({'message':msg,'context':context}).encode(),system_prompt=system)
                check();wait=self.text.budget.charge(bucket(h.client_address[0]),owner=h.owner,request=rid,public_demo=public_demo)
                if wait:raise SpeechFailure(429)
                check();result=self.api.state.provider.complete(prompt,turn,lambda _:None);check()
                reply=result.get('reply')
                if (not self._safe_text(reply) or not 1<=len(reply.strip())<=900 or result.get('model')!=MODEL or result.get('truncated') is True):raise SpeechFailure(503)
                # Apply exactly the existing guest context validation to the new
                # pair before retaining it. Text is temporary only, no DB writes.
                pair=[{'role':'user','content':msg},{'role':'assistant','content':reply.strip()}]
                rows(json.dumps({'message':'check','context':pair}).encode(),system_prompt=SYSTEM)
                check()
                with self.lock:
                    if s.active is not turn or s.closed or turn.stopped.is_set() or monotonic()>=s.deadline:raise SpeechFailure(409)
                    s.context=(s.context+pair)[-4:];s.last_request=rid;s.active=None;s.request=''
                    remaining=MAX_TURNS-s.count
                receipt=self._receipt(s.owner,s.login,s.email,s.id,s.generation,rid,msg,reply.strip(),s.thread)
                return h._json(200,{'outcome':'reply','transcript':msg,'reply':reply.strip(),'model':MODEL,'speechModel':STT_MODEL,'remaining':remaining,'receipt':receipt})
            except ProviderError as exc:
                return terminal_error(429 if exc.status==429 else 409 if exc.status==409 else 503,exc.status!=409)
            except SpeechFailure as exc:
                return terminal_error(exc.status,exc.status in (429,503) and op=='turn')
            except (ValueError,TypeError,KeyError,AttributeError,EOFError,wave.Error,OSError,RecursionError):
                return terminal_error(400 if op=='turn' else 503,op=='turn')
            except Exception:
                return terminal_error(503,op=='turn')
            finally:
                for gate in reversed(acquired):gate.release()
                with self.lock:
                    if s.active is turn:s.active=None;s.request=''
        except SpeechFailure as exc:return error(exc.status)
