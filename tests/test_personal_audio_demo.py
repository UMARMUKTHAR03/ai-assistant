"""Synthetic provider/session and app ledger verification. No external inference."""
import io,json,sqlite3,tempfile,unittest,wave
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from email.message import Message
import httpx
from backend import personal_audio as audio,demo_status as demo,providers,openrouter_free_byok as router,deepseek_byok
from backend.shared_free_budget import DurableTextBudget
from backend.shared_free_speech import SpeechBudget
from backend.shared_free_image import ImageBudget
KEY="synthetic-own-test-secret-only";OWNER="a"*32;SESSION="c"*64
def wav():
    f=io.BytesIO()
    with wave.open(f,"wb") as w:w.setparams((1,2,24000,0,"NONE",""));w.writeframes(b"\x01\x01"*2400)
    return f.getvalue()
class Audio(unittest.TestCase):
    def connect(self,c,slot,provider,model,voice=""):
        with patch.object(audio,"catalog",return_value=(model,)):
            p=c.change(SESSION,OWNER,{"action":"discover","slot":slot,"provider":provider,"key":KEY+slot,"consent":True,"activeRevision":"","version":audio.VERSION},lambda:True)["pending"]
        self.assertNotIn(KEY,json.dumps(p))
        v=c.change(SESSION,OWNER,{"action":"connect","slot":slot,"model":model,"voice":voice,"revision":p["revision"],"consent":True,"activeRevision":"","version":audio.VERSION},lambda:True)["personalSpeech"]
        self.assertNotIn(KEY,json.dumps(v));return v[slot]
    def setUp(self):
        self.c=audio.AudioConnections();self.addCleanup(self.c.revoke,SESSION)
    def test_separate_slots_and_stale_revocation(self):
        stt=self.connect(self.c,"stt","gemini","gemini-transcribe-1")
        tts=self.connect(self.c,"tts","gemini","gemini-3.8-flash-tts","Charon")
        self.assertEqual(self.c.get(SESSION,OWNER,"stt").revision,stt["revision"])
        self.assertIsNone(self.c.get(SESSION,"b"*32,"stt"));self.assertIsNone(self.c.get("z",OWNER,"tts"))
        with self.assertRaises(audio.AudioError):self.c.change(SESSION,OWNER,{"action":"disconnect","slot":"stt","activeRevision":"stale"},lambda:True)
        h=SimpleNamespace(audio_enabled=True,owner=OWNER,session_id=SESSION,headers=Message(),server=SimpleNamespace(accounts=SimpleNamespace(providers=SimpleNamespace(audio=self.c,get=lambda session,owner:None))))
        with self.assertRaises(audio.AudioError):audio.check_slot(h,"stt")
        h.headers["X-Oxygen-Audio-STT"]=stt["revision"];self.c.revoke(SESSION)
        with self.assertRaises(audio.AudioError):audio.check_slot(h,"stt")
        self.assertEqual(self.c.public(SESSION,OWNER),{"stt":None,"tts":None})
    def test_catalog_actual_intersection(self):
        with patch.object(audio,"_fetch",return_value=("application/json",json.dumps({"models":[{"name":"models/gemini-transcribe-1"},{"name":"models/gemini-3.8-flash-tts"}]}).encode())) as f:
            self.assertEqual(audio.catalog("stt","gemini",KEY,lambda:True),("gemini-transcribe-1",))
            self.assertEqual(f.call_args.args[:4],("GET","gemini",KEY,"/models"))
        with patch.object(audio,"_fetch",return_value=("application/json",b'{"data":[{"id":"unsupported-audio"}]}')):
            with self.assertRaises(audio.AudioError):audio.catalog("stt","groq",KEY,lambda:True)
    def test_selected_routes_no_fallback(self):
        self.connect(self.c,"stt","gemini","gemini-transcribe-1");self.connect(self.c,"tts","groq","canopylabs/orpheus-v1-english","troy")
        h=SimpleNamespace(audio_enabled=True,owner=OWNER,session_id=SESSION,server=SimpleNamespace(oxygen_unified=None,accounts=SimpleNamespace(providers=SimpleNamespace(audio=self.c,get=lambda session,owner:None),session_current=lambda *_:True,allow=lambda *_:True)),_client_disconnected=lambda:False)
        stt=self.c.get(SESSION,OWNER,"stt");tts=self.c.get(SESSION,OWNER,"tts")
        with patch.object(audio,"_fetch",return_value=("application/json",b'{"status":"completed","steps":[{"type":"model_output","content":[{"type":"text","text":"Hello"}]}]}')) as f:
            self.assertEqual(audio.transcribe(h,stt,wav(),"en"),"Hello")
            body=f.call_args.kwargs["json"];self.assertFalse(body["store"]);self.assertEqual(body["model"],"gemini-transcribe-1")
            self.assertEqual(body["input"][0]["type"],"audio")
        with patch.object(audio,"_fetch",side_effect=audio.AudioError(429)) as f:
            with self.assertRaises(audio.AudioError) as err:audio.transcribe(h,stt,wav(),"en")
            self.assertEqual(err.exception.status,429);f.assert_called_once()
        with patch.object(audio,"_fetch",return_value=("audio/wav",wav())) as f:
            self.assertEqual(audio.speak(h,tts,"Hello")[2],"groq");self.assertEqual(f.call_args.kwargs["json"]["voice"],"troy")
        with patch.object(audio,"_fetch") as f:
            with self.assertRaises(audio.AudioError):audio.speak(h,tts,"தமிழ்")
            f.assert_not_called()
    def test_discover_cancelled(self):
        def fake(*args):self.c.revoke(SESSION);return ("whisper-large-v3",)
        with patch.object(audio,"catalog",side_effect=fake):
            with self.assertRaises(audio.AudioError):self.c.change(SESSION,OWNER,{"action":"discover","slot":"stt","provider":"groq","key":KEY,"activeRevision":"","consent":True,"version":audio.VERSION},lambda:True)
        self.assertIsNone(self.c.get(SESSION,OWNER,"stt"))
    def test_same_call_context_bounded_and_cleared(self):
        revisions=("chat","stt","tts")
        item,recent=self.c.begin_turn(SESSION,OWNER,"call","turn1",revisions)
        self.assertEqual(recent,())
        self.c.finish_turn(SESSION,OWNER,item,"turn1",("one","answer1"))
        for i in (2,3,4):
            item,recent=self.c.begin_turn(SESSION,OWNER,"call",f"turn{i}",revisions)
            self.assertLessEqual(len(recent),2)
            self.c.finish_turn(SESSION,OWNER,item,f"turn{i}",(str(i),"a"+str(i)))
        item,recent=self.c.begin_turn(SESSION,OWNER,"call","turn5",revisions)
        self.assertEqual(recent,(("3","a3"),("4","a4")))
        self.c.clear_call(SESSION,"b"*32,"call")
        self.assertTrue(self.c.turn_current(SESSION,OWNER,item,"turn5"))
        self.c.clear_call(SESSION,OWNER,"call")
        self.assertFalse(self.c.turn_current(SESSION,OWNER,item,"turn5"))
        item,recent=self.c.begin_turn(SESSION,OWNER,"new","new-turn",revisions)
        self.assertEqual(recent,())
    def test_flags_default_off(self):
        with patch.dict("os.environ",{},clear=True):
            self.assertFalse(audio.enabled(None,object(),True,False));self.assertFalse(audio.enabled(None,None,False,True))
