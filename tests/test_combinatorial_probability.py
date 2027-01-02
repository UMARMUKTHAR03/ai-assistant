"""Bounded exact combinations, permutations and binomial probability and independent trusted-coefficient oracles."""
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
from backend import combinatorial_probability as s,descriptive_stats,matrix_math,linear_system,tool_registry as t,storage,current_clock,math_solver,polynomial_derivative,polynomial_integral,unit_conversion,delegated_tasks
from backend.accounts import Accounts
from backend.assistant_state import AssistantUnavailable
from backend.model import MockAdapter
from backend.transcribe import TestTranscriptionAdapter,TranscriptionJobs
from tests.browser_workspace_entry import Quiet
from tests.test_sky_local_tool_preview import pending_task

from math import comb, perm, factorial
EN="Calculate combinations: n=10, r=3"
TA="சேர்வுகளைக் கணக்கிடு: n=10, r=3"
ANSWER="`C(10,3) = 120`"
PREFIX="Calculate combinations: "
BIN="Calculate binomial probability: "
PERM="Calculate permutations: "
def uid():return str(uuid4())
ORDINARY=("Explain probability","How do I calculate permutations?","Calculate combinations using Python",
          "Calculate combinations for the data using Python","Calculate binomial probability with this table using Excel",
          "Explain conditional probability","How many cards are in a deck?","Solve the system: x+y=2; x-y=0",
          "Find the determinant of [[1,2],[3,4]]","Calculate descriptive statistics for [1,2,3]",
          "Solve 2x+5=13","Integrate x^2","Differentiate x^2","Convert 5 km to mi","Time in Dubai","Analyze this CSV")
UNSUPPORTED=tuple(PREFIX+x for x in ("n=101,r=1","n=2,r=3","n=-1,r=0","n=1.5,r=1","n=10,r=03",
          "n=10,r=3,r=4","n=10,r=3 and explain another problem","", "the attached data"))+tuple(BIN+x for x in
          ("n=33,k=3,p=1/2","n=2,k=3,p=1/2","n=2,k=-1,p=1/2","n=2,k=1,p=2","n=2,k=1,p=-1/2",
           "n=2,k=1,p=1/0","n=2,k=1,p=25%","n=2,k=1,p=0.5+0.1","n=2,p=1/2,k=1","n=2,k=1",
           "n=32,k=16,p=1/999999999989"))+(PERM+"n=100,r=100","Calculate combinations from this CSV","Calculate binomial probability for the attached table","Calculate combinations")
def fixture(rng,i):
    n=i%101;r=rng.randrange(n+1)
    if i%7==0:r=0
    elif i%11==0:r=n
    bn=i%33;bk=rng.randrange(bn+1);d=rng.randrange(1,9);p=F(rng.randrange(d+1),d)
    if i%13==0:p=F(1)
    elif i%17==0:p=F(0)
    return n,r,bn,bk,p

def check(n,r,bn,bk,p):
    cq=s.parse(PREFIX+f"n={n},r={r}");c=s.calculate(cq)
    ce=factorial(n)//(factorial(r)*factorial(n-r));assert c.count==ce==comb(n,r)
    pq=s.parse(PERM+f"n={n},r={r}");pe=factorial(n)//factorial(n-r);assert pe==perm(n,r)
    if pe.bit_length()<=128:assert s.calculate(pq).count==pe
    else:
        try:s.calculate(pq)
        except ValueError:pass
        else:raise AssertionError("unbounded permutation result")
        assert "No answer was guessed" in s.solve(pq)
    bq=s.parse(BIN+f"n={bn},k={bk},p={p}")
    result=s.calculate(bq);expected=comb(bn,bk)*p**bk*(1-p)**(bn-bk)
    assert result.probability==expected and result.p_power==p**bk and result.q_power==(1-p)**(bn-bk)
    assert sum(comb(bn,k)*p**k*(1-p)**(bn-k) for k in range(bn+1))==1
    assert result.count==comb(bn,bk) and result.p==p and result.q==1-p
    for q in (cq,pq,bq):assert len(s.solve(q).encode())<=s.MAX_ANSWER_BYTES
    return ce,pe,expected

