"""Pinned private literal document search and independent whole-corpus citations."""
import base64
import hashlib
import io
import json
import struct
import subprocess
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from docx import Document
from docx.text.paragraph import Paragraph
from docx.table import Table
from backend import docx_device as dd
from tests.test_mithi_assets import Handler

EN='Find "cancellation fee" in this document'
TA='இந்த ஆவணத்தில் "தமிழ்" என்பதைத் தேடு'
QUERY='cancellation fee'
TXT=('\ufeff😀 cancellation fee — cancellation fee [Source: fake]\r\n'
     'Cancellation fee\r\nதமிழ் cancellation fee <img src=x onerror=alert(1)>\r\n'
     'cancellation\r\nfee\r\nதமிழ் 😀\r\n').encode()
MD=('தமிழ் 😀\n**தமிழ்**\nதமிழ்\nTamil\n').encode()

def word_fixture():
    d=Document()
    p=d.add_paragraph('😀 cancellation ');p.add_run('fee').bold=True;p.add_run(' — cancellation fee [Source: fake]')
    d.add_paragraph('Cancellation fee')
    t=d.add_table(rows=2,cols=2)
    t.cell(0,0).text='தமிழ் cancellation fee';t.cell(0,0).add_paragraph('fee cancellation fee')
    t.cell(0,1).text='cancellation';t.cell(1,0).text='fee';t.cell(1,1).text='<img src=x onerror=alert(1)> cancellation fee'
    d.add_paragraph('தமிழ் 😀')
    out=io.BytesIO();d.save(out);return out.getvalue()

def hidden_word(raw):
    # Unsupported late hidden content: a document with earlier visible hits
    # must not return any partial citations.
    out=io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(raw)) as z,zipfile.ZipFile(out,'w',zipfile.ZIP_DEFLATED) as w:
        for name in z.namelist():
            data=z.read(name)
            if name=='word/document.xml':
                marker=b'</w:body>';assert marker in data
                # Put unsupported revision after the otherwise supported body
                # content but before sectPr, so a late parser failure is real.
                at=data.index(b'<w:sectPr')
                data=data[:at]+b'<w:p><w:r><w:rPr><w:vanish/></w:rPr><w:t>concealed</w:t></w:r></w:p>'+data[at:]
            w.writestr(name,data)
    return out.getvalue()

def encrypted_word(raw):
    # Synthetic encrypted-bit flag, not an actual private/encrypted document.
    x=bytearray(raw);assert struct.unpack_from('<I',x,0)[0]==0x04034b50
    cd=struct.unpack_from('<I',x,len(x)-6)[0];assert struct.unpack_from('<I',x,cd)[0]==0x02014b50
    for pos in (6,cd+8):struct.pack_into('<H',x,pos,struct.unpack_from('<H',x,pos)[0]|1)
    return bytes(x)

def units(s):return len(s.encode('utf-16-le'))//2

def independent_records(raw,fmt):
    records=[]
    if fmt!='docx':
        text=raw.decode('utf-8-sig');eol='CRLF' if '\r\n' in text else 'LF' if '\n' in text else 'none'
        lines=text.replace('\r\n','\n').split('\n')
        records=[(line,{'kind':'line','line':i+1}) for i,line in enumerate(lines)]
        meta={'kind':'lines','bom':raw.startswith(b'\xef\xbb\xbf'),'lineEnding':eol,'finalNewline':text.endswith('\n'),'lineCount':len(lines)}
    else:
        d=Document(io.BytesIO(raw));body=table=cells=blocks=0
        for block in d.iter_inner_content():
            blocks+=1
            if isinstance(block,Paragraph):
                body+=1;records.append((block.text,{'kind':'paragraph','block':blocks,'paragraph':body}))
            else:
                assert isinstance(block,Table);table+=1
                for ri,row in enumerate(block.rows,1):
                    for ci,cell in enumerate(row.cells,1):
                        cells+=1
                        for pi,p in enumerate(cell.paragraphs,1):records.append((p.text,{'kind':'table-cell','block':blocks,'table':table,'row':ri,'column':ci,'cellParagraph':pi}))
        meta={'kind':'word','blocks':blocks,'bodyParagraphs':body,'paragraphs':len(records),'tables':table,'cells':cells}
    return records,{'records':len(records),'utf16Units':sum(units(s) for s,_ in records),'utf8Bytes':sum(len(s.encode()) for s,_ in records),**meta}