class Demo(unittest.TestCase):
    def test_snapshot_shared_app_limits_no_charge(self):
        with tempfile.TemporaryDirectory() as d,patch("backend.storage.production_ready",return_value=True):
            db=Path(d)/"demo.sqlite3";text=DurableTextBudget(db)
            with sqlite3.connect(db) as conn:
                now,=conn.execute("SELECT CAST(strftime('%s','now') AS INTEGER)").fetchone()
                for i in range(4):conn.execute("INSERT INTO oxygen_shared_text_reservations_v1(at,peer,owner,request) VALUES(?,?,?,?)",(now,demo._id("peer","192.0.2.1"),demo._id("owner",OWNER),str(i)))
            v=demo.text_snapshot(text,OWNER,"192.0.2.2")
            self.assertEqual(v["sharedDailyRemaining"],20);self.assertFalse(v["available"]);self.assertGreater(v["resetAt"],now);self.assertFalse(v["providerQuotaKnown"])
            with sqlite3.connect(db) as conn:self.assertEqual(conn.execute("SELECT count(*) FROM oxygen_shared_text_reservations_v1").fetchone()[0],4)
            self.assertTrue(demo.speech_snapshot(SpeechBudget(db),OWNER,"stt")["available"])
            self.assertEqual(demo.image_snapshot(ImageBudget(db),OWNER,"192.0.2.2")["sharedDailyRemaining"],8)
