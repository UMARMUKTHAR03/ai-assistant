"""Exact private full-row duplicate removal. Actual production worker and independent Python CSV proof."""
import base64
import csv
import hashlib
import io
import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from backend import table_device as td
from tests.test_mithi_assets import Handler

EN='Remove duplicate rows from this CSV'
TSV_EN='Remove duplicate rows from this TSV'
TA='இந்த csv கோப்பில் உள்ள ஒரே மாதிரியான வரிசைகளை நீக்கு'
TSV_TA='இந்த tsv கோப்பில் உள்ள ஒரே மாதிரியான வரிசைகளை நீக்கு'
HEADER=['id','பெயர்','note']
ROWS=[['001','தமிழ்','line\nsecond'],['001','தமிழ்','line\nsecond'],['1','தமிழ்','line\nsecond'],['001','தமிழ்','line\r\nsecond'],['2','😀',''],['2','😀',''],['2','😀',' '],['3','"quoted"','<img src=x onerror=alert(1)>'],['3','"quoted"','<img src=x onerror=alert(1)>'],['a,b','c','d'],['a','b,c','d'],['001','தமிழ்','line\nsecond'],['X','Case',''],['x','Case',''],['-1','+2','3.0']]

def encoded(header,rows,fmt='csv',bom=False,ending='\r\n',final=True,quoting=csv.QUOTE_ALL):
    out=io.StringIO(newline='');w=csv.writer(out,delimiter=',' if fmt=='csv' else '\t',lineterminator=ending,quoting=quoting);w.writerows([header,*rows]);s=out.getvalue();s=s if final else s[:-len(ending)];return (b'\xef\xbb\xbf' if bom else b'')+s.encode('utf-8')
CSV=encoded(HEADER,ROWS,bom=True)
TSV=encoded(HEADER,ROWS,'tsv',ending='\n',final=False)

def reference(raw,fmt):
    txt=raw.decode('utf-8-sig');grid=list(csv.reader(io.StringIO(txt,newline=''),delimiter=',' if fmt=='csv' else '\t',strict=True));return grid[0],grid[1:]

def verify_result(raw,fmt,v,output):
    header,rows=reference(raw,fmt);seen={};kept=[];retained=[];removed=[];before=[0]*len(header);after=[0]*len(header)
    for record,row in enumerate(rows,2):
        for i,s in enumerate(row):before[i]+=s==''
        key=tuple(row)
        if key in seen:
            orig,target=seen[key];removed.append({'sourceRecord':record,'keptSourceRecord':orig,'keptOutputRecord':target,'values':row})
        else:
            target=len(kept)+2;seen[key]=(record,target);retained.append({'sourceRecord':record,'outputRecord':target});kept.append(row)
            for i,s in enumerate(row):after[i]+=s==''
    assert v['kind']=='deduplicated' and v['version']==1 and v['verified'] and v['format']==fmt
    assert v['source']['size']==len(raw) and v['source']['sha256']==hashlib.sha256(raw).hexdigest() and v['source']['rows']==len(rows) and v['source']['bom']==raw.startswith(b'\xef\xbb\xbf')
    assert v['header']==header and v['columns']==len(header) and v['sourceCells']==(len(rows)+1)*len(header)
    assert v['retained']==retained and v['removed']==removed and v['retainedRows']==kept and v['emptyBefore']==before and v['emptyAfter']==after
    expected=encoded(header,kept,fmt,bom=True);assert output==expected and reference(output,fmt)==(header,kept)
    assert v['outputSize']==len(output) and v['outputSha256']==hashlib.sha256(output).hexdigest() and v['bom'] and v['lineEnding']=='CRLF' and v['finalNewline']
    return kept,removed

