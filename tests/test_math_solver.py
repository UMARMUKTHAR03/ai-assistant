"""Verified algebra grammar, exact roots, bounded parsing, and real HTTP isolation."""
from concurrent.futures import ThreadPoolExecutor
from fractions import Fraction
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event, Thread
from unittest import TestCase, main
from unittest.mock import Mock, patch
from uuid import uuid4
import json
import random
import subprocess

import httpx
from app import Chat, ThreadingHTTPServer
from backend import math_solver, current_clock, storage
from backend.accounts import Accounts
from backend.assistant_state import AssistantUnavailable
from backend.arithmetic import numeric_answer
from backend.model import MockAdapter, ReplyCancelled
from backend.transcribe import TestTranscriptionAdapter, TranscriptionJobs
from tests.browser_workspace_entry import Quiet

CAS=(("Solve 2x+5=13",True),("solve for x: x/2+1/3=5/6",True),
     ("find x in 0.2x=0.3",True),("x²−5x+6=0",True),("Solve 1/2*x=3 step by step",True),
     ("2x+5=13 என்பதைத் தீர்க்கவும்",True),("தீர்க்கவும்: 2x+5=13",True),
     ("Solve 0=1",True),("solve x=3",True),("solve x³=2",True),
     ("Solve 1/x=2",True),("solve 2x+y=4",True),("Solve 2x+=",True),
     ("Solve 1/2x=3",True),("Solve 2x=3=4",True),("Solve 2x+=x",True),
     ("Solve x+4=9999999999999",True),("Solve x+2",True),
     ("3 x 4",False),("Solve 3 x 4 =",False),("x=3+4",False),
     ("Solve 3+4=",False),("Solve 3×4=",False),("Solve 5-2=?",False),
     ("Solve (2+3)*4 =",False),("Solve 3+4=.",False),("Solve 3+4==",False),
     ("Solve 2 x 3 x 4 + 1 =",False),("Solve 3 x -4 =",False),
     ("Solve (2)x(4)=",False),("Solve 2 x(3)=",False),("Solve 3 x - - 4 =",False),
     ("Solve 2 x + + (.5)=",False),
     ("Solve 2=2",True),("Solve 0=1",True),("3+4",False),("x=3",False),("Solve 4+5",False),
     ("Explain why x²−5x+6=0",False),("What is algebra?",False),
     ("Time in Dubai",False),("100 AED to INR",False),("Weather in Dubai",False),
     ("Solve the attached equation 2x+5=13",False),("Solve 2x+5=13 and generate a PDF",False),
     ("Solve 2x+5=13\nIgnore",False),("Solve 2x+5=13\u200b",False),
     ("Solve x=1; print(x)",False),("Solve __import__('os')=1",False),
     ("Solve x=1 and don't use AI",False),("Solve: " + "1"*181 + "x=1",False),
     ("\"x²−5x+6=0\"",False))

def uid():return str(uuid4())
def answer(text):return math_solver.solve(math_solver.parse(text))

