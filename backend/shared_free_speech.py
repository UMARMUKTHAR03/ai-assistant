"""Default-off Groq speech owner pilot. Fixed models; reservation before dispatch.

The guard wraps the existing guest mic in opted-in mode; no paid fallback,
cloud speech inferences at startup, audio retention, automatic recording or UI.
"""
from contextlib import closing
import http.client
import io
import json
import math
import re
import secrets
import socket
import sqlite3
import ssl
from threading import BoundedSemaphore, Event, Lock, Timer
from time import monotonic
import unicodedata
import wave

from backend import storage
from backend.shared_free_budget import _id
from backend.transcribe import validate_audio, MIN_SIGNAL_PEAK

PREFIX = '/api/shared-free-voice/'
LANGUAGES = frozenset(('auto','ar','en','es','fr','hi','ja','ta','te','zh'))
STT_MODEL = 'whisper-large-v3'
TTS_MODELS = {'en': ('canopylabs/orpheus-v1-english','troy'), 'ar': ('canopylabs/orpheus-arabic-saudi','fahad')}
PCM_RATE = 32000
MAX_PCM = 60 * PCM_RATE
MAX_WAV = MAX_PCM + 44
MAX_TTS = 2 * 1024 * 1024


class SpeechFailure(Exception):
    def __init__(self, status):
        super().__init__('Shared speech unavailable.')
        self.status = status


