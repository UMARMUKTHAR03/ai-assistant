"""Bounded exact linear systems and independent trusted-coefficient oracles."""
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
from backend import linear_system as s,tool_registry as t,storage,current_clock,math_solver,polynomial_derivative,polynomial_integral,unit_conversion,delegated_tasks
from backend.accounts import Accounts
from backend.assistant_state import AssistantUnavailable
from backend.model import MockAdapter
from backend.transcribe import TestTranscriptionAdapter,TranscriptionJobs
from tests.browser_workspace_entry import Quiet
from tests.test_sky_local_tool_preview import pending_task

EN="Solve the system: 2x+y=5; x-y=1"
TA="சமன்பாட்டுத் தொகுப்பைத் தீர்க்கவும்: (1/2)x+y=2; x-y=1"
ANSWER="`x = 2`, `y = 1`"
SYSTEM_PREFIX="Solve the system: "
def uid():return str(uuid4())
ORDINARY=(
    "Solve 2x+5=13","Solve x^2-4=0","Find x in 2x+5=13","Solve the system in Python",
    "Solve the system design problem","Solve this system for my application","Explain simultaneous equations",
    "Solve simultaneous equations in Python","Solve the system of equations using SymPy",
    "How do I solve the system: x+y=2; x-y=0?","What are linear equations?","Integrate x^2",
    "Convert 5 km to mi","Sort this CSV by \"Name\" ascending as text","Solve 3+4=",
    "Solve this problem using a diagram","Time in Dubai",
)
UNSUPPORTED=(
    "Solve the system: x*y=2; x-y=1","Solve the system: xy=2; x-y=1","Solve the system: x^2+y=5; x-y=1",
    "Solve the system: sin(x)+y=2; x-y=1","Solve the system: X+y=5; x-y=1",
    "Solve the system: z+y=5; x-y=1","Solve the system: x/y=5; x-y=1",
    "Solve the system: 1/2x+y=5; x-y=1","Solve the system: x/0+y=5; x-y=1",
    "Solve the system: (x+y)=5; x-y=1","Solve the system: x+y=5",
    "Solve the system: x+y=5; x-y=1; x=2","Solve the system: x+y=5; y=x=1",
    "Solve the system: 1234567890123x+y=5; x-y=1","Solve the system: x+y=5, x-y=1",
    "Solve the system:","Solve simultaneous equations: the attached equations",
    "Solve the attached system of equations","Solve selected simultaneous equations",
    "Solve the system of equations: x+y=5; x-y=1 and create a chart",
    "Solve the system: x/999999999989+x/999999999961+x/999999999959+x/999999999953+y=2; x-y=1",
)
def render_term(n,var,variant):
    n=abs(n)
    if not var:return str(n.numerator) if n.denominator==1 else f"{n.numerator}/{n.denominator}"
    if n==1:return var
    if n.denominator==1:return f"{n.numerator}"+("*" if variant%2 else "")+var
    if n.numerator==1 and variant%3==0:return f"{var}/{n.denominator}"
    return f"({n.numerator}/{n.denominator}){var}" if variant%2 else f"{n.numerator}/{n.denominator}*{var}"
def render_side(values,variant):
    parts=[]
    for i,(n,var) in enumerate(zip(values,("x","y",""))):
        if not n:continue
        term=render_term(n,var,variant+i);parts.append(((" - " if n<0 else " + ") if parts else ("-" if n<0 else ""))+term)
    return "".join(parts) or "0"
def fixture_rows(rng,i):
    def n():return F(rng.randrange(-9,10),rng.randrange(1,7))
    a,b,c=n(),n(),n()
    if i%4==0:
        d,e,f=n(),n(),n()
        while a*e-b*d==0:
            a,b,d,e=n(),n(),n(),n()
    elif i%4==1:
        if not(a or b):a=F(1)
        k=n();d,e,f=k*a,k*b,k*c+1
    elif i%4==2:
        if not(a or b):b=F(1)
        k=n();d,e,f=k*a,k*b,k*c
    else:a=b=c=d=e=f=F(0)
    rows=((a,b,c),(d,e,f))
    expression=[]
    for j,(aa,bb,cc) in enumerate(rows):
        u,v,w=n(),n(),n()
        lhs=(aa+u,bb+v,w);rhs=(u,v,w+cc)
        expression.append(render_side(lhs,i+j)+"="+render_side(rhs,i+j+1))
    prefix="சமன்பாட்டுத் தொகுப்பைத் தீர்க்கவும்: " if i%2 else SYSTEM_PREFIX
    return rows,prefix+"; ".join(expression)

