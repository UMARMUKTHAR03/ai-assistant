"""Bounded exact matrix determinant and inverse and independent trusted-coefficient oracles."""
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
from backend import matrix_math as s,linear_system,tool_registry as t,storage,current_clock,math_solver,polynomial_derivative,polynomial_integral,unit_conversion,delegated_tasks
from backend.accounts import Accounts
from backend.assistant_state import AssistantUnavailable
from backend.model import MockAdapter
from backend.transcribe import TestTranscriptionAdapter,TranscriptionJobs
from tests.browser_workspace_entry import Quiet
from tests.test_sky_local_tool_preview import pending_task

EN="Find the inverse of [[2,1],[1,1]]"
TA="தலைகீழ் அணியைக் கணக்கிடு: [[2,1],[1,1]]"
ANSWER="`A⁻¹ = [[1, -1], [-1, 2]]`"
PREFIX="Find the determinant of "
def uid():return str(uuid4())
ORDINARY=("Find the inverse of f(x)","Find the inverse of a function","Find the determinant of the matrix using NumPy",
          "How do I find the determinant of a matrix?","Explain matrix determinants","Find the determinant formula",
          "Solve the system: x+y=2; x-y=0","Solve 2x+5=13","Integrate x^2","Differentiate x^2",
          "Convert 5 km to mi","Time in Dubai","Analyze this CSV","Find a matrix library","Explain matrix inversion")
UNSUPPORTED=tuple(PREFIX+x for x in ("[[1,2,3],[4,5,6]]","[[1],[2]]","[[1,2],[3]]",
          "[[1,2],[3,4],[5,6]]","[[1,2],[3,4],]","[[1,2],[3,4]] and explain a different problem",
          "[[1/0,2],[3,4]]","[[x,2],[3,4]]","[[2^2,2],[3,4]]","[[1e3,2],[3,4]]",
          "[[1/2/3,2],[3,4]]","[[1,2],[3,4.]]","[[1,2],[3,1234567890123]]",
          "[[1,2,3,4],[1,2,3,4],[1,2,3,4],[1,2,3,4]]",
          "[[1/999999999989,2/999999999961,3/999999999953],[4/999999999937,5/999999999929,6/999999999893],[7/999999999883,8/999999999881,9/999999999877]]",
          "the attached matrix","this matrix","the matrix from this file"))

def fixture(rng,i):
    n=2+i%2
    matrix=[[F(rng.randrange(-15,16),rng.randrange(1,9)) for _ in range(n)] for _ in range(n)]
    if i%5==0:matrix[-1]=list(matrix[0])
    if i%7==0:matrix[0][0]=F(0)
    if i%13==0:matrix[-1]=[F(0)]*n
    a=tuple(tuple(row) for row in matrix)
    # Render solely from independent trusted rational coefficients.
    return a,"["+", ".join("["+", ".join(str(v) for v in row)+"]" for row in a)+"]"

def reference_det(a):
    # Independent Fraction triangularization, not cofactor/permutation.
    n=len(a)
    if n==0:return F(1)
    w=[list(row) for row in a];d=F(1)
    for k in range(n):
        pivot=next((i for i in range(k,n) if w[i][k]),None)
        if pivot is None:return F(0)
        if pivot!=k:w[k],w[pivot]=w[pivot],w[k];d=-d
        v=w[k][k];d*=v
        for i in range(k+1,n):
            f=w[i][k]/v
            w[i]=[x-f*y for x,y in zip(w[i],w[k])]
    return d

def reference_inverse(a,d):
    if not d:return None
    n=len(a)
    return tuple(tuple((-1)**(i+j)*reference_det(tuple(tuple(a[r][c] for c in range(n) if c!=i) for r in range(n) if r!=j))/d for j in range(n)) for i in range(n))

