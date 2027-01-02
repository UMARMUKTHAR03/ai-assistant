"""Exact finite polynomial samples versus an independent Fraction oracle."""
from fractions import Fraction as F
import hashlib,io,json,random,struct,subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from PIL import Image
from backend import plot_device as pd,polynomial_derivative as derivative
from tests.test_mithi_assets import Handler

EN="Plot y = 2x^2 - 3x + 1 from x = -5 to 5"
TA="வரைபடம் வரையவும்: y = x^2; x = -2 முதல் 2 வரை"
BAD=tuple("Plot y = "+expr+" from x = -2 to 2" for expr in
          ("sin(x)","x^9","x^-1","1/2x","x*x","x/y","X^2","x^2 +","(x+1)^2","1/0","1234567890123x","x\ny"))+(
          "Plot y = x^2 from x = 2 to -2","Plot y = x from x = 0 to 0",
          "Plot y = x from x = -101 to 2","Plot y = x from x = -2 to 101",
          "Plot y = x from x = 1/0 to 2","Plot y = x","Plot y = x from x = -2 to 2 and explain",
          "Plot y = "+"1"*180,"Plot y = x from x = -2 to\n2")
ORDINARY=("Plot this CSV","Explain how to plot functions","Plot a line chart from this CSV","Plot your monthly data",
          "How do I plot y = x in Python?","Create a line chart of \"Revenue\" by \"Month\" from this CSV",
          "Solve 2x+5=13","Calculate combinations: n=10,r=3","Differentiate x^2")
def node(prompts):
    script="require('./web/polynomial_plot_core.js');const fs=require('fs'); const commands=JSON.parse(fs.readFileSync(0,'utf8')); console.log(JSON.stringify(commands.map(q=>{try{const d=PlotMath.compute(q);return {intent:PlotMath.intent(q),verified:PlotMath.verify(q,d),data:d,geometry:PlotMath.geometry(d)}}catch{return {intent:PlotMath.intent(q),data:null}}})));"
    return json.loads(subprocess.check_output(["node","-e",script],input=json.dumps(prompts,ensure_ascii=False),text=True))

def expected(expression,lo,hi,tamil=False):
    source=derivative.terms(expression);coeff=[F(0)]*9
    for t in source:coeff[t.degree]+=t.coefficient
    points=[]
    for i in range(101):
        x=lo+(hi-lo)*F(i,100)
        y=sum((t.coefficient*x**t.degree for t in source),F(0))
        points.append({"index":i,"x":str(x),"y":str(y)})
    return {"version":1,"expression":expression,"tamil":tamil,"domain":{"min":str(lo),"max":str(hi)},
            "coefficients":list(map(str,coeff)),"points":points}

def geometry(data):
    lo,hi=F(data["domain"]["min"]),F(data["domain"]["max"])
    yy=[F(p["y"]) for p in data["points"]];mn,mx=min(0,*yy),max(0,*yy)
    if mn==mx:mn,mx=F(-1),F(1)
    def rounded(z):return (z+F(1,2)).numerator//(z+F(1,2)).denominator
    def x(v):return 142+rounded((v-lo)*842/(hi-lo))
    def y(v):return 490-rounded((v-mn)*358/(mx-mn))
    return {"width":1024,"height":640,"left":142,"right":984,"top":132,"bottom":490,
            "ymin":str(mn),"ymax":str(mx),"zeroX":x(F(0)) if lo<=0<=hi else None,"zeroY":y(F(0)),
            "points":[{"index":p["index"],"px":x(F(p["x"])),"py":y(F(p["y"]))} for p in data["points"]]}

def check_outputs(raw,expression,lo,hi,tamil,png,report):
    data=json.loads(report);ex=expected(expression,lo,hi,tamil);g=geometry(ex)
    assert len(report)<=131072 and len(png)<=2097152
    assert data["command"]==raw.strip() and data["commandSha256"]==hashlib.sha256(raw.strip().encode()).hexdigest()
    assert data["version"]==1 and data["sampled"] is True and "approximated, not certified" in data["note"]
    assert data["exact"]==ex and data["geometry"]==g
    assert data["png"]=={"width":1024,"height":640,"bytes":len(png),"sha256":hashlib.sha256(png).hexdigest()}
    assert png[:8]==b"\x89PNG\r\n\x1a\n" and struct.unpack(">II",png[16:24])==(1024,640)
    with Image.open(io.BytesIO(png)) as im:im.verify()
    with Image.open(io.BytesIO(png)) as im:
        assert im.format=="PNG" and im.size==(1024,640)
        px=im.convert("RGB");blue=(35,101,168)
        assert px.getpixel((4,4))==(255,255,255)
        for p in g["points"]:
            assert px.getpixel((p["px"],p["py"]))==blue,p
        for a,b in zip(g["points"],g["points"][1:]):
            x,y=round((a["px"]+b["px"])/2),round((a["py"]+b["py"])/2)
            assert any(px.getpixel((x+dx,y+dy))==blue for dx in range(-2,3) for dy in range(-2,3)),(a,b)
    return data