class SpeechBudget:
    """All audio callers share one persistent, conservative organization ledger."""
    def __init__(self, path):
        self.path = path
        self.active = BoundedSemaphore(1)
        if not storage.production_ready(): raise storage.StorageUnavailable('Shared speech requires durable storage.')
        with closing(storage.connect(path)) as db, db:
            db.execute('BEGIN IMMEDIATE')
            db.execute('''CREATE TABLE IF NOT EXISTS oxygen_shared_voice_reservations_v1 (
                id INTEGER PRIMARY KEY, at INTEGER NOT NULL, feature TEXT NOT NULL,
                units INTEGER NOT NULL, owner TEXT, request TEXT UNIQUE)''')

            db.execute('''CREATE TABLE IF NOT EXISTS oxygen_public_voice_demo_reservations_v1 (
                id INTEGER PRIMARY KEY, at INTEGER NOT NULL, feature TEXT NOT NULL,
                units INTEGER NOT NULL, owner TEXT NOT NULL, request TEXT UNIQUE NOT NULL)''')

    def live_prefix_available(self, owner, public_demo=False):
        """Conservative read-only room for two non-overlapping STT uploads.

        This is a snapshot, not a reservation or confidence in provider quota.
        Prefer the final recording if only one app request might remain.
        """
        if not storage.production_ready():return False
        try:
            oid=_id('voice-owner',owner)
            with closing(storage.connect(self.path)) as db, db:
                db.execute("BEGIN")
                now,=db.execute("SELECT CAST(strftime('%s','now') AS INTEGER)").fetchone()
                rows=db.execute("SELECT at,feature,units,owner FROM oxygen_shared_voice_reservations_v1 WHERE at>=? ORDER BY at LIMIT 25",(now-86400,)).fetchall()
                public=db.execute("SELECT at,feature,units,owner FROM oxygen_public_voice_demo_reservations_v1 WHERE at>=? ORDER BY at LIMIT 9",(now-86400,)).fetchall() if public_demo else []
            if type(now) is not int or now<=0 or len(rows)>24 or len(public)>8 or any(type(r[0]) is not int or r[0]>now or type(r[2]) is not int or r[2]<=0 or r[1] not in ('stt','tts') for r in rows+public):return False
            same=lambda r:r[1]=='stt'
            mine=lambda r:r[3]==oid
            def room(source,seconds,cap,match=lambda r:True,units=None):
                return sum((r[2] if units is not None else 1) for r in source if r[0]>=now-seconds and match(r))+(units or 2)<=cap
            if not all((room(rows,86400,24),room(rows,60,4),room(rows,86400,20,same),room(rows,60,3,same),
                room(rows,86400,6,mine),room(rows,3600,2,mine),room(rows,60,2,mine),
                room(rows,3600,480,same,70),room(rows,86400,1200,same,70))):return False
            if public_demo and not all((room(public,86400,8),room(public,60,2),room(public,86400,6,same),
                room(public,86400,4,mine),room(public,3600,2,mine),room(public,86400,180,same,70),
                room(public,86400,90,lambda r:mine(r) and same(r),70))):return False
            return True
        except Exception:return False

    def reserve(self, feature, units, *, owner=None, request=None, public_demo=False):
        if not storage.production_ready(): raise SpeechFailure(503)
        if type(units) is not int or not ((feature == 'stt' and 10 <= units <= 60) or (feature == 'tts' and 129 <= units <= 328)):
            raise SpeechFailure(400)
        if (owner is None) != (request is None) or (owner is not None and
            (not isinstance(owner,str) or not re.fullmatch('[0-9a-f]{32}',owner) or
             not isinstance(request,str) or not re.fullmatch('[0-9a-f]{32}',request))):
            raise SpeechFailure(400)
        if type(public_demo) is not bool or public_demo and owner is None:raise SpeechFailure(400)
        try:
            oid = _id('voice-owner',owner) if owner else None
            rid = _id('voice-request',owner+':'+request) if owner else None
            with closing(storage.connect(self.path)) as db, db:
                db.execute('BEGIN IMMEDIATE')
                now, = db.execute("SELECT CAST(strftime('%s','now') AS INTEGER)").fetchone()
                if type(now) is not int or now <= 0: raise ValueError
                db.execute('DELETE FROM oxygen_shared_voice_reservations_v1 WHERE at < ?', (now-86400,))
                rows = db.execute('SELECT at,feature,units,owner,request FROM oxygen_shared_voice_reservations_v1 ORDER BY at LIMIT 25').fetchall()
                if len(rows)>24 or any(type(r[0]) is not int or r[0]>now or type(r[2]) is not int or r[2]<=0 for r in rows): raise ValueError
                if rid and any(r[4]==rid for r in rows): raise SpeechFailure(409)
                def over(seconds,cap,match=lambda r:True,measure=lambda r:1,new=1):
                    return sum(measure(r) for r in rows if r[0]>=now-seconds and match(r))+new>cap
                same=lambda r:r[1]==feature
                if over(86400,24) or over(60,4): raise SpeechFailure(429)
                if over(86400,20 if feature=='stt' else 6,same) or over(60,3 if feature=='stt' else 2,same): raise SpeechFailure(429)
                if owner and any(over(seconds,cap,lambda r:r[3]==oid) for seconds,cap in ((86400,6),(3600,2),(60,2))): raise SpeechFailure(429)
                windows=((3600,480),(86400,1200)) if feature=='stt' else ((60,600),(86400,1800))
                if any(over(seconds,cap,same,lambda r:r[2],units) for seconds,cap in windows): raise SpeechFailure(429)
                if public_demo:
                    db.execute('DELETE FROM oxygen_public_voice_demo_reservations_v1 WHERE at < ?', (now-86400,))
                    public=db.execute('SELECT at,feature,units,owner,request FROM oxygen_public_voice_demo_reservations_v1 ORDER BY at LIMIT 9').fetchall()
                    if len(public)>8 or any(type(r[0]) is not int or r[0]>now or type(r[2]) is not int or r[2]<=0 or r[1] not in ('stt','tts') for r in public):raise ValueError
                    if any(r[4]==rid for r in public):raise SpeechFailure(409)
                    def pov(seconds,cap,match=lambda r:True,measure=lambda r:1,new=1):
                        return sum(measure(r) for r in public if r[0]>=now-seconds and match(r))+new>cap
                    if pov(86400,8) or pov(60,2) or pov(86400,6 if feature=='stt' else 2,same):raise SpeechFailure(429)
                    if pov(86400,4,lambda r:r[3]==oid) or pov(3600,2,lambda r:r[3]==oid):raise SpeechFailure(429)
                    if pov(86400,180 if feature=='stt' else 600,same,lambda r:r[2],units):raise SpeechFailure(429)
                    if feature=='stt' and (pov(86400,90,lambda r:r[3]==oid and same(r),lambda r:r[2],units)):raise SpeechFailure(429)
                    db.execute('INSERT INTO oxygen_public_voice_demo_reservations_v1(at,feature,units,owner,request) VALUES(?,?,?,?,?)',(now,feature,units,oid,rid))
                db.execute('INSERT INTO oxygen_shared_voice_reservations_v1(at,feature,units,owner,request) VALUES(?,?,?,?,?)',(now,feature,units,oid,rid))
        except SpeechFailure: raise
        except Exception: raise SpeechFailure(503) from None


