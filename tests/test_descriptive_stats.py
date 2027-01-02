"""Bounded exact literal-list descriptive statistics and independent trusted-coefficient oracles."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from fractions import Fraction as F
import json,random,subprocess
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event,Thread
from unittest import TestCase
from unittest.mock import Mock,patch
from uuid import uuid4
import httpx
from app import Chat,ThreadingHTTPServer,ReplyCancelled
from backend import descriptive_stats as s,matrix_math,linear_system,tool_registry as t,storage,current_clock,math_solver,polynomial_derivative,polynomial_integral,unit_conversion,delegated_tasks
from backend.accounts import Accounts
from backend.assistant_state import AssistantUnavailable
from backend.model import MockAdapter
from backend.transcribe import TestTranscriptionAdapter,TranscriptionJobs
from tests.browser_workspace_entry import Quiet
from tests.test_sky_local_tool_preview import pending_task

import statistics
EN="Calculate descriptive statistics for [1,2,2,4]"
TA="விளக்கப் புள்ளியியலைக் கணக்கிடு: [1,2,2,4]"
ANSWER="`mean = (9)/4 = 9/4`"
PREFIX="Calculate descriptive statistics for "
def uid():return str(uuid4())
ORDINARY=("Explain descriptive statistics","How do I calculate descriptive statistics?","Calculate descriptive statistics for data using Python",
          "Calculate descriptive statistics for the dataset using R","Describe mean and median","Calculate descriptive statistics for the US population",
          "Solve the system: x+y=2; x-y=0","Find the determinant of [[1,2],[3,4]]","Solve 2x+5=13",
          "Integrate x^2","Differentiate x^2","Convert 5 km to mi","Time in Dubai","Analyze this CSV",
          "Remove duplicate rows from this CSV","Explain a sample population")
UNSUPPORTED=tuple(PREFIX+x for x in ("[]","[1,2,]","[1,,2]","[[1,2],[3,4]]","[1/0,2]",
          "[x,2]","[1e3,2]","[NaN,2]","[1,2.]","[1,1234567890123]","["+",".join(["1"]*25)+"]",
          "[1,2,3] and explain another problem","[1/999999999989,2/999999999961,3/999999999953,4/999999999937,5/999999999929]",
          "the attached data","this CSV","the selected list","data from this file"))
def fixture(rng,i):
    n=1+i%24
    values=[F(rng.randrange(-20,21),rng.randrange(1,9)) for _ in range(n)]
    if i%5==0:values=[F(i%7-3)]*n
    elif i%7==0:values=list(map(F,range(n)))
    elif i%11==0:values=[F(j%2) for j in range(n)]
    v=tuple(values)
    return v,"["+",".join(str(x) for x in v)+"]"
def check(values,raw):
    r=s.calculate(raw);n=len(values)
    assert r.values==values and r.ordered==tuple(sorted(values))
    assert r.total==sum(values) and r.minimum==min(values) and r.maximum==max(values) and r.spread==max(values)-min(values)
    assert r.mean==statistics.mean(values) and r.median==statistics.median(values)
    modes=tuple(sorted(statistics.multimode(values))) if len(set(values))<n else ()
    assert r.modes==modes
    assert r.frequency==max(values.count(v) for v in values)
    pop=statistics.pvariance(values)
    assert r.population_variance==pop and r.squared_deviation_sum==pop*n
    assert r.sample_variance==(statistics.variance(values) if n>1 else None)
    for variance in (r.population_variance,r.sample_variance):
        if variance is None:continue
        text=s._sqrt(variance)
        from math import isqrt
        square=lambda k:isqrt(k)**2==k
        if square(variance.numerator) and square(variance.denominator):
            exact=F(text);assert exact>=0 and exact*exact==variance
        else:assert text=="√("+str(variance)+")"
    return r

class DescriptiveStatsTests(TestCase):
    def test_512_independent_exact_statistics_lists(self):
        rng=random.Random(20270106);unique=single=tied=0
        for i in range(512):
            values,raw=fixture(rng,i);r=check(values,raw)
            unique+=int(not r.modes);single+=int(len(values)==1);tied+=int(len(r.modes)>1)
            for prefix in (PREFIX,"விளக்கப் புள்ளியியலைக் கணக்கிடு: "):
                q=s.parse(prefix+raw);self.assertTrue(s.valid_query(q));body=s.solve(q)
                self.assertLessEqual(len(body.encode()),s.MAX_ANSWER_BYTES);self.assertNotIn("No answer was guessed",body)
        self.assertGreater(unique,20);self.assertGreater(single,10);self.assertGreater(tied,20)
        r=check((F(1),F(2),F(2),F(4)),"[1,2,2,4]")
        self.assertEqual((r.mean,r.median,r.population_variance,r.sample_variance),(F(9,4),F(2),F(19,16),F(19,12)))
        self.assertIn(ANSWER,s.solve(s.parse(EN)));self.assertIn(ANSWER,s.solve(s.parse(TA)))
        self.assertIn("median = (2 + 2)/2 = 2",s.solve(s.parse(EN)))
        self.assertIn("Σx² − (Σx)²/n",s.solve(s.parse(EN)))
        self.assertIn("Sample variance and sample standard deviation are undefined",s.solve(s.parse(PREFIX+"[3]")))
        self.assertEqual(check((F(-1,2),F(1,2)),"[-.5,1/2]").population_variance,F(1,4))
        self.assertEqual(check((F(1),F(1),F(2),F(2),F(3)),"[1,1,2,2,3]").modes,(F(1),F(2)))
        print(f"Independent exact stdlib statistics: 512 rational lists; {unique} no-mode, {single} one-value, {tied} tied-mode cases.")

    def test_literal_bounds_ordinary_and_browser_parity(self):
        for q in UNSUPPORTED:
            self.assertTrue(s.matches(q),q);query=s.parse(q);self.assertIsNotNone(query,q);self.assertIn("No answer was guessed",s.solve(query),q)
        for q in ORDINARY:self.assertFalse(s.matches(q),q);self.assertIsNone(s.parse(q),q)
        supported=(EN,TA,PREFIX+"[1,2,3]",PREFIX+"data [1,2,3]","Calculate the descriptive statistics for [−1/2, 1÷2] step by step")
        malformed=(PREFIX+"["*181,PREFIX+"[1,\n2]",PREFIX+"[1,\u200b2]","Calculate\t descriptive statistics for [1,2]","Calculate\u00a0descriptive statistics for [1,2]")
        prompts=[*supported,*UNSUPPORTED,*ORDINARY,*malformed]
        script="global.window=global;"+Path("web/js/math-statistics.js").read_text()+"\nconsole.log(JSON.stringify("+json.dumps(prompts,ensure_ascii=False)+".map(x=>[localStatsIntent(x),localStatsBounded(x)])))"
        result=json.loads(subprocess.check_output(["node","-e",script],text=True))
        self.assertEqual(result,[[s.matches(x),s.parse(x) is not None] for x in prompts])
        for q in supported:self.assertTrue(s.matches(q));self.assertIsNotNone(s.parse(q))
        for q in malformed:self.assertIsNone(s.parse(q))
        chat=Path("web/js/chat.js").read_text();fallback=chat[chat.index("function statsDecision("):chat.index("function localStatsDraft(")]
        degraded=[EN,TA,PREFIX+"data from this file",PREFIX+"this CSV?",PREFIX+"the attached data",PREFIX+"data using Python","Explain descriptive statistics"]
        code="global.window={};"+fallback+"\nconsole.log(JSON.stringify("+json.dumps(degraded,ensure_ascii=False)+".map(x=>statsDecision(x))))"
        self.assertEqual(json.loads(subprocess.check_output(["node","-e",code],text=True)),[
            {"intent":i<5,"bounded":False,"unavailable":True} for i in range(len(degraded))])
        print(f"Exact ordinary stats browser/backend recipient parity: {len(prompts)} prompts; seven degraded controller routes.")
    def test_broker_exact_scope_and_cancellation(self):
        q=t.prepare(t.STATS,EN);self.assertEqual(q.arguments,s.parse(EN));self.assertEqual(t.execute(q,t.TurnScope("__draft__",uid(),"General"),current=lambda:True).sources,())
        self.assertIn(ANSWER,t.execute(q,t.TurnScope("__draft__",uid(),"General"),current=lambda:True).answer)
        for key in ("has_files","has_personal_provider","has_shared_provider","has_voice","has_visual","plan","study","edit","reuse","context_consent","personalized","has_temporary_context"):
            with self.assertRaises(t.ToolRejected):t.authorize(q,replace(t.TurnScope("__draft__",uid(),"General"),**{key:True}))
        with self.assertRaises(t.ToolRejected):t.bind_legacy(EN,stats_query=s.parse(TA))
        with self.assertRaises(t.ToolCancelled):t.execute(q,t.TurnScope("__draft__",uid(),"General"),current=lambda:False)
        with self.assertRaises(t.ToolRejected):t.prepare_preview(EN)
    def test_actual_chat_scope_receipt_pending_and_cancellation(self):
        with TemporaryDirectory() as tmp,patch("app.find_sources",side_effect=AssertionError("No web search")):
            adapter=MockAdapter();adapter.reply=Mock(wraps=adapter.reply);chat=Chat(Path(tmp)/"chat.sqlite3",adapter);q=s.parse(EN);rid=uid();resolved={}
            result=chat.turn(EN,stats_query=q,thread_id="__draft__",request_id=rid,generation=0,resolved_thread=resolved)
            tid=resolved["id"];self.assertIn(ANSWER,result[-1]["content"])
            with patch.object(s,"solve",side_effect=AssertionError("No replay computation")):self.assertEqual(chat.turn(EN,stats_query=q,thread_id="__draft__",request_id=rid,generation=0),result)
            with storage.connect(chat.database) as db:self.assertEqual(set(db.execute("SELECT client_turn,role FROM messages WHERE client_turn=?",("stats:"+rid,)).fetchall()),{("stats:"+rid,"user"),("stats:"+rid,"assistant")})
            before=chat.state.list_conversations();temp=chat.turn(TA,stats_query=s.parse(TA),thread_id="__temp__",request_id=uid(),generation=0)
            self.assertIn(ANSWER,temp[-1]["content"]);self.assertEqual(chat.state.list_conversations(),before)
            actual=s.solve;active=True
            def retire(q):
                nonlocal active
                answer=actual(q);active=False;return answer
            with patch.object(s,"solve",side_effect=retire),self.assertRaises(ReplyCancelled):
                chat.turn(EN,stats_query=q,thread_id=tid,request_id=uid(),generation=0,personal_current=lambda:active)
            self.assertEqual(chat.history(tid),result)
            task=pending_task(chat,"synthetic-owner","synthetic-session")
            target=task["threadId"];before=chat.history(target)
            with patch.object(s,"solve",side_effect=AssertionError("Pending task must not compute")),self.assertRaises(AssistantUnavailable):
                chat.turn(EN,stats_query=q,thread_id=target,request_id=uid(),generation=0)
            self.assertEqual(chat.history(target),before);self.assertEqual(chat.delegated_tasks.status(target)["state"],"queued")
            with self.assertRaises(delegated_tasks.TaskError):chat.delegated_tasks.preview("Create a separate task: "+EN,"__draft__",uid(),0,"synthetic-owner","synthetic-session")
            adapter.reply.assert_not_called()

    def test_http_owner_generation_strict_envelope_and_all_receipt_kinds(self):
        with TemporaryDirectory() as folder,patch("app.find_sources",side_effect=AssertionError("No web search")):
            adapter=MockAdapter();adapter.reply=Mock(wraps=adapter.reply);server=ThreadingHTTPServer(("127.0.0.1",0),partial(Quiet,chat=None,transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
            server.accounts=Accounts(Path(folder),lambda p:Chat(p,adapter));server.local_personal_keys=False;origin=f"http://127.0.0.1:{server.server_port}";Thread(target=server.serve_forever,daemon=True).start();path=t.STATS.endpoint
            try:
                with httpx.Client(base_url=origin,headers={"Origin":origin},trust_env=False) as a,httpx.Client(base_url=origin,headers={"Origin":origin},trust_env=False) as b:
                    payload={"message":EN,"threadId":"__draft__","requestId":uid(),"generation":0};self.assertEqual(a.post(path,json=payload).status_code,401)
                    def register(c,name):
                        r=c.post("/auth/register",json={"name":name,"email":name+"@example.test","password":"Synthetic-password-123456"});self.assertEqual(r.status_code,200,r.text);return json.loads(c.get("/account.js").text.removeprefix("window.account=").removesuffix(";"))["sessionContext"]
                    ca,cb=register(a,"stats-a"),register(b,"stats-b");self.assertEqual(a.post(path,json=payload).status_code,403);a.headers["X-Oxygen-Workspace-Context"]=ca;b.headers["X-Oxygen-Workspace-Context"]=cb
                    for bad in ({**payload,"attachments":[]},{**payload,"tool":t.STATS.id},{**payload,"generation":False},{**payload,"message":"Explain descriptive statistics"},{**payload,"threadId":"dot"},{**payload,"message":PREFIX+"9"*181}):
                        self.assertEqual(a.post(path,json=bad).status_code,400,bad)
                    self.assertEqual(a.post(path,content=json.dumps(payload)[:-1]+',"message":"Calculate descriptive statistics for [1,2,2,4]"}',headers={"Content-Type":"application/json"}).status_code,400)
                    self.assertEqual(a.post(path,content=json.dumps(payload),headers={"Content-Type":"application/json; charset=iso-8859-1"}).status_code,400)
                    self.assertEqual(a.post(path,json=payload,headers={"Origin":"https://unrelated.invalid"}).status_code,403)
                    self.assertEqual(a.post(path,json={**payload,"generation":99}).status_code,409)
                    r=a.post(path,json=payload);self.assertEqual(r.status_code,200,r.text);v=r.json();tid=v["threadId"];self.assertIn(ANSWER,v["messages"][-1]["content"])
                    self.assertEqual(v["messages"][0]["requestId"],payload["requestId"]);self.assertNotIn("stats:"+payload["requestId"],r.text)
                    with patch.object(s,"solve",side_effect=AssertionError("No replay computation")):self.assertEqual(a.post(path,json=payload).json(),v)
                    for route,msg in (("/api/current-clock","Time in Dubai"),("/api/math-solve","Solve 2x+5=13"),("/api/math-derivative","Differentiate x^2"),("/api/math-integral","Integrate x^2"),("/api/unit-convert","Convert 5 km to mi"),("/api/math-system","Solve the system: x+y=2; x-y=0"),("/api/math-matrix","Find the determinant of [[1,2],[3,4]]"),("/api/chat","Explain basic algebra")):
                        self.assertEqual(a.post(route,json={**payload,"threadId":tid,"message":msg}).status_code,409)
                        first={**payload,"threadId":"__draft__","requestId":uid(),"message":msg};other=a.post(route,json=first);self.assertEqual(other.status_code,200,other.text)
                        self.assertEqual(a.post(path,json={**first,"message":EN}).status_code,409)
                    self.assertEqual(b.post(path,json={**payload,"threadId":tid,"requestId":uid()}).status_code,409);self.assertEqual(b.post(path,json=payload,headers={"X-Oxygen-Workspace-Context":ca}).status_code,401)
                    self.assertEqual(a.post("/api/chat",json={**payload,"requestId":uid()}).status_code,409)
                    for raw in (PREFIX+"[3]",PREFIX+"[2,2,2]",UNSUPPORTED[0]):
                        new={**payload,"requestId":uid(),"message":raw};out=a.post(path,json=new);self.assertEqual(out.status_code,200,out.text)
                        self.assertTrue(any(k in out.json()["messages"][-1]["content"] for k in ("Sample variance and sample standard deviation are undefined","Σ(x−μ)²/n = 0","No answer was guessed")))
                    before=a.get("/api/conversations").json();temp=a.post(path,json={**payload,"threadId":"__temp__","requestId":uid(),"message":TA})
                    self.assertTrue(temp.json()["temporary"]);self.assertEqual(a.get("/api/conversations").json(),before)
                    self.assertEqual(a.post("/auth/logout",json={}).status_code,200);self.assertEqual(a.post(path,json=payload).status_code,401)
                    self.assertEqual(adapter.reply.call_count,1)
            finally:server.shutdown();server.server_close()

    def test_concurrent_cross_kind_commit_both_directions(self):
        for old in ("clock","algebra","derivative","integral","unit","system","matrix","provider"):
            for first,second in (("stats",old),(old,"stats")):
                with self.subTest(first=first,second=second),TemporaryDirectory() as folder:
                    db=Path(folder)/"chat.sqlite3";adapter=MockAdapter();chat1=Chat(db,adapter);chat2=Chat(db,adapter);rid=uid();started=Event();release=Event()
                    actions={"stats":(s,"solve",EN,{"stats_query":s.parse(EN)}),
                        "algebra":(math_solver,"solve","Solve 2x+5=13",{"math_query":math_solver.parse("Solve 2x+5=13")}),
                        "clock":(current_clock,"clock_answer","Time in Dubai",{"clock_query":current_clock.parse("Time in Dubai")}),
                        "derivative":(polynomial_derivative,"solve","Differentiate x^2",{"derivative_query":polynomial_derivative.parse("Differentiate x^2")}),
                        "integral":(polynomial_integral,"solve","Integrate x^2",{"integral_query":polynomial_integral.parse("Integrate x^2")}),
                        "unit":(unit_conversion,"solve","Convert 5 km to mi",{"unit_query":unit_conversion.parse("Convert 5 km to mi")}),
                        "system":(linear_system,"solve","Solve the system: x+y=2; x-y=0",{"system_query":linear_system.parse("Solve the system: x+y=2; x-y=0")}),
                        "matrix":(matrix_math,"solve","Find the determinant of [[1,2],[3,4]]",{"matrix_query":matrix_math.parse("Find the determinant of [[1,2],[3,4]]")}),
                        "provider":(adapter,"reply","Explain basic algebra",{})}
                    owner,attr,_,_=actions[first];real=getattr(owner,attr)
                    def held(*args,**kwargs):started.set();self.assertTrue(release.wait(8));return real(*args,**kwargs)
                    def run(chat,kind):
                        _,_,msg,kw=actions[kind];return chat.turn(msg,thread_id="__draft__",request_id=rid,generation=0,**kw)
                    with patch.object(owner,attr,side_effect=held),ThreadPoolExecutor(2) as pool:
                        blocked=pool.submit(run,chat1,first)
                        try:self.assertTrue(started.wait(5));winner=run(chat2,second)
                        finally:release.set()
                        with self.assertRaisesRegex(AssistantUnavailable,"reply kind"):blocked.result(10)
                    self.assertEqual(winner[0]["requestId"],rid);keys=t.receipt_keys(rid)
                    with storage.connect(db) as conn:rows=conn.execute("SELECT client_turn,role FROM messages WHERE client_turn IN ("+",".join("?" for _ in keys)+")",keys).fetchall()
                    key=keys[{"provider":0,"clock":1,"algebra":2,"derivative":3,"integral":4,"unit":5,"system":6,"matrix":7,"stats":8}[second]]
                    self.assertEqual(set(rows),{(key,"user"),(key,"assistant")})



def verify_installed_sympy_oracle():
    """Optional already installed exact symbolic arithmetic, trusted numbers only."""
    import sympy as sp
    assert sp.__version__=="1.14.0",sp.__version__;rng=random.Random(20270107)
    for i in range(512):
        values,raw=fixture(rng,i);r=check(values,raw);n=len(values)
        exact=lambda q:sp.Rational(q.numerator,q.denominator)
        a=[exact(x) for x in values];mu=sum(a)/n
        total=sum((v-mu)**2 for v in a)
        assert exact(r.mean)==mu and exact(r.population_variance)==total/n
        if n>1:assert exact(r.sample_variance)==total/(n-1)
    print("Installed SymPy1.14.0: 512 independent exact trusted descriptive statistics lists.")
