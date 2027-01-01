"""Exact typed Word comparison, real OOXML inputs and atomic owner scope."""
import base64
import hashlib
import io
import json
import subprocess
import unittest
from pathlib import Path
from unittest.mock import patch

from docx import Document
from backend import storage
from backend.files_gen import build_docx_from_text
from tests import test_accounts
from tests.test_docx_device import fixture as existing_fixture, variants


def fixture(revised=False, styled=False):
    d=Document()
    p=d.add_paragraph();p.add_run("English ");p.add_run("குறிப்பு").bold=styled
    d.add_paragraph("changed" if revised else "original");d.add_paragraph("")
    t=d.add_table(rows=1,cols=2)
    t.cell(0,0).text="  Amount\t42"
    t.cell(0,1).text="தமிழ் 7" if revised else "தமிழ் 5"
    d.add_paragraph("Tail\nnext")
    d.add_paragraph("\u202eunsafe\u00a0<img src=x onerror=alert(1)>")
    b=io.BytesIO();d.save(b);return b.getvalue()


def records(revised=False):
    return [["paragraph","English குறிப்பு"],["paragraph","changed" if revised else "original"],["paragraph",""],
            ["table-start",1,2],["cell-start",1,1],["cell-paragraph","  Amount\t42"],["cell-start",1,2],
            ["cell-paragraph","தமிழ் 7" if revised else "தமிழ் 5"],["table-end"],["paragraph","Tail\nnext"],
            ["paragraph","\u202eunsafe\u00a0<img src=x onerror=alert(1)>"]]


ROOT=Path(__file__).resolve().parents[1]
MIME="application/vnd.openxmlformats-officedocument.wordprocessingml.document"


