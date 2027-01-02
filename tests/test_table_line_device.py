"""Private ordered line chart, exact pinned worker and independent output checks."""
import base64
import csv
from decimal import Decimal, ROUND_HALF_UP, localcontext
import hashlib
import io
import json
from pathlib import Path
import struct
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image
from backend import table_device as td
from tests.test_mithi_assets import Handler

CSV = ('\ufeffMonth,Revenue,Note\r\n"தமிழ், ஒன்று",-2.25,"quoted\r\ntext"\r\nFeb,+1.75,007\r\nFeb, -0.25 ,literal\r\nJan,4.5,"<img src=x onerror=alert(1)>"\r\n').encode()
TSV = ('மாதம்\tவருவாய்\nமார்ச்\t0\nஜனவரி\t0.000000\nமார்ச்\t+0\n').encode()
EN = 'Create a line chart of "Revenue" by "Month" from this CSV'
TA = 'இந்த TSV கோப்பில் "வருவாய்" மதிப்பை "மாதம்" அடிப்படையில் கோடு வரைபடமாக உருவாக்கு'


def verify_records(source, result, numeric, label, format="csv"):
    """Independent stdlib CSV and arbitrary-precision Decimal expected points."""
    text = source.decode("utf-8-sig")
    grid = list(csv.reader(io.StringIO(text, newline=""), delimiter="," if format == "csv" else "\t", strict=True))
    headers, *rows = grid
    n, l = headers.index(numeric), headers.index(label)
    assert result["version"] == 1 and result["headers"] == headers
    assert result["source"]["format"] == format and result["source"]["size"] == len(source)
    assert result["source"]["sha256"] == hashlib.sha256(source).hexdigest()
    assert result["source"]["bom"] == source.startswith(b"\xef\xbb\xbf")
    assert result["source"]["lineEnding"] == ("CRLF" if "\r\n" in text else "LF")
    assert result["source"]["finalNewline"] == text.endswith("\n")
    assert result["numericColumn"] == {"index": n+1, "name": numeric}
    assert result["labelColumn"] == {"index": l+1, "name": label}
    # Keep the independent verifier's rounding flags local to this
    # calculation. Do not contaminate subsequent legacy Decimal tests.
    with localcontext() as ctx:
        ctx.prec=60
        ctx.clear_flags()
        values = [Decimal(r[n].strip(" \t")) for r in rows]
        lo, hi = min(0, *values), max(0, *values)
        if lo == hi:
            lo, hi = Decimal(-1), Decimal(1)
        def canonical(x):
            return "0" if not x else format_decimal(x)
        def ry(v):
            return 492-int(((v-lo)*362/(hi-lo)).quantize(Decimal(1), rounding=ROUND_HALF_UP))
        def rx(i):
            return 128+int((Decimal(i*856)/(len(rows)-1)).quantize(Decimal(1), rounding=ROUND_HALF_UP))
        assert result["domain"] == {"min": canonical(lo), "max": canonical(hi)}
        assert result["zeroY"] == ry(Decimal(0))
        assert result["points"] == [{"row":i+2,"label":r[l],"raw":r[n],"value":canonical(v),"x":rx(i),"y":ry(v)}
                                    for i,(r,v) in enumerate(zip(rows,values))]

def format_decimal(x):
    text = f"{x:f}"
    return text.rstrip("0").rstrip(".") if "." in text else text


def verify_png_json(png, report, source, numeric="Revenue", label="Month", format="csv"):
    data = json.loads(report)
    assert len(report) <= 65536 and len(png) <= 2097152
    verify_records(source,data,numeric,label,format)
    chart=data["chart"]
    assert chart["kind"]=="line" and chart["order"]=="source-data-record-order" and chart["spacing"]=="ordinal"
    assert chart["aggregation"] is False and chart["dateInference"] is False
    assert (chart["width"],chart["height"])==(1024,640) and chart["plot"]=={"left":128,"right":984,"top":130,"bottom":492}
    assert chart["pngSha256"]==hashlib.sha256(png).hexdigest()
    assert png[:8]==b"\x89PNG\r\n\x1a\n" and struct.unpack(">II",png[16:24])==(1024,640)
    with Image.open(io.BytesIO(png)) as im:
        im.verify()
    with Image.open(io.BytesIO(png)) as im:
        assert im.format=="PNG" and im.size==(1024,640)
        pixels=im.convert("RGB")
        assert pixels.getpixel((5,5))==(255,255,255)
        blue=(35,101,168)
        for p in data["points"]:
            assert pixels.getpixel((p["x"],p["y"]))==blue,(p,pixels.getpixel((p["x"],p["y"])))
        # Check connecting line pixels too, not merely an unconnected scatter.
        for a,b in zip(data["points"],data["points"][1:]):
            x,y=round((a["x"]+b["x"])/2),round((a["y"]+b["y"])/2)
            assert any(pixels.getpixel((x+dx,y+dy))==blue for dx in range(-2,3) for dy in range(-2,3)),(a,b,x,y)
    return data


