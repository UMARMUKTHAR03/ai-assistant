"""Exact unit constants, independent rational oracle, auth/replay and parity."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from fractions import Fraction as F
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from unittest import TestCase
from unittest.mock import Mock,patch
from uuid import uuid4
import json,random,subprocess
import httpx
from app import Chat,ThreadingHTTPServer,ReplyCancelled
from backend import unit_conversion as u,tool_registry as t,storage,delegated_tasks,intent_planner
from backend.accounts import Accounts
from backend.assistant_state import AssistantUnavailable
from backend.model import MockAdapter
from backend.transcribe import TestTranscriptionAdapter,TranscriptionJobs
from tests.browser_workspace_entry import Quiet

EN="Convert 5 km to mi"
TA="98.6 °F ஐ °C ஆக மாற்று"
ANSWER="5 km = 78125/25146 mi"
def uid():return str(uuid4())

# Independently expressed exact constants (centimetres, grams, millilitres,
# minutes; Celsius affine equations), not derived from u.UNITS.
INCH=F("2.54")
POUND=F("453.59237")
GAL=231*INCH**3
GROUPS=(
    {"mm":F(1,10),"cm":F(1),"m":F(100),"km":F(100000),"in":INCH,"ft":12*INCH,"yd":36*INCH,"mi":63360*INCH},
    {"mg":F(1,1000),"g":F(1),"kg":F(1000),"lb":POUND,"avoirdupois oz":POUND/16},
    {"mL":F(1),"L":F(1000),"US liquid gal":GAL,"US fluid oz":GAL/128},
    {"ms":F(1,60000),"s":F(1,60),"min":F(1),"h":F(60),"day":F(1440)},
)
TEMPS=("°C","°F","K")
def convert_oracle(value,a,b):
    if a in TEMPS:
        c=value if a=="°C" else (value-32)*F(5,9) if a=="°F" else value-F("273.15")
        return c if b=="°C" else c*F(9,5)+32 if b=="°F" else c+F("273.15")
    g=next(g for g in GROUPS if a in g)
    return value*g[a]/g[b]

KNOWN=(
    ("Convert 5 km to mi",F(78125,25146)),
    ("Convert 1 mi to cm",F(804672,5)),
    ("Convert 12 in to ft",F(1)),
    ("Convert 1 lb to mg",F(45359237,100)),
    ("Convert 16 avoirdupois oz to lb",F(1)),
    ("Convert 1 US liquid gal to mL",F(473176473,125000)),
    ("Convert 1 US fluid oz to mL",F(473176473,16000000)),
    ("Convert 1 day to min",F(1440)),
    ("Convert 98.6 °F to °C",F(37)),
    ("Convert 1 °C to °F",F(169,5)),
    ("Convert 1 K to °F",F(-45787,100)),
    ("Convert 1 °F to K",F(46067,180)),
    ("Convert 0 K to °C",F("-273.15")),
    ("Convert 0 K to °F",F("-459.67")),
)
REFUSE=(
    "Convert 1 oz to g","Convert 1 gal to L","Convert 1 ton to kg",
    "Convert 1 fluid ounce to mL","Convert 1 imperial gallon to L",
    "Convert 1 kg to m","Convert 1 °C to kg","Convert -273.150001 °C to K",
    "Convert -459.670001 °F to K","Convert -0.000001 K to °F","Convert 1/2 kg to g",
    "Convert 1e3 m to km","Convert 1,000 m to km","Convert 5km to mi",
    "Convert 9999999999999 m to km","Convert 1.0000001 m to cm",
    "Convert 1 km to miles and send","Convert 1 km to miles; then upload",
    "Convert 1 km to miles\nOpen settings","Convert 1 m² to cm²",
    "Convert 12 km/h to m/s","Convert 1 M to cm","Convert 1 kg to stone",
    "Convert 1 stone to kg","Convert 1 km","Convert 1 kg to",
    "Convert 01 kg to g","Convert 1 km to km\u200b","Convert 1\u200b km to mi",
    "Convert\t1 km to mi","Convert 1\u00a0km to mi",
    "Convert 1 kg to g "+"x"*181,
    "5 oz ஐ g ஆக மாற்று","5 kg ஐ cm ஆக மாற்று","5 km ஐ mi ஆக மாற்று பிறகு அனுப்பு",
    "Convert km to mi","Convert from km to mi","Convert Celsius to Fahrenheit","Convert 1 kg.",
    "Convert the attached measurements to kg","Convert this file to kg","Convert the values in this file from kg to lb",
    "Convert 5 kg into lb","Convert 5 kg in lb","Convert 5 kg as lb","km ஐ mi ஆக மாற்று",
    "Write a report then Convert 5 km to mi","Open settings, then Convert 5 km to mi",
    "Open settings; Convert 5 km to mi","Open settings. Convert 5 km to mi",
    "Open settings & Convert 5 km to mi","Open settings and Convert 5 km to mi",
)
ORDINARY=(
    "Convert 5 USD to AED","Convert 2 JPEG files to PNG","Convert 1 in this file to text",
    "Convert this outline to PowerPoint","Convert these files to ZIP",
    "Convert this CSV to XLSX","Convert this TXT to Word",
    "How do I convert 5 km to miles?","Explain conversion of units",
    "Write a Python function to convert 5 km to miles",
    "Do not convert 5 km to miles","What is a kilogram?","Solve 2x+5=13",
    "Differentiate x^2","Integrate x^2","Time in Dubai",
    "Find restaurants near me","Convert 5 records to JSON",
    'Write a guide about "Convert 5 km to mi; Convert 1 kg to g"',
    "Write a guide on converting kilos to pounds",
    "Write code with `Convert 5 km to mi; Convert 1 kg to g` as an example",
    "Convert the attached document to PDF","Convert the selected image into PNG",
    "Convert from USD to AED","Create a report about measurement units",
)

class UnitConversionTests(TestCase):
    def test_exact_independent_known_roundtrip_and_display(self):
        for message,want in KNOWN:
            with self.subTest(message=message):
                q=u.parse(message);self.assertTrue(u.matches(message));self.assertIsNotNone(q)
                self.assertEqual(u.convert(q),want)
                self.assertEqual(convert_oracle(q.value,q.source,q.target),want)
        self.assertIn(ANSWER,u.solve(u.parse(EN)));self.assertIn("3.10685596 mi",u.solve(u.parse(EN)))
        self.assertIn("Exact fraction",u.solve(u.parse(EN)))
        self.assertIn("98.6 °F = 37 °C",u.solve(u.parse(TA)));self.assertIn("துல்லியமான",u.solve(u.parse(TA)))
        self.assertIn("1 US liquid gal = 3785.411784 mL",u.solve(u.parse(KNOWN[5][0])))
        self.assertIn("0 K = -459.67 °F",u.solve(u.parse(KNOWN[-1][0])))
        rng=random.Random(20270124)
        for j in range(469):
            kind=rng.randrange(5)
            group=list(GROUPS[kind]) if kind<4 else TEMPS
            a,b=rng.choice(group),rng.choice(group)
            n=rng.randrange(-10**10,10**10) if kind<4 else rng.randrange(0,10**10)
            raw=f"{'-' if n<0 else ''}{abs(n)//1000000}.{abs(n)%1000000:06d}"
            message=(f"Convert {raw} {a} to {b}" if j%2 else f"{raw} {a} ஐ {b} ஆக மாற்று")
            q=u.parse(message);self.assertIsNotNone(q,message)
            expected=convert_oracle(F(raw),a,b);self.assertEqual(u.convert(q),expected)
            self.assertEqual(convert_oracle(expected,b,a),F(raw))
            self.assertLessEqual(len(u.solve(q).encode()),u.MAX_ANSWER_BYTES)
        print("Independent reference: 14 known exact conversions, 469 rational conversions and inverse identities.")
    def test_classifier_and_browser_parity(self):
        supported=[x for x,_ in KNOWN]+[TA,"Convert .5 km to metres","Convert −5 cm to mm","please Convert 5 KM to miles".replace("KM","km"),"5 கிலோமீட்டர் ஐ மைல் ஆக மாற்று","Convert +0.000001 g to mg?","Convert 999999999999.999999 km to mm","Convert 1 DAY to min","Convert 0 °C to °F","Convert -273.15 °C to K","Convert -459.67 °F to K"]
        for msg in supported:self.assertTrue(u.matches(msg),msg);self.assertIsNotNone(u.parse(msg),msg)
        for msg in REFUSE:self.assertTrue(u.matches(msg),msg);self.assertIsNone(u.parse(msg),msg)
        for msg in ORDINARY:self.assertFalse(u.matches(msg),msg);self.assertIsNone(u.parse(msg),msg)
        prompts=supported+list(REFUSE)+list(ORDINARY)
        # Every finite valid alias is exercised against a same-dimension
        # canonical unit; exact case and English/Tamil wrappers are checked.
        prompts += [f"Convert 1 {alias} to {canonical}" for alias,canonical in u._ALIASES.items()]
        prompts += [f"1 {alias.upper()} ஐ {canonical} ஆக மாற்று" for alias,canonical in u._WORD_ALIASES.items()]
        script="global.window=global;"+Path("web/js/unit-conversion.js").read_text()+"\nconsole.log(JSON.stringify("+json.dumps(prompts,ensure_ascii=False)+".map(x=>[localUnitIntent(x),localUnitBounded(x)])))"
        results=json.loads(subprocess.check_output(["node","-e",script],text=True))
        self.assertEqual(results,[[u.matches(x),u.parse(x) is not None] for x in prompts])
        self.assertFalse(u.matches("Convert 1 dollar to euros"));self.assertIsNone(u.parse("Convert 1 k to °F"))
        print(f"Exact backend/browser parity: {len(prompts)} prompts.")
    def test_unit_classifier_failure_is_distinct_from_ordinary_and_compound(self):
        chat=Path("web/js/chat.js").read_text()
        guard=chat[chat.index("function unitDecision("):chat.index("function localUnitDraft(")]
        script=r"""global.window=global;const assert=require('assert');
