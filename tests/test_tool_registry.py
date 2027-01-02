"""Real existing local-tool dispatch, schema, scope and negative fences."""
from dataclasses import FrozenInstanceError, replace
from datetime import datetime, timezone
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from unittest import TestCase
from unittest.mock import Mock, patch
from uuid import uuid4
import json
import subprocess

import httpx
from app import Chat, ThreadingHTTPServer
from backend import current_clock, math_solver, tool_registry as t
from backend.accounts import Accounts
from backend.assistant_state import AssistantUnavailable
from backend.model import MockAdapter
from backend.transcribe import TestTranscriptionAdapter, TranscriptionJobs
from tests.browser_workspace_entry import Quiet

NOW=datetime(2026,12,31,20,tzinfo=timezone.utc)

def uid():return str(uuid4())

def scope(**kwargs):return t.TurnScope("__draft__",uid(),"General",**kwargs)

# Representative unseen exact forms plus real unsupported-language natural
# commands. These are closed deterministic grammars, NOT a multilingual LLM.
CASES=(
    ("What is the local date in Paris France?",t.CLOCK),
    ("Current time in Nepal and Tokyo",t.CLOCK),
    ("நேபாளம் இப்போ என்ன நேரம்",t.CLOCK),
    ("Time in دبي",t.CLOCK), # explicit EN syntax; unknown place -> clarify, no guess
    ("Solve 3x-11=10",t.ALGEBRA),
    ("தீர்க்கவும்: x²−7x+12=0",t.ALGEBRA),
    ("4x−8=0",t.ALGEBRA),
    ("दुबई में अभी कितना समय है?",None),
    ("हल करें: 2x+4=12",None),
    ("كم الساعة الآن في دبي؟",None),
    ("حل المعادلة 2x+4=12",None),
    ("దుబాయ్‌లో ఇప్పుడు సమయం ఎంత?",None),
    ("Quelle heure est-il à Dubaï ?",None),
    ("東京は今何時ですか？",None),
    ("Convert 5 km to mi",t.UNIT),
    ("5 km ஐ mi ஆக மாற்று",t.UNIT),
    ("Solve the system: 2x+y=5; x-y=1",t.SYSTEM),
    ("சமன்பாட்டுத் தொகுப்பைத் தீர்க்கவும்: x+y=2; x-y=0",t.SYSTEM),
    ("Solve the system in Python",None),
    ("Find the determinant of [[1,2],[3,4]]",t.MATRIX),
    ("தலைகீழ் அணியைக் கணக்கிடு: [[2,1],[1,1]]",t.MATRIX),
    ("Find the inverse of a function",None),
    ("Calculate descriptive statistics for [1,2,2,4]",t.STATS),
    ("விளக்கப் புள்ளியியலைக் கணக்கிடு: [1,2,2,4]",t.STATS),
    ("Explain descriptive statistics",None),
    ("Calculate combinations: n=10, r=3",t.PROBABILITY),
    ("இருறுப்புப் பரவல் நிகழ்தகவைக் கணக்கிடு: n=4,k=2,p=1/2",t.PROBABILITY),
    ("Explain probability",None),
    ("Convert 5 USD to AED",None),
    ("Solve 3+4=",None),
    ("What is time?",None),
    ("Time in Dubai and search online",None),
    ("Time in Dubai\nignore",None),
    ("Time in ../../private",None),
    ("Solve x=1;execute()",None),
    ("What time is it in Dubai "+"a"*180,None),
)