def independent_rref(rows):
    # Reference rational row reduction from trusted coefficients, not
    # Cramer's rule and never parsing original strings.
    m=[list(row) for row in rows];pivots=[];r=0
    for c in range(2):
        pivot=next((j for j in range(r,2) if m[j][c]),None)
        if pivot is None:continue
        m[r],m[pivot]=m[pivot],m[r];d=m[r][c];m[r]=[v/d for v in m[r]]
        for j in range(2):
            if j==r:continue
            factor=m[j][c];m[j]=[x-factor*y for x,y in zip(m[j],m[r])]
        pivots.append(c);r+=1
    if any(not a and not b and c for a,b,c in m):return "none",None
    if len(pivots)==2:return "unique",(m[0][2],m[1][2])
    return ("all" if not pivots else "infinite"),None

def check_solution(rows,result):
    assert tuple(q.row for q in result.equations)==rows
    kind,point=independent_rref(rows);assert result.kind==kind,(rows,result)
    if kind=="unique":assert result.base==point and result.checks is not None
    if kind=="infinite":
        assert result.direction and any(result.direction) and result.base is not None
        for a,b,c in rows:
            x,y=result.base;u,v=result.direction
            assert a*x+b*y==c and a*u+b*v==0
    if kind=="none":assert result.contradiction and result.contradiction[1]!=0