class WordCompareAdapter(unittest.TestCase):
    def test_actual_workers_replay_canonical_bounds_and_exact_metadata(self):
        old,new,styled=fixture(),fixture(True,True),fixture(False,True)
        _,_,own=build_docx_from_text("Synthetic title","Heading English\n\nதமிழ் **bold**")
        hidden=dict(variants(existing_fixture()))["hidden run"]
        script=r'''
const fs=require('fs'),vm=require('vm'),assert=require('node:assert/strict'),crypto=require('crypto').webcrypto;
function worker(code){
 let output;const ctx={crypto,Uint8Array,Uint16Array,Uint32Array,ArrayBuffer,DataView,TextDecoder,TextEncoder,ReadableStream,WritableStream,TransformStream,DecompressionStream,self:{postMessage:v=>{output=JSON.parse(JSON.stringify(v))}}};
 vm.createContext(ctx);vm.runInContext(code,ctx);
 return async d=>{ctx.d=d;output=null;await vm.runInContext('self.onmessage({data:d})',ctx);return output;};
}
const word=worker('const DeviceSaxParser=(()=>{const exports={};\n'+fs.readFileSync("web/vendor/sax-2.0.1/index.min.js",'utf8')+'\n;return exports.parser;})();\n'+fs.readFileSync('web/docx_device_worker.js','utf8'));
const lcs=worker(fs.readFileSync('web/text_compare_worker.js','utf8'));
const ctx={window:{},TextEncoder};vm.createContext(ctx);vm.runInContext(fs.readFileSync('web/js/docx-compare-records.js','utf8'),ctx);
const adapter=ctx.window.docxCompareRecords;
const plain=v=>JSON.parse(JSON.stringify(v));
const raw=v=>Uint8Array.from(Buffer.from(v,'base64')).buffer;
const input=JSON.parse(fs.readFileSync(0,'utf8'));
(async()=>{
 const extracted=[];
 for(const b64 of input.files.slice(0,4)){
   const r=await word({buffer:raw(b64)});assert.equal(r.ok,true,JSON.stringify(r));extracted.push(r.result);
 }
 const hidden=await word({buffer:raw(input.files[4])});assert.equal(hidden.ok,false);
 const prep=v=>adapter.prepare(v,{size:v.size});
 const compare=async(a,b)=>{
   const sides=[prep(a),prep(b)],r=await lcs({original:sides[0].buffer,revised:sides[1].buffer});
   assert.equal(r.ok,true,JSON.stringify(r));return {combined:plain(adapter.combine(r.result,sides)),r:r.result,sides};
 };
 const x=await compare(extracted[0],extracted[1]),v=x.combined;
 assert.deepEqual(v.counts,{equal:9,removed:2,added:2});
 assert.deepEqual(v.rows.filter(r=>r.oldRecord!==null).map(r=>r.record),input.old);
 assert.deepEqual(v.rows.filter(r=>r.newRecord!==null).map(r=>r.record),input.new);
 assert.equal(v.original.sha256,input.shas[0]);assert.equal(v.revised.sha256,input.shas[1]);
 assert.notEqual(v.original.sha256,v.original.canonicalSha256);assert.equal(v.sourceDigestMatch,false);assert.equal(v.storedEqual,false);
 for(const [i,meta] of [v.original,v.revised].entries()){
   assert.equal(meta.size,input.sizes[i]);assert.equal(meta.recordCount,11);assert.equal(meta.paragraphs,7);assert.equal(meta.tables,1);assert.equal(meta.cells,2);
   const expect=Buffer.from((i?input.new:input.old).map(r=>JSON.stringify(r)).join('\n')+'\n');
   assert.equal(meta.canonicalBytes,expect.length);
   assert.equal(meta.canonicalSha256,require('crypto').createHash('sha256').update(expect).digest('hex'));
 }
 const same=(await compare(extracted[0],extracted[0])).combined;
 assert.equal(same.storedEqual,true);assert.equal(same.sourceDigestMatch,true);
 const styled=(await compare(extracted[0],extracted[2])).combined;
 assert.equal(styled.storedEqual,true);assert.equal(styled.sourceDigestMatch,false);assert.deepEqual(styled.counts,{equal:11,removed:0,added:0});
 const own=(await compare(extracted[3],extracted[3])).combined;assert(own.storedEqual&&own.sourceDigestMatch);
 const corrupt=structuredClone(x.r);corrupt.rows[0].text='["paragraph","forged"]';assert.throws(()=>adapter.combine(corrupt,x.sides),/replay/);
 const mismatch=structuredClone(x.r);mismatch.original.lineCount++;assert.throws(()=>adapter.combine(mismatch,x.sides),/metadata/);
 const flags=structuredClone(x.r);flags.byteIdentical=true;assert.throws(()=>adapter.combine(flags,x.sides),/mismatch/);
 const base={size:10,sha256:'a'.repeat(64),blocks:[{kind:'paragraph',text:'ok'}],counts:{paragraphs:1,tables:0,cells:0}};
 const limit=(blocks,counts,match)=>assert.throws(()=>prep({...base,blocks,counts}),match);
 limit([{kind:'paragraph',text:'x'.repeat(4096)}],base.counts,/4,096/);
 limit([{kind:'paragraph',text:'\u0085'}],base.counts,/Invalid/);
 limit([{kind:'paragraph',text:'ok'}],{...base.counts,paragraphs:2},/Invalid/);
 // 800 cells + 800 paragraphs + boundaries exceeds record cap despite
 // being inside original extraction's valid table/paragraph/cell limits.
 limit([{kind:'table',rows:Array.from({length:40},()=>Array.from({length:20},()=>['x']))}],{paragraphs:800,tables:1,cells:800},/1,500/);
 // Reject oversized decoded text even when each individual record fits.
 limit(Array.from({length:250},()=>({kind:'paragraph',text:'x'.repeat(401)})),{paragraphs:250,tables:0,cells:0},/text exceeds/);
 console.log('PASS actual DOCX worker → typed records → exact LCS, replay, canonical/source SHA, formatting-only distinction, bounds and tamper refusal.');
})().catch(e=>{console.error(e);process.exitCode=1});
'''
        data=[old,new,styled,own,hidden]
        r=subprocess.run(["node","-e",script],cwd=ROOT,input=json.dumps({"files":[base64.b64encode(v).decode() for v in data],
             "old":records(),"new":records(True),"shas":[hashlib.sha256(v).hexdigest() for v in data],"sizes":list(map(len,data))}),
             text=True,capture_output=True,timeout=90)
        self.assertEqual(r.returncode,0,r.stdout+r.stderr)