class CombinatorialProbabilityTests(TestCase):
    def test_independent_exact_count_probability_oracle(self):
        rng=random.Random(20270108);overflow=edges=0
        for i in range(512):
            n,r,bn,bk,p=fixture(rng,i);ce,pe,expected=check(n,r,bn,bk,p)
            overflow+=int(pe.bit_length()>128);edges+=int(p in (0,1) or bn==0)
        self.assertGreater(overflow,10);self.assertGreater(edges,50)
        self.assertIn(ANSWER,s.solve(s.parse(EN)));self.assertIn(ANSWER,s.solve(s.parse(TA)))
        self.assertIn("P(10,3) = 720",s.solve(s.parse(PERM+"n=10,r=3")))
        q=s.parse(BIN+"n=10,k=3,p=.5")
        self.assertEqual(s.calculate(q).probability,F(15,128));self.assertIn("all outcomes sum to exactly 1",s.solve(q))
        self.assertEqual(s.calculate(s.parse(BIN+"n=0,k=0,p=0")).probability,1)
        self.assertEqual(s.calculate(s.parse(BIN+"n=4,k=4,p=1")).probability,1)
        self.assertEqual(s.calculate(s.parse(BIN+"n=4,k=0,p=1")).probability,0)
        print(f"Independent trusted factorial/count + exact point probability: 512 vectors, {overflow} bounded permutation refusals, {edges} binomial endpoint/zero-trial cases.")
    def test_literal_bounds_ordinary_and_browser_parity(self):
        for q in UNSUPPORTED:
            self.assertTrue(s.matches(q),q);query=s.parse(q);self.assertIsNotNone(query,q);self.assertIn("No answer was guessed",s.solve(query),q)
        for q in ORDINARY:self.assertFalse(s.matches(q),q);self.assertIsNone(s.parse(q),q)
        supported=(EN,TA,PERM+"n=10,r=3",BIN+"n=10,k=3,p=1/2",
                   "Calculate binomial probability for n=4,k=2,p=.5 step by step","Calculate permutations with n=10,r=3",
                   "இருறுப்புப் பரவல் நிகழ்தகவைக் கணக்கிடு: n=4,k=2,p=1/2","வரிசைமாற்றங்களைக் கணக்கிடு: n=5,r=2")
        malformed=(PREFIX+"9"*181,PREFIX+"n=10,\nr=3",PREFIX+"n=10,r=\u200b3","Calculate\t combinations: n=10,r=3","Calculate\u00a0combinations: n=10,r=3")
        prompts=[*supported,*UNSUPPORTED,*ORDINARY,*malformed]
        script="global.window=global;"+Path("web/js/math-probability.js").read_text()+"\nconsole.log(JSON.stringify("+json.dumps(prompts,ensure_ascii=False)+".map(x=>[localProbabilityIntent(x),localProbabilityBounded(x)])))"
        result=json.loads(subprocess.check_output(["node","-e",script],text=True))
        self.assertEqual(result,[[s.matches(x),s.parse(x) is not None] for x in prompts])
        for q in supported:self.assertTrue(s.matches(q));self.assertIsNotNone(s.parse(q))
        for q in malformed:self.assertIsNone(s.parse(q))
        chat=Path("web/js/chat.js").read_text();fallback=chat[chat.index("function probabilityDecision("):chat.index("function localProbabilityDraft(")]
        degraded=[EN,TA,PERM+"n=10,r=3","Calculate binomial probability for n=4,k=2,p=.5","Calculate combinations from this CSV",
                  "Calculate binomial probability for the attached table","Calculate combinations for the data using Python","Explain probability"]
        code="global.window={};"+fallback+"\nconsole.log(JSON.stringify("+json.dumps(degraded,ensure_ascii=False)+".map(x=>probabilityDecision(x))))"
        self.assertEqual(json.loads(subprocess.check_output(["node","-e",code],text=True)),[
            {"intent":i<6,"bounded":False,"unavailable":True} for i in range(len(degraded))])
        print(f"Exact ordinary combinatorics browser/backend recipient parity: {len(prompts)} prompts; eight degraded decisions.")
    def test_broker_exact_scope_and_cancellation(self):
        q=t.prepare(t.PROBABILITY,EN);self.assertEqual(q.arguments,s.parse(EN));self.assertEqual(t.execute(q,t.TurnScope("__draft__",uid(),"General"),current=lambda:True).sources,())
        self.assertIn(ANSWER,t.execute(q,t.TurnScope("__draft__",uid(),"General"),current=lambda:True).answer)
        for key in ("has_files","has_personal_provider","has_shared_provider","has_voice","has_visual","plan","study","edit","reuse","context_consent","personalized","has_temporary_context"):
            with self.assertRaises(t.ToolRejected):t.authorize(q,replace(t.TurnScope("__draft__",uid(),"General"),**{key:True}))
        with self.assertRaises(t.ToolRejected):t.bind_legacy(EN,probability_query=s.parse(TA))
        with self.assertRaises(t.ToolCancelled):t.execute(q,t.TurnScope("__draft__",uid(),"General"),current=lambda:False)
        with self.assertRaises(t.ToolRejected):t.prepare_preview(EN)
    def test_actual_chat_scope_receipt_pending_and_cancellation(self):
        with TemporaryDirectory() as tmp,patch("app.find_sources",side_effect=AssertionError("No web search")):
            adapter=MockAdapter();adapter.reply=Mock(wraps=adapter.reply);chat=Chat(Path(tmp)/"chat.sqlite3",adapter);q=s.parse(EN);rid=uid();resolved={}
            result=chat.turn(EN,probability_query=q,thread_id="__draft__",request_id=rid,generation=0,resolved_thread=resolved)
            tid=resolved["id"];self.assertIn(ANSWER,result[-1]["content"])
            with patch.object(s,"solve",side_effect=AssertionError("No replay computation")):self.assertEqual(chat.turn(EN,probability_query=q,thread_id="__draft__",request_id=rid,generation=0),result)
            with storage.connect(chat.database) as db:self.assertEqual(set(db.execute("SELECT client_turn,role FROM messages WHERE client_turn=?",("probability:"+rid,)).fetchall()),{("probability:"+rid,"user"),("probability:"+rid,"assistant")})
            before=chat.state.list_conversations();temp=chat.turn(TA,probability_query=s.parse(TA),thread_id="__temp__",request_id=uid(),generation=0)
            self.assertIn(ANSWER,temp[-1]["content"]);self.assertEqual(chat.state.list_conversations(),before)
            actual=s.solve;active=True
            def retire(q):
                nonlocal active
                answer=actual(q);active=False;return answer
            with patch.object(s,"solve",side_effect=retire),self.assertRaises(ReplyCancelled):
                chat.turn(EN,probability_query=q,thread_id=tid,request_id=uid(),generation=0,personal_current=lambda:active)
            self.assertEqual(chat.history(tid),result)
            task=pending_task(chat,"synthetic-owner","synthetic-session")
            target=task["threadId"];before=chat.history(target)
            with patch.object(s,"solve",side_effect=AssertionError("Pending task must not compute")),self.assertRaises(AssistantUnavailable):
                chat.turn(EN,probability_query=q,thread_id=target,request_id=uid(),generation=0)
            self.assertEqual(chat.history(target),before);self.assertEqual(chat.delegated_tasks.status(target)["state"],"queued")
            with self.assertRaises(delegated_tasks.TaskError):chat.delegated_tasks.preview("Create a separate task: "+EN,"__draft__",uid(),0,"synthetic-owner","synthetic-session")
            adapter.reply.assert_not_called()

    def test_http_owner_generation_strict_envelope_and_all_receipt_kinds(self):
        with TemporaryDirectory() as folder,patch("app.find_sources",side_effect=AssertionError("No web search")):
            adapter=MockAdapter();adapter.reply=Mock(wraps=adapter.reply);server=ThreadingHTTPServer(("127.0.0.1",0),partial(Quiet,chat=None,transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
            server.accounts=Accounts(Path(folder),lambda p:Chat(p,adapter));server.local_personal_keys=False;origin=f"http://127.0.0.1:{server.server_port}";Thread(target=server.serve_forever,daemon=True).start();path=t.PROBABILITY.endpoint
            try:
                with httpx.Client(base_url=origin,headers={"Origin":origin},trust_env=False) as a,httpx.Client(base_url=origin,headers={"Origin":origin},trust_env=False) as b:
                    payload={"message":EN,"threadId":"__draft__","requestId":uid(),"generation":0};self.assertEqual(a.post(path,json=payload).status_code,401)
                    def register(c,name):
                        r=c.post("/auth/register",json={"name":name,"email":name+"@example.test","password":"Synthetic-password-123456"});self.assertEqual(r.status_code,200,r.text);return json.loads(c.get("/account.js").text.removeprefix("window.account=").removesuffix(";"))["sessionContext"]
                    ca,cb=register(a,"probability-a"),register(b,"probability-b");self.assertEqual(a.post(path,json=payload).status_code,403);a.headers["X-Oxygen-Workspace-Context"]=ca;b.headers["X-Oxygen-Workspace-Context"]=cb
                    for bad in ({**payload,"attachments":[]},{**payload,"tool":t.PROBABILITY.id},{**payload,"generation":False},{**payload,"message":"Explain probability"},{**payload,"threadId":"dot"},{**payload,"message":PREFIX+"9"*181}):
                        self.assertEqual(a.post(path,json=bad).status_code,400,bad)
                    self.assertEqual(a.post(path,content=json.dumps(payload)[:-1]+',"message":"Calculate combinations: n=10, r=3"}',headers={"Content-Type":"application/json"}).status_code,400)
                    self.assertEqual(a.post(path,content=json.dumps(payload),headers={"Content-Type":"application/json; charset=iso-8859-1"}).status_code,400)
                    self.assertEqual(a.post(path,json=payload,headers={"Origin":"https://unrelated.invalid"}).status_code,403)
                    self.assertEqual(a.post(path,json={**payload,"generation":99}).status_code,409)
                    r=a.post(path,json=payload);self.assertEqual(r.status_code,200,r.text);v=r.json();tid=v["threadId"];self.assertIn(ANSWER,v["messages"][-1]["content"])
                    self.assertEqual(v["messages"][0]["requestId"],payload["requestId"]);self.assertNotIn("probability:"+payload["requestId"],r.text)
                    with patch.object(s,"solve",side_effect=AssertionError("No replay computation")):self.assertEqual(a.post(path,json=payload).json(),v)
                    for route,msg in (("/api/current-clock","Time in Dubai"),("/api/math-solve","Solve 2x+5=13"),("/api/math-derivative","Differentiate x^2"),("/api/math-integral","Integrate x^2"),("/api/unit-convert","Convert 5 km to mi"),("/api/math-system","Solve the system: x+y=2; x-y=0"),("/api/math-matrix","Find the determinant of [[1,2],[3,4]]"),("/api/math-statistics","Calculate descriptive statistics for [1,2,3]"),("/api/chat","Explain basic algebra")):
                        self.assertEqual(a.post(route,json={**payload,"threadId":tid,"message":msg}).status_code,409)
                        first={**payload,"threadId":"__draft__","requestId":uid(),"message":msg};other=a.post(route,json=first);self.assertEqual(other.status_code,200,other.text)
                        self.assertEqual(a.post(path,json={**first,"message":EN}).status_code,409)
                    self.assertEqual(b.post(path,json={**payload,"threadId":tid,"requestId":uid()}).status_code,409);self.assertEqual(b.post(path,json=payload,headers={"X-Oxygen-Workspace-Context":ca}).status_code,401)
                    self.assertEqual(a.post("/api/chat",json={**payload,"requestId":uid()}).status_code,409)
                    for raw in ("Calculate binomial probability: n=0, k=0, p=0","Calculate permutations: n=0, r=0",UNSUPPORTED[0]):
                        new={**payload,"requestId":uid(),"message":raw};out=a.post(path,json=new);self.assertEqual(out.status_code,200,out.text)
                        self.assertTrue(any(k in out.json()["messages"][-1]["content"] for k in ("P(X=0) = 1×(1)×(1) = 1","P(0,0) = 1","No answer was guessed")))
                    before=a.get("/api/conversations").json();temp=a.post(path,json={**payload,"threadId":"__temp__","requestId":uid(),"message":TA})
                    self.assertTrue(temp.json()["temporary"]);self.assertEqual(a.get("/api/conversations").json(),before)
                    self.assertEqual(a.post("/auth/logout",json={}).status_code,200);self.assertEqual(a.post(path,json=payload).status_code,401)
                    self.assertEqual(adapter.reply.call_count,1)
            finally:server.shutdown();server.server_close()

    def test_concurrent_cross_kind_commit_both_directions(self):
        for old in ("clock","algebra","derivative","integral","unit","system","matrix","stats","provider"):
            for first,second in (("probability",old),(old,"probability")):
                with self.subTest(first=first,second=second),TemporaryDirectory() as folder:
                    db=Path(folder)/"chat.sqlite3";adapter=MockAdapter();chat1=Chat(db,adapter);chat2=Chat(db,adapter);rid=uid();started=Event();release=Event()
                    actions={"probability":(s,"solve",EN,{"probability_query":s.parse(EN)}),
                        "algebra":(math_solver,"solve","Solve 2x+5=13",{"math_query":math_solver.parse("Solve 2x+5=13")}),
                        "clock":(current_clock,"clock_answer","Time in Dubai",{"clock_query":current_clock.parse("Time in Dubai")}),
                        "derivative":(polynomial_derivative,"solve","Differentiate x^2",{"derivative_query":polynomial_derivative.parse("Differentiate x^2")}),
                        "integral":(polynomial_integral,"solve","Integrate x^2",{"integral_query":polynomial_integral.parse("Integrate x^2")}),
                        "unit":(unit_conversion,"solve","Convert 5 km to mi",{"unit_query":unit_conversion.parse("Convert 5 km to mi")}),
                        "system":(linear_system,"solve","Solve the system: x+y=2; x-y=0",{"system_query":linear_system.parse("Solve the system: x+y=2; x-y=0")}),
                        "matrix":(matrix_math,"solve","Find the determinant of [[1,2],[3,4]]",{"matrix_query":matrix_math.parse("Find the determinant of [[1,2],[3,4]]")}),
                        "stats":(descriptive_stats,"solve","Calculate descriptive statistics for [1,2,3]",{"stats_query":descriptive_stats.parse("Calculate descriptive statistics for [1,2,3]")}),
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
                    key=keys[{"provider":0,"clock":1,"algebra":2,"derivative":3,"integral":4,"unit":5,"system":6,"matrix":7,"stats":8,"probability":9}[second]]
                    self.assertEqual(set(rows),{(key,"user"),(key,"assistant")})




def verify_installed_sympy_oracle():
    """Optional already installed exact symbolic reference, trusted numbers only."""
    import sympy as sp
    assert sp.__version__=="1.14.0",sp.__version__;rng=random.Random(20270109)
    for i in range(512):
        n,r,bn,bk,p=fixture(rng,i);ce,pe,expected=check(n,r,bn,bk,p)
        assert ce==sp.binomial(n,r) and pe==sp.factorial(n)//sp.factorial(n-r)
        x=sp.Rational(p.numerator,p.denominator)
        assert sp.Rational(expected.numerator,expected.denominator)==sp.binomial(bn,bk)*x**bk*(1-x)**(bn-bk)
    print("Installed SymPy1.14.0: 512 trusted exact combinatorial and single-binomial vectors.")