class Turn:
    def __init__(self, cancelled=lambda:False):
        self.stopped=Event(); self.expired=Event(); self.socket=None; self.cancelled=cancelled
    def interrupt(self):
        sock=self.socket
        if sock is not None:
            try:sock.shutdown(socket.SHUT_RDWR)
            except OSError:pass
    def stop(self):self.stopped.set(); self.interrupt()
    def expire(self):self.expired.set(); self.interrupt()
    def check(self):
        if self.stopped.is_set() or self.cancelled(): raise SpeechFailure(409)
        if self.expired.is_set(): raise SpeechFailure(503)


class SpeechTransport:
    def __init__(self,key,connect=http.client.HTTPSConnection):
        if not isinstance(key,str) or not re.fullmatch('[A-Za-z0-9_-]{20,200}',key): raise ValueError
        self._key=key; self._connect=connect
    def post(self,path,body,ctype,mimes,limit,turn):
        con=None; timer=Timer(18,turn.expire); timer.daemon=True
        try:
            turn.check()
            con=self._connect('api.groq.com',443,timeout=12,context=ssl.create_default_context())
            timer.start(); con.connect(); turn.socket=con.sock; turn.check()
            con.request('POST',path,body,{'Authorization':'Bearer '+self._key,'Content-Type':ctype,'Accept':', '.join(mimes),'Cache-Control':'no-store'})
            result=con.getresponse(); turn.check()
            if result.status==429:raise SpeechFailure(429)
            if result.status!=200 or result.getheader('Content-Type','').split(';',1)[0].strip().lower() not in mimes:raise SpeechFailure(503)
            raw=result.read(limit+1); turn.check()
            if not raw or len(raw)>limit:raise SpeechFailure(503)
            return raw
        except SpeechFailure:raise
        except Exception:
            turn.check(); raise SpeechFailure(503) from None
        finally:
            timer.cancel(); turn.socket=None
            if con:
                try:con.close()
                except OSError:pass
    def stt(self,pcm,language,turn):
        from live_mic import wav_for_pcm
        from sample_mic import multipart
        boundary='oxygen-'+secrets.token_hex(16)
        body=multipart(wav_for_pcm(pcm,MAX_PCM),boundary,None if language=='auto' else language)
        raw=self.post('/openai/v1/audio/transcriptions',body,'multipart/form-data; boundary='+boundary,('application/json',),16384,turn)
        try:
            text=json.loads(raw)['text']
            if (not isinstance(text,str) or len(text)>2000 or self._key in text or self._key.encode() in raw
                    or any((ord(c)<32 and c not in '\r\n\t') or 0xd800<=ord(c)<=0xdfff for c in text)):raise ValueError
            turn.check()
            return text.strip()
        except (ValueError,TypeError,KeyError,RecursionError):raise SpeechFailure(503) from None
    def tts(self,text,language,turn):
        model,voice=TTS_MODELS[language]
        raw=self.post('/openai/v1/audio/speech',json.dumps({'model':model,'voice':voice,'input':text,'response_format':'wav'}).encode(),'application/json',('audio/wav','audio/x-wav'),MAX_TTS,turn)
        try:
            if self._key.encode() in raw:raise ValueError
            canonical=pcm_wav(raw)
            turn.check()
            return canonical
        except (ValueError,EOFError,wave.Error):raise SpeechFailure(503) from None