class Router(unittest.TestCase):
    def test_auth_catalog_and_zero_price_payload(self):
        calls=[]
        def response(value):return httpx.Response(200,stream=httpx.ByteStream(json.dumps(value).encode()),headers={"content-type":"application/json"})
        def handler(req):
            calls.append(req.url.path);self.assertEqual(req.headers["authorization"],"Bearer "+KEY)
            if req.url.path.endswith("/key"):return response({"data":{"is_free_tier":True,"is_management_key":False,"is_provisioning_key":False,"organization_id":None,"free_model_daily_requests":{"remaining":5,"limit":10,"used":5}}})
            if req.url.path.endswith("/credits"):return response({"data":{"total_credits":0,"total_usage":0}})
            if req.url.path.endswith("/models"):return response({"data":[{"id":"openrouter/free"},{"id":"vendor/model:free","pricing":{"prompt":"0","completion":"0"}},{"id":"vendor/paid:free","pricing":{"prompt":"0.01","completion":"0"}}]})
            body=json.loads(req.content);self.assertEqual(body["provider"],{"allow_fallbacks":False,"max_price":{"prompt":0,"completion":0,"request":0}})
            self.assertEqual(body["messages"],[{"role":"user","content":"Hello"}]);self.assertEqual(body["plugins"],[{"id":"web","enabled":False}])
            return response({"choices":[{"finish_reason":"stop","message":{"content":"Reply"}}],"usage":{"cost":0}})
        with patch.object(deepseek_byok,"_client",side_effect=lambda:httpx.Client(transport=httpx.MockTransport(handler),follow_redirects=False,trust_env=False)):
            models=router.discover(KEY);self.assertEqual(models,("openrouter/free","vendor/model:free"))
            conn=providers.Connection("openrouter-free-key",KEY,models,model=models[0],search="off")
            self.assertEqual(router.reply(conn,"Hello"),"Reply")
            self.assertEqual(router.usage(conn),{"quotaKnown":True,"limit":10,"remaining":5,"used":5,"usageDashboard":"https://openrouter.ai/activity"})
        self.assertEqual(calls,["/api/v1/key","/api/v1/models","/api/v1/key","/api/v1/credits","/api/v1/chat/completions","/api/v1/key"])
from tests.test_verified_typed_byok import VerifiedTypedHTTP
from tests.test_shared_free_text import SharedFreeTests,ROUTE
from backend.shared_free_text import SharedFreeText
from uuid import uuid4