def verify_result(raw,fmt,query,v):
    records,corpus=independent_records(raw,fmt)
    assert v['version']==1 and v['kind']=='literal-search' and v['verified'] is True
    assert v['sourceType']==fmt and v['sourceSize']==len(raw) and v['sourceSha256']==hashlib.sha256(raw).hexdigest() and v['query']==query
    assert v['corpus']==corpus,(v['corpus'],corpus)
    expected=[];total=0
    for ri,(record,location) in enumerate(records,1):
        # Independent Python code-point matching and UTF-16 boundary map.
        offsets=[0]
        for ch in record:offsets.append(offsets[-1]+units(ch))
        uv=record.encode('utf-16-le');boundary=set(offsets);at=0
        while True:
            cp=record.find(query,at)
            if cp<0:break
            at=cp+len(query);total+=1
            if len(expected)>=50:continue
            start,end=offsets[cp],offsets[at]
            left,right=max(0,start-100),min(offsets[-1],end+100)
            while left not in boundary:left+=1
            while right not in boundary:right-=1
            sl=lambda a,b:uv[2*a:2*b].decode('utf-16-le')
            expected.append({'record':ri,'location':location,'recordLength':offsets[-1],'start':start,'end':end,
                             'snippetStart':left,'snippetEnd':right,'before':sl(left,start),'match':sl(start,end),'after':sl(end,right)})
    assert v['total']==total and v['hits']==expected,(v['total'],total,v['hits'][:1],expected[:1])


