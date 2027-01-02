"""Exact PDF controller equivalence, closed assets, synthetic parser-contract tests.
Actual PDF.js parsing and UI are separately required in browser_pdf_literal_search.
"""
import base64
import hashlib
import io
import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from pypdf import PdfReader,PdfWriter
from pypdf.generic import NameObject,DictionaryObject,DecodedStreamObject,RectangleObject
from backend import pdf_device as pd
from tests.test_mithi_assets import Handler
from tests.test_document_search_device import units

QUERY='cancellation fee'
PAGES=['cancellation fee [Page 99] cancellation fee [Source: fake]', '', 'cancellation', 'fee cancellation fee <img src=x onerror=alert(1)>']

def generated_pdf(pages, *, bad_geometry=False, encrypted=None, page_width=612, font_size=12):
    """Actual minimal benign PDF with known ASCII selectable text per physical page."""
    writer=PdfWriter()
    for i,text in enumerate(pages):
        page=writer.add_blank_page(page_width,792)
        if bad_geometry and i==len(pages)-1:page.mediabox=RectangleObject((0,0,100001,100001))
        if not text:continue
        font=DictionaryObject({NameObject('/Type'):NameObject('/Font'),NameObject('/Subtype'):NameObject('/Type1'),NameObject('/BaseFont'):NameObject('/Helvetica')})
        page[NameObject('/Resources')]=DictionaryObject({NameObject('/Font'):DictionaryObject({NameObject('/F1'):writer._add_object(font)})})
        escaped=text.encode('ascii').replace(b'\\',b'\\\\').replace(b'(',b'\\(').replace(b')',b'\\)')
        stream=DecodedStreamObject();stream.set_data(f'BT /F1 {font_size} Tf 20 700 Td ('.encode()+escaped+b') Tj ET')
        page[NameObject('/Contents')]=writer._add_object(stream)
    if encrypted is not None:writer.encrypt(encrypted,owner_password='synthetic-owner')
    out=io.BytesIO();writer.write(out);return out.getvalue()

def unicode_pdf(text='தமிழ் 😀 தமிழ்'):
    """Actual benign PDF ToUnicode stored text, not a rendered-glyph claim."""
    mapping={c:32 if c==' ' else 33+i for i,c in enumerate(dict.fromkeys(text))}
    assert len(set(mapping.values()))==len(mapping) and max(mapping.values())<127
    writer=PdfWriter();page=writer.add_blank_page(612,792);cmap=DecodedStreamObject()
    pairs='\n'.join(f'<{v:02x}> <{c.encode("utf-16-be").hex()}>' for c,v in mapping.items())
    content=f"""/CIDInit /ProcSet findresource begin
12 dict begin
begincmap
/CIDSystemInfo << /Registry (Adobe) /Ordering (UCS) /Supplement 0 >> def
/CMapName /FixtureUnicode def
/CMapType 2 def
1 begincodespacerange
<00> <FF>
endcodespacerange
{len(mapping)} beginbfchar
{pairs}
endbfchar
endcmap
CMapName currentdict /CMap defineresource pop
end
end"""
    cmap.set_data(content.encode('ascii'))
    font=DictionaryObject({NameObject('/Type'):NameObject('/Font'),NameObject('/Subtype'):NameObject('/Type1'),NameObject('/BaseFont'):NameObject('/Helvetica'),NameObject('/Encoding'):NameObject('/WinAnsiEncoding'),NameObject('/ToUnicode'):writer._add_object(cmap)})
    page[NameObject('/Resources')]=DictionaryObject({NameObject('/Font'):DictionaryObject({NameObject('/F1'):writer._add_object(font)})})
    stream=DecodedStreamObject();stream.set_data(b'BT /F1 12 Tf 20 700 Td <'+bytes(mapping[c] for c in text).hex().encode()+b'> Tj ET');page[NameObject('/Contents')]=writer._add_object(stream)
    out=io.BytesIO();writer.write(out);raw=out.getvalue();assert PdfReader(io.BytesIO(raw)).pages[0].extract_text()==text
    return raw


