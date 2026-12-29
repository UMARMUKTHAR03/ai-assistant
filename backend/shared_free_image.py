"""Default-off, prompt-only Cloudflare image pilot; no automatic fallback.

All image attempts share a durable reservation before dispatch. A pending
reservation survives crashes and ambiguous transport outcomes until reviewed.
The authenticated response is private, no-store, and never saved server-side.
"""
import base64
from contextlib import closing
import http.client
import io
import json
import re
import secrets
import socket
import sqlite3
import ssl
from threading import BoundedSemaphore, Event, Lock, Timer, local
from urllib.parse import urlsplit

from PIL import Image
from backend import storage
from backend.hosted_oauth import test_email_allowlist
from backend.shared_free_budget import _id
from backend.shared_free_text import SharedFreeText

PREFIX = '/api/shared-free-image/'
MAX_IMAGE = 3 * 1024 * 1024
MAX_JSON = 4 * ((MAX_IMAGE + 2) // 3) + 16384
MAX_SIDE = 1024
ID = re.compile('[0-9a-f]{32}')
TABLE = 'oxygen_shared_image_reservations_v1'


class ImageFailure(Exception):
    def __init__(self, status, *, terminal=False, retry_after=None):
        super().__init__('Shared free image unavailable.')
        self.status, self.terminal, self.retry_after = status, terminal, retry_after


class ImageBudget:
    """One persistent account-wide app ledger; no prompt, image or raw IDs."""
    def __init__(self, path):
        self.path = path
        self.active = BoundedSemaphore(1)
        self.guest_ticket = local()
        if not storage.production_ready():
            raise storage.StorageUnavailable('Durable image budget unavailable.')
        with closing(storage.connect(path)) as db, db:
            db.execute('BEGIN IMMEDIATE')
            db.execute(f'''CREATE TABLE IF NOT EXISTS {TABLE} (
                ticket TEXT PRIMARY KEY, at INTEGER NOT NULL, peer TEXT NOT NULL,
                owner TEXT, request TEXT UNIQUE, pending INTEGER NOT NULL)''')

    def readiness(self):
        try:
            if not storage.production_ready(): return "storage-unavailable"
            with closing(storage.connect(self.path)) as db:
                return "pending-review" if db.execute(f'SELECT 1 FROM {TABLE} WHERE pending != 0 LIMIT 1').fetchone() else "ready"
        except Exception:
            return "storage-unavailable"

    def available(self):
        return self.readiness()=="ready"

    def reserve(self, peer, *, owner=None, request=None):
        if not storage.production_ready(): raise ImageFailure(503)
        if (not isinstance(peer, str) or not re.fullmatch('[a-f0-9.:/]{1,64}', peer)
                or (owner is None) != (request is None)
                or owner is not None and (not isinstance(owner,str) or not ID.fullmatch(owner)
                    or not isinstance(request,str) or not ID.fullmatch(request))):
            raise ImageFailure(400)
        ticket = secrets.token_hex(16)
        pid = _id('image-peer',peer)
        oid = _id('image-owner',owner) if owner else None
        rid = _id('image-request',owner+':'+request) if owner else None
        try:
            with closing(storage.connect(self.path)) as db, db:
                db.execute('BEGIN IMMEDIATE')
                # An ambiguous request is never deleted by the time-window sweep.
                if db.execute(f'SELECT 1 FROM {TABLE} WHERE pending != 0 LIMIT 1').fetchone():
                    raise ImageFailure(503)
                now, = db.execute("SELECT CAST(strftime('%s','now') AS INTEGER)").fetchone()
                if type(now) is not int or now <= 0: raise ValueError
                db.execute(f'DELETE FROM {TABLE} WHERE pending=0 AND at < ?', (now-86400,))
                rows=db.execute(f'SELECT at,peer,owner,request FROM {TABLE} ORDER BY at LIMIT 9').fetchall()
                if len(rows)>8 or any(type(row[0]) is not int or row[0]>now for row in rows): raise ValueError
                if rid and any(row[3]==rid for row in rows): raise ImageFailure(409)
                windows=[(86400,8,lambda row:True),(60,1,lambda row:True),(3600,3,lambda row:row[1]==pid)]
                if oid:windows.extend((seconds,cap,lambda row:row[2]==oid) for seconds,cap in ((86400,3),(3600,2)))
                delay=0
                for seconds,cap,match in windows:
                    times=[row[0] for row in rows if row[0]>=now-seconds and match(row)]
                    if len(times)>=cap:delay=max(delay,times[-cap]+seconds+1-now)
                if delay:raise ImageFailure(429,retry_after=delay)
                db.execute(f'INSERT INTO {TABLE} VALUES(?,?,?,?,?,1)',(ticket,now,pid,oid,rid))
            return ticket  # dispatch only after the durable commit succeeds
        except ImageFailure: raise
        except Exception: raise ImageFailure(503) from None

    def finish(self,ticket):
        # No quota refund. Resolving only allows a future manually initiated
        # attempt after its normal time/rate limits.
        try:
            if not storage.production_ready(): raise ValueError
            with closing(storage.connect(self.path)) as db, db:
                db.execute('BEGIN IMMEDIATE')
                row=db.execute(f'SELECT pending FROM {TABLE} WHERE ticket=?',(ticket,)).fetchone()
                if not row or len(row)!=1 or row[0]!=1: raise ValueError
                db.execute(f'UPDATE {TABLE} SET pending=0 WHERE ticket=?',(ticket,))
        except Exception: raise ImageFailure(503) from None

    def charge(self,peer):
        """GuestAPI charges before invoking the adapter on this same thread."""
        from guest_features import GuestFeatureError
        self.guest_ticket.value = None
        try:
            self.guest_ticket.value = self.reserve(peer)
            return 0
        except ImageFailure as exc:
            if exc.status == 429: return exc.retry_after
            raise GuestFeatureError('Shared free image unavailable.',503) from None

    def take_guest_ticket(self):
        ticket=getattr(self.guest_ticket,'value',None)
        self.guest_ticket.value=None
        if not ticket: raise ImageFailure(503)
        return ticket


class Turn:
    def __init__(self,cancelled=lambda:False):
        self.stopped=Event()
        self.expired=Event()
        self.socket=None
        self.cancelled=cancelled
    def interrupt(self):
        sock=self.socket
        if sock is not None:
            try:sock.shutdown(socket.SHUT_RDWR)
            except OSError:pass
    def expire(self):
        self.expired.set();self.interrupt()
    def check(self):
        if self.stopped.is_set() or self.cancelled():raise ImageFailure(409)
        if self.expired.is_set():raise ImageFailure(503)


def clean_raster(encoded, key):
    """Strict decode and re-encode one small raster; no source metadata."""
    try:
        if not isinstance(encoded,str) or len(encoded)>4*((MAX_IMAGE+2)//3) or key in encoded:raise ValueError
        raw=base64.b64decode(encoded,validate=True)
        key_bytes=key.encode('ascii')
        if not 0<len(raw)<=MAX_IMAGE or key_bytes in raw:raise ValueError
        # PNG text/profile compression can expand before Pillow's pixel limit.
        # Reject these unnecessary compressed metadata chunks and trailing data.
        if raw.startswith(b'\x89PNG\r\n\x1a\n'):
            pos=8;count=0;ended=False
            while pos<len(raw):
                count+=1
                if len(raw)-pos<12 or count>1024:raise ValueError
                length=int.from_bytes(raw[pos:pos+4],'big');kind=raw[pos+4:pos+8]
                pos+=length+12
                if pos>len(raw) or kind in (b'zTXt',b'iTXt',b'iCCP'):raise ValueError
                if kind==b'IEND':
                    if length or pos!=len(raw):raise ValueError
                    ended=True
                    break
            if not ended:raise ValueError
        def validate(im):
            if (im.format not in ('PNG','JPEG') or not 1<=im.width<=MAX_SIDE
                    or not 1<=im.height<=MAX_SIDE or getattr(im,'n_frames',1)!=1):raise ValueError
        with Image.open(io.BytesIO(raw),formats=('PNG','JPEG')) as probe:
            validate(probe);probe.verify()
        with Image.open(io.BytesIO(raw),formats=('PNG','JPEG')) as im:
            validate(im);im.load();pixels=im.convert('RGB').tobytes()
            if key_bytes in pixels:raise ValueError
            clean=Image.frombytes('RGB',im.size,pixels)
        out=io.BytesIO();clean.save(out,format='PNG');data=out.getvalue()
        if not 0<len(data)<=MAX_IMAGE or key_bytes in data:raise ValueError
        return data
    except (ValueError,TypeError,OSError,SyntaxError,RuntimeError,MemoryError,Image.DecompressionBombError):
        raise ImageFailure(503) from None


class ImageTransport:
    def __init__(self,account,key,connect=http.client.HTTPSConnection):
        from guest_images import MODEL
        if not isinstance(account,str) or not ID.fullmatch(account) or not isinstance(key,str) or not re.fullmatch('[A-Za-z0-9_.-]{16,256}',key):
            raise ValueError
        self._key=key
        self._path=f'/client/v4/accounts/{account}/ai/run/{MODEL}'
        self._connect=connect

    def generate(self,prompt,turn):
        from server import unique_pairs
        con=None; dispatched=False
        timer=Timer(45,turn.expire);timer.daemon=True
        try:
            turn.check()
            con=self._connect('api.cloudflare.com',443,timeout=30,context=ssl.create_default_context())
            timer.start();con.connect();turn.socket=con.sock;turn.check()
            dispatched=True # possibly accepted as soon as socket write begins
            con.request('POST',self._path,json.dumps({'prompt':prompt,'steps':4}).encode('utf-8'),
                {'Authorization':'Bearer '+self._key,'Content-Type':'application/json','Accept':'application/json',
                 'Accept-Encoding':'identity','Cache-Control':'no-store'})
            result=con.getresponse()
            # Definite rejected HTTP requests remain charged, but are not pending.
            if result.status in (400,401,403,404,422,429):raise ImageFailure(429 if result.status==429 else 503,terminal=True)
            if result.status!=200:raise ImageFailure(503)
            types=result.headers.get_all('Content-Type',[])
            enc=result.headers.get_all('Content-Encoding',[])
            lengths=result.headers.get_all('Content-Length',[])
            transfer=result.headers.get_all('Transfer-Encoding',[])
            if (transfer not in ([],['chunked']) or transfer and lengths or len(types)!=1 or types[0].split(';',1)[0].strip().lower()!='application/json'
                    or enc not in ([],['identity']) or len(lengths)>1
                    or lengths and (not re.fullmatch('[1-9][0-9]{0,7}',lengths[0]) or int(lengths[0])>MAX_JSON)):
                raise ImageFailure(503)
            raw=result.read(MAX_JSON+1)
            if not 0<len(raw)<=MAX_JSON or (lengths and len(raw)!=int(lengths[0])) or self._key.encode() in raw:
                raise ImageFailure(503)
            obj=json.loads(raw,object_pairs_hook=unique_pairs)
            if (not isinstance(obj,dict) or obj.get('success',True) is not True or obj.get('errors',[])!=[]
                    or obj.get('error') is not None or not isinstance(obj.get('result'),dict)):
                raise ImageFailure(503)
            data=clean_raster(obj['result'].get('image'),self._key)
            # A completely validated response resolves the attempt even if the
            # owner now cancels; publication separately rechecks the session.
            try:turn.check()
            except ImageFailure as exc:
                exc.terminal=True
                raise
            return data
        except ImageFailure as exc:
            if not dispatched:exc.terminal=True
            raise
        except Exception:
            try:turn.check()
            except ImageFailure as exc:
                exc.terminal = not dispatched
                raise
            raise ImageFailure(503,terminal=not dispatched) from None
        finally:
            timer.cancel();turn.socket=None
            if con:
                try:con.close()
                except OSError:pass


class SharedFreeImage:
    def __init__(self,origin,emails,api,budget,transport,guest_enabled):
        self.origin=origin;self.host=urlsplit(origin).netloc
        self.api,self.budget,self.transport=api,budget,transport
        # Exact allowlist used by the same verified workspace auth helper.
        self.owner_budgets={email:True for email in emails}
        self.public_demo_enabled=False
        self.running={};self.lock=Lock()
        self.guest_enabled=guest_enabled

    @classmethod
    def from_env(cls,env,unified,accounts):
        if not unified or env.get('OXYGEN_SHARED_FREE_IMAGE_PILOT')!='1':return None
        try:
            from guest_images import CloudflareImages
            api=unified.guest_api
            old=api.images
            guest_enabled = type(old) is CloudflareImages or isinstance(old,cls) and old.guest_enabled
            api.images=None # activating unsuccessfully may not leave guest on ephemeral quotas
            if (old is not None and not guest_enabled or not accounts or not storage.production_ready()
                    or any(env.get(k)!='1' for k in ('OXYGEN_CF_FREE_PLAN_REVIEWED','OXYGEN_CF_NO_SPEND_CONFIRMED','OXYGEN_CF_IMAGE_TERMS_REVIEWED'))):
                return None
            origin=env.get('BOT_ORIGIN','')
            uri=urlsplit(origin)
            emails=test_email_allowlist(env.get('OXYGEN_SHARED_FREE_IMAGE_TEST_EMAILS',''))
            if (not emails or uri.scheme!='https' or not uri.hostname or uri.username or uri.password
                    or uri.path or uri.query or uri.fragment or origin!=api.origin):return None
            transport=ImageTransport(env.get('OXYGEN_CF_ACCOUNT_ID',''),env.get('OXYGEN_CF_AI_TOKEN',''))
            budget=ImageBudget(accounts.db)
            pilot=cls(origin,emails,api,budget,transport,guest_enabled)
            pilot.public_demo_enabled=all(env.get(f)=="1" for f in (
                "OXYGEN_HOSTED_SHARED_DEMO","OXYGEN_HOSTED_SHARED_DEMO_REVIEWED",
                "OXYGEN_HOSTED_SHARED_IMAGE_DEMO","OXYGEN_HOSTED_SHARED_IMAGE_DEMO_REVIEWED"))
            api.state.images_quota=budget
            if guest_enabled:api.images=pilot
            return pilot
        except (AttributeError,ValueError,ImportError,sqlite3.Error):return None

    def permitted(self,h):
        return SharedFreeText._authorize(self,h,separately_reviewed_images=True,owner_image_with_personal=True)

    def available(self):
        return (self.api.state.images_quota is self.budget
                and (self.api.images is self if self.guest_enabled else self.api.images is None))

    def run_reserved(self,prompt,ticket,turn):
        try:
            try:turn.check()
            except ImageFailure as exc:
                exc.terminal=True  # the provider has not been contacted
                raise
            result=self.transport.generate(prompt,turn)
        except ImageFailure as exc:
            if exc.terminal:self.budget.finish(ticket)
            raise
        self.budget.finish(ticket)
        return result

    def generate_image(self,data):
        """Existing guest route, only after its durable charge."""
        from guest_images import image_prompt
        from guest_features import GuestFeatureError
        try:
            if not self.available() or not storage.production_ready():raise ImageFailure(503)
            prompt=image_prompt(data)
            raw=self.run_reserved(prompt,self.budget.take_guest_ticket(),Turn())
            return {'mimeType':'image/png','dataBase64':base64.b64encode(raw).decode('ascii'),'bytes':len(raw),'isFixture':False}
        except ImageFailure as exc:
            raise GuestFeatureError('Shared free image unavailable.',exc.status) from None

    def handle(self,h):
        from server import bucket
        from guest_images import image_prompt
        from guest_features import GuestFeatureError
        h.close_connection=True
        def reply(status,retry_after=None,reason=None):
            return h._json(status,{'error':{
                400:'Invalid image request or missing consent.',403:'Shared free images unavailable for this sign-in.',
                409:'Image generation stopped, changed or already reserved.',429:'Shared free image limit reached. Try again later.',
                503:'Shared free images unavailable. No automatic fallback.'}[status],
                **({'retryAfter':retry_after} if status==429 and retry_after else {}),
                **({'reason':reason} if reason else {})})
        email=self.permitted(h)
        if not email:return reply(403)
        op=h.path.rsplit('/',1)[-1]
        if op=='status':
            if h.headers.get_all('Content-Length') not in (None,['0']) or h.headers.get_all('Transfer-Encoding') or h.headers.get_all('Content-Encoding'):return reply(400)
            if not self.available():return reply(503,reason="configuration-unavailable")
            readiness=self.budget.readiness()
            if readiness!="ready":return reply(503,reason=readiness)
            return h._json(200,{'available':True,'provider':'Cloudflare Workers AI','model':'FLUX.1 schnell','promptOnly':True,'persistent':False})
        try:
            val=SharedFreeText._read(h)
            rid=val.get('requestId')
            expected={'requestId'} if op=='cancel' else {'requestId','prompt','consent'}
            if not isinstance(rid,str) or not ID.fullmatch(rid) or set(val)!=expected:raise ValueError
            if op=='generate':
                if val['consent'] is not True:raise ValueError
                prompt=image_prompt({'prompt':val['prompt']})
            elif op!='cancel':raise ValueError
        except (ValueError,TypeError,OSError,RecursionError,GuestFeatureError):return reply(400)
        key=(h.session_id,rid)
        if op=='cancel':
            with self.lock:
                entry=self.running.get(key)
                if entry:entry[1].stopped.set()
            if entry:entry[1].interrupt()
            return h._json(200,{'stopped':bool(entry)})
        turn=Turn(lambda:h._client_disconnected() or self.permitted(h)!=email)
        with self.lock:
            duplicate=key in self.running or any(row[0]==h.owner for row in self.running.values())
            if not duplicate:self.running[key]=(h.owner,turn)
        if duplicate:return reply(409)
        acquired=[]
        try:
            if not self.available() or not storage.production_ready():return reply(503)
            for gate in (self.api.workers,self.budget.active):
                if not gate.acquire(False):return reply(429)
                acquired.append(gate)
            turn.check()
            ticket=self.budget.reserve(bucket(h.client_address[0]),owner=h.owner,request=rid)
            data=self.run_reserved(prompt,ticket,turn)
            turn.check()
            with self.lock:
                stopped=self.running.get(key)!=(h.owner,turn) or turn.stopped.is_set()
                if not stopped:del self.running[key]
            if stopped:return reply(409)
            return h._send(200,data,'image/png')
        except ImageFailure as exc:return reply(exc.status,exc.retry_after)
        except (ValueError,TypeError,OSError,RecursionError):return reply(503)
        finally:
            for gate in reversed(acquired):gate.release()
            with self.lock:
                if self.running.get(key)==(h.owner,turn):self.running.pop(key,None)