def check(a,raw):
    det=reference_det(a);inv=reference_inverse(a,det)
    actual=s.calculate(raw,"determinant")
    assert actual.determinant==det and actual.inverse is None and not actual.operations
    result=s.calculate(raw,"inverse")
    assert result.determinant==det and result.inverse==inv
    assert s.matrix_literal(raw)==a
    if inv:
        # Replay the actual returned elementary row operations independently.
        n=len(a);identity=tuple(tuple(F(i==j) for j in range(n)) for i in range(n))
        w=[list(a[i]+identity[i]) for i in range(n)]
        for op,i,j,v in result.operations:
            if op=="swap":w[i],w[j]=w[j],w[i]
            elif op=="divide":w[i]=[x/v for x in w[i]]
            elif op=="subtract":w[i]=[x-v*y for x,y in zip(w[i],w[j])]
            else:raise AssertionError(op)
        assert tuple(tuple(row) for row in w)==tuple(identity[i]+inv[i] for i in range(n))
        for x,y in ((a,inv),(inv,a)):
            assert tuple(tuple(sum(x[i][k]*y[k][j] for k in range(n)) for j in range(n)) for i in range(n))==identity
    return det,inv

class MatrixMathTests(TestCase):
    def test_independent_exact_rational_matrices(self):
        rng=random.Random(20270104);counts={"singular":0,"invertible":0}
        for i in range(512):
            a,raw=fixture(rng,i);d,inv=check(a,raw)
            counts["invertible" if inv else "singular"]+=1
            for prefix in (PREFIX,"Find the inverse of ","அணிக்கோவையைக் கணக்கிடு: ","தலைகீழ் அணியைக் கணக்கிடு: "):
                q=s.parse(prefix+raw);self.assertTrue(s.valid_query(q));self.assertLessEqual(len(s.solve(q).encode()),s.MAX_ANSWER_BYTES)
        self.assertGreater(counts["singular"],80);self.assertGreater(counts["invertible"],150)
        self.assertIn(ANSWER,s.solve(s.parse(EN)));self.assertIn(ANSWER,s.solve(s.parse(TA)))
        self.assertIn("Both products were verified exactly",s.solve(s.parse(EN)))
        self.assertIn("R1 ↔ R2",s.solve(s.parse("Find the inverse of [[0,1],[1,0]]")))
        self.assertIn("No inverse",s.solve(s.parse("Find the inverse of [[1,2],[2,4]]")))
        self.assertEqual(s.calculate("[[.5,-1.5],[+2,3/2]]","determinant").determinant,F(15,4))
        self.assertEqual(s.calculate("[[0,0,0],[0,0,0],[0,0,0]]","inverse").inverse,None)
        print("Independent exact elimination/adjugate + actual row operations and both products: 512 matrices, "+str(counts))
    def test_literal_bounds_ordinary_and_browser_parity(self):
        for q in UNSUPPORTED:
            self.assertTrue(s.matches(q),q);query=s.parse(q);self.assertIsNotNone(query,q);self.assertIn("No answer was guessed",s.solve(query),q)
        for q in ORDINARY:self.assertFalse(s.matches(q),q);self.assertIsNone(s.parse(q),q)
        supported=(EN,TA,PREFIX+"[[1,2],[3,4]]",PREFIX+"matrix [[1,2],[3,4]]",
                   "Find inverse of [[0,1],[1,0]] step by step","அணிக்கோவையைக் கணக்கிடு: [[−2,1÷2],[4,3]]")
        malformed=(PREFIX+"["*181,PREFIX+"[[1,2],\n[3,4]]",PREFIX+"[[1,2],[3,\u200b4]]",
                   "Find\t the determinant of [[1,2],[3,4]]","Find\u00a0the inverse of [[2,1],[1,1]]")
        prompts=[*supported,*UNSUPPORTED,*ORDINARY,*malformed]
        script="global.window=global;"+Path("web/js/math-matrix.js").read_text()+"\nconsole.log(JSON.stringify("+json.dumps(prompts,ensure_ascii=False)+".map(x=>[localMatrixIntent(x),localMatrixBounded(x)])))"
        result=json.loads(subprocess.check_output(["node","-e",script],text=True))
        self.assertEqual(result,[[s.matches(x),s.parse(x) is not None] for x in prompts])
        for q in supported:self.assertTrue(s.matches(q));self.assertIsNotNone(s.parse(q))
        for q in malformed:self.assertIsNone(s.parse(q))
        print(f"Exact matrix browser/backend recipient parity: {len(prompts)} natural prompt forms.")
    def test_broker_exact_scope_and_cancellation(self):
        q=t.prepare(t.MATRIX,EN);self.assertEqual(q.arguments,s.parse(EN));self.assertEqual(t.execute(q,t.TurnScope("__draft__",uid(),"General"),current=lambda:True).sources,())
        self.assertIn(ANSWER,t.execute(q,t.TurnScope("__draft__",uid(),"General"),current=lambda:True).answer)
        for key in ("has_files","has_personal_provider","has_shared_provider","has_voice","has_visual","plan","study","edit","reuse","context_consent","personalized","has_temporary_context"):
            with self.assertRaises(t.ToolRejected):t.authorize(q,replace(t.TurnScope("__draft__",uid(),"General"),**{key:True}))
        with self.assertRaises(t.ToolRejected):t.bind_legacy(EN,matrix_query=s.parse(TA))
        with self.assertRaises(t.ToolCancelled):t.execute(q,t.TurnScope("__draft__",uid(),"General"),current=lambda:False)
        with self.assertRaises(t.ToolRejected):t.prepare_preview(EN)
    def test_actual_chat_scope_receipt_pending_and_cancellation(self):
        with TemporaryDirectory() as tmp,patch("app.find_sources",side_effect=AssertionError("No web search")):
            adapter=MockAdapter();adapter.reply=Mock(wraps=adapter.reply);chat=Chat(Path(tmp)/"chat.sqlite3",adapter);q=s.parse(EN);rid=uid();resolved={}
            result=chat.turn(EN,matrix_query=q,thread_id="__draft__",request_id=rid,generation=0,resolved_thread=resolved)
            tid=resolved["id"];self.assertIn(ANSWER,result[-1]["content"])
            with patch.object(s,"solve",side_effect=AssertionError("No replay computation")):self.assertEqual(chat.turn(EN,matrix_query=q,thread_id="__draft__",request_id=rid,generation=0),result)
            with storage.connect(chat.database) as db:self.assertEqual(set(db.execute("SELECT client_turn,role FROM messages WHERE client_turn=?",("matrix:"+rid,)).fetchall()),{("matrix:"+rid,"user"),("matrix:"+rid,"assistant")})
            before=chat.state.list_conversations();temp=chat.turn(TA,matrix_query=s.parse(TA),thread_id="__temp__",request_id=uid(),generation=0)
            self.assertIn(ANSWER,temp[-1]["content"]);self.assertEqual(chat.state.list_conversations(),before)
            actual=s.solve;active=True
            def retire(q):
                nonlocal active
                answer=actual(q);active=False;return answer
            with patch.object(s,"solve",side_effect=retire),self.assertRaises(ReplyCancelled):
                chat.turn(EN,matrix_query=q,thread_id=tid,request_id=uid(),generation=0,personal_current=lambda:active)
            self.assertEqual(chat.history(tid),result)
            task=pending_task(chat,"synthetic-owner","synthetic-session")
            target=task["threadId"];before=chat.history(target)
            with patch.object(s,"solve",side_effect=AssertionError("Pending task must not compute")),self.assertRaises(AssistantUnavailable):
                chat.turn(EN,matrix_query=q,thread_id=target,request_id=uid(),generation=0)
            self.assertEqual(chat.history(target),before);self.assertEqual(chat.delegated_tasks.status(target)["state"],"queued")
            with self.assertRaises(delegated_tasks.TaskError):chat.delegated_tasks.preview("Create a separate task: "+EN,"__draft__",uid(),0,"synthetic-owner","synthetic-session")
            adapter.reply.assert_not_called()

    def test_http_owner_generation_strict_envelope_and_all_receipt_kinds(self):
        with TemporaryDirectory() as folder,patch("app.find_sources",side_effect=AssertionError("No web search")):
            adapter=MockAdapter();adapter.reply=Mock(wraps=adapter.reply);server=ThreadingHTTPServer(("127.0.0.1",0),partial(Quiet,chat=None,transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
            server.accounts=Accounts(Path(folder),lambda p:Chat(p,adapter));server.local_personal_keys=False;origin=f"http://127.0.0.1:{server.server_port}";Thread(target=server.serve_forever,daemon=True).start();path=t.MATRIX.endpoint
            try:
                with httpx.Client(base_url=origin,headers={"Origin":origin},trust_env=False) as a,httpx.Client(base_url=origin,headers={"Origin":origin},trust_env=False) as b:
                    payload={"message":EN,"threadId":"__draft__","requestId":uid(),"generation":0};self.assertEqual(a.post(path,json=payload).status_code,401)
                    def register(c,name):
                        r=c.post("/auth/register",json={"name":name,"email":name+"@example.test","password":"Synthetic-password-123456"});self.assertEqual(r.status_code,200,r.text);return json.loads(c.get("/account.js").text.removeprefix("window.account=").removesuffix(";"))["sessionContext"]
                    ca,cb=register(a,"matrix-a"),register(b,"matrix-b");self.assertEqual(a.post(path,json=payload).status_code,403);a.headers["X-Oxygen-Workspace-Context"]=ca;b.headers["X-Oxygen-Workspace-Context"]=cb
                    for bad in ({**payload,"attachments":[]},{**payload,"tool":t.MATRIX.id},{**payload,"generation":False},{**payload,"message":"Find the inverse of a function"},{**payload,"threadId":"dot"},{**payload,"message":PREFIX+"9"*181}):
                        self.assertEqual(a.post(path,json=bad).status_code,400,bad)
                    self.assertEqual(a.post(path,content=json.dumps(payload)[:-1]+',"message":"Find the determinant of [[1,2],[3,4]]"}',headers={"Content-Type":"application/json"}).status_code,400)
                    self.assertEqual(a.post(path,content=json.dumps(payload),headers={"Content-Type":"application/json; charset=iso-8859-1"}).status_code,400)
                    self.assertEqual(a.post(path,json=payload,headers={"Origin":"https://unrelated.invalid"}).status_code,403)
                    self.assertEqual(a.post(path,json={**payload,"generation":99}).status_code,409)
                    r=a.post(path,json=payload);self.assertEqual(r.status_code,200,r.text);v=r.json();tid=v["threadId"];self.assertIn(ANSWER,v["messages"][-1]["content"])
                    self.assertEqual(v["messages"][0]["requestId"],payload["requestId"]);self.assertNotIn("matrix:"+payload["requestId"],r.text)
                    with patch.object(s,"solve",side_effect=AssertionError("No replay computation")):self.assertEqual(a.post(path,json=payload).json(),v)
                    for route,msg in (("/api/current-clock","Time in Dubai"),("/api/math-solve","Solve 2x+5=13"),("/api/math-derivative","Differentiate x^2"),("/api/math-integral","Integrate x^2"),("/api/unit-convert","Convert 5 km to mi"),("/api/math-system","Solve the system: x+y=2; x-y=0"),("/api/chat","Explain basic algebra")):
                        self.assertEqual(a.post(route,json={**payload,"threadId":tid,"message":msg}).status_code,409)
                        first={**payload,"threadId":"__draft__","requestId":uid(),"message":msg};other=a.post(route,json=first);self.assertEqual(other.status_code,200,other.text)
                        self.assertEqual(a.post(path,json={**first,"message":EN}).status_code,409)
                    self.assertEqual(b.post(path,json={**payload,"threadId":tid,"requestId":uid()}).status_code,409);self.assertEqual(b.post(path,json=payload,headers={"X-Oxygen-Workspace-Context":ca}).status_code,401)
                    self.assertEqual(a.post("/api/chat",json={**payload,"requestId":uid()}).status_code,409)
                    for raw in ("Find the inverse of [[1,2],[2,4]]",PREFIX+"[[1,2,3],[4,5,6],[7,8,9]]",UNSUPPORTED[0]):
                        new={**payload,"requestId":uid(),"message":raw};out=a.post(path,json=new);self.assertEqual(out.status_code,200,out.text)
                        self.assertTrue(any(k in out.json()["messages"][-1]["content"] for k in ("No inverse","det(A) = 0","No answer was guessed")))
                    before=a.get("/api/conversations").json();temp=a.post(path,json={**payload,"threadId":"__temp__","requestId":uid(),"message":TA})
                    self.assertTrue(temp.json()["temporary"]);self.assertEqual(a.get("/api/conversations").json(),before)
                    self.assertEqual(a.post("/auth/logout",json={}).status_code,200);self.assertEqual(a.post(path,json=payload).status_code,401)
                    self.assertEqual(adapter.reply.call_count,1)
            finally:server.shutdown();server.server_close()

    def test_concurrent_cross_kind_commit_both_directions(self):
        for old in ("clock","algebra","derivative","integral","unit","system","provider"):
            for first,second in (("matrix",old),(old,"matrix")):
                with self.subTest(first=first,second=second),TemporaryDirectory() as folder:
                    db=Path(folder)/"chat.sqlite3";adapter=MockAdapter();chat1=Chat(db,adapter);chat2=Chat(db,adapter);rid=uid();started=Event();release=Event()
                    actions={"matrix":(s,"solve",EN,{"matrix_query":s.parse(EN)}),
                        "algebra":(math_solver,"solve","Solve 2x+5=13",{"math_query":math_solver.parse("Solve 2x+5=13")}),
                        "clock":(current_clock,"clock_answer","Time in Dubai",{"clock_query":current_clock.parse("Time in Dubai")}),
                        "derivative":(polynomial_derivative,"solve","Differentiate x^2",{"derivative_query":polynomial_derivative.parse("Differentiate x^2")}),
                        "integral":(polynomial_integral,"solve","Integrate x^2",{"integral_query":polynomial_integral.parse("Integrate x^2")}),
                        "unit":(unit_conversion,"solve","Convert 5 km to mi",{"unit_query":unit_conversion.parse("Convert 5 km to mi")}),
                        "system":(linear_system,"solve","Solve the system: x+y=2; x-y=0",{"system_query":linear_system.parse("Solve the system: x+y=2; x-y=0")}),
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
                    key=keys[{"provider":0,"clock":1,"algebra":2,"derivative":3,"integral":4,"unit":5,"system":6,"matrix":7}[second]]
                    self.assertEqual(set(rows),{(key,"user"),(key,"assistant")})


def verify_installed_sympy_oracle():
    """Optional installed SymPy test oracle, only trusted numeric matrices."""
    import sympy as sp
    assert sp.__version__=="1.14.0",sp.__version__
    rng=random.Random(20270105)
    for i in range(512):
        a,raw=fixture(rng,i);d,inv=check(a,raw)
        exact=lambda v:sp.Rational(v.numerator,v.denominator)
        matrix=sp.Matrix([[exact(v) for v in row] for row in a]);assert matrix.det()==exact(d)
        if inv:assert matrix.inv()==sp.Matrix([[exact(v) for v in row] for row in inv])
        else:assert not matrix.det()
    print("Installed SymPy1.14.0: 512 independent trusted matrix det/inv cases.")