class TableLineTests(unittest.TestCase):
    def test_exact_asset_and_denials(self):
        raw=td.LINE_WORKER.read_bytes()
        self.assertEqual((len(raw),hashlib.sha256(raw).hexdigest()),td.LINE_PINS[td.LINE_WORKER])
        self.assertIn('web/table_line_worker.js -text',(td.ROOT/'.gitattributes').read_text().splitlines())
        self.assertIn(td.LINE_URL,(td.ROOT/'web/js/line-chart-tools.js').read_text())
        body=b'/*\n'+(td.VENDOR/'LICENSE').read_bytes()+b'\n*/\n'+(td.VENDOR/'papaparse.min.js').read_bytes()+b'\n;\n'+raw
        old=b'/*\n'+(td.VENDOR/'LICENSE').read_bytes()+b'\n*/\n'+(td.VENDOR/'papaparse.min.js').read_bytes()+b'\n;\n'+td.WORKER.read_bytes()
        self.assertEqual((len(body),hashlib.sha256(body).hexdigest()),(td.LINE_BUNDLE_BYTES,td.LINE_BUNDLE_SHA))
        for method,path,expected in [('GET',td.LINE_URL,body),('HEAD',td.LINE_URL,b''),('GET',td.URL,old)]:
            h=Handler(path,method);self.assertTrue(td.handle(h));self.assertEqual(h.status,200);self.assertEqual(h.wfile.getvalue(),expected)
            for policy in ("connect-src 'none'","script-src 'none'","worker-src 'none'"):self.assertIn(policy,h.out['Content-Security-Policy'])
            self.assertEqual(h.out['Cache-Control'],'public, max-age=31536000, immutable')
        for method,path,headers,status in [('POST',td.LINE_URL,{},405),('GET',td.LINE_URL+'?data=private',{},404),
            ('GET',td.LINE_URL,{'Content-Length':'2'},400),('GET',td.LINE_URL,{'Transfer-Encoding':'chunked'},400),
            ('GET',td.LINE_URL,{'Content-Encoding':'gzip'},400),('GET',td.LINE_URL,{'Origin':'https://untrusted.invalid'},403),
            ('GET',td.LINE_URL,{'Sec-Fetch-Site':'cross-site'},403)]:
            h=Handler(path,method)
            for k,v in headers.items():h.headers[k]=v
            self.assertTrue(td.handle(h));self.assertEqual(h.status,status)
        with tempfile.TemporaryDirectory() as tmp:
            f=Path(tmp)/'line.js';f.write_bytes(bytes([raw[0]^1])+raw[1:])
            with patch.multiple(td,LINE_WORKER=f,LINE_PINS={f:td.LINE_PINS[td.LINE_WORKER]}):
                h=Handler(td.LINE_URL);td.handle(h);self.assertEqual(h.status,503)
                h=Handler(td.URL);td.handle(h);self.assertEqual(h.wfile.getvalue(),old)
        with patch.object(td,'LINE_BUNDLE_SHA','0'*64):
            h=Handler(td.LINE_URL);td.handle(h);self.assertEqual(h.status,503)

    def test_exact_worker_lexical_numeric_matrix(self):
        script=r'''
const fs=require('fs'),vm=require('vm'),assert=require('node:assert/strict'),crypto=require('node:crypto').webcrypto;
const out=[],ctx={TextEncoder,TextDecoder,ArrayBuffer,Uint8Array,crypto,postMessage:v=>out.push(v)};ctx.self=ctx;vm.createContext(ctx);
vm.runInContext(fs.readFileSync('web/vendor/papaparse-5.7.2/papaparse.min.js','utf8')+'\n;\n'+fs.readFileSync('web/table_line_worker.js','utf8'),ctx);
let id=0;const good=[];
async function send(s,format='csv',numeric='Revenue',label='Month',extra={}){
  const buffer=typeof s==='string'?new TextEncoder().encode(s).buffer:s;
  const source=Buffer.from(buffer).toString('base64'),sha=require('node:crypto').createHash('sha256').update(Buffer.from(buffer)).digest('hex');
  await ctx.onmessage({data:{id:++id,action:'line-chart',format,numeric,label,buffer,...extra}});
  const r=out.pop();assert.equal(r.id,id);assert(new Uint8Array(buffer).every(x=>x===0));
  if(r.ok){assert.equal(r.data.source.sha256,sha);good.push({source,format,numeric,label,data:r.data});}
  return r;
}
async function yes(...args){const r=await send(...args);assert.equal(r.ok,true,JSON.stringify(r));}
async function no(...args){const r=await send(...args);assert.equal(r.ok,false,JSON.stringify(r));assert(!r.data);}
(async()=>{
  for(const a of [
    'Month,Revenue\nB,-999999999999.999999\nA,999999999999.999998\nB,0.000001',
    'Month,Revenue\nJan,-2\nFeb,-2\nJan,-2',
    'Month,Revenue\nJan,8\nFeb,8',
    'Month,Revenue\nA,0\nB,-0.000000',
    'Month,Revenue\nA,0.000001\nA,0.000002',
    'Month,Revenue\n"<b>test</b>",3\n"தமிழ் ""ஒன்று""",+4',
    'Month,Revenue\n'+Array.from({length:50},(_,i)=>'A,'+(i-25)).join('\n')
  ])await yes(a);
  await yes(new TextDecoder('utf-8',{ignoreBOM:true}).decode(Buffer.from(process.argv[1],'base64')));
  await yes(new TextDecoder('utf-8',{ignoreBOM:true}).decode(Buffer.from(process.argv[2],'base64')),'tsv','வருவாய்','மாதம்');
  const h=Array.from({length:40},(_,i)=>i===0?'Month':i===1?'Revenue':'h'+i).join(','),row=['A','1',...Array(38).fill('ok')].join(',');
  await yes(h+'\n'+Array(49).fill(row).join('\n'));await no(h+'\n'+Array(50).fill(row).join('\n'));
  for(const a of ['Month,Revenue\nA,1','Month,Revenue\nA,1\nB,','Month,Revenue\nA,1\nB,  ',
   'Month,Revenue\nA,1\nB,001','Month,Revenue\nA,1\nB,1e2','Month,Revenue\nA,1\nB,1.1234567',
   'Month,Revenue\nA,1\nB,1000000000000','Month,Revenue\nA,1\n,2','Month,Revenue\nA,1\n"\nB",2',
   'Month,Revenue\nA,1\n'+('x'.repeat(65))+',2','Month,Revenue,Revenue\nA,1,2\nB,3,4','Month,Revenue,\u200b\nA,1,x\nB,2,x',
   'Month,Revenue\nA,1\nB,2,3','Month,Revenue\nA,1\n\nB,2','Month,Revenue\nA,1\r\nB,2','Month,Revenue\nA,1\n"oops,2',
   'Month,Revenue\nA,1\nB,2\x00','Month,Revenue\nA,1\nB,2\u0085','Month,Revenue\nA,1\nB,=2+3',
   'Month,Revenue,extra\nA,1,ok\nB,2,\u200b＝1','Month,Revenue\nA,1\n@x,2','Month,Revenue\nA,1\n\u202eX,2',
   '\ufeff\ufeffMonth,Revenue\nA,1\nB,2','Month,Revenue\n'+Array(51).fill('A,1').join('\n'),
   new Uint8Array([255,255]).buffer,new ArrayBuffer(262145)])await no(a);
  const a='Month,Revenue\nA,1\nB,2';await no(a,'csv','revenue','Month');await no(a,'csv','Revenue','Revenue');
  await no(a,'xlsx');await no(a,'csv','Revenue','Month',{url:'https://example.invalid'});await no(a,'csv','Revenue','Month',{action:'analyze'});
  console.log(JSON.stringify(good));
})().catch(e=>{console.error(e);process.exitCode=1;});
'''
        proc=subprocess.run(['node','-e',script,base64.b64encode(CSV).decode(),base64.b64encode(TSV).decode()],
                            cwd=td.ROOT,capture_output=True,text=True,timeout=45)
        self.assertEqual(proc.returncode,0,proc.stdout+proc.stderr)
        results=json.loads(proc.stdout);self.assertEqual(len(results),10)
        for r in results:verify_records(base64.b64decode(r['source']),r['data'],r['numeric'],r['label'],r['format'])
