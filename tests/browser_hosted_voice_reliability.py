"""Owner verified HTTPS workspace, real session checks, synthetic STT/TTS only."""
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from types import SimpleNamespace
from unittest.mock import patch
import os,secrets,sqlite3,ssl,subprocess,time
from playwright.sync_api import sync_playwright
from app import Chat
from backend.accounts import Accounts,digest
from backend.firebase_native import NativeFirebaseExchange
from backend.guest_static import GuestStatic
from backend.model import MockAdapter
from backend.providers import HostedPersonalAPI
from backend.transcribe import TestTranscriptionAdapter,TranscriptionJobs
from backend.unified_entry import UnifiedEntry
from tests.browser_workspace_boot_navigation import TLSFixtureServer,Quiet,ROOT
from tests.browser_owner_dictation_live import personal_stt
from tests.browser_personal_voice_call import exercise


def run():
    with TemporaryDirectory() as tmp,sync_playwright() as pw:
        path=Path(tmp)
        subprocess.run(["openssl","req","-x509","-newkey","rsa:2048","-nodes","-days","1","-subj","/CN=localhost",
            "-keyout",str(path/"tls.key"),"-out",str(path/"tls.crt")],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,check=True)
        tls=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);tls.load_cert_chain(path/"tls.crt",path/"tls.key")
        server=TLSFixtureServer(("127.0.0.1",0),partial(Quiet,chat=None,transcriber=TranscriptionJobs(TestTranscriptionAdapter())),tls)
        server.accounts=Accounts(path/"data",lambda p:Chat(p,MockAdapter()))
        origin=server.accounts.origin=f"https://127.0.0.1:{server.server_port}"
        server.local_personal_keys=False;server.hosted_verified_text_api=None
        server.hosted_personal_api=HostedPersonalAPI(origin,"owner@example.org")
        project="fixture-voice-project"
        server.oxygen_unified=UnifiedEntry(guest=GuestStatic(ROOT/"public-preview-dist"),exchange=None,origin=origin)
        server.oxygen_unified.signup_exchange=SimpleNamespace(project=project,extended_sessions=True,verify_workspace_session=lambda *_:None)
        NativeFirebaseExchange.initialize(server.accounts.db)
        owner="0"*31+"1";now=int(time.time())
        with sqlite3.connect(server.accounts.db) as db:
            db.execute("CREATE TABLE oxygen_verified_workspace_session (digest TEXT PRIMARY KEY,project TEXT NOT NULL,uid TEXT NOT NULL,issued INTEGER NOT NULL,qr_until INTEGER NOT NULL)")
            db.execute("INSERT INTO accounts VALUES(?,?,?,?,?,?)",(owner,"owner@example.org","fixture",b"",b"",now))
            db.execute("INSERT INTO oxygen_firebase_native_identity VALUES(?,?,?)",(project,"owner",owner))
        def seed(ctx):
            token="v2."+secrets.token_hex(32);session=digest(token)
            with sqlite3.connect(server.accounts.db) as db:
                db.execute("INSERT INTO sessions VALUES(?,?,?)",(session,owner,now+3600))
                db.execute("INSERT INTO oxygen_verified_workspace_session VALUES(?,?,?,?,?)",(session,project,"owner",now-1,0))
            ctx.add_cookies([{"name":"bot_session","value":token,"url":origin,"secure":True,"httpOnly":True}])
        Thread(target=server.serve_forever,daemon=True).start()
        try:
            with patch("backend.storage.production_ready",return_value=True),patch.dict(os.environ,
                    {"OXYGEN_HOSTED_AUDIO_BYOK":"1","OXYGEN_HOSTED_AUDIO_BYOK_REVIEWED":"1"}):
                browser=pw.chromium.launch(executable_path=os.getenv("OXYGEN_TEST_CHROMIUM"),args=["--disable-background-networking"])
                personal_stt(browser,origin,seed)
                exercise(browser,origin,seed)
                browser.close()
        finally:
            server.shutdown();server.server_close()

if __name__=="__main__":run()