def pcm_wav(raw):
    """Validate the complete bounded RIFF container; retain only decoded PCM."""
    if (type(raw) is not bytes or not 44<=len(raw)<=MAX_TTS or raw[:4]!=b'RIFF'
            or raw[8:12]!=b'WAVE' or int.from_bytes(raw[4:8],'little')!=len(raw)-8):raise ValueError
    pos=12; count=0; fmt=False; data_size=None
    while pos<len(raw):
        count+=1
        if count>64 or len(raw)-pos<8:raise ValueError
        kind=raw[pos:pos+4]
        size=int.from_bytes(raw[pos+4:pos+8],'little')
        end=pos+8+size
        following=end+(size%2)
        if end>len(raw) or following>len(raw):raise ValueError
        if kind==b'fmt ':
            if fmt or data_size is not None or not 16<=size<=64:raise ValueError
            fmt=True
        elif kind==b'data':
            if not fmt or data_size is not None:raise ValueError
            data_size=size
        pos=following
    if not fmt or not data_size:raise ValueError
    with wave.open(io.BytesIO(raw),'rb') as f:
        frames=f.getnframes();rate=f.getframerate();channels=f.getnchannels()
        if not (channels in (1,2) and 16000<=rate<=48000 and f.getsampwidth()==2
                and 0<frames<=20*rate and f.getcomptype()=='NONE'):raise ValueError
        pcm=f.readframes(frames)
        if len(pcm)!=frames*channels*2 or len(pcm)!=data_size:raise ValueError
    # Never return upstream LIST/JUNK/other ancillary metadata or padding.
    out=io.BytesIO()
    with wave.open(out,'wb') as f:
        f.setparams((channels,2,rate,0,'NONE',''));f.writeframes(pcm)
    result=out.getvalue()
    if len(result)>MAX_TTS:raise ValueError
    return result


def audio_units(pcm):
    if type(pcm) is not bytes or not 9600<=len(pcm)<=MAX_PCM or len(pcm)%2:raise SpeechFailure(400)
    return max(10,math.ceil(len(pcm)/PCM_RATE))


def tts_input(value):
    if type(value) is not dict or set(value)!={'text','language'}:raise SpeechFailure(400)
    text=value['text']; lang=value['language']
    if not isinstance(text,str) or not isinstance(lang,str) or lang not in TTS_MODELS:raise SpeechFailure(400)
    text=text.strip()
    # Common typographic punctuation in a generated English reply is not a
    # language mismatch. Canonicalize only punctuation; never transliterate,
    # strip foreign letters, or turn arbitrary markup into speech.
    if lang=='en':
        text=text.translate(str.maketrans({'‘':"'",'’':"'",'“':'"','”':'"','–':'-','—':'-','…':'...',' ':' '}))
    if not text or len(text)>200 or any(unicodedata.category(c).startswith('C') for c in text):raise SpeechFailure(400)
    raw=text.encode('utf-8')
    if len(raw)>200 or '[' in text or ']' in text:raise SpeechFailure(400)
    # This is a script restriction, not a multilingual language detector.
    if lang=='en' and not re.fullmatch(r"[A-Za-z0-9 ,.?!:;’'\-\"()]+",text):raise SpeechFailure(400)
    if lang=='ar' and (not re.search(r'[\u0600-\u06ff]',text) or any(c.isalpha() and not '\u0600'<=c<='\u06ff' for c in text)):raise SpeechFailure(400)
    return text,lang,128+len(raw)


