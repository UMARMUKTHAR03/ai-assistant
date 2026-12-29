"""Default-off verified-email-account shared text panel.

Independent of the allowlisted owner voice/text pilots. All upstream attempts
reserve the existing durable ledger. No keys, prior saved chat, tools or paid
fallback. Optional context is explicit, bounded to this ephemeral panel only.
"""
from contextlib import closing
from dataclasses import dataclass, field
from http.cookies import CookieError, SimpleCookie
import json
import logging
import re
import sqlite3
from threading import Event, Lock, Timer
from time import monotonic, time
from backend import storage
from backend.accounts import digest, workspace_context
from backend.signup_provisioning import VERIFIED_SESSION_PREFIX
from backend.shared_free_text import SharedFreeText
from backend.shared_free_budget import DurableTextBudget

PREFIX='/api/general-free-text/'
SESSION_SECONDS=600
PANEL_TURNS=6
SYSTEM=("You are ChatTPG's independent shared text assistant, not ChatGPT or an OpenAI service. "
        "Answer briefly and accurately in the user's language. You receive the current message and, only if enabled, "
        "a few recent messages from this temporary panel. You have no saved history, account data, memories, "
        "files, web access or tools. Do not claim to have performed actions or accessed information you lack.")


def valid_id(value):return type(value) is str and re.fullmatch('[0-9a-f]{32}',value) is not None


@dataclass
class Panel:
    id:str
    owner:str
    login:str
    email:str
    recent:bool
    deadline:float
    context:list=field(default_factory=list,repr=False)
    count:int=0
    active:object=None
    request:str=''
    timer:object=None
    closed:bool=False