"""+guard+r"""
function selectExactTool(q){return q.startsWith('Integrate')?{kind:'localIntegral'}:{kind:'localUnit'};}
const combinations=[
 [undefined,()=>false],[()=>false,undefined],[7,()=>false],[()=>false,7],
 [()=>{throw Error('fixture')},()=>false],[()=>false,()=>{throw Error('fixture')}],
 [()=>({}),()=>false],[()=>false,()=>({})],[()=>false,()=>true],
];
for (const [a,b] of combinations){window.localUnitIntent=a;window.localUnitBounded=b;assert.equal(unitDecision('fixture'),null);}
window.localUnitIntent=()=>false;window.localUnitBounded=()=>false;assert.deepEqual(unitDecision('fixture'),{intent:false,bounded:false});
window.localUnitIntent=()=>true;window.localUnitBounded=()=>false;assert.equal(unitCompound('Integrate x and Convert 1 km to m'),true);assert.equal(unitCompound('Convert 1 km to m and Integrate x'),false);
window.localUnitBounded=()=>true;assert.equal(unitCompound('Integrate x'),false);
console.log('PASS unavailable/ordinary/compound classifier distinctions');
"""
        self.assertIn("PASS",subprocess.check_output(["node","-e",script],text=True))
    def test_broker_typed_scope_and_no_preview_planner_or_task_expansion(self):
        req=t.prepare(t.UNIT,EN);scope=t.TurnScope("__draft__",uid(),"General")
        self.assertIn(ANSWER,t.execute(req,scope,current=lambda:True).answer)
        self.assertEqual(t.execute(req,scope,current=lambda:True).sources,())
        for flag in ("has_project_id","has_files","has_personal_provider","has_shared_provider","has_voice","has_visual","plan","study","edit","reuse","context_consent","personalized","has_temporary_context"):
            with self.subTest(flag=flag),self.assertRaises(t.ToolRejected):t.authorize(req,replace(scope,**{flag:True}))
        for forged in (replace(req.arguments,value=F(6)),replace(req.arguments,target="ft"),replace(req.arguments,value=F(1,3)),{"source":"km","target":"mi"}):
            with self.assertRaises(t.ToolRejected):t.authorize(replace(req,arguments=forged),scope)
        with self.assertRaises(t.ToolRejected):t.bind_legacy(EN,unit_query=replace(req.arguments,value=F(99)))
        with self.assertRaises(t.ToolRejected):t.bind_legacy(EN,unit_query=req.arguments,clock_query=(False,("dubai",)))
        with patch.object(u,"solve",side_effect=AssertionError("stale conversion")),self.assertRaises(t.ToolCancelled):
            t.execute(req,scope,current=lambda:False)
        states=iter((True,False))
        with self.assertRaises(t.ToolCancelled):t.execute(req,scope,current=lambda:next(states))
        with patch.object(u,"solve",return_value="த"*3000),self.assertRaises(t.ToolRejected):t.execute(req,scope,current=lambda:True)
        with self.assertRaises(t.ToolRejected):t.prepare_preview(EN)
        self.assertIs(delegated_tasks.CAPABILITY,t.ALGEBRA)
        self.assertEqual([c["id"] for c in intent_planner.capability_projection()["capabilities"]],["local.current_clock","local.exact_algebra"])
    def test_actual_chat_pending_session_generation_and_source_refusal(self):
        from tests.test_delegated_tasks import COMMAND,OWNER,SESSION
        with TemporaryDirectory() as folder,patch("app.find_sources",side_effect=AssertionError("no web")):
            adapter=MockAdapter();adapter.reply=Mock(side_effect=AssertionError("no model"))
            chat=Chat(Path(folder)/"local.sqlite3",adapter);resolved={};q=u.parse(EN);rid=uid()
            for msg in (EN,*REFUSE[:8]):
                with self.assertRaises(AssistantUnavailable):chat.turn(msg,thread_id="__draft__",request_id=uid(),generation=0)
            result=chat.turn(EN,unit_query=q,thread_id="__draft__",request_id=rid,generation=0,resolved_thread=resolved)
            tid=resolved["id"];self.assertEqual(result[0]["requestId"],rid);self.assertIn(ANSWER,result[-1]["content"]);self.assertNotIn("sources",result[-1])
            with storage.connect(chat.database) as db:self.assertEqual(set(db.execute("SELECT client_turn,role FROM messages WHERE client_turn=?",("unit:"+rid,)).fetchall()),{("unit:"+rid,"user"),("unit:"+rid,"assistant")})
            before=chat.state.list_conversations();temp=chat.turn(TA,unit_query=u.parse(TA),thread_id="__temp__",request_id=uid(),generation=0)
            self.assertIn("98.6 °F = 37 °C",temp[-1]["content"]);self.assertEqual(chat.state.list_conversations(),before)
            actual=u.solve;active=True
            def retire(query):
                nonlocal active
                answer=actual(query);active=False;return answer
            with patch.object(u,"solve",side_effect=retire),self.assertRaises(ReplyCancelled):
                chat.turn(EN,unit_query=q,thread_id=tid,request_id=uid(),generation=0,personal_current=lambda:active)
            self.assertEqual(chat.history(tid),result)
            def lock(query):
                answer=actual(query)
                with storage.connect(chat.database) as db:db.execute("UPDATE conversations SET locked=1 WHERE id=?",(tid,))
                return answer
            with patch.object(u,"solve",side_effect=lock),self.assertRaises(AssistantUnavailable):
                chat.turn(EN,unit_query=q,thread_id=tid,request_id=uid(),generation=0)
            self.assertEqual(chat.history(tid),result)
            manager=chat.delegated_tasks;rid=uid()
            with self.assertRaises(delegated_tasks.TaskError):manager.preview("Create a separate task: "+EN,"__draft__",uid(),0,OWNER,SESSION)
            review=manager.preview(COMMAND,"__draft__",rid,0,OWNER,SESSION)
            task=manager.create(message=COMMAND,source="__draft__",request_id=rid,generation=0,epoch=review["epoch"],revision=review["sourceRevision"],digest=review["digest"],expires=review["expires"],proof=review["proof"],owner=OWNER,session=SESSION,session_current=lambda:True)
            target=task["threadId"];before=chat.history(target)
            with patch.object(u,"solve",side_effect=AssertionError("pending conversion")),self.assertRaises(AssistantUnavailable):
                chat.turn(EN,unit_query=q,thread_id=target,request_id=uid(),generation=0)
            self.assertEqual(chat.history(target),before);manager.control("cancel",task["id"],0,lambda:True)
            self.assertIn(ANSWER,chat.turn(EN,unit_query=q,thread_id=target,request_id=uid(),generation=0)[-1]["content"])
            adapter.reply.assert_not_called()
    def test_authenticated_http_strict_receipts_cross_kind_and_isolation(self):
        with TemporaryDirectory() as folder:
            adapter=MockAdapter();adapter.reply=Mock(wraps=adapter.reply)
            server=ThreadingHTTPServer(("127.0.0.1",0),partial(Quiet,chat=None,transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
            server.accounts=Accounts(Path(folder),lambda p:Chat(p,adapter));server.local_personal_keys=False
            origin=f"http://127.0.0.1:{server.server_port}";Thread(target=server.serve_forever,daemon=True).start();path=t.UNIT.endpoint
            try:
                with httpx.Client(base_url=origin,headers={"Origin":origin},trust_env=False) as a,httpx.Client(base_url=origin,headers={"Origin":origin},trust_env=False) as b:
                    payload={"message":EN,"threadId":"__draft__","requestId":uid(),"generation":0}
                    self.assertEqual(a.post(path,json=payload).status_code,401)
                    def register(c,name):
                        r=c.post("/auth/register",json={"name":name,"email":name+"@example.test","password":"Synthetic-password-123456"})
                        self.assertEqual(r.status_code,200,r.text)
                        return json.loads(c.get("/account.js").text.removeprefix("window.account=").removesuffix(";"))["sessionContext"]
                    ca,cb=register(a,"unit-a"),register(b,"unit-b")
                    self.assertEqual(a.post(path,json=payload).status_code,403)
                    a.headers["X-Oxygen-Workspace-Context"]=ca;b.headers["X-Oxygen-Workspace-Context"]=cb
                    for bad in ({**payload,"attachments":[]},{**payload,"tool":t.UNIT.id},{**payload,"generation":False},{**payload,"message":"Convert 1 oz to g"},{**payload,"threadId":"dot"},{**payload,"message":"Convert 1 kg to g "+"9"*181}):
                        self.assertEqual(a.post(path,json=bad).status_code,400,bad)
                    for raw,typ in ((json.dumps(payload)[:-1]+',"message":"Convert 2 m to cm"}',"application/json"),
                                    (json.dumps(payload).encode("utf-16"),"application/json"),
                                    (json.dumps(payload),"application/json; charset=utf-16")):
                        self.assertEqual(a.post(path,content=raw,headers={"Content-Type":typ}).status_code,400)
                    self.assertEqual(a.post(path,json=payload,headers={"Origin":"https://other.invalid"}).status_code,403)
                    self.assertEqual(a.post(path,json={**payload,"generation":99}).status_code,409)
                    r=a.post(path,json=payload);self.assertEqual(r.status_code,200,r.text);out=r.json();tid=out["threadId"]
                    self.assertIn(ANSWER,out["messages"][-1]["content"]);self.assertEqual(out["messages"][0]["requestId"],payload["requestId"])
                    self.assertNotIn("unit:"+payload["requestId"],r.text)
                    with patch.object(u,"solve",side_effect=AssertionError("no replay compute")):self.assertEqual(a.post(path,json=payload).json(),out)
                    for route,msg in (("/api/current-clock","Time in Dubai"),("/api/math-solve","Solve 2x+5=13"),("/api/math-derivative","Differentiate x^2"),("/api/math-integral","Integrate 2x"),("/api/chat","Explain basic physics")):
                        self.assertEqual(a.post(route,json={**payload,"threadId":tid,"message":msg}).status_code,409)
                        first={**payload,"requestId":uid(),"message":msg};other=a.post(route,json=first)
                        self.assertEqual(other.status_code,200,other.text)
                        self.assertEqual(a.post(path,json={**first,"message":EN}).status_code,409)
                    self.assertEqual(b.post(path,json={**payload,"threadId":tid,"requestId":uid()}).status_code,409)
                    self.assertEqual(b.post(path,json=payload,headers={"X-Oxygen-Workspace-Context":ca}).status_code,401)
                    for msg in (EN,REFUSE[0],REFUSE[17]):
                        self.assertEqual(a.post("/api/chat",json={**payload,"message":msg,"requestId":uid()}).status_code,409)
                    before=a.get("/api/conversations").json()
                    temp=a.post(path,json={**payload,"threadId":"__temp__","requestId":uid(),"message":TA})
                    self.assertEqual(temp.status_code,200,temp.text);self.assertTrue(temp.json()["temporary"])
                    self.assertEqual(a.get("/api/conversations").json(),before)
                    rid=uid()
                    with ThreadPoolExecutor(max_workers=2) as pool:
                        one=pool.submit(a.post,path,json={**payload,"requestId":rid})
                        two=pool.submit(a.post,"/api/math-integral",json={**payload,"requestId":rid,"message":"Integrate x"})
                        self.assertEqual(sorted((one.result().status_code,two.result().status_code)),[200,409])
            finally:server.shutdown();server.server_close()
            self.assertEqual(adapter.reply.call_count,1)