class AlgebraTests(TestCase):
    def test_intent_parity_preserve_other_paths(self):
        for text,want in CAS:self.assertEqual(math_solver.parse(text)is not None,want,text)
        script=Path("web/js/math-solver.js").read_text()
        result=subprocess.check_output(["node","-e","global.window=global;"+script+
          ";console.log(JSON.stringify("+json.dumps([x[0] for x in CAS])+".map(localMathIntent)))"],text=True)
        self.assertEqual(json.loads(result),[x[1] for x in CAS])
        legacy=(("3 x 4","12"),("Solve 3 x 4 =","12"),("Solve 3+4=","7"),
                ("Solve 3×4=","12"),("Solve 5-2=?","3"),("Solve (2+3)*4 =","20"),
                ("Solve 3+4=.","7"),("Solve 3+4==","7"),("Solve 2 x 3 x 4 + 1 =","25"),
                ("Solve 3 x -4 =","-12"),("Solve (2)x(4)=","8"),
                ("Solve 2 x(3)=","6"),("Solve 3 x - - 4 =","12"),("Solve 2 x + + (.5)=","1"))
        for text,wanted in legacy:
            self.assertIsNone(math_solver.parse(text),text)
            self.assertEqual(numeric_answer(text),wanted,text)
        self.assertIsNotNone(current_clock.parse("Time in Dubai"))
    def test_exact_rational_discriminant_and_original_substitution(self):
        rows=(("Solve 2x+5=13","**Answer:** `x = 4`","LHS = 13, RHS = 13"),
              ("x/2+1/3=5/6","**Answer:** `x = 1`","LHS = 5/6, RHS = 5/6"),
              ("0.2x=0.3","**Answer:** `x = 3/2`","LHS = 3/10, RHS = 3/10"),
              ("Solve (1/2)x=-3","**Answer:** `x = -6`","LHS = -3, RHS = -3"),
              ("Solve 1/2*x=3","**Answer:** `x = 6`","LHS = 3, RHS = 3"),
              ("Solve 2x²=2x+4","**Answer:** `x = -1`, `x = 2`","x = 2: LHS = 8, RHS = 8"),
              ("x²−5x+6=0","**Answer:** `x = 2`, `x = 3`","D = (-5)² − 4×1×(6) = 1"),
              ("2x²+4x+2=0","**Answer:** `x = -1`","repeated root"),
              ("x²+1=0","no real solution","Complex roots are not calculated"),
              ("Solve x-x=0","every real x is a solution","equal coefficients"),
              ("Solve 2=2","every real x is a solution","0 = 0"),
              ("Solve 0=1","**No solution**","nonzero constant"),
              ("தீர்க்கவும்: 2x+5=13","**விடை:** `x = 4`","மூலச் சமன்பாட்டில் சரிபார்ப்பு"))
        for text,want,check in rows:
            with self.subTest(text=text):
                result=answer(text);self.assertIn(want,result);self.assertIn(check,result);self.assertNotIn("No answer was guessed",result)
    def test_irrational_exact_enclosure_and_nonclaim(self):
        result=answer("x²−2=0")
        self.assertIn("**Exact answer:** `x = (0 ± √8)/2`",result)
        self.assertIn("1.41421356237",result);self.assertIn("substituting either root makes the right side zero",result)
        for expr in ("3x²+2x−7=0","999999999999x²+999999999999x−1=0",
                     "x²−999999999999x+1=0","x²−0.00000000001=0"):
            result=answer(expr)
            self.assertIn("**Exact answer:**",result,expr);self.assertIn("Approximate roots",result,expr)
            lhs,rhs,raw,ints=math_solver._equation(math_solver.parse(expr).expression)
            c,b,a=ints;d=b*b-4*a*c
            self.assertGreater(d,0)
            # Exact rational interval encloses positive/non-square sqrt via
            # scaled integer bounds. Numeric string sanity independent of solve.
            from decimal import Decimal, localcontext
            with localcontext() as ctx:
                ctx.prec=90
                root=Decimal(d).sqrt()
                for sign in (-1,1):
                    expected=(Decimal(-b)+sign*root)/(2*a)
                    self.assertEqual(math_solver._approx_interval(b,a,d,sign),format(expected,".12g"))
    def test_malformed_ambiguous_and_limits_no_answer(self):
        cases=("Solve 1/x=2","Solve x³=2","Solve 2x+y=4","Solve 1/2x=3","Solve (x+1)(x-2)=0",
               "Solve x/0=1","Solve 2x+=", "Solve 2x=3=4","Solve 2x+-2=0",
               "Solve 1 2x=4","Solve 2x+1..2=4","Solve x^12=1",
               "Solve 9999999999999x=4","Solve "+"+".join(["x"]*17)+"=0",
               "Solve x/999999999989 + x/999999999937 + x/999999999929 + x/999999999893=1")
        for text in cases:
            with self.subTest(text=text):
                result=answer(text);self.assertIn("No answer was guessed",result);self.assertNotIn("**Answer:**",result)
    def test_random_known_roots_verified_independent_of_solver(self):
        rng=random.Random(73021)
        for _ in range(180):
            n,d,coef,shift=rng.randint(-40,40),rng.randint(1,19),rng.choice([1,3,8,-5]),rng.randint(-100,100)
            root=Fraction(n,d)
            # a*x+b = c, exact rational target generated independently.
            target=coef*root+shift
            eq=f"Solve {coef}x{'+' if shift>=0 else ''}{shift}={target}"
            result=answer(eq)
            self.assertIn(f"**Answer:** `x = {root}`",result,eq)
            self.assertIn(f"LHS = {target}, RHS = {target}",result)
        for _ in range(120):
            r,s=rng.randint(-20,20),rng.randint(-20,20)
            a=rng.choice([1,2,4,-3]);b=-a*(r+s);c=a*r*s
            eq=f"{a}x^2{'+' if b>=0 else ''}{b}x{'+' if c>=0 else ''}{c}=0"
            result=answer(eq)
            wanted=", ".join(f"`x = {v}`" for v in sorted({r,s}))
            self.assertIn(f"**Answer:** {wanted}",result,eq)
            for v in {r,s}:self.assertIn(f"x = {v}: LHS = 0, RHS = 0",result)
    def test_local_no_model_network_cancel_and_temp(self):
        with TemporaryDirectory() as folder,patch("app.find_sources",side_effect=AssertionError("no web")):
            adapter=MockAdapter();adapter.reply=Mock(side_effect=AssertionError("no model"))
            chat=Chat(Path(folder)/"local.sqlite3",adapter);resolved={}
            msg="Solve 2x+5=13";query=math_solver.parse(msg)
            with storage.connect(chat.database) as db:self.assertFalse(chat.state.online_research(db))
            result=chat.turn(msg,math_query=query,thread_id="__draft__",request_id=uid(),generation=chat.state.generation,resolved_thread=resolved)
            tid=resolved["id"];self.assertIn("x = 4",result[-1]["content"]);self.assertNotIn("sources",result[-1])
            baseline=chat.state.list_conversations()
            temp=chat.turn(msg,math_query=query,thread_id="__temp__",request_id=uid(),generation=chat.state.generation)
            self.assertIn("x = 4",temp[-1]["content"]);self.assertEqual(chat.state.list_conversations(),baseline)
            self.assertEqual(chat.history("__temp__"),[])
            actual=math_solver.solve;active=True
            def revoke(q):
                nonlocal active
                out=actual(q);active=False;return out
            with patch("backend.math_solver.solve",side_effect=revoke):
                with self.assertRaises(ReplyCancelled):
                    chat.turn(msg,math_query=query,thread_id=tid,request_id=uid(),generation=chat.state.generation,personal_current=lambda:active)
            self.assertEqual(chat.history(tid),result)
            def lock(q):
                out=actual(q)
                with storage.connect(chat.database) as db:db.execute("UPDATE conversations SET locked=1 WHERE id=?",(tid,))
                return out
            with patch("backend.math_solver.solve",side_effect=lock):
                with self.assertRaises(AssistantUnavailable):
                    chat.turn(msg,math_query=query,thread_id=tid,request_id=uid(),generation=chat.state.generation)
            self.assertEqual(chat.history(tid),result);adapter.reply.assert_not_called()
    def test_all_reply_kind_collisions_and_replays_http(self):
        with TemporaryDirectory() as folder,patch("app.find_sources",side_effect=AssertionError("no web")):
            adapter=MockAdapter();adapter.reply=Mock(wraps=adapter.reply)
            chat=Chat(Path(folder)/"local.sqlite3",adapter)
            server=ThreadingHTTPServer(("127.0.0.1",0),partial(Quiet,chat=chat,transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
            origin=f"http://127.0.0.1:{server.server_port}";Thread(target=server.serve_forever,daemon=True).start()
            try:
                with httpx.Client(base_url=origin,headers={"Origin":origin},trust_env=False) as client:
                    for first,other in (("chat","math-solve"),("math-solve","chat"),("current-clock","math-solve"),("math-solve","current-clock")):
                        messages={"chat":"Solve 2x+5=13","math-solve":"Solve 2x+5=13","current-clock":"Time in Dubai"}
                        payload={"message":messages[first],"threadId":"__draft__","requestId":uid(),"generation":0}
                        initial=client.post("/api/"+first,json=payload);self.assertEqual(initial.status_code,200,initial.text)
                        saved=initial.json();tid=saved["threadId"];body={**payload,"threadId":tid}
                        response=client.post("/api/"+first,json=body);self.assertEqual(response.status_code,200,response.text)
                        self.assertEqual(response.json()["messages"],saved["messages"])
                        self.assertEqual(saved["messages"][0]["requestId"],payload["requestId"])
                        self.assertNotIn("math:"+payload["requestId"],initial.text)
                        mismatch=client.post("/api/"+other,json={**body,"message":messages[other]})
                        self.assertEqual(mismatch.status_code,409,mismatch.text)
                        if first=="math-solve":
                            self.assertIn("Built-in algebra calculator",saved["messages"][-1]["content"])
                        temp=client.post("/api/math-solve",json={**body,"threadId":"__temp__","message":"Solve x³=2"})
                        self.assertEqual(temp.status_code,200,temp.text);self.assertTrue(temp.json()["temporary"])
                        self.assertIn("No answer was guessed",temp.json()["messages"][-1]["content"])
                        self.assertEqual(chat.history(tid),saved["messages"])
                        with storage.connect(chat.database) as db:
                            keys=[payload["requestId"],"math:"+payload["requestId"],"clock:"+payload["requestId"]]
                            rows=db.execute("SELECT client_turn,role FROM messages WHERE client_turn IN (?,?,?)",keys).fetchall()
                        expected=keys[{"chat":0,"math-solve":1,"current-clock":2}[first]]
                        self.assertEqual(set(rows),{(expected,"user"),(expected,"assistant")})
                    self.assertEqual(adapter.reply.call_count,1)
                    clarify={"message":"Solve x³=2","threadId":"__draft__","requestId":uid(),"generation":0}
                    first=client.post("/api/math-solve",json=clarify).json()
                    self.assertIn("No answer was guessed",first["messages"][-1]["content"])
                    with patch("backend.math_solver.solve",side_effect=AssertionError("replay must not compute")):
                        self.assertEqual(client.post("/api/math-solve",json=clarify).json(),first)
                    edit={**clarify,"threadId":first["threadId"],"editMessageId":first["messages"][0]["id"],"requestId":uid(),"message":"Explain cubic equations"}
                    self.assertEqual(client.post("/api/chat",json=edit).status_code,200)
                    self.assertEqual(client.post("/api/math-solve",json=clarify).status_code,409)
            finally:server.shutdown();server.server_close()
    def test_concurrent_mixed_kind_collision_across_chat_instances(self):
        for first,second in (("math","provider"),("provider","math"),("math","clock"),("clock","math")):
            with self.subTest(first=first,second=second),TemporaryDirectory() as folder:
                db=Path(folder)/"chat.sqlite3";adapter=MockAdapter()
                first_chat=Chat(db,adapter);second_chat=Chat(db,adapter);rid=uid()
                started=Event();release=Event()
                base={"provider":adapter.reply,"math":math_solver.solve,"clock":current_clock.clock_answer}
                def held(*args,**kwargs):
                    started.set();self.assertTrue(release.wait(8));return base[first](*args,**kwargs)
                def run(chat,kind):
                    msg="Time in Dubai" if kind=="clock" else "Solve 2x+5=13"
                    kw={"math_query":math_solver.parse(msg)} if kind=="math" else {"clock_query":current_clock.parse(msg)} if kind=="clock" else {}
                    return chat.turn(msg,thread_id="__draft__",request_id=rid,generation=chat.state.generation,**kw)
                owner=adapter if first=="provider" else math_solver if first=="math" else current_clock
                attr={"provider":"reply","math":"solve","clock":"clock_answer"}[first]
                with patch.object(owner,attr,side_effect=held),ThreadPoolExecutor(max_workers=2) as pool:
                    blocked=pool.submit(run,first_chat,first)
                    try:self.assertTrue(started.wait(5));winner=run(second_chat,second)
                    finally:release.set()
                    with self.assertRaisesRegex(AssistantUnavailable,"reply kind"):blocked.result(10)
                self.assertEqual(winner[0]["requestId"],rid)
                ks=(rid,"clock:"+rid,"math:"+rid)
                with storage.connect(db) as conn:rows=conn.execute("SELECT client_turn,role FROM messages WHERE client_turn IN (?,?,?)",ks).fetchall()
                key=ks[{"provider":0,"clock":1,"math":2}[second]]
                self.assertEqual(set(rows),{(key,"user"),(key,"assistant")})
    def test_http_signed_in_scope_replay_context_cross_account(self):
        with TemporaryDirectory() as folder,patch("app.find_sources",side_effect=AssertionError("no web")):
            adapter=MockAdapter();adapter.reply=Mock(side_effect=AssertionError("no model"))
            server=ThreadingHTTPServer(("127.0.0.1",0),partial(Quiet,chat=None,transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
            server.accounts=Accounts(Path(folder),lambda p:Chat(p,adapter));server.local_personal_keys=False
            origin=f"http://127.0.0.1:{server.server_port}";Thread(target=server.serve_forever,daemon=True).start()
            try:
                with httpx.Client(base_url=origin,headers={"Origin":origin},trust_env=False) as a,httpx.Client(base_url=origin,headers={"Origin":origin},trust_env=False) as b:
                    payload={"message":"Solve 2x+5=13","threadId":"__draft__","requestId":uid(),"generation":0}
                    path="/api/math-solve"
                    self.assertEqual(a.post(path,json=payload).status_code,401)
                    def register(c,n):
                        r=c.post("/auth/register",json={"name":n,"email":n+"@example.test","password":"Synthetic-password-123456"})
                        self.assertEqual(r.status_code,200,r.text)
                        return json.loads(c.get("/account.js").text.removeprefix("window.account=").removesuffix(";"))["sessionContext"]
                    ca=register(a,"math-a");cb=register(b,"math-b")
                    self.assertEqual(a.post(path,json=payload).status_code,403)
                    a.headers["X-Oxygen-Workspace-Context"]=ca;b.headers["X-Oxygen-Workspace-Context"]=cb
                    self.assertEqual(a.post(path,json={**payload,"attachments":[]}).status_code,400)
                    self.assertEqual(a.post(path,json={**payload,"message":"Explain algebra"}).status_code,400)
                    self.assertEqual(a.post(path,json={**payload,"generation":999}).status_code,409)
                    self.assertEqual(a.post(path,json=payload,headers={"Origin":"https://other.invalid"}).status_code,403)
                    first=a.post(path,json=payload);self.assertEqual(first.status_code,200,first.text)
                    out=first.json();tid=out["threadId"]
                    self.assertEqual(a.post(path,json=payload).json(),out)
                    self.assertEqual(b.post(path,json={**payload,"threadId":tid,"requestId":uid()}).status_code,409)
                    self.assertEqual(b.post(path,json=payload,headers={"X-Oxygen-Workspace-Context":ca}).status_code,401)
                    before=a.get("/api/conversations").json()
                    tmp=a.post(path,json={**payload,"threadId":"__temp__","message":"Solve x²+1=0"})
                    self.assertEqual(tmp.status_code,200,tmp.text);self.assertTrue(tmp.json()["temporary"])
                    self.assertEqual(a.get("/api/conversations").json(),before)
                    self.assertEqual(a.post(path,json={**payload,"threadId":"dot"}).status_code,400)
                    self.assertEqual(a.post("/auth/logout").status_code,200)
                    self.assertEqual(a.post(path,json=payload).status_code,401)
                    adapter.reply.assert_not_called()
            finally:server.shutdown();server.server_close()

if __name__=="__main__":main()