class PolynomialPlotTests(TestCase):
    def test_512_independent_exact_polynomial_samples(self):
        rng=random.Random(20270108)
        rows=[(EN,"2x^2 - 3x + 1",F(-5),F(5),False),(TA,"x^2",F(-2),F(2),True),
              ("Plot y = 0 from x = -1/2 to 1/2","0",F(-1,2),F(1,2),False),
              ("Plot y = (1/2)x - 1/3 from x = -1/2 to 1/2","(1/2)x - 1/3",F(-1,2),F(1,2),False)]
        for i in range(508):
            terms=[]
            for j in range(1+i%6):
                degree=(i+j*3)%9;num=rng.randrange(0,10);den=rng.choice((1,2,3,4))
                term=str(num) if not degree else str(num)+"x"+("^"+str(degree) if degree>1 else "")
                if den>1:term=(str(num)+"/"+str(den) if not degree else "("+str(num)+"/"+str(den)+")x"+("^"+str(degree) if degree>1 else ""))
                terms.append((" - " if rng.random()<.5 else " + ")+term)
            expr="".join(terms).removeprefix(" + ").removeprefix(" - ").strip()
            lo=F(rng.randrange(-12,5),rng.choice((1,2,4)));hi=lo+F(rng.randrange(1,9),rng.choice((1,2,4)))
            tamil=i%7==0
            raw=f"வரைபடம் வரையவும்: y = {expr}; x = {lo} முதல் {hi} வரை" if tamil else f"Plot y = {expr} from x = {lo} to {hi}"
            self.assertLessEqual(len(raw),180);rows.append((raw,expr,lo,hi,tamil))
        result=node([r[0] for r in rows]);self.assertEqual(len(result),512)
        for row,res in zip(rows,result):
            with self.subTest(raw=row[0]):
                ex=expected(*row[1:]);self.assertTrue(res["intent"]);self.assertTrue(res["verified"])
                self.assertEqual(res["data"],ex);self.assertEqual(res["geometry"],geometry(ex))
        print("512 trusted Fraction polynomial/geometry vectors; 51,712 exact x/y samples independently checked.")
    def test_bounds_and_ordinary_grammar(self):
        for query,result in zip((*BAD,*ORDINARY),node([*BAD,*ORDINARY])):
            self.assertEqual(result["intent"],query in BAD,query)
            self.assertEqual(pd.matches(query),result["intent"],query)
            self.assertIsNone(result["data"],query)
        self.assertTrue(pd.matches(EN));self.assertTrue(pd.matches(TA))
    def test_closed_worker_and_review(self):
        js=r"""
const fs=require('fs'),vm=require('vm'),assert=require('node:assert/strict');let out=[];
const sandbox={TextEncoder,postMessage:v=>out.push(v)};sandbox.self=sandbox;vm.createContext(sandbox);
vm.runInContext(fs.readFileSync('web/polynomial_plot_core.js','utf8')+'\n;\n'+fs.readFileSync('web/polynomial_plot_worker.js','utf8'),sandbox);
const q='Plot y = x^2 from x = -2 to 2';
sandbox.onmessage({data:{id:1,action:'plot',message:q}});assert.equal(out.length,1);assert.equal(out[0].ok,true);
assert.equal(out[0].data.points.length,101);assert.equal(sandbox.PlotMath.verify(q,out[0].data),true);
const wrong=JSON.parse(JSON.stringify(out[0].data));wrong.points[50].y='99';assert.equal(sandbox.PlotMath.verify(q,wrong),false);
const extra=JSON.parse(JSON.stringify(out[0].data));extra.points[0].name='unrelated';assert.equal(sandbox.PlotMath.verify(q,extra),false);
for(const data of [{id:1,action:'plot',message:q,extra:true},{id:1,action:'other',message:q},{id:1,action:'plot',message:'Plot y = sin(x) from x = -1 to 1'}]){
  const n=out.length;sandbox.onmessage({data});assert.equal(out.length,n+1);assert.equal(out.at(-1).ok,false);
}
"""
        subprocess.run(["node","-e",js],check=True)
    def test_immutable_assets_and_no_query_endpoint(self):
        core=pd.CORE.read_bytes();suffix=pd.WORKER.read_bytes()
        for path,body in ((pd.CORE,core),(pd.WORKER,suffix)):self.assertEqual((len(body),hashlib.sha256(body).hexdigest()),pd.PINS[path])
        bundle=core+b"\n;\n"+suffix
        self.assertEqual((len(bundle),hashlib.sha256(bundle).hexdigest()),(pd.BUNDLE_BYTES,pd.BUNDLE_SHA))
        for url,body in ((pd.CORE_URL,core),(pd.WORKER_URL,bundle)):
            for method in ("GET","HEAD"):
                h=Handler(url,method);self.assertTrue(pd.handle(h));self.assertEqual(h.status,200);self.assertEqual(h.wfile.getvalue(),body if method=="GET" else b"")
                self.assertEqual(h.out["Content-Length"],str(len(body)));self.assertEqual(h.out["Cache-Control"],"public, max-age=31536000, immutable")
                for policy in ("connect-src 'none'","script-src 'none'","worker-src 'none'"):self.assertIn(policy,h.out["Content-Security-Policy"])
            for method,path,headers,status in [("POST",url,{},405),("GET",url+"?q=local",{},404),("GET",url,{"Content-Length":"1"},400),
                 ("GET",url,{"Content-Encoding":"gzip"},400),("GET",url,{"Origin":"https://other.invalid"},403)]:
                h=Handler(path,method)
                for k,v in headers.items():h.headers[k]=v
                self.assertTrue(pd.handle(h));self.assertEqual(h.status,status)
        with patch.object(pd,"BUNDLE_SHA","0"*64):
            h=Handler(pd.WORKER_URL);pd.handle(h);self.assertEqual(h.status,503)
    def test_existing_chat_turn_refuses_explicit_plot_without_provider(self):
        from app import Chat
        from backend.assistant_state import AssistantUnavailable
        from backend.model import MockAdapter
        with TemporaryDirectory() as tmp:
            adapter=MockAdapter()
            chat=Chat(Path(tmp)/"state.db",adapter)
            with self.assertRaisesRegex(AssistantUnavailable,"private polynomial chart review"):chat.turn(EN)

if __name__=="__main__":
    import unittest
    unittest.main()