def pdf_result(raw,records,query,v):
    """Independent Python literal matches from exact expected extracted page texts."""
    assert v['version']==1 and v['kind']=='literal-search' and v['verified'] is True
    assert v['sourceType']=='pdf' and v['sourceSize']==len(raw) and v['sourceSha256']==hashlib.sha256(raw).hexdigest() and v['query']==query
    pages=[];searched=0;budget=0;u=b=hits_total=0;hits=[]
    for n,text in enumerate(records,1):
        has=bool(text.strip());length=units(text);size=len(text.encode('utf-8'))
        pages.append({'page':n,'utf16Units':length,'utf8Bytes':size,'hasText':has})
        budget+=len(('[Page %d]\n'%n))+ (2 if n>1 else 0) + length
        if not has:budget+=len('[No selectable text on this page.]');continue
        searched+=1;u+=length;b+=size
        offsets=[0]
        for ch in text:offsets.append(offsets[-1]+units(ch))
        uv=text.encode('utf-16-le');boundary=set(offsets);at=0
        while True:
            cp=text.find(query,at)
            if cp<0:break
            at=cp+len(query);hits_total+=1
            if len(hits)>=50:continue
            start,end=offsets[cp],offsets[at];left,right=max(0,start-100),min(length,end+100)
            while left not in boundary:left+=1
            while right not in boundary:right-=1
            sl=lambda a,b:uv[2*a:2*b].decode('utf-16-le')
            hits.append({'record':n,'location':{'kind':'page','page':n},'recordLength':length,'start':start,'end':end,'snippetStart':left,'snippetEnd':right,'before':sl(left,start),'match':sl(start,end),'after':sl(end,right)})
    assert v['corpus']=={'kind':'pages','records':len(records),'utf16Units':u,'utf8Bytes':b,'searchedPages':searched,'budgetUnits':budget,'pages':pages},(v['corpus'],pages)
    assert v['total']==hits_total and v['hits']==hits,(v['total'],hits_total,v['hits'],hits)