class WordCompareSources(unittest.TestCase):
    setUp=test_accounts.HostedTests.setUp
    client=test_accounts.HostedTests.client
    signup=test_accounts.HostedTests.signup
    def action(self,c,action,**kw):return c.post("/api/workspace",json={"action":action,**kw})
    def upload(self,c,name,raw):
        r=self.action(c,"upload",name=name,data=base64.b64encode(raw).decode());self.assertEqual(r.status_code,200,r.text)
        return {"id":r.json()["id"],"source":"generated","name":name}
    def compare(self,c,refs,include=True,**kw):return self.action(c,"docx-compare-sources",sources=refs,includeBytes=include,**kw)
    def denied(self,r):
        self.assertEqual(r.status_code,400,r.text);self.assertNotIn("sources",r.json())
    def test_ordered_pair_same_name_ownership_caps_and_cross_kind(self):
        self.signup(self.a,"WordCompareOne");self.signup(self.b,"WordCompareOther")
        old,new=fixture(),fixture(True,True)
        a=self.upload(self.a,"draft.docx",old);b=self.upload(self.a,"draft.docx",new)
        text=self.upload(self.a,"draft.txt",b"literal");foreign=self.upload(self.b,"draft.docx",new)
        for refs,values in (([a,b],[old,new]),([b,a],[new,old]),([a],[old])):
            r=self.compare(self.a,refs);self.assertEqual(r.status_code,200,r.text)
            self.assertEqual([base64.b64decode(x["data"]) for x in r.json()["sources"]],values)
            metas=self.compare(self.a,refs,False).json()["sources"]
            self.assertEqual(metas,[{"name":"draft.docx","size":len(v),"sha256":hashlib.sha256(v).hexdigest()} for v in values])
        for refs in ([a,a],[a,b,foreign],[a,foreign],[foreign,a],[a,text],[],[a,{**b,"name":"other.docx"}],[a,{**b,"source":"uploaded"}]):
            self.denied(self.compare(self.a,refs))
        self.denied(self.compare(self.b,[a,b]))
        self.denied(self.compare(self.a,[a,b],"yes"))
        self.denied(self.compare(self.a,[a,b],True,raw="not allowed"))
        self.denied(self.action(self.a,"text-compare-sources",sources=[a,b],includeBytes=True))
        with patch.object(storage,"remote_enabled",return_value=True),patch.object(storage,"REMOTE_BLOB_MAX",len(old)-1):
            self.denied(self.compare(self.a,[a,b]))
        self.assertEqual(len(self.action(self.a,"list").json()["files"]),3)
        self.assertEqual(self.action(self.a,"rename",id=b["id"],source=b["source"],name="revised.docx").status_code,200)
        self.denied(self.compare(self.a,[a,b],False))
        renamed={**b,"name":"revised.docx"}
        self.assertEqual(self.compare(self.a,[a,renamed],False).status_code,200)
        self.assertEqual(self.action(self.a,"delete",**a).status_code,200)
        self.denied(self.compare(self.a,[renamed,a]))
    def test_pending_bound_and_locked_pair_denies_all_bytes(self):
        self.signup(self.a,"WordCompareLock")
        a=self.upload(self.a,"original.docx",fixture())
        # A plain genuine app-authored document is valid on the ordinary legacy
        # chat parser; document reader and legacy extraction remain separate.
        _,_,raw=build_docx_from_text("Synthetic title","Original English\n\nதமிழ்")
        reply=self.a.post("/api/attachments",headers={"X-File-Name":"revision.docx","X-Chat-Upload":"1"},content=raw)
        self.assertEqual(reply.status_code,200,reply.text);attach=reply.json()
        b={"id":attach["blobId"],"source":"uploaded","name":"revision.docx"}
        self.denied(self.compare(self.a,[a,b]))
        sent=self.a.post("/api/chat",json={"threadId":"__draft__","message":"Inspect synthetic notes","attachments":[attach]})
        self.assertEqual(sent.status_code,200,sent.text);cid=sent.json()["threadId"]
        self.assertEqual(self.compare(self.a,[a,b],False).status_code,200)
        project=self.a.post("/api/conversations",json={"action":"project-create","name":"Independent"}).json()["projects"][0]["id"]
        self.assertEqual(self.action(self.a,"project-file-add",projectId=project,source="uploaded",id=b["id"]).status_code,200)
        self.assertEqual(self.a.post("/api/conversations",json={"action":"lock","id":cid,"locked":True}).status_code,200)
        self.assertEqual(self.action(self.a,"project-file-download",projectId=project,source="uploaded",id=b["id"]).status_code,200)
        self.denied(self.compare(self.a,[a,b]));self.denied(self.compare(self.a,[b,a],False))

if __name__=="__main__":unittest.main()