class TableDedupTests(unittest.TestCase):
    def test_exact_assets_policy_and_unchanged_existing_routes(self):
        raw=td.DEDUP_WORKER.read_bytes();self.assertEqual((len(raw),hashlib.sha256(raw).hexdigest()),td.DEDUP_PINS[td.DEDUP_WORKER]);bundle=b'/*\n'+(td.VENDOR/'LICENSE').read_bytes()+b'\n*/\n'+(td.VENDOR/'papaparse.min.js').read_bytes()+b'\n;\n'+raw
        self.assertEqual((len(bundle),hashlib.sha256(bundle).hexdigest()),(td.DEDUP_BUNDLE_BYTES,td.DEDUP_BUNDLE_SHA));self.assertIn(td.DEDUP_URL,(td.ROOT/'web/js/table-dedup-tools.js').read_text())
        h=Handler(td.DEDUP_URL);self.assertTrue(td.handle(h));self.assertEqual(h.status,200);self.assertEqual(h.wfile.getvalue(),bundle)
        csp=h.out['Content-Security-Policy'];self.assertIn("connect-src 'none'",csp);self.assertIn("worker-src 'none'",csp);self.assertNotIn('unsafe-eval',csp)
        self.assertEqual(h.out['Cache-Control'],'public, max-age=31536000, immutable')
        for url in (td.URL,td.XLSX_URL,td.COMBINE_URL,td.CONVERT_URL,td.LINE_URL):h=Handler(url);self.assertTrue(td.handle(h));self.assertEqual(h.status,200)
        for path,method,code in ((td.DEDUP_URL+'?source=secret','GET',404),(td.DEDUP_URL,'POST',405),(td.PREFIX+'dedup-incorrect.js','GET',404)):
            h=Handler(path,method);td.handle(h);self.assertEqual(h.status,code)
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'worker';p.write_bytes(b'X'+raw[1:])
            with patch.object(td,'DEDUP_WORKER',p),patch.object(td,'DEDUP_PINS',{p:td.DEDUP_PINS[td.ROOT/'web/table_dedup_worker.js']}):h=Handler(td.DEDUP_URL);td.handle(h);self.assertEqual(h.status,503)

    def test_actual_worker_literal_partition_and_ui_schema(self):
        cases=[]
        def add(raw,fmt='csv',ok=True,extra=None):cases.append({'raw':base64.b64encode(raw).decode(),'fmt':fmt,'ok':ok,'extra':extra or {}})
        add(CSV);add(TSV,'tsv');add(b'h');add(b'h\r\n""\r\n""\r\n');add(b'"h"\n"different"\n"other"');add(encoded(['h'],[['a']]*500));add(encoded([f'c{i}' for i in range(20)],[['x']*20]*499));add(encoded(HEADER,[['001','e\u0301',''],['001','é',''],['001','é',''],['001','💡','']]))
        add(encoded(['h'],[['-1'],['+2'],['2.500000'],['0'],['001'],['001']]))
        # Independently bounded complete review must reject, not truncate.
        large_review=encoded(['h'],[['\t'*2000]]*260);self.assertLessEqual(len(large_review),524288);add(large_review,ok=False)
        for raw in (b'',b'\xff',b'h,h\n1,2',b'"",h\na,b',b'h\na\r\nb\n',b'h\n\na',b'h\n"unclosed',b'h\n"a"x',b'h\na\x00',b'h\n\x01a',b'h\na,b',b'\xef\xbb\xbf\xef\xbb\xbfh\nx',b'h\na\r',b'=1\ntext',b'h\n"\t=1"',b'h\n"=2"\n"=2"',b'h\n"\xe2\x80\x8b\xef\xbc\x9d1"',b'h\n+001',b'h\n@x',b'h\n-abc',b'h\n'+b'x'*2001,b'x'*161,b'h\n'+b'a\n'*501,b'a'*524289):add(raw,ok=False)
        add(encoded([f'c{i}' for i in range(41)],[['a']*41]),ok=False);add(encoded([f'c{i}' for i in range(20)],[['x']*20]*500),ok=False);add(CSV,'xlsx',False);add(CSV,extra={'action':'combine'},ok=False);add(CSV,extra={'url':'https://example.invalid'},ok=False)
        script=r'''
const fs=require('fs'),vm=require('vm'),assert=require('node:assert/strict'),crypto=require('node:crypto').webcrypto;
const out=[],ctx={TextEncoder,TextDecoder,ArrayBuffer,Uint8Array,crypto,postMessage:v=>out.push(v)};ctx.self=ctx;vm.createContext(ctx);vm.runInContext(fs.readFileSync('web/vendor/papaparse-5.7.2/papaparse.min.js','utf8')+'\n;\n'+fs.readFileSync('web/table_dedup_worker.js','utf8'),ctx);
const ui={TextEncoder,TextDecoder,ArrayBuffer,document:{querySelector:()=>({})}};ui.window=ui;vm.createContext(ui);vm.runInContext(fs.readFileSync('web/js/table-dedup-tools.js','utf8').replace(/\}\)\(\);\s*$/,'window.__test={intent,resultOK};})();'),ui);
const selected=[{name:'local.csv'}],{intent,resultOK}=ui.__test;let notices=[];ui.showTurnStatus=(m,e)=>notices.push({m,e});
for(const [q,type] of [['Remove duplicate rows from this CSV','csv'],['Remove duplicate rows from this TSV','tsv'],['இந்த csv கோப்பில் உள்ள ஒரே மாதிரியான வரிசைகளை நீக்கு','csv'],['இந்த tsv கோப்பில் உள்ள ஒரே மாதிரியான வரிசைகளை நீக்கு','tsv']])assert.equal(intent(' \n'+q+' \n',[]).type,type,q);
for(const q of ['Remove duplicate rows from the attached CSV','Remove duplicate rows from this "CSV"','Remove duplicate rows from this CSV and upload','Remove duplicate rows from this\nCSV','Remove duplicate rows','Remove duplicates from this CSV','Delete duplicates in the attached CSV','Remove duplicates','Remove duplicate rows and summarize this CSV','Remove duplicate rows, then download the table','Remove duplicate rows by ID in this CSV','Remove duplicates from my CSV','இந்த "csv" கோப்பில் உள்ள ஒரே மாதிரியான வரிசைகளை நீக்கு']){assert.equal(intent(q,selected).invalid,true,q);assert.equal(ui.routeDeviceTableDedup(q,selected),true,q);assert.equal(notices.pop().e,true);}
for(const q of ['How do I remove duplicates?','What duplicate rows are in the CSV?','Find "news" on the web','Analyze this table','Combine these CSV files','Remove duplicates from my contacts','Remove duplicate rows from my SQL database','Remove duplicate rows from this image']){assert.equal(intent(q,selected),null,q);assert.equal(ui.routeDeviceTableDedup(q,selected),false,q);}
assert.equal(intent('Remove duplicate rows from the attached CSV',[]),null);assert.equal(intent('Remove duplicates from this CSV',[]),null);
const cases=JSON.parse(fs.readFileSync(0,'utf8')),results=[];
(async()=>{let id=0;for(const c of cases){const b=Buffer.from(c.raw,'base64'),buffer=b.buffer.slice(b.byteOffset,b.byteOffset+b.byteLength),hash=require('node:crypto').createHash('sha256').update(b).digest('hex');await ctx.onmessage({data:{id:++id,action:'dedup',format:c.fmt,buffer,...c.extra}});const r=out.pop();assert.equal(r.id,id);assert.equal(r.ok,c.ok,JSON.stringify({id,fmt:c.fmt,ok:r.ok,message:r.message,raw:c.raw.slice(0,80)}));assert(new Uint8Array(buffer).every(x=>x===0));if(!r.ok){assert(!r.data);continue;}
const d=r.data;assert.equal(resultOK(d,{type:c.fmt,size:b.byteLength},hash),true,'valid result schema '+id);const make=()=>({...JSON.parse(JSON.stringify(d)),output:d.output});
for(const change of [x=>x.emptyBefore[0]++,x=>x.source.rows++,x=>x.outputSize++,x=>x.header[0]+='fake',x=>x.retained.push({sourceRecord:999,outputRecord:999})]){const v=make();change(v);assert.equal(resultOK(v,{type:c.fmt,size:b.byteLength},hash),false);}
if(d.removed.length){const v=make();v.removed[0].keptSourceRecord=v.removed[0].sourceRecord;assert.equal(resultOK(v,{type:c.fmt,size:b.byteLength},hash),false);}
results.push({i:id-1,v:{...d,output:undefined},output:Buffer.from(d.output).toString('base64')});}
console.log(JSON.stringify(results));})().catch(e=>{console.error(e);process.exitCode=1});
'''
        proc=subprocess.run(['node','-e',script],cwd=td.ROOT,input=json.dumps(cases),capture_output=True,text=True,timeout=60);self.assertEqual(proc.returncode,0,proc.stdout+proc.stderr)
        rows=json.loads(proc.stdout);self.assertEqual(len(rows),sum(c['ok'] for c in cases))
        for r in rows:
            c=cases[r['i']];verify_result(base64.b64decode(c['raw']),c['fmt'],r['v'],base64.b64decode(r['output']))