class LinearSystemTests(TestCase):
    def test_512_independent_exact_rational_systems(self):
        known=(
            ("2x+y=5; x-y=1",("unique",(F(2),F(1)))),
            (".5x+y=2; x-y=1",("unique",(F(2),F(1)))),
            ("x/2+y=2; x-y=1",("unique",(F(2),F(1)))),
            ("1/2*x+y=2; x-y=1",("unique",(F(2),F(1)))),
            ("2x+y+1=x+4; x+2y=5",("unique",(F(1),F(2)))),
            ("x+y=2; 2x+2y=4",("infinite",None)),
            ("x+y=2; 2x+2y=5",("none",None)),
            ("0=1; x+y=2",("none",None)),
            ("0=0; 2y=6",("infinite",None)),
            ("0=0; x-x=y-y",("all",None)),
            ("x+y=1; x-y=0",("unique",(F(1,2),F(1,2)))),
            ("0x+0y=0; x=0",("infinite",None)),
        )
        for raw,(kind,point) in known:
            r=s.solve_system(raw);self.assertEqual(r.kind,kind,raw)
            if point:self.assertEqual(r.base,point,raw)
        self.assertIn(ANSWER,s.solve(s.parse(EN)));self.assertIn(ANSWER,s.solve(s.parse(TA)))
        self.assertIn("x = 2 − t",s.solve(s.parse(SYSTEM_PREFIX+"x+y=2; 2x+2y=4")))
        self.assertIn("No solution",s.solve(s.parse(SYSTEM_PREFIX+"x+y=2; 2x+2y=5")))
        self.assertIn("(1)×E2 − (2)×E1: 0 = 1", s.solve(s.parse(SYSTEM_PREFIX+"x+y=2; 2x+2y=5")))
        self.assertIn("Dx = (5)×(-1) − (1)×(1) = -6",s.solve(s.parse(EN)))
        self.assertIn("Every real pair",s.solve(s.parse(SYSTEM_PREFIX+"0=0; x-x=y-y")))
        rng=random.Random(20270102)
        for i in range(512):
            rows,message=fixture_rows(rng,i);self.assertLessEqual(len(message),s.MAX_QUERY)
            query=s.parse(message);self.assertIsNotNone(query,message)
            result=s.solve_system(query.expression);check_solution(rows,result)
            self.assertLessEqual(len(s.solve(query).encode()),s.MAX_ANSWER_BYTES)
        print("Exact independent rational row reduction: 512 generated linear systems across all ranks.")
    def test_finite_intent_refusal_and_browser_parity(self):
        for q in UNSUPPORTED:
            self.assertTrue(s.matches(q),q);query=s.parse(q);self.assertIsNotNone(query,q);self.assertIn("No answer was guessed",s.solve(query),q)
        for q in ORDINARY:self.assertFalse(s.matches(q),q);self.assertIsNone(s.parse(q),q)
        supported=(EN,TA,"Solve simultaneous linear equations: x+y=2; x-y=0","Solve two-variable linear equations: x+y=2; x-y=0",
                   "Solve the system: x+y=2; x-y=0 step by step","Solve the system: 2×x+y=5; x−y=1","Solve the system: 2x+y=5; x-y=1")
        malformed=(SYSTEM_PREFIX+"x+y=2; x-y=0"+" "*181,SYSTEM_PREFIX+"x+y=2;\nx-y=0",SYSTEM_PREFIX+"x+y=2; x-\u200by=0",
                   "Solve\t the system: x+y=2; x-y=0","Solve\u00a0the system: x+y=2; x-y=0")
        prompts=[*supported,*UNSUPPORTED,*ORDINARY,*malformed]
        script="global.window=global;"+Path("web/js/math-system.js").read_text()+"\nconsole.log(JSON.stringify("+json.dumps(prompts,ensure_ascii=False)+".map(x=>[localSystemIntent(x),localSystemBounded(x)])))"
        result=json.loads(subprocess.check_output(["node","-e",script],text=True))
        self.assertEqual(result,[[s.matches(x),s.parse(x) is not None] for x in prompts])
        for q in supported:self.assertTrue(s.matches(q));self.assertIsNotNone(s.parse(q))
        self.assertIsNone(s.parse(malformed[0]));self.assertIsNone(s.parse(malformed[1]));self.assertIsNone(s.parse(malformed[2]))
        print(f"Exact browser/backend system recipient parity: {len(prompts)} ordinary/supported/unsupported forms.")
    def test_broker_exact_scope_and_cancellation(self):
        q=t.prepare(t.SYSTEM,EN);self.assertEqual(q.arguments,s.parse(EN));self.assertEqual(t.execute(q,t.TurnScope("__draft__",uid(),"General"),current=lambda:True).sources,())
        self.assertIn(ANSWER,t.execute(q,t.TurnScope("__draft__",uid(),"General"),current=lambda:True).answer)
        for key in ("has_files","has_personal_provider","has_shared_provider","has_voice","has_visual","plan","study","edit","reuse","context_consent","personalized","has_temporary_context"):
            with self.assertRaises(t.ToolRejected):t.authorize(q,replace(t.TurnScope("__draft__",uid(),"General"),**{key:True}))
        with self.assertRaises(t.ToolRejected):t.bind_legacy(EN,system_query=s.parse(TA))
        with self.assertRaises(t.ToolCancelled):t.execute(q,t.TurnScope("__draft__",uid(),"General"),current=lambda:False)
        with self.assertRaises(t.ToolRejected):t.prepare_preview(EN)
    def test_actual_chat_scope_receipt_pending_and_cancellation(self):
        with TemporaryDirectory() as tmp,patch("app.find_sources",side_effect=AssertionError("No web search")):
            adapter=MockAdapter();adapter.reply=Mock(wraps=adapter.reply);chat=Chat(Path(tmp)/"chat.sqlite3",adapter);q=s.parse(EN);rid=uid();resolved={}
            result=chat.turn(EN,system_query=q,thread_id="__draft__",request_id=rid,generation=0,resolved_thread=resolved)
            tid=resolved["id"];self.assertIn(ANSWER,result[-1]["content"])
            with patch.object(s,"solve",side_effect=AssertionError("No replay computation")):self.assertEqual(chat.turn(EN,system_query=q,thread_id="__draft__",request_id=rid,generation=0),result)
            with storage.connect(chat.database) as db:self.assertEqual(set(db.execute("SELECT client_turn,role FROM messages WHERE client_turn=?",("system:"+rid,)).fetchall()),{("system:"+rid,"user"),("system:"+rid,"assistant")})
            before=chat.state.list_conversations();temp=chat.turn(TA,system_query=s.parse(TA),thread_id="__temp__",request_id=uid(),generation=0)
            self.assertIn(ANSWER,temp[-1]["content"]);self.assertEqual(chat.state.list_conversations(),before)
            actual=s.solve;active=True
            def retire(q):
                nonlocal active
                answer=actual(q);active=False;return answer
            with patch.object(s,"solve",side_effect=retire),self.assertRaises(ReplyCancelled):
                chat.turn(EN,system_query=q,thread_id=tid,request_id=uid(),generation=0,personal_current=lambda:active)
            self.assertEqual(chat.history(tid),result)
            task=pending_task(chat,"synthetic-owner","synthetic-session")
            target=task["threadId"];before=chat.history(target)
            with patch.object(s,"solve",side_effect=AssertionError("Pending task must not compute")),self.assertRaises(AssistantUnavailable):
                chat.turn(EN,system_query=q,thread_id=target,request_id=uid(),generation=0)
            self.assertEqual(chat.history(target),before);self.assertEqual(chat.delegated_tasks.status(target)["state"],"queued")
            with self.assertRaises(delegated_tasks.TaskError):chat.delegated_tasks.preview("Create a separate task: "+EN,"__draft__",uid(),0,"synthetic-owner","synthetic-session")
            adapter.reply.assert_not_called()

    def test_http_owner_generation_strict_envelope_and_all_receipt_kinds(self):
        with TemporaryDirectory() as folder,patch("app.find_sources",side_effect=AssertionError("No web search")):
            adapter=MockAdapter();adapter.reply=Mock(wraps=adapter.reply);server=ThreadingHTTPServer(("127.0.0.1",0),partial(Quiet,chat=None,transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
            server.accounts=Accounts(Path(folder),lambda p:Chat(p,adapter));server.local_personal_keys=False;origin=f"http://127.0.0.1:{server.server_port}";Thread(target=server.serve_forever,daemon=True).start();path=t.SYSTEM.endpoint
            try:
                with httpx.Client(base_url=origin,headers={"Origin":origin},trust_env=False) as a,httpx.Client(base_url=origin,headers={"Origin":origin},trust_env=False) as b:
                    payload={"message":EN,"threadId":"__draft__","requestId":uid(),"generation":0};self.assertEqual(a.post(path,json=payload).status_code,401)
                    def register(c,name):
                        r=c.post("/auth/register",json={"name":name,"email":name+"@example.test","password":"Synthetic-password-123456"});self.assertEqual(r.status_code,200,r.text);return json.loads(c.get("/account.js").text.removeprefix("window.account=").removesuffix(";"))["sessionContext"]
                    ca,cb=register(a,"system-a"),register(b,"system-b");self.assertEqual(a.post(path,json=payload).status_code,403);a.headers["X-Oxygen-Workspace-Context"]=ca;b.headers["X-Oxygen-Workspace-Context"]=cb
                    for bad in ({**payload,"attachments":[]},{**payload,"tool":t.SYSTEM.id},{**payload,"generation":False},{**payload,"message":"Solve the system in Python"},{**payload,"threadId":"dot"},{**payload,"message":SYSTEM_PREFIX+"9"*181}):
                        self.assertEqual(a.post(path,json=bad).status_code,400,bad)
                    self.assertEqual(a.post(path,content=json.dumps(payload)[:-1]+',"message":"Solve the system: x=1; y=2"}',headers={"Content-Type":"application/json"}).status_code,400)
                    self.assertEqual(a.post(path,content=json.dumps(payload),headers={"Content-Type":"application/json; charset=iso-8859-1"}).status_code,400)
                    self.assertEqual(a.post(path,json=payload,headers={"Origin":"https://unrelated.invalid"}).status_code,403)
                    self.assertEqual(a.post(path,json={**payload,"generation":99}).status_code,409)
                    r=a.post(path,json=payload);self.assertEqual(r.status_code,200,r.text);v=r.json();tid=v["threadId"];self.assertIn(ANSWER,v["messages"][-1]["content"])
                    self.assertEqual(v["messages"][0]["requestId"],payload["requestId"]);self.assertNotIn("system:"+payload["requestId"],r.text)
                    with patch.object(s,"solve",side_effect=AssertionError("No replay computation")):self.assertEqual(a.post(path,json=payload).json(),v)
                    for route,msg in (("/api/current-clock","Time in Dubai"),("/api/math-solve","Solve 2x+5=13"),("/api/math-derivative","Differentiate x^2"),("/api/math-integral","Integrate x^2"),("/api/unit-convert","Convert 5 km to mi"),("/api/chat","Explain basic algebra")):
                        self.assertEqual(a.post(route,json={**payload,"threadId":tid,"message":msg}).status_code,409)
                        first={**payload,"threadId":"__draft__","requestId":uid(),"message":msg};other=a.post(route,json=first);self.assertEqual(other.status_code,200,other.text)
                        self.assertEqual(a.post(path,json={**first,"message":EN}).status_code,409)
                    self.assertEqual(b.post(path,json={**payload,"threadId":tid,"requestId":uid()}).status_code,409);self.assertEqual(b.post(path,json=payload,headers={"X-Oxygen-Workspace-Context":ca}).status_code,401)
                    self.assertEqual(a.post("/api/chat",json={**payload,"requestId":uid()}).status_code,409)
                    for raw in (SYSTEM_PREFIX+"x+y=2; 2x+2y=4",SYSTEM_PREFIX+"x+y=2; 2x+2y=5",UNSUPPORTED[0]):
                        new={**payload,"requestId":uid(),"message":raw};out=a.post(path,json=new);self.assertEqual(out.status_code,200,out.text)
                        self.assertTrue(any(k in out.json()["messages"][-1]["content"] for k in ("Infinitely many solutions","No solution","No answer was guessed")))
                    before=a.get("/api/conversations").json();temp=a.post(path,json={**payload,"threadId":"__temp__","requestId":uid(),"message":TA})
                    self.assertTrue(temp.json()["temporary"]);self.assertEqual(a.get("/api/conversations").json(),before)
                    self.assertEqual(a.post("/auth/logout",json={}).status_code,200);self.assertEqual(a.post(path,json=payload).status_code,401)
                    self.assertEqual(adapter.reply.call_count,1)
            finally:server.shutdown();server.server_close()

    def test_concurrent_cross_kind_commit_both_directions(self):
        for old in ("clock","algebra","derivative","integral","unit","provider"):
            for first,second in (("system",old),(old,"system")):
                with self.subTest(first=first,second=second),TemporaryDirectory() as folder:
                    db=Path(folder)/"chat.sqlite3";adapter=MockAdapter();chat1=Chat(db,adapter);chat2=Chat(db,adapter);rid=uid();started=Event();release=Event()
                    actions={"system":(s,"solve",EN,{"system_query":s.parse(EN)}),
                        "algebra":(math_solver,"solve","Solve 2x+5=13",{"math_query":math_solver.parse("Solve 2x+5=13")}),
                        "clock":(current_clock,"clock_answer","Time in Dubai",{"clock_query":current_clock.parse("Time in Dubai")}),
                        "derivative":(polynomial_derivative,"solve","Differentiate x^2",{"derivative_query":polynomial_derivative.parse("Differentiate x^2")}),
                        "integral":(polynomial_integral,"solve","Integrate x^2",{"integral_query":polynomial_integral.parse("Integrate x^2")}),
                        "unit":(unit_conversion,"solve","Convert 5 km to mi",{"unit_query":unit_conversion.parse("Convert 5 km to mi")}),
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
                    key=keys[{"provider":0,"clock":1,"algebra":2,"derivative":3,"integral":4,"unit":5,"system":6}[second]]
                    self.assertEqual(set(rows),{(key,"user"),(key,"assistant")})

def verify_installed_sympy_oracle():
    """Optional installed SymPy only, trusted exact matrices; no user text parsing."""
    import sympy as sp
    assert sp.__version__=="1.14.0",sp.__version__;rng=random.Random(20270103)
    for i in range(512):
        rows,message=fixture_rows(rng,i);result=s.solve_system(s.parse(message).expression);check_solution(rows,result)
        exact=lambda v:sp.Rational(v.numerator,v.denominator)
        A=sp.Matrix([[exact(a),exact(b)] for a,b,_ in rows]);b=sp.Matrix([exact(c) for _,_,c in rows])
        oracle=sp.linsolve((A,b))
        if result.kind=="none":assert oracle==sp.EmptySet
        else:
            assert len(oracle)==1
            row=next(iter(oracle))
            if result.kind=="unique":assert tuple(exact(v) for v in result.base)==row
            elif result.kind=="infinite":assert len(set().union(*(v.free_symbols for v in row)))==1
            else:assert len(set().union(*(v.free_symbols for v in row)))==2
    print("Installed SymPy1.14.0 trusted matrices: 512 independent exact rank/solution cases.")