class PDFLiteralSearchTests(unittest.TestCase):
    def test_equivalent_exact_parser_source_and_immutable_old_route(self):
        old=pd.WORKER.read_bytes();new=pd.SEARCH_WORKER.read_bytes()
        self.assertEqual(len(old),8006);self.assertEqual(hashlib.sha256(old).hexdigest(),'5fe8d736c550cc8b427b96464a6c7a1f6aa999f971c132e22c0d7fa8381f5d4e')
        self.assertEqual(len(new),pd.SEARCH_BYTES);self.assertEqual(hashlib.sha256(new).hexdigest(),pd.SEARCH_SHA)
        # Byte-identical import/constants/resources/container validation; same
        # actual parser creation, flags, permissions and nested cleanup.
        self.assertEqual(old.split(b'function result(payload)')[0],new.split(b'// Separate structured literal-page result projection.')[0])
        def section(s,a,b):return s[s.index(a):s.index(b,s.index(a))+len(b)]
        for start,end in ((b'function result(payload)',b'    try{'),(b'        const BinaryDataFactory=await resources();',b'fail(\'unsupported\');'),(b'            const stream=page.streamTextContent',b'reader.releaseLock();page.cleanup();}')):
            self.assertEqual(section(old,start,end),section(new,start,end))
        for key in (b'pdf.getDocument(',b'doc.getPage(',b'page.streamTextContent(',b'new pdf.PDFWorker(',b'new Worker('):self.assertEqual(new.count(key),1)
        self.assertEqual(pd.LOCK['version'],'6.5.438');self.assertEqual(pd.LOCK['license'],'Apache-2.0')
        self.assertIn(pd.SEARCH_URL,(pd.ROOT/'web/js/document-search-tools.js').read_text())
        self.assertIn('web/pdf_literal_search_worker.mjs -text',(pd.ROOT/'.gitattributes').read_text())
        with patch.object(pd,'available',return_value=True):
            oldh=Handler(pd.PREFIX+'extract-worker.mjs');pd.handle(oldh);self.assertEqual(oldh.status,200);self.assertEqual(oldh.wfile.getvalue(),old)
            h=Handler(pd.SEARCH_URL);pd.handle(h);self.assertEqual(h.status,200);self.assertEqual(h.wfile.getvalue(),new)
            self.assertEqual(h.out['Content-Security-Policy'],oldh.out['Content-Security-Policy']);self.assertEqual(h.out['Cache-Control'],'public, max-age=31536000, immutable')
            for path,method,code in ((pd.SEARCH_URL+'?file=abc','GET',404),(pd.SEARCH_URL,'POST',405),(pd.PREFIX+'literal-search-fake.mjs','GET',404)):
                h=Handler(path,method);pd.handle(h);self.assertEqual(h.status,code)
            with tempfile.TemporaryDirectory() as tmp:
                altered=Path(tmp)/'worker.mjs';altered.write_bytes(b'X'+new[1:])
                with patch.object(pd,'SEARCH_WORKER',altered):
                    h=Handler(pd.SEARCH_URL);pd.handle(h);self.assertEqual(h.status,503)

    def test_controller_contract_and_page_schema_doubles(self):
        # No pretend parser or layout proof: controlled PDF.js protocol doubles
        # exercise exact production controller orchestration and output limits.
        # Actual real parser assets / CSP / generated PDF proof in browser module.
        raw=generated_pdf(PAGES);self.assertEqual(len(PdfReader(io.BytesIO(raw)).pages),4)
        cases=[]
        def add(records,q=QUERY,ok=True,extra=None,code=None):cases.append({'records':records,'q':q,'ok':ok,'extra':extra or {},'code':code})
        add(PAGES);add(PAGES,'[Page 99]');add(PAGES,'[Page 1]');add(PAGES,'No selectable text');add(PAGES,'CANCELLATION FEE');add(['a'*85],'a');add(['😀 தமிழ் 😀','', 'தமிழ்'], 'தமிழ்');add(['😀'*50+'x🎉x'+'😀'*50],'🎉')
        add(['cancellation','fee']);add(['',''],ok=False,code='no_text');add([' ', '\n'],ok=False,code='no_text');add(['A']*21,ok=False,code='range')
        add(['a'*15991],q='a',ok=False,code='unsupported');add(['a'*15940,'a'],q='a',ok=False,code='unsupported');add(['a'*15929,' ' * 40],q='a',ok=False,code='unsupported')
        add(PAGES,ok=False,extra={'wrongPage':2},code='unsupported');add(PAGES,ok=False,extra={'badGeometry':4},code='unsupported');add(PAGES,ok=False,extra={'lateError':4},code='unsupported');add(PAGES,ok=False,extra={'overItems':4},code='unsupported');add(PAGES,ok=False,extra={'resourceExceeded':4},code='unsupported');add(PAGES,ok=False,extra={'encrypted':True},code='encrypted');add(PAGES,ok=False,extra={'extraKey':True},code='range')
        script=r'''
const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm'),crypto=require('node:crypto').webcrypto;
const input=JSON.parse(fs.readFileSync(0,'utf8')),raw=Buffer.from(input.raw,'base64');
const src=fs.readFileSync('web/pdf_literal_search_worker.mjs','utf8').replace("import * as pdf from './pdf.min.mjs';",'').replace('import.meta.url',"'http://127.0.0.1/pdf-device/controller.mjs'");
// Stub only resources and PDF.js protocol for pure contract tests. Exact
// unchanged resources and parser body are independently source-compared.
const ui={TextEncoder,TextDecoder,document:{querySelector:()=>({})}};ui.window=ui;vm.createContext(ui);
vm.runInContext(fs.readFileSync('web/js/document-search-tools.js','utf8').replace(/\}\)\(\);\s*$/,'window.__test={resultOK,intent};})();'),ui);
// Refusal-only PDF contextual wording with a selected local PDF: never
// let a quoted local near-match slip into a ready provider, never broaden
// actual executable document grammar or claim generic web/semantic Q&A.
const selectedPdf=[{name:'local.pdf'}],selectedTxt=[{name:'local.txt'}];let notices=[];ui.showTurnStatus=(message,error)=>notices.push({message,error});
for(const q of ['Find "cancellation fee" in this PDF','Find "cancellation fee" in the attached PDF','Find "cancellation fee" in this attached PDF','Find "cancellation fee" in attached PDF']){
  assert.equal(ui.__test.intent(q,selectedPdf).invalid,true,q);assert.equal(ui.__test.intent(q,[]),null,q);assert.equal(ui.__test.intent(q,selectedTxt),null,q);
  assert.equal(ui.routeDeviceDocumentSearch(q,selectedPdf),true,q);assert.equal(notices.pop().error,true);
}
for(const q of ['What is the cancellation fee in this PDF?','Summarize the attached PDF','Find "news" on the web','Find restaurants nearby']){
  assert.equal(ui.__test.intent(q,selectedPdf),null,q);assert.equal(ui.routeDeviceDocumentSearch(q,selectedPdf),false,q);assert.equal(notices.length,0);
}
assert.equal(ui.__test.intent('Find "cancellation fee" in this document',selectedPdf).query,'cancellation fee');
(async()=>{const result=[];for(const c of input.cases){let output=[],docs=0,pages=[],cleanup=0,terminated=0;const factory=class{static budgetExceeded=false};
const ctx={TextEncoder,TextDecoder,ArrayBuffer,Uint8Array,URL,crypto,Worker:class{addEventListener(){}terminate(){terminated++}},close(){},postMessage:r=>output.push(r)};ctx.self=ctx;
ctx.pdf={version:'6.5.438',PDFWorker:class{destroy(){}},getDocument(opts){docs++;assert.equal(opts.stopAtErrors,true);assert.equal(opts.disableAutoFetch,true);assert.equal(opts.useWorkerFetch,false);assert.equal(opts.enableXfa,false);assert.equal(opts.useWasm,false);assert.equal(opts.disableFontFace,true);assert.equal(opts.disableRange,true);assert.equal(opts.disableStream,true);assert.equal(opts.useSystemFonts,false);assert.equal(opts.maxImageSize,0);assert.equal(opts.BinaryDataFactory,factory);
return {promise:Promise.resolve({numPages:c.records.length,isPureXfa:false,getPermissions:async()=>c.extra.encrypted?[1]:null,getPage:async n=>{pages.push(n);return {pageNumber:c.extra.wrongPage===n?99:n,view:[0,0,c.extra.badGeometry===n?100001:612,792],cleanup(){cleanup++},streamTextContent(flags){assert.equal(flags.includeMarkedContent,false);let first=true;return {getReader(){return {async read(){if(c.extra.lateError===n)throw Error('parser error');if(c.extra.resourceExceeded===n)factory.budgetExceeded=true;if(!first)return {done:true};first=false;return {done:false,value:{items:c.extra.overItems===n?Array.from({length:100001},()=>({str:''})):c.records[n-1]?[{str:c.records[n-1],hasEOL:false}]:[]}}},async cancel(){},releaseLock(){}}}}}}}})};}};
vm.createContext(ctx);vm.runInContext(src+"\nresources=async()=>globalThis.factory;",Object.assign(ctx,{factory}));
let buffer=raw.buffer.slice(raw.byteOffset,raw.byteOffset+raw.byteLength);await ctx.onmessage({data:{id:1,action:'search',type:'pdf',query:c.q,buffer,...(c.extra.extraKey?{unknown:true}:{})}});
const r=output[0];assert.equal(output.length,1);assert.equal(r.ok,c.ok,JSON.stringify({c:c.extra,q:c.q,r,records:c.records.length}));assert(new Uint8Array(buffer).every(x=>x===0));
if(!c.ok){assert.equal(r.code,c.code,JSON.stringify(c.extra));assert.equal(r.data,undefined);if(docs)assert.equal(terminated,1);continue;}
assert.equal(docs,1);assert.equal(terminated,1);assert.equal(cleanup,c.records.length);assert.deepEqual(pages,c.records.map((_,i)=>i+1));
const d=r.data,hash=require('node:crypto').createHash('sha256').update(raw).digest('hex');assert.equal(ui.__test.resultOK(d,{type:'pdf',size:raw.length},hash,c.q),true);
for(const edit of [x=>x.corpus.budgetUnits++,x=>x.corpus.pages[0].page++,x=>x.corpus.searchedPages++,x=>x.corpus.records++,x=>x.corpus.pages[0].utf16Units++]){const x=JSON.parse(JSON.stringify(d));edit(x);assert.equal(ui.__test.resultOK(x,{type:'pdf',size:raw.length},hash,c.q),false);}
if(d.hits.length){const x=JSON.parse(JSON.stringify(d));x.hits[0].location.page++;assert.equal(ui.__test.resultOK(x,{type:'pdf',size:raw.length},hash,c.q),false);}
result.push(d);
}console.log(JSON.stringify(result));})().catch(e=>{console.error(e);process.exitCode=1});
'''
        result=subprocess.run(['node','-e',script],cwd=pd.ROOT,input=json.dumps({'raw':base64.b64encode(raw).decode(),'cases':cases}),capture_output=True,text=True,timeout=60)
        self.assertEqual(result.returncode,0,result.stdout+result.stderr)
        rows=json.loads(result.stdout);self.assertEqual(len(rows),sum(c['ok'] for c in cases))
        for c,v in zip((c for c in cases if c['ok']),rows):pdf_result(raw,c['records'],c['q'],v)