class VoiceHTTP(unittest.TestCase):
    setUp=VerifiedTypedHTTP.setUp;client=VerifiedTypedHTTP.client;signup=VerifiedTypedHTTP.signup
    setup_pilot=VerifiedTypedHTTP.setup_pilot;configure=VerifiedTypedHTTP.configure
    def test_current_typed_voice_only_explicit_exact_slots_and_persisted_text(self):
        self.configure()
        with patch.dict("os.environ",{"OXYGEN_HOSTED_AUDIO_BYOK":"1","OXYGEN_HOSTED_AUDIO_BYOK_REVIEWED":"1"}):
            with patch.object(providers,"discover",return_value=("gemini-fixture",)):
                r=self.a.post("/api/provider",json={"action":"discover","activeRevision":"","provider":"gemini-typed","key":KEY,"consent":True})
                self.assertEqual(r.status_code,200,r.text);p=r.json()["pending"]
                r=self.a.post("/api/provider",json={"action":"connect","activeRevision":"","revision":p["revision"],"model":"gemini-fixture","search":"off","speech":"","consent":True})
                self.assertEqual(r.status_code,200,r.text);rev=r.json()["personal"]["revision"]
            call={"message":"Hello through selected speech","threadId":"dot","personalVoice":True,
                "voice":{"session":str(uuid4()),"turn":str(uuid4())}}
            headers={"X-Oxygen-Provider":rev}
            self.assertIn(self.a.post("/api/chat",json=call,headers=headers).status_code,(403,409))
            for slot,model,voice in (("stt","gemini-transcribe-1",""),("tts","gemini-3.8-flash-tts","Charon")):
                with patch.object(audio,"catalog",return_value=(model,)):
                    r=self.a.post("/api/provider/audio",json={"action":"discover","slot":slot,"activeRevision":"","provider":"gemini","key":KEY+slot,"consent":True,"version":audio.VERSION})
                self.assertEqual(r.status_code,200,r.text);p=r.json()["pending"]
                r=self.a.post("/api/provider/audio",json={"action":"connect","slot":slot,"activeRevision":"","revision":p["revision"],"model":model,"voice":voice,"consent":True,"version":audio.VERSION})
                self.assertEqual(r.status_code,200,r.text)
                headers["X-Oxygen-Audio-"+slot.upper()]=r.json()["personalSpeech"][slot]["revision"]
                self.assertNotIn(KEY,r.text)
            self.assertIsNone(self.b.get("/api/mic").json()["personalSpeech"]["stt"])
            with patch("backend.verified_og_text.reply",return_value="Own provider reply") as reply:
                r=self.a.post("/api/chat",headers={**headers,"X-Oxygen-Audio-STT":"stale"},json=call)
                self.assertEqual(r.status_code,409,r.text);reply.assert_not_called()
                r=self.a.post("/api/chat",headers=headers,json=call)
                self.assertEqual(r.status_code,200,r.text);self.assertIn("Own provider reply",r.text)
                self.assertEqual(reply.call_args.args[1],call["message"]);self.assertEqual(reply.call_count,1)
            with sqlite3.connect(self.accounts.db) as db:
                owner,=db.execute("SELECT id FROM accounts WHERE email='first@example.org'").fetchone()
            with sqlite3.connect(self.accounts.folder/f"{owner}.sqlite3") as db:
                entries=db.execute("SELECT role,content FROM messages WHERE voice_session=? ORDER BY id",(call["voice"]["session"],)).fetchall()
                self.assertEqual(entries,[("user",call["message"]),("assistant","Own provider reply")])
            with patch("backend.verified_og_text.reply",return_value="Follow up") as reply:
                second={**call,"message":"What did I just say?","voice":{"session":call["voice"]["session"],"turn":str(uuid4())}}
                r=self.a.post("/api/chat",headers=headers,json=second)
                self.assertEqual(r.status_code,200,r.text);self.assertIn("Follow up",r.text)
                sent=reply.call_args.args[1];self.assertIn(call["message"],sent);self.assertIn("Own provider reply",sent)
                self.assertIn(second["message"],sent)
                new={**call,"message":"New call","voice":{"session":str(uuid4()),"turn":str(uuid4())}}
                r=self.a.post("/api/chat",headers=headers,json=new)
                self.assertEqual(r.status_code,200,r.text);self.assertEqual(reply.call_args.args[1],"New call")
            with patch.object(self.accounts,"allow",return_value=True):
                # Real normal-chat scoped own-key calls: create two ordinary
                # threads; bounded context stays within exact conversation/call.
                first_normal=self.a.post("/api/conversations",json={"action":"create","title":"Normal voice","space":"General"}).json()["created"]["id"]
                second_normal=self.a.post("/api/conversations",json={"action":"create","title":"Other chat","space":"General"}).json()["created"]["id"]
                normal_sid=str(uuid4())
                def scoped(thread,message,sid=normal_sid):
                    return self.a.post("/api/chat",headers=headers,json={**call,"threadId":thread,"message":message,
                        "voice":{"session":sid,"turn":str(uuid4())}})
                foreign=self.b.post("/api/conversations",json={"action":"create","title":"Foreign chat","space":"General"}).json()["created"]["id"]
                project=self.a.post("/api/conversations",json={"action":"create","title":"Project chat","space":"Restricted project"}).json()["created"]["id"]
                archived=self.a.post("/api/conversations",json={"action":"create","title":"Archived chat","space":"General"}).json()["created"]["id"]
                with sqlite3.connect(self.accounts.folder/f"{owner}.sqlite3") as db:
                    db.execute("UPDATE conversations SET archived=1 WHERE id=?",(archived,))
                with patch("backend.verified_og_text.reply",return_value="Earlier ordinary typed answer"):
                    self.assertEqual(self.a.post("/api/chat",headers=headers,json={"message":"Earlier private typed history",
                        "threadId":first_normal,"geminiTextCurrentTurn":True}).status_code,200)
                with patch("backend.verified_og_text.reply",return_value="Normal answer") as reply:
                    for bad in ("__temp__","__draft__",str(uuid4()),foreign,project,archived):
                        self.assertIn(scoped(bad,"not allowed").status_code,(400,409))
                    reply.assert_not_called()
                    self.assertEqual(scoped(first_normal,"Private normal call phrase").status_code,200)
                    self.assertEqual(reply.call_args.args[1],"Private normal call phrase")
                    self.assertEqual(scoped(first_normal,"Follow up only").status_code,200)
                    self.assertIn("Private normal call phrase",reply.call_args.args[1])
                    self.assertIn("Normal answer",reply.call_args.args[1])
                    before=reply.call_count
                    # Cross-chat same UUID rejected before provider dispatch, even
                    # when the original conversation has already completed a turn.
                    self.assertEqual(scoped(second_normal,"Do not copy context").status_code,409)
                    self.assertEqual(scoped("dot","Do not copy context").status_code,409)
                    self.assertEqual(reply.call_count,before)
                    end={"session":normal_sid,"generation":0,"duration":4,"voice":2,"typed":0,
                        "threadId":second_normal,"completedVoiceTurns":[]}
                    self.assertEqual(self.a.post("/api/call-end",json=end).status_code,400)
                    end["threadId"]=first_normal
                    self.assertEqual(self.a.post("/api/call-end",json=end).status_code,200)
                    # A new call in the other ordinary chat starts with no old
                    # history/context, and only its own messages are persisted.
                    next_sid=str(uuid4())
                    self.assertEqual(scoped(second_normal,"New private call",next_sid).status_code,200)
                    self.assertEqual(reply.call_args.args[1],"New private call")
                with sqlite3.connect(self.accounts.folder/f"{owner}.sqlite3") as db:
                    self.assertEqual(db.execute("SELECT DISTINCT thread_id FROM messages WHERE voice_session=?",(normal_sid,)).fetchall(),[(first_normal,)])
                    self.assertEqual(db.execute("SELECT thread_id FROM call_ends WHERE session=?",(normal_sid,)).fetchone(),(first_normal,))
                    db.execute("UPDATE conversations SET locked=1 WHERE id=?",(first_normal,))
                    db.execute("UPDATE conversations SET study=1 WHERE id=?",(second_normal,))
                with patch("backend.verified_og_text.reply") as reply:
                    self.assertEqual(scoped(first_normal,"Locked chat",str(uuid4())).status_code,409)
                    self.assertEqual(scoped(second_normal,"Study chat",str(uuid4())).status_code,409)
                    reply.assert_not_called()
                # A valid normal call revoked while the provider is running
                # cannot deliver its fragment or persist a cross-thread answer.
                from threading import Event,Thread
                from queue import Queue
                in_flight=self.a.post("/api/conversations",json={"action":"create","title":"Lock during voice","space":"General"}).json()["created"]["id"]
                in_flight_sid=str(uuid4());entered=Event();release=Event();out=Queue()
                def blocked(*args,**kwargs):
                    entered.set();self.assertTrue(release.wait(5))
                    return "LATE PRIVATE NORMAL VOICE"
                with patch("backend.verified_og_text.reply",side_effect=blocked):
                    worker=Thread(target=lambda:out.put(scoped(in_flight,"Recognized before lock",in_flight_sid)))
                    worker.start()
                    try:
                        self.assertTrue(entered.wait(5))
                        with sqlite3.connect(self.accounts.folder/f"{owner}.sqlite3") as db:
                            db.execute("UPDATE conversations SET locked=1 WHERE id=?",(in_flight,))
                    finally:
                        release.set();worker.join(8)
                    self.assertFalse(worker.is_alive())
                    self.assertNotIn("LATE PRIVATE NORMAL VOICE",out.get_nowait().text)
                with sqlite3.connect(self.accounts.folder/f"{owner}.sqlite3") as db:
                    self.assertFalse(db.execute("SELECT 1 FROM messages WHERE voice_session=?",(in_flight_sid,)).fetchone())
            r=self.a.post("/api/provider/audio",json={"action":"disconnect","slot":"stt","activeRevision":headers["X-Oxygen-Audio-STT"]})
            self.assertEqual(r.status_code,200,r.text)
            self.assertEqual(self.a.post("/api/chat",headers=headers,json=call).status_code,409)
    def test_reset_delete_clear_own_key_same_call_context_and_inflight_response(self):
        from threading import Event,Thread
        from queue import Queue
        self.configure()
        flags={"OXYGEN_HOSTED_AUDIO_BYOK":"1","OXYGEN_HOSTED_AUDIO_BYOK_REVIEWED":"1"}
        with patch.dict("os.environ",flags):
            with patch.object(providers,"discover",return_value=("gemini-fixture",)):
                r=self.a.post("/api/provider",json={"action":"discover","activeRevision":"","provider":"gemini-typed","key":KEY,"consent":True})
                self.assertEqual(r.status_code,200,r.text)
                r=self.a.post("/api/provider",json={"action":"connect","activeRevision":"","revision":r.json()["pending"]["revision"],
                    "model":"gemini-fixture","search":"off","speech":"","consent":True})
                self.assertEqual(r.status_code,200,r.text)
            headers={"X-Oxygen-Provider":r.json()["personal"]["revision"]}
            for slot,model,voice in (("stt","gemini-transcribe-1",""),("tts","gemini-3.8-flash-tts","Charon")):
                with patch.object(audio,"catalog",return_value=(model,)):
                    r=self.a.post("/api/provider/audio",json={"action":"discover","slot":slot,"activeRevision":"","provider":"gemini","key":KEY+slot,
                        "consent":True,"version":audio.VERSION})
                self.assertEqual(r.status_code,200,r.text)
                r=self.a.post("/api/provider/audio",json={"action":"connect","slot":slot,"activeRevision":"","revision":r.json()["pending"]["revision"],
                    "model":model,"voice":voice,"consent":True,"version":audio.VERSION})
                self.assertEqual(r.status_code,200,r.text)
                headers["X-Oxygen-Audio-"+slot.upper()]=r.json()["personalSpeech"][slot]["revision"]
            sid=str(uuid4())
            def call(message):
                return self.a.post("/api/chat",headers=headers,json={"message":message,"threadId":"dot","personalVoice":True,
                    "voice":{"session":sid,"turn":str(uuid4())}})
            store=self.accounts.providers.audio
            with patch("backend.verified_og_text.reply",return_value="PRIOR CALL REPLY") as reply:
                self.assertEqual(call("PRIOR CALL TEXT").status_code,200)
                self.assertTrue(store.calls)
                self.assertEqual(self.a.post("/api/profile",json={"action":"reboot"}).status_code,200)
                self.assertFalse(store.calls)
                self.assertEqual(call("After reboot same call UUID").status_code,200)
                self.assertEqual(reply.call_args.args[1],"After reboot same call UUID")
            # A reset while the old provider turn is running suppresses its
            # response/commit and removes all previous same-call context.
            entered=Event();release=Event();out=Queue()
            def blocked(*args,**kwargs):
                entered.set();self.assertTrue(release.wait(5));return "LATE DELETED PRIVATE RESPONSE"
            with patch("backend.verified_og_text.reply",side_effect=blocked) as reply:
                worker=Thread(target=lambda:out.put(call("Delete while speaking")))
                worker.start()
                try:
                    self.assertTrue(entered.wait(5))
                    self.assertEqual(self.a.post("/api/profile",json={"action":"delete","confirmation":"DELETE"}).status_code,200)
                    self.assertFalse(store.calls)
                finally:release.set();worker.join(8)
                self.assertFalse(worker.is_alive());r=out.get_nowait()
                self.assertNotIn("LATE DELETED PRIVATE RESPONSE",r.text)
            with patch("backend.verified_og_text.reply",return_value="Fresh answer") as reply:
                self.assertEqual(call("After delete same call UUID").status_code,200)
                self.assertEqual(reply.call_args.args[1],"After delete same call UUID")
            with sqlite3.connect(self.accounts.db) as db:
                owner,=db.execute("SELECT id FROM accounts WHERE email='first@example.org'").fetchone()
            with sqlite3.connect(self.accounts.folder/f"{owner}.sqlite3") as db:
                rows=db.execute("SELECT content FROM messages WHERE voice_session=? ORDER BY id",(sid,)).fetchall()
                self.assertEqual(rows,[("After delete same call UUID",),("Fresh answer",)])