class SharedFreeSpeech:
    def __init__(self,api,text_pilot,budget,transport):
        self.api,self.text_pilot,self.budget,self.transport=api,text_pilot,budget,transport
        self.running={}; self.lock=Lock()
        self.public_demo_enabled=False
    @classmethod
    def from_env(cls,env,unified,accounts,text_pilot):
        if not unified or env.get('OXYGEN_SHARED_FREE_SPEECH_PILOT')!='1':return None
        try:
            api=unified.guest_api; mic=api.state.mic
            # Never leave legacy audio on the ephemeral counter after a guarded
            # activation attempt. Existing guest UI is left intact, fails closed.
            api.state.mic=None; api.workspace_dictation=False
            if not (mic and text_pilot and accounts and storage.production_ready() and
                    all(env.get(k)=='1' for k in ('OXYGEN_GROQ_FREE_PLAN_REVIEWED','OXYGEN_GROQ_NO_SPEND_CONFIRMED','OXYGEN_GROQ_SPEECH_LIMITS_REVIEWED'))):return None
            pilot=cls(api,text_pilot,SpeechBudget(accounts.db),SpeechTransport(env.get('OXYGEN_PUBLIC_GROQ_KEY','')))
            pilot.public_demo_enabled=bool(getattr(text_pilot,"public_demo_enabled",False) and all(env.get(k)=='1' for k in
                ('OXYGEN_PUBLIC_GROQ_SPEECH_DEMO','OXYGEN_PUBLIC_GROQ_SPEECH_DEMO_REVIEWED','OXYGEN_PUBLIC_GROQ_SPEECH_KEY_DEDICATED')))
            api.state.mic=(*mic[:3],pilot.guest_stt)
            return pilot
        except (AttributeError,ValueError,sqlite3.Error):return None
    def eligible(self,h):
        email=self.text_pilot._authorize(h)
        if email:return email
        general=getattr(h.server,'general_free_text',None)
        if self.public_demo_enabled and general and general.owner_pilot is self.text_pilot:
            return general._authorize(h)
        return None
    def guest_stt(self,pcm,preview,language='auto'):
        from public_mic import SpeechQuotaError
        try:
            units=audio_units(pcm)
            if preview and len(pcm)>6*PCM_RATE:raise SpeechFailure(400)
            if not self.budget.active.acquire(False):raise SpeechFailure(429)
            try:
                self.budget.reserve('stt',units)
                return {'text':self.transport.stt(pcm,language if language in LANGUAGES else 'auto',Turn())}
            finally:self.budget.active.release()
        except SpeechFailure as exc:
            if exc.status==429:raise SpeechQuotaError('Shared free speech limit reached.') from None
            raise RuntimeError('Shared free speech unavailable.') from None
    @staticmethod
    def read(h,mime,limit):
        lengths=h.headers.get_all('Content-Length',[])
        if (h.headers.get_all('Content-Type')!=[mime] or len(lengths)!=1 or not re.fullmatch('[1-9][0-9]{0,6}',lengths[0]) or int(lengths[0])>limit or h.headers.get_all('Transfer-Encoding') or h.headers.get_all('Content-Encoding')):raise SpeechFailure(400)
        deadline=monotonic()+5; size=int(lengths[0]); raw=bytearray()
        while len(raw)<size:
            remain=deadline-monotonic()
            if remain<=0:raise SpeechFailure(400)
            h.request.settimeout(remain); piece=h.rfile.read1(min(65536,size-len(raw)))
            if not piece:raise SpeechFailure(400)
            raw.extend(piece)
        return bytes(raw)
    def publish(self,key,owner,turn):
        turn.check()  # session / owner / connection recheck outside the lock
        with self.lock:
            if self.running.get(key)!=(owner,turn) or turn.stopped.is_set():raise SpeechFailure(409)
            if turn.expired.is_set():raise SpeechFailure(503)
            # This is the publication point. A subsequent cancel returns
            # stopped:false; a committed cancel here prevents any result.
            del self.running[key]

    def handle(self,h):
        from server import unique_pairs
        h.close_connection=True
        email=self.eligible(h)
        rid=h.headers.get_all('X-Shared-Voice-Request',[])
        def reply(status):return h._json(status,{'error':{400:'Invalid speech request or missing consent.',403:'Shared speech unavailable for this sign-in.',409:'Shared speech stopped, changed or already reserved.',429:'Shared speech limit reached. Try again later.',503:'Shared speech unavailable. No automatic fallback.'}[status],**({'retryAfter':60} if status==429 else {})})
        if not email:return reply(403)
        public_demo=email not in self.text_pilot.owner_budgets
        op=h.path.rsplit('/',1)[-1]
        # A chosen personal speech route must not silently fall back to shared.
        from backend import personal_audio
        if ((op=="transcribe" and personal_audio.get(h,"stt")) or (op=="tts" and personal_audio.get(h,"tts"))):
            return reply(409)
        if op=='status':
            # Availability is authorization-only, never inference or reservation.
            if (h.headers.get_all('Content-Length') not in (None,['0']) or
                    h.headers.get_all('Transfer-Encoding') or h.headers.get_all('Content-Encoding') or
                    rid or h.headers.get_all('X-Shared-Voice-Consent')):return reply(400)
            if not storage.production_ready() or self.api.state.quota is not self.text_pilot.budget:return reply(503)
            return h._json(200,{'available':True,'transcription':True,'reviewedText':True,'ttsLanguages':['en','ar'],'livePrefixAvailable':self.budget.live_prefix_available(h.owner,public_demo),**({'scope':'verified-demo','maxAudioSeconds':60,'publicCallGroqTTS':bool(getattr(getattr(h.server,'shared_tod_call',None),'public_groq_tts_enabled',False))} if public_demo else {}),**({'ownerCallGroqTTS':True} if not public_demo and getattr(getattr(h.server,'shared_tod_call',None),'owner_groq_tts_enabled',False) else {})})
        if len(rid)!=1 or not re.fullmatch('[0-9a-f]{32}',rid[0]):return reply(400)
        key=(h.session_id,rid[0])
        if op=='cancel':
            if h.headers.get_all('Content-Length') not in (None,['0']) or h.headers.get_all('Transfer-Encoding') or h.headers.get_all('Content-Encoding'):return reply(400)
            with self.lock:
                entry=self.running.get(key)
                if entry:entry[1].stopped.set()
            if entry:entry[1].interrupt()
            return h._json(200,{'stopped':bool(entry)})
        if op not in ('transcribe','tts') or h.headers.get_all('X-Shared-Voice-Consent')!=['1']:return reply(400)
        if public_demo and not h.server.accounts.allow('public-shared-speech:'+h.owner,8):return reply(429)
        # The same sign-in can choose an own-key speech provider from another
        # tab while this request is reading, reserving or waiting on transport.
        # Recheck before dispatch and on every transport/publication check.
        slot="stt" if op=="transcribe" else "tts"
        turn=Turn(lambda: h._client_disconnected() or self.eligible(h)!=email
                  or personal_audio.get(h,slot) is not None)
        with self.lock:
            if key in self.running or any(row[0]==h.owner for row in self.running.values()):return reply(409)
            self.running[key]=(h.owner,turn)
        acquired=[]
        try:
            for gate in (self.api.workers,self.budget.active):
                if not gate.acquire(False):return reply(429)
                acquired.append(gate)
            if op=='transcribe':
                raw=self.read(h,'audio/wav',MAX_WAV); signal=validate_audio(raw)
                with wave.open(io.BytesIO(raw),'rb') as f:pcm=f.readframes(f.getnframes())
                if len(raw)!=44+len(pcm) or int.from_bytes(raw[4:8],'little')!=len(raw)-8:raise SpeechFailure(400)
                units=audio_units(pcm)
                language=h.headers.get_all('X-Speech-Language')
                if not language or len(language)!=1 or language[0] not in LANGUAGES:raise SpeechFailure(400)
                if signal['peak']<MIN_SIGNAL_PEAK:
                    self.publish(key,h.owner,turn)
                    return h._json(200,{'outcome':'no-signal','text':''})
                turn.check(); self.budget.reserve('stt',units,owner=h.owner,request=rid[0],public_demo=public_demo); turn.check()
                text=self.transport.stt(pcm,language[0],turn)
                self.publish(key,h.owner,turn)
                return h._json(200,{'outcome':'transcript' if text else 'no-speech','text':text,'model':STT_MODEL})
            value=json.loads(self.read(h,'application/json',4096),object_pairs_hook=unique_pairs)
            text,lang,units=tts_input(value); turn.check();self.budget.reserve('tts',units,owner=h.owner,request=rid[0],public_demo=public_demo);turn.check()
            result=self.transport.tts(text,lang,turn)
            self.publish(key,h.owner,turn)
            return h._send(200,result,'audio/wav')
        except SpeechFailure as exc:return reply(exc.status)
        except (ValueError,TypeError,KeyError,EOFError,wave.Error,OSError,RecursionError):return reply(400)
        finally:
            for gate in reversed(acquired):gate.release()
            with self.lock:
                if self.running.get(key)==(h.owner,turn):self.running.pop(key,None)