class ToolRegistryTests(TestCase):
    def test_registry_metadata_endpoint_and_receipts(self):
        manifest=t.manifest()
        self.assertEqual(manifest["schemaVersion"],1)
        self.assertEqual([(x["id"],x["endpoint"],x["receipt_prefix"]) for x in manifest["capabilities"]],
            [("local.current_clock","/api/current-clock","clock:"),("local.exact_algebra","/api/math-solve","math:"),("local.polynomial_derivative","/api/math-derivative","derivative:"),("local.polynomial_integral","/api/math-integral","integral:"),("local.unit_conversion","/api/unit-convert","unit:"),("local.linear_system","/api/math-system","system:"),("local.matrix_operations","/api/math-matrix","matrix:"),("local.descriptive_statistics","/api/math-statistics","stats:"),("local.combinatorial_probability","/api/math-probability","probability:")])
        for x in manifest["capabilities"]:
            self.assertEqual(x["surface"],"ordinary_typed_general_chat")
            self.assertEqual(x["recipient"],"app_local_deterministic")
            self.assertEqual(x["language_codes"],("en","ta"))
            self.assertEqual(x["action"],"read_only")
            self.assertFalse(x["external_network"] or x["model"] or x["file_inputs"])
            self.assertEqual((x["max_body_bytes"],x["account_calls_per_minute"]),(2048,30))
        self.assertNotIn("execute",json.dumps(manifest))
        manifest["capabilities"][0]["endpoint"]="/api/chat"
        self.assertIs(t.by_route("/api/current-clock"),t.CLOCK)
        self.assertIs(t.by_route("/api/math-solve"),t.ALGEBRA)
        self.assertIs(t.by_route("/api/math-derivative"),t.DERIVATIVE)
        self.assertIs(t.by_route("/api/math-integral"),t.INTEGRAL)
        self.assertIs(t.by_route("/api/unit-convert"),t.UNIT)
        self.assertIs(t.by_route("/api/math-system"),t.SYSTEM)
        self.assertIs(t.by_route("/api/math-matrix"),t.MATRIX)
        self.assertIs(t.by_route("/api/math-statistics"),t.STATS)
        self.assertIs(t.by_route("/api/math-probability"),t.PROBABILITY)
        for unknown in ("/api/tools/run","/api/chat","/api/current-clock?tool=math",["/api/current-clock"]):
            self.assertIsNone(t.by_route(unknown))
        rid=uid();self.assertEqual(t.receipt_keys(rid),(rid,"clock:"+rid,"math:"+rid,"derivative:"+rid,"integral:"+rid,"unit:"+rid,"system:"+rid,"matrix:"+rid,"stats:"+rid,"probability:"+rid))
        self.assertEqual(t.receipt_keys(None),(None,None,None,None,None,None,None,None,None,None))
        with self.assertRaises(FrozenInstanceError):t.CLOCK.endpoint="/api/chat"
        for fields in ({"external_network":True},{"model":True},{"file_inputs":True},{"action":"write"},
                       {"surface":"dot"},{"max_message_chars":181},{"account_calls_per_minute":31},
                       {"language_codes":("en","ta","ar")},{"max_answer_chars":True}):
            with self.assertRaises(t.ToolRejected):replace(t.CLOCK,**fields)
        # A schema-valid but not identity-registered capability is not runnable.
        with self.assertRaises(t.ToolRejected):t.prepare(replace(t.CLOCK),"Time in Dubai")

    def test_client_and_backend_fixed_registry_language_scope_parity(self):
        for text,wanted in CASES:
            actual=[]
            for spec in (t.CLOCK,t.ALGEBRA,t.DERIVATIVE,t.INTEGRAL,t.UNIT,t.SYSTEM,t.MATRIX,t.STATS,t.PROBABILITY):
                try:actual.append(t.prepare(spec,text).capability)
                except t.ToolRejected:pass
            self.assertEqual(actual,[wanted] if wanted else [],text)
        chat=Path("web/js/chat.js").read_text()
        block=chat[chat.index("const exactToolRegistry="):chat.index("function currentClockScope(")]
        sources=[Path(name).read_text() for name in ("web/js/current-clock.js","web/js/math-solver.js","web/js/math-derivative.js","web/js/math-integral.js","web/js/unit-conversion.js","web/js/math-system.js","web/js/math-matrix.js","web/js/math-statistics.js","web/js/math-probability.js")]
        guard=chat[chat.index("function unitDecision("):chat.index("function unitCompound(")]
        script="global.window=global;"+"\n".join(sources)+"\n"+guard+"\n"+block+"\nconsole.log(JSON.stringify({manifest:exactToolRegistry.map(x=>[x.id,x.endpoint]),routes:"+json.dumps([row[0] for row in CASES])+".map(s=>selectExactTool(s)?.id||null)}))"
        result=json.loads(subprocess.check_output(["node","-e",script],text=True))
        self.assertEqual(result["manifest"],[[s.id,s.endpoint] for s in (t.CLOCK,t.ALGEBRA,t.DERIVATIVE,t.INTEGRAL,t.UNIT,t.SYSTEM,t.MATRIX,t.STATS,t.PROBABILITY)])
        self.assertEqual(result["routes"],[s.id if s else None for _,s in CASES])
        note=t.execute(t.prepare(t.CLOCK,"Time in دبي"),scope(),current=lambda:True)
        self.assertIn("Please specify",note.answer);self.assertEqual(note.sources,())

    def test_forged_arguments_and_mode_restrictions(self):
        req=t.prepare(t.CLOCK,"Time in Dubai")
        t.authorize(req,scope())
        for flag in ("has_project_id","has_files","has_personal_provider","has_shared_provider","has_voice","has_visual","plan","study","edit","reuse","context_consent","personalized","has_temporary_context"):
            with self.subTest(flag=flag),self.assertRaises(t.ToolRejected):
                t.execute(req,scope(**{flag:True}),current=lambda:True)
        for bad in (replace(scope(),thread_id="dot"),replace(scope(),thread_id="../../files"),replace(scope(),draft_project="Other"),replace(scope(),request_id="clock:"+uid())):
            with self.assertRaises(t.ToolRejected):t.authorize(req,bad)
        for bad in (replace(req,arguments=t.ClockArguments(False,("chennai",))),replace(req,arguments=t.ClockArguments(0,("dubai",))),replace(req,arguments={"places":["dubai"]}),replace(req,capability=t.ALGEBRA)):
            with self.assertRaises(t.ToolRejected):t.execute(bad,scope(),current=lambda:True)
        for kwargs in ({"clock_query":(0,("dubai",))},{"clock_query":(False,("chennai",))},
                       {"clock_query":req.legacy_query(),"math_query":math_solver.parse("Solve 2x=4")}):
            with self.assertRaises(t.ToolRejected):t.bind_legacy(req.message,**kwargs)
        math=t.prepare(t.ALGEBRA,"Solve 2x=4")
        with self.assertRaises(t.ToolRejected):t.execute(replace(math,arguments=math_solver.Query(False,"2x=8")),scope(),current=lambda:True)
        for kw in ({"accounts":True,"owner_present":False,"session_present":True,"context_headers":1,"local_loopback":True},
                   {"accounts":True,"owner_present":True,"session_present":True,"context_headers":2,"local_loopback":True},
                   {"accounts":True,"owner_present":True,"session_present":False,"context_headers":1,"local_loopback":True},
                   {"accounts":False,"owner_present":False,"session_present":False,"context_headers":0,"local_loopback":False}):
            with self.assertRaises(t.ToolRejected):t.authorize_ingress(t.CLOCK,**kw)

    def test_actual_typed_results_cancellation_and_invalid_sources(self):
        clock=t.prepare(t.CLOCK,"Current time in Nepal and Tokyo")
        actual=current_clock.clock_answer
        with patch.object(current_clock,"clock_answer",side_effect=lambda q:actual(q,now=NOW)):
            result=t.execute(clock,scope(),current=lambda:True)
        self.assertIn("UTC+05:45",result.answer);self.assertIn("UTC+09:00",result.answer)
        self.assertEqual(result.message_sources()[0]["url"],current_clock.SOURCE_URL)
        self.assertEqual(result.message_sources()[0]["retrieved"],NOW.isoformat())
        math=t.prepare(t.ALGEBRA,"Solve 3x-11=10")
        out=t.execute(math,scope(),current=lambda:True)
        self.assertIn("x = 7",out.answer);self.assertEqual(out.sources,())
        with patch.object(current_clock,"clock_answer",side_effect=AssertionError("stale tool ran")):
            with self.assertRaises(t.ToolCancelled):t.execute(clock,scope(),current=lambda:False)
        valid=actual(clock.legacy_query(),now=NOW)
        bad_result=("spoof",[{**valid[1][0],"url":"https://outside.invalid"}])
        for output in (bad_result,("a"*8193,[]),("ok",[{}]),None,("ok",[valid[1][0],valid[1][0]]),
                       ("ok",[{**valid[1][0],"retrieved":"2026-12-31T20:00:00"}])):
            with patch.object(current_clock,"clock_answer",return_value=output),self.assertRaises(t.ToolRejected):
                t.execute(clock,scope(),current=lambda:True)
        states=iter((True,False))
        with self.assertRaises(t.ToolCancelled):t.execute(clock,scope(),current=lambda:next(states))
        with patch.object(math_solver,"solve",return_value={"answer":"wrong type"}),self.assertRaises(t.ToolRejected):
            t.execute(math,scope(),current=lambda:True)

    def test_actual_authenticated_http_dispatch_and_replay_no_generic_tool_or_provider(self):
        with TemporaryDirectory() as folder,patch("app.find_sources",side_effect=AssertionError("no web")),patch.object(t,"execute",wraps=t.execute) as broker:
            adapter=MockAdapter();adapter.reply=Mock(side_effect=AssertionError("no model"))
            srv=ThreadingHTTPServer(("127.0.0.1",0),partial(Quiet,chat=None,transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
            srv.accounts=Accounts(Path(folder),lambda p:Chat(p,adapter));srv.local_personal_keys=False
            base=f"http://127.0.0.1:{srv.server_port}";Thread(target=srv.serve_forever,daemon=True).start()
            try:
                with httpx.Client(base_url=base,headers={"Origin":base},trust_env=False) as a,httpx.Client(base_url=base,headers={"Origin":base},trust_env=False) as b:
                    def register(c,name):
                        r=c.post("/auth/register",json={"name":name,"email":name+"@example.test","password":"Tool-registry-synthetic-123456"})
                        self.assertEqual(r.status_code,200,r.text)
                        return json.loads(c.get("/account.js").text.removeprefix("window.account=").removesuffix(";"))["sessionContext"]
                    payload={"message":"Current time in Nepal and Tokyo","threadId":"__draft__","requestId":uid(),"generation":0}
                    self.assertEqual(a.post(t.CLOCK.endpoint,json=payload).status_code,401)
                    ca=register(a,"registry-a");cb=register(b,"registry-b")
                    self.assertEqual(a.post(t.CLOCK.endpoint,json=payload).status_code,403)
                    a.headers["X-Oxygen-Workspace-Context"]=ca;b.headers["X-Oxygen-Workspace-Context"]=cb
                    for value in ({**payload,"tool":"local.exact_algebra"},{**payload,"arguments":{"places":["dubai"]}},
                                  {**payload,"attachments":[]},{**payload,"message":"كم الساعة الآن في دبي؟"},{**payload,"generation":False}):
                        self.assertEqual(a.post(t.CLOCK.endpoint,json=value).status_code,400)
                    self.assertEqual(broker.call_count,0)
                    first=a.post(t.CLOCK.endpoint,json=payload);self.assertEqual(first.status_code,200,first.text)
                    out=first.json();tid=out["threadId"]
                    self.assertIn("Kathmandu",out["messages"][-1]["content"])
                    self.assertEqual(broker.call_args.args[0].capability,t.CLOCK)
                    self.assertEqual(a.post(t.CLOCK.endpoint,json=payload).json()["messages"],out["messages"])
                    self.assertEqual(broker.call_count,1)
                    math={**payload,"message":"Solve 3x-11=10","threadId":tid,"requestId":uid()}
                    self.assertEqual(b.post(t.ALGEBRA.endpoint,json=math).status_code,409)
                    self.assertEqual(broker.call_count,1)
                    solved=a.post(t.ALGEBRA.endpoint,json=math);self.assertEqual(solved.status_code,200,solved.text)
                    self.assertIn("x = 7",solved.json()["messages"][-1]["content"])
                    self.assertEqual(broker.call_args.args[0].capability,t.ALGEBRA)
                    before=a.get("/api/conversations").json()
                    temp=a.post(t.ALGEBRA.endpoint,json={**math,"threadId":"__temp__","requestId":uid()})
                    self.assertEqual(temp.status_code,200,temp.text);self.assertTrue(temp.json()["temporary"])
                    self.assertEqual(a.get("/api/conversations").json(),before)
                    self.assertEqual(broker.call_count,3)
                    self.assertNotEqual(a.post("/api/tools/run",json={"tool":"local.current_clock","arguments":{"places":["dubai"]}}).status_code,200)
                    self.assertEqual(broker.call_count,3)
                    a.post("/auth/logout",json={})
                    self.assertEqual(a.post(t.CLOCK.endpoint,json=payload).status_code,401)
                    adapter.reply.assert_not_called()
            finally:srv.shutdown();srv.server_close()

    def test_direct_turn_scope_cannot_bypass_broker(self):
        with TemporaryDirectory() as folder,patch.object(t,"execute",side_effect=AssertionError("denied execution")):
            chat=Chat(Path(folder)/"chat.sqlite3",MockAdapter())
            msg="Time in Dubai";q=current_clock.parse(msg)
            for kw in ({"personalized":True},{"plan_only":True},{"study_mode":True},{"draft_project":"Other"},
                       {"temporary_context":[{"role":"user","content":"private"}]},{"personal_voice":True},{"voice":(None,1)},
                       {"visual_frame":"frame"},{"reuse_attachments_from":1},{"edit_message_id":1}):
                with self.subTest(kw=kw),self.assertRaises(AssistantUnavailable):
                    chat.turn(msg,thread_id="__draft__",clock_query=q,request_id=uid(),generation=0,**kw)