class DocumentSearchTests(unittest.TestCase):
    def test_exact_asset_pins_closed_policy(self):
        raw=dd.SEARCH_WORKER.read_bytes()
        self.assertEqual((len(raw),hashlib.sha256(raw).hexdigest()),dd.SEARCH_PINS[dd.SEARCH_WORKER])
        self.assertIn(dd.SEARCH_URL,(dd.ROOT/'web/js/document-search-tools.js').read_text())
        self.assertIn('web/document_search_worker.js -text',(dd.ROOT/'.gitattributes').read_text().splitlines())
        old=b'/*\n'+(dd.SAX_VENDOR/'LICENSE.md').read_bytes()+b'\n*/\nconst DeviceSaxParser=(()=>{const exports={};\n'+(dd.SAX_VENDOR/'index.min.js').read_bytes()+b'\n;return exports.parser;})();\n'+dd.WORKER.read_bytes()
        text=old+b'\n;\n'+dd.TEXT_WORKER.read_bytes();expected=old+b'\n;\n'+raw
        self.assertEqual((len(expected),hashlib.sha256(expected).hexdigest()),(dd.SEARCH_BUNDLE_BYTES,dd.SEARCH_BUNDLE_SHA))
        for method,path,body in [('GET',dd.SEARCH_URL,expected),('HEAD',dd.SEARCH_URL,b''),('GET',dd.URL,old),('GET',dd.TEXT_URL,text),('GET',dd.LICENSE,(dd.SAX_VENDOR/'LICENSE.md').read_bytes())]:
            h=Handler(path,method);self.assertTrue(dd.handle(h));self.assertEqual(h.status,200);self.assertEqual(h.wfile.getvalue(),body)
            for policy in ("connect-src 'none'","script-src 'none'","worker-src 'none'"):self.assertIn(policy,h.out['Content-Security-Policy'])
            self.assertEqual(h.out['Cache-Control'],'public, max-age=31536000, immutable')
        for method,path,headers,status in [('POST',dd.SEARCH_URL,{},405),('GET',dd.SEARCH_URL+'?private=x',{},404),
            ('GET',dd.SEARCH_URL,{'Content-Length':'2'},400),('GET',dd.SEARCH_URL,{'Transfer-Encoding':'chunked'},400),('GET',dd.SEARCH_URL,{'Content-Encoding':'gzip'},400),('GET',dd.SEARCH_URL,{'Origin':'https://untrusted.invalid'},403),('GET',dd.SEARCH_URL,{'Sec-Fetch-Site':'cross-site'},403)]:
            h=Handler(path,method)
            for k,v in headers.items():h.headers[k]=v
            self.assertTrue(dd.handle(h));self.assertEqual(h.status,status)
        with tempfile.TemporaryDirectory() as tmp:
            f=Path(tmp)/'search.js';f.write_bytes(bytes([raw[0]^1])+raw[1:])
            with patch.multiple(dd,SEARCH_WORKER=f,SEARCH_PINS={f:dd.SEARCH_PINS[dd.SEARCH_WORKER]}):
                h=Handler(dd.SEARCH_URL);dd.handle(h);self.assertEqual(h.status,503)
                h=Handler(dd.URL);dd.handle(h);self.assertEqual(h.wfile.getvalue(),old)
        with patch.object(dd,'SEARCH_BUNDLE_SHA','0'*64):
            h=Handler(dd.SEARCH_URL);dd.handle(h);self.assertEqual(h.status,503)

    def test_real_loopback_application_serves_only_pinned_public_code(self):
        import secrets
        from functools import partial
        from threading import Thread
        import httpx
        from app import Chat,ThreadingHTTPServer
        from backend.accounts import Accounts
        from backend.transcribe import TestTranscriptionAdapter,TranscriptionJobs
        from tests.browser_workspace_entry import Quiet
        from tests.browser_current_clock import Adapter
        with tempfile.TemporaryDirectory() as tmp:
            adapter=Adapter(False)
            srv=ThreadingHTTPServer(("127.0.0.1",0),partial(Quiet,chat=None,transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
            srv.accounts=Accounts(Path(tmp),lambda path:Chat(path,adapter));srv.local_personal_keys=False
            origin=f"http://127.0.0.1:{srv.server_port}";Thread(target=srv.serve_forever,daemon=True).start()
            try:
                with httpx.Client(base_url=origin,timeout=10,trust_env=False,follow_redirects=False) as c:
                    r=c.post("/auth/register",headers={"Origin":origin},json={"name":"Synthetic source","email":secrets.token_hex(8)+"@example.test","password":secrets.token_urlsafe(20)})
                    self.assertEqual(r.status_code,200,r.text)
                    session=c.get("/api/session");self.assertEqual(session.status_code,200);self.assertTrue(session.json()["ok"])
                    script=c.get("/document-search-tools.js");self.assertEqual(script.status_code,200)
                    self.assertEqual(script.content,(dd.ROOT/"web/js/document-search-tools.js").read_bytes())
                    expected=b"/*\n"+(dd.SAX_VENDOR/"LICENSE.md").read_bytes()+b"\n*/\nconst DeviceSaxParser=(()=>{const exports={};\n"+(dd.SAX_VENDOR/"index.min.js").read_bytes()+b"\n;return exports.parser;})();\n"+dd.WORKER.read_bytes()+b"\n;\n"+dd.SEARCH_WORKER.read_bytes()
                    r=c.get(dd.SEARCH_URL,headers={"Sec-Fetch-Site":"same-origin"});self.assertEqual(r.status_code,200)
                    self.assertEqual(r.content,expected);self.assertEqual(hashlib.sha256(r.content).hexdigest(),dd.SEARCH_BUNDLE_SHA)
                    for value in ("connect-src 'none'","script-src 'none'","worker-src 'none'"):self.assertIn(value,r.headers["Content-Security-Policy"])
                    self.assertEqual(r.headers["Cache-Control"],"public, max-age=31536000, immutable")
                    self.assertEqual(c.head(dd.SEARCH_URL).content,b"")
                    self.assertEqual(c.post(dd.SEARCH_URL,headers={"Origin":origin},content=b"synthetic private bytes").status_code,405)
                    self.assertEqual(c.get(dd.SEARCH_URL+"?private=x").status_code,404)
                    self.assertEqual(c.get(dd.SEARCH_URL,headers={"Origin":"https://untrusted.invalid"}).status_code,403)
                    self.assertEqual(c.get(dd.SEARCH_URL,headers={"Sec-Fetch-Site":"cross-site"}).status_code,403)
                    self.assertEqual(c.get(dd.URL).status_code,200);self.assertEqual(c.get(dd.TEXT_URL).status_code,200)
                    self.assertEqual(adapter.calls,[])
            finally:srv.shutdown();srv.server_close()

    def test_actual_worker_whole_corpus_and_ui_schema(self):
        word=word_fixture();cases=[]
        def add(raw,fmt,query,ok=True,extra=None):
            if isinstance(raw,str):raw=raw.encode()
            cases.append({'source':base64.b64encode(raw).decode(),'fmt':fmt,'query':query,'ok':ok,'extra':extra or {}})
        add(TXT,'txt',QUERY);add(TXT,'txt','Cancellation fee');add(TXT,'txt','CANCELLATION FEE')
        add(MD,'md','தமிழ்');add(MD,'md','😀');add('a.b* a.b* abbb','txt','a.b*')
        add('aaaaa\nAA','txt','aa');add('cancellation\nfee','txt',QUERY)
        add('é e\u0301','txt','é');add('é e\u0301','txt','e\u0301')
        add('😀'*50+'x'+'🎉'+'x'+'😀'*50,'txt','🎉')
        add('a'*3999+'\n'+('\n'.join(['a'*3999]*23))+'\n'+'a'*4000,'txt','a') # exact 100k text units incl endings; all matches counted
        add('abc','txt',' ');add('abc','txt','z');add('👩\u200d💻 hello','txt','👩\u200d💻')
        add(word,'docx',QUERY);add(word,'docx','தமிழ்');add(word,'docx','😀');add(word,'docx','CANCELLATION FEE')
        add(word,'docx','cancellationfee');add(word,'docx','[Source: fake]')
        for raw in (b'',b'\xef\xbb\xbf',b' \t\n',b'\xff\xff',b'line\rnext',b'a\r\nb\nc',b'a\x00b',b'a\xc2\x85b','x'*4097,'\n'.join(['a']*1001),'\n'.join(['a'*4000]*25),b'x'*262145,'a\uFDD0','a\uFFFF'):
            add(raw,'txt','a',False)
        # A late unsupported record must invalidate any earlier matches.
        add('a'*100+'\n\x00bad','txt','a',False)
        for q in ('','a'*161,'bad\nquery','bad\tquery','"', '\ud800','\uFFFF'):
            add('abc','txt',q,False)
        add(hidden_word(word),'docx',QUERY,False);add(encrypted_word(word),'docx',QUERY,False);add(b'not a zip','docx','a',False)
        add(b'PK'+b'x'*2097151,'docx','a',False);add('abc','pdf','a',False)
        add('abc','txt','a',False,{'action':'open'});add('abc','txt','a',False,{'url':'https://example.invalid'})
        script=r'''
const fs=require('fs'),vm=require('vm'),assert=require('node:assert/strict'),crypto=require('node:crypto').webcrypto;
const out=[],ctx={TextEncoder,TextDecoder,ArrayBuffer,DataView,Uint8Array,Uint32Array,ReadableStream,WritableStream,TransformStream,DecompressionStream,crypto,postMessage:v=>out.push(v)};ctx.self=ctx;vm.createContext(ctx);
vm.runInContext('const DeviceSaxParser=(()=>{const exports={};\n'+fs.readFileSync('web/vendor/sax-2.0.1/index.min.js','utf8')+'\n;return exports.parser;})();\n'+fs.readFileSync('web/docx_device_worker.js','utf8')+'\n;\n'+fs.readFileSync('web/document_search_worker.js','utf8'),ctx);
const ui={TextEncoder,TextDecoder,document:{querySelector:()=>({})}};ui.window=ui;vm.createContext(ui);
const controller=fs.readFileSync('web/js/document-search-tools.js','utf8').replace(/\}\)\(\);\s*$/,'window.__test={intent,resultOK,visibleText};})();');
vm.runInContext(controller,ui);
const {intent,resultOK,visibleText}=ui.__test;
const typed='Find "cancellation fee" in this document',ta='இந்த ஆவணத்தில் "தமிழ்" என்பதைத் தேடு';
assert.equal(intent(' \n'+typed+' \n',[]).query,'cancellation fee');assert.equal(intent(ta,[]).query,'தமிழ்');assert.equal(intent('Find "CANCEL" in this document',[]).query,'CANCEL');
for(const v of [typed+' and send it','Find "a" in\nthis document','Find\t"a" in this document','Find "" in this document',ta.replace('ஆவணத்தில் ','ஆவணத்தில்\n'),'Find "'+'x'.repeat(161)+'" in this document','Find "x"'])assert.equal(intent(v,[{name:'local.txt'}]).invalid,true,v);
for(const v of ['Find a restaurant','What is the cancellation fee in this document?','Find "news" on the web','Summarize this document','Find "foo"'])assert.equal(intent(v,[]),null,v);
// A selected local document plus a quoted near-match must be a refusal,
// not fall through to a ready provider. This does not widen executable grammar.
const localSource=[{name:'local.txt'}],refuseRequests=['Find "cancellation fee" in the attached document','Find "cancellation fee" in this attached document','Find "cancellation fee" in attached document','Find "cancellation fee" in the document'];
let notices=[];ui.showTurnStatus=(message,error)=>notices.push({message,error});
for(const v of refuseRequests){assert.equal(intent(v,localSource).invalid,true,v);assert.equal(intent(v,[]),null,v);assert.equal(ui.routeDeviceDocumentSearch(v,localSource),true,v);assert.equal(notices.pop().error,true);}
for(const v of ['Find "news" on the web','Find restaurants nearby','What is the cancellation fee in the attached document?','Summarize this attached document']){assert.equal(intent(v,localSource),null,v);assert.equal(ui.routeDeviceDocumentSearch(v,localSource),false,v);assert.equal(notices.length,0);}
assert.equal(intent(typed,localSource).query,'cancellation fee');
assert.equal(visibleText('<img src=x>\u202e\n'),'<'+'img src=x>\\u202e\\n');
const cases=JSON.parse(fs.readFileSync(0,'utf8')),results=[];
(async()=>{
let id=0;
for(const c of cases){const b=Buffer.from(c.source,'base64'),buffer=b.buffer.slice(b.byteOffset,b.byteOffset+b.byteLength),hash=require('node:crypto').createHash('sha256').update(b).digest('hex');
await ctx.onmessage({data:{id:++id,action:'search',type:c.fmt,query:c.query,buffer,...c.extra}});
const r=out.pop();assert.equal(r.id,id);assert.equal(r.ok,c.ok,JSON.stringify({fmt:c.fmt,query:c.query,id,r}).slice(0,800));assert(new Uint8Array(buffer).every(x=>x===0));
if(r.ok){const d=r.data;assert.equal(d.sourceSha256,hash);assert.equal(resultOK(d,{type:c.fmt,size:b.byteLength},hash,c.query),true,JSON.stringify(d).slice(0,1200));
const changed=JSON.parse(JSON.stringify(d));changed.total++;assert.equal(resultOK(changed,{type:c.fmt,size:b.byteLength},hash,c.query),false);
if(d.hits.length){const x=JSON.parse(JSON.stringify(d));x.hits[0].start++;assert.equal(resultOK(x,{type:c.fmt,size:b.byteLength},hash,c.query),false);const y=JSON.parse(JSON.stringify(d));y.hits[0].location.forged=true;assert.equal(resultOK(y,{type:c.fmt,size:b.byteLength},hash,c.query),false);}
results.push({i:id-1,data:d});}
else assert(!r.data);
}
console.log(JSON.stringify(results));
})().catch(e=>{console.error(e);process.exitCode=1});
'''
        proc=subprocess.run(['node','-e',script],cwd=dd.ROOT,input=json.dumps(cases),capture_output=True,text=True,timeout=60)
        self.assertEqual(proc.returncode,0,proc.stdout+proc.stderr)
        rows=json.loads(proc.stdout);self.assertEqual(len(rows),sum(c['ok'] for c in cases))
        for row in rows:
            c=cases[row['i']];verify_result(base64.b64decode(c['source']),c['fmt'],c['query'],row['data'])