class DemoHTTP(unittest.TestCase):
    setUp=SharedFreeTests.setUp;client=SharedFreeTests.client;signup=SharedFreeTests.signup;setup_pilot=SharedFreeTests.setup_pilot;configure=SharedFreeTests.configure
    def test_separate_review_required_and_snapshot_does_not_charge(self):
        self.configure()
        env={**self.env,"OXYGEN_SHARED_FREE_TEXT_TEST_EMAILS":"first@example.org"}
        flags={"OXYGEN_HOSTED_SHARED_DEMO":"1","OXYGEN_HOSTED_SHARED_DEMO_REVIEWED":"1","OXYGEN_GENERAL_FREE_TEXT_PILOT":"1","OXYGEN_GENERAL_FREE_TEXT_ABUSE_REVIEWED":"1","OXYGEN_PUBLIC_GROQ_DEMO_KEY_DEDICATED":"1"}
        self.server.shared_free_text=SharedFreeText.from_env({**env,**flags,"OXYGEN_HOSTED_SHARED_DEMO_REVIEWED":"0"},self.server.oxygen_unified,self.accounts)
        self.assertEqual(self.b.post(ROUTE+"/status").status_code,403)
        self.server.shared_free_text=SharedFreeText.from_env({**env,**flags},self.server.oxygen_unified,self.accounts)
        pilot=self.server.shared_free_text
        from backend.general_free_text import GeneralFreeText
        self.server.general_free_text=GeneralFreeText.from_env({**env,**flags},self.server.oxygen_unified,pilot)
        self.assertIsNotNone(self.server.general_free_text)
        with self.assertRaises(ValueError):pilot.owner_gate("other@example.org")
        with patch.object(self.api.state.provider,"complete") as model,patch.object(pilot.budget,"charge") as charge:
            self.assertEqual(self.b.post("/api/general-free-text/status").status_code,200)
            snapshot=self.b.post("/api/demo/status").json()
            self.assertEqual(snapshot["scope"],"verified-demo")
            self.assertEqual(snapshot["features"]["chat"]["sharedDailyRemaining"],8)
            self.assertEqual(snapshot["features"]["chat"]["personalDailyRemaining"],4)
            self.assertEqual(self.b.post(ROUTE+"/status").status_code,403)
            self.assertEqual(self.b.post("/api/demo/status",headers={"X-Oxygen-Workspace-Context":"stale"}).status_code,401)
            model.assert_not_called();charge.assert_not_called()
            with sqlite3.connect(self.accounts.db) as db:db.execute("DELETE FROM oxygen_verified_workspace_session WHERE uid='other'")
            self.assertEqual(self.b.post(ROUTE+"/status").status_code,403)
if __name__=="__main__":unittest.main()