class GeneralFreeText:
    def __init__(self, owner_pilot):
        self.owner_pilot=owner_pilot;self.api=owner_pilot.api;self.budget=owner_pilot.budget;self.provider=self.api.state.provider
        self.origin,self.host=owner_pilot.origin,owner_pilot.host
        self.lock=Lock();self.panels={}

    @classmethod
    def from_env(cls,env,unified,owner_pilot):
        from groq_adapter import GroqAdapter
        if not all(env.get(flag)=='1' for flag in ('OXYGEN_GENERAL_FREE_TEXT_PILOT','OXYGEN_GENERAL_FREE_TEXT_ABUSE_REVIEWED','OXYGEN_GROQ_FREE_PLAN_REVIEWED','OXYGEN_GROQ_NO_SPEND_CONFIRMED','OXYGEN_HOSTED_SHARED_DEMO','OXYGEN_HOSTED_SHARED_DEMO_REVIEWED','OXYGEN_PUBLIC_GROQ_DEMO_KEY_DEDICATED')):return None
        if not (unified and owner_pilot and owner_pilot.public_demo_enabled and storage.production_ready() and
                getattr(getattr(unified,'signup_exchange',None),'extended_sessions',False) and
                type(owner_pilot.budget) is DurableTextBudget and owner_pilot.api is unified.guest_api and
                owner_pilot.api.state.quota is owner_pilot.budget and type(owner_pilot.api.state.provider) is GroqAdapter):return None
        return cls(owner_pilot)

    def _authorize(self,h,*,main=False,read_only=False):
        # Independently require a *current*, verified-email native sign-in, not
        # an email header, legacy password/phone-only account or relaxed owner pilot.
        unified=getattr(h.server,'oxygen_unified',None)
        validator=getattr(unified,'signup_exchange',None)
        if (not self.owner_pilot.public_demo_enabled or getattr(h.server,"general_free_text",None) is not self or not storage.production_ready() or self.api.state.quota is not self.budget or self.api.state.provider is not self.provider or
            getattr(unified,'origin',None)!=self.origin or not getattr(validator,'extended_sessions',False) or
            h.headers.get_all('Host')!=[self.host] or (h.headers.get_all('Origin')!=[self.origin] and not (main and read_only and h.command=='GET' and h.headers.get_all('Origin') is None)) or
            h.headers.get_all('Sec-Fetch-Site') not in (None,['same-origin']) or
            not (callable(getattr(h.request,'cipher',None)) or self.api.trusted_https_proxy and h.headers.get_all('X-Forwarded-Proto')==['https']) or
            (not main and (getattr(h,'personal',None) or h.headers.get_all('X-Oxygen-Provider') not in (None,[''])))):return None
        personal=getattr(h,'personal',None)
        if main and not read_only and personal is not None and h.headers.get_all('X-Oxygen-Provider') != [personal.revision]:return None
        if main and not personal and h.headers.get_all('X-Oxygen-Provider') not in (None,['']):return None
        try:
            if len(h.headers.get_all('Cookie',[]))!=1:return None
            token=SimpleCookie(h.headers.get('Cookie',''))['bot_session'].value
            if (not token.startswith(VERIFIED_SESSION_PREFIX) or digest(token)!=h.session_id or
                h.headers.get_all('X-Oxygen-Workspace-Context')!=[workspace_context(token)] or
                not valid_id(h.owner) or h.server.accounts.providers.get(h.session_id,h.owner) is not (personal if main else None)):return None
            project=getattr(validator,'project',None)
            if not project:return None
            # Accounts.handle already verifies the real provider session. Recheck
            # the exact native registry row, session expiry and verified mapping
            # before dispatch/publication, even if that provider check is cached.
            with closing(storage.connect(h.server.accounts.db)) as db:
                row=db.execute('''SELECT a.email FROM accounts a JOIN sessions s ON s.owner=a.id
                    JOIN oxygen_verified_workspace_session v ON v.digest=s.digest
                    JOIN oxygen_firebase_native_identity i ON i.project=v.project AND i.uid=v.uid AND i.owner=a.id
                    WHERE s.digest=? AND a.id=? AND s.expires>? AND v.project=? AND length(a.salt)=0 AND typeof(v.issued)='integer' AND v.issued>0 AND v.issued<=?''',
                    (h.session_id,h.owner,time(),project,time())).fetchone()
            return row[0].casefold() if row and isinstance(row[0],str) and row[0].isascii() and len(row[0])<=254 and re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+',row[0]) else None
        except Exception:return None

    def main_status(self,h):
        """Read-only, exact verified session; no upstream request/charge."""
        from backend.demo_status import text_snapshot
        from groq_adapter import MODEL
        from server import bucket
        email=self._authorize(h,main=True,read_only=True)
        if not email:return None
        try:
            public=email not in self.owner_pilot.owner_budgets
            snapshot=text_snapshot(self.budget,h.owner,bucket(h.client_address[0]),public_demo=public,include_personal=True)
            # One effective limit for display, not an upstream guarantee.
            remaining=min(snapshot['sharedDailyRemaining'],snapshot.get('personalDailyRemaining',snapshot['sharedDailyRemaining']))
            return {'model':MODEL,'available':snapshot['available'],'dailyRemaining':remaining,'resetAt':snapshot['resetAt'],'maxChars':500}
        except Exception:
            return {'model':MODEL,'available':False,'dailyRemaining':None,'resetAt':None,'maxChars':500}

    def safe_main_text(self,h,text):
        # Fail closed for the retained chat key and separate speech overrides,
        # plus recognizable credential formats, before any Groq reservation.
        if not self.safe_text(text):return False
        if re.search(r"(?i)(?:AIza[A-Za-z0-9_-]{20,}|(?:sk|gsk|rk|pk)[_-][A-Za-z0-9_-]{16,}|Bearer\s+[A-Za-z0-9._~-]{16,}|(?:ghp_|github_pat_)[A-Za-z0-9_-]{18,}|-----BEGIN (?:[A-Z]+ )*PRIVATE KEY-----)",text):return False
        try:
            registry=h.server.accounts.providers
            connections=[getattr(h,'personal',None),registry.audio.get(h.session_id,h.owner,'stt'),registry.audio.get(h.session_id,h.owner,'tts')]
            return all(not getattr(c,'key',None) or c.key not in text for c in connections)
        except Exception:return False

    def main_reply(self,h,message,request_id,cancelled,thread_current):
        """One ordinary saved-chat turn, same durable quota and gates as the panel.

        The retained personal connection is identity/revision only; its key,
        instructions, memory, history and tools never reach this transport.
        """
        from groq_adapter import ProviderError,MODEL
        from server import rows,bucket,Turn
        from backend.model import ModelError,ReplyCancelled
        email=self._authorize(h,main=True)
        if not email or not thread_current():raise ReplyCancelled
        if not self.safe_main_text(h,message) or not valid_id(request_id):raise ModelError('Remove credentials or invalid content before sending to the shared demo.')
        try:
            prompt=rows(json.dumps({'message':message,'context':[]}).encode(),system_prompt=(
                "You are ChatTPG's independent shared text assistant. Answer briefly and accurately in the user's language. "
                "You receive only this current message. You have no prior chat, tools, files, account data or live web access. "
                "Do not claim actions or knowledge you lack."))
        except (ValueError,TypeError):raise ModelError('Use up to 500 characters for the shared demo.') from None
        pilot=self
        class CheckedTurn(Turn):
            provider_deadline=20  # Main composer only. Not client-configurable.
            def __init__(self):self.stopped=Event();self.last_auth=0.0
            def check(self,force=False):
                if self.stopped.is_set() or cancelled():raise ProviderError(409,'Shared turn ended.')
                if force or monotonic()-self.last_auth>.25:
                    self.last_auth=monotonic()
                    if pilot._authorize(h,main=True)!=email or not thread_current():raise ProviderError(409,'Shared turn ended.')
        turn=CheckedTurn();acquired=[];reserved=False
        try:
            gates=[self.api.workers,self.budget.active,self.owner_pilot.owner_gate(email) if email in self.owner_pilot.owner_budgets else self.owner_pilot.visitor_gate]
            for gate in gates:
                if not gate.acquire(False):raise ModelError('Shared demo is busy. Try again later.')
                acquired.append(gate)
            turn.check(force=True)
            wait=self.budget.charge(bucket(h.client_address[0]),owner=h.owner,request=request_id,public_demo=email not in self.owner_pilot.owner_budgets)
            if wait:raise ModelError('Shared demo limit reached. Try again later. No paid fallback.')
            reserved=True
            turn.check(force=True)
            result=self.provider.complete(prompt,turn,lambda _:None)
            turn.check(force=True)
            reply=result.get('reply')
            if not self.safe_main_text(h,reply) or len(reply)>6000 or result.get('model')!=MODEL or result.get('truncated') is True:
                raise ModelError('Shared demo did not return a complete reply. One attempt was reserved; no reply was saved. No fallback.')
            return reply.strip()
        except ProviderError as exc:
            if exc.status==409:raise ReplyCancelled from None
            if not reserved:
                raise ModelError('Could not confirm shared capacity. No model request was sent.') from None
            logging.getLogger(__name__).warning("Shared model reply failed: %s", exc.status if exc.status in (429,502,503,504) else "other")
            reason={
                429:'The shared provider reached its rate limit.',
                504:'The shared provider timed out.',
                502:'The shared provider did not return a valid, complete reply.',
            }.get(exc.status,'The shared provider could not complete this request.')
            raise ModelError(reason+' One attempt was reserved; no reply was saved. No fallback.') from None
        except TimeoutError:
            raise ModelError(('The shared provider timed out. One attempt was reserved; no reply was saved.' if reserved else 'Could not confirm shared capacity. No model request was sent.')+' No fallback.') from None
        except (ValueError,TypeError,AttributeError,OSError):
            raise ModelError(('The shared request did not complete. One attempt was reserved; no reply was saved.' if reserved else 'Could not confirm shared capacity. No model request was sent.')+' No fallback.') from None
        finally:
            for gate in reversed(acquired):gate.release()

    def _detach(self,panel):
        if self.panels.get(panel.owner) is panel:self.panels.pop(panel.owner,None)
        panel.closed=True;panel.context.clear()
        if panel.timer:panel.timer.cancel()
        if panel.active:panel.active.stopped.set()
        return panel.active
    def close(self,panel):
        with self.lock:active=self._detach(panel)
        if active:active.break_connection()

    def revoke(self,login,others_for=None):
        stopped=[]
        with self.lock:
            for panel in list(self.panels.values()):
                if (others_for is None and panel.login==login) or (others_for==panel.owner and panel.login!=login):
                    turn=self._detach(panel)
                    if turn:stopped.append(turn)
        for turn in stopped:turn.break_connection()

    def current(self,panel,h,email):
        with self.lock:
            return (self.panels.get(h.owner) is panel and not panel.closed and panel.login==h.session_id and
                    panel.email==email and monotonic()<panel.deadline)

    def safe_text(self,text):
        secret=getattr(self.provider,'_credential',None)
        return (type(text) is str and bool(text.strip()) and type(secret) is str and bool(secret) and secret not in text and
                not any((ord(c)<32 and c not in '\r\n\t') or 0xd800<=ord(c)<=0xdfff for c in text))

    def handle(self,h):
        from groq_adapter import ProviderError,MODEL
        from server import rows,bucket,Turn
        h.close_connection=True
        email=self._authorize(h)
        def error(status,wait=None):
            return h._json(status,{'error':{400:'Invalid free chat request or missing consent.',403:'Free shared chat is unavailable for this verified sign-in.',409:'Free chat panel or request ended.',429:'Shared free capacity is exhausted or busy. No automatic retry or paid fallback.',503:'Shared free chat unavailable. No automatic fallback.'}[status],**({'retryAfter':wait} if type(wait) is int and wait>0 else {})})
        if not email:return error(403)
        op=h.path.rsplit('/',1)[-1]
        if op=='status':
            if h.headers.get_all('Content-Length') not in (None,['0']) or h.headers.get_all('Transfer-Encoding') or h.headers.get_all('Content-Encoding'):return error(400)
            return h._json(200,{'available':True,'model':MODEL,'maxChars':500,'recentPairs':2,'seconds':SESSION_SECONDS,'maxTurns':PANEL_TURNS,'publicDailyCap':8,'personalDailyCap':4})
        try:
            data=SharedFreeText._read(h)
            if op=='start':
                if set(data)!={'sessionId','consent','recent'} or data['consent'] is not True or type(data['recent']) is not bool or not valid_id(data['sessionId']):return error(400)
                if not h.server.accounts.allow('general-free-start:'+h.owner,4):return error(429,60)
                active=None;denied=0
                with self.lock:
                    prior=self.panels.get(h.owner)
                    if prior and prior.login!=h.session_id and monotonic()<prior.deadline:
                        denied=409
                    else:
                        if prior:active=self._detach(prior)
                        if len(self.panels)>=16:
                            denied=429
                        else:
                            panel=Panel(data['sessionId'],h.owner,h.session_id,email,data['recent'],monotonic()+SESSION_SECONDS)
                            self.panels[h.owner]=panel
                            panel.timer=Timer(SESSION_SECONDS,self.close,args=(panel,));panel.timer.daemon=True;panel.timer.start()
                if active:active.break_connection()
                if denied:return error(denied,60 if denied==429 else None)
                return h._json(200,{'sessionId':panel.id,'recent':panel.recent,'seconds':SESSION_SECONDS,'remaining':PANEL_TURNS})
            expected={'sessionId'} if op=='end' else {'sessionId','requestId'} if op=='cancel' else {'sessionId','requestId','message','consent'}
            if op not in ('end','cancel','send') or set(data)!=expected or not valid_id(data.get('sessionId')) or (op!='end' and not valid_id(data.get('requestId'))):return error(400)
            with self.lock:panel=self.panels.get(h.owner)
            if not panel or panel.id!=data['sessionId'] or panel.login!=h.session_id or panel.email!=email:return error(409)
            if not self.current(panel,h,email):
                if monotonic()>=panel.deadline:self.close(panel)
                return error(409)
            if op=='end':self.close(panel);return h._json(200,{'ended':True})
            rid=data['requestId']
            if op=='cancel':
                with self.lock:
                    active=panel.active if panel.request==rid else None
                    if active:active.stopped.set()
                if active:active.break_connection()
                return h._json(200,{'stopped':bool(active)})
            msg=data['message']
            if data['consent'] is not True or not self.safe_text(msg):return error(400)
            base=rows(json.dumps({'message':msg,'context':[]}).encode(),system_prompt=SYSTEM)
        except (ValueError,TypeError,OSError,RecursionError):return error(400)
        pilot=self
        class CheckedTurn(Turn):
            def __init__(self):self.stopped=Event();self.last_auth=0.0
            def check(self,force=False):
                if self.stopped.is_set() or not pilot.current(panel,h,email) or h._client_disconnected():raise ProviderError(409,'Panel ended.')
                if force or monotonic()-self.last_auth>.25:
                    self.last_auth=monotonic()
                    if pilot._authorize(h)!=email:raise ProviderError(409,'Panel ended.')
        turn=CheckedTurn()
        with self.lock:
            denied=self.panels.get(h.owner) is not panel or panel.closed or panel.active is not None
            exhausted=panel.count>=PANEL_TURNS
            if not denied and not exhausted:panel.active,panel.request=turn,rid
            context=list(panel.context) if panel.recent and not denied else []
        if denied:return error(409)
        if exhausted:self.close(panel);return error(429,60)
        acquired=[]
        try:
            gates=[self.api.workers,self.budget.active]
            if email in self.owner_pilot.owner_budgets:
                gates.append(self.owner_pilot.owner_gate(email))
            else:
                gates.append(self.owner_pilot.visitor_gate)
            for gate in gates:
                if not gate.acquire(False):return error(429,30)
                acquired.append(gate)
            # Never accept client-supplied history. Drop oldest panel pairs
            # only when necessary to fit the existing bounded text validator.
            prompt=base
            while context:
                try:prompt=rows(json.dumps({'message':msg,'context':context}).encode(),system_prompt=SYSTEM);break
                except (ValueError,TypeError):context=context[2:]
            turn.check(force=True)
            wait=self.budget.charge(bucket(h.client_address[0]),owner=h.owner,request=rid,public_demo=email not in self.owner_pilot.owner_budgets)
            if wait:return error(429,wait)
            with self.lock:
                denied=panel.closed or panel.active is not turn or turn.stopped.is_set()
                if not denied:panel.count+=1
            if denied:return error(409)
            turn.check(force=True)
            result=self.provider.complete(prompt,turn,lambda _:None);turn.check(force=True)
            reply=result.get('reply')
            # Independent final-result guard, even before transport hardening.
            if not self.safe_text(reply) or len(reply)>6000 or result.get('model')!=MODEL or result.get('truncated') is True:return error(503)
            candidate=[]
            if panel.recent:
                candidate=(context+[{'role':'user','content':msg.strip()},{'role':'assistant','content':reply.strip()}])[-4:]
                while candidate:
                    try:rows(json.dumps({'message':'check','context':candidate}).encode(),system_prompt=SYSTEM);break
                    except (ValueError,TypeError):candidate=candidate[2:]
            # Candidate validation may run after the prior registry check.
            # Recheck immediately before linearizing publication; never query
            # storage or write to the client socket while holding this lock.
            turn.check(force=True)
            with self.lock:
                denied=(self.panels.get(h.owner) is not panel or panel.closed or panel.active is not turn
                        or turn.stopped.is_set() or monotonic()>=panel.deadline)
                if not denied:
                    panel.context=candidate;panel.active=None;panel.request='';remaining=PANEL_TURNS-panel.count
            if denied:return error(409)
            return h._json(200,{'reply':reply.strip(),'model':MODEL,'recentPairsUsed':len(context)//2,'recentPairsRetained':len(candidate)//2,'remaining':remaining})
        except ProviderError as exc:return error(429,60) if exc.status==429 else error(409) if exc.status==409 else error(503)
        except (ValueError,TypeError,AttributeError,OSError):return error(503)
        finally:
            for gate in reversed(acquired):gate.release()
            with self.lock:
                if panel.active is turn:panel.active=None;panel.request=''
