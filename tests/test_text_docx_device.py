"""Generated-only Word artifact: exact package pins and independent literal verification."""
import base64,hashlib,io,json,struct,subprocess,tempfile,unittest,zipfile
from pathlib import Path
from unittest.mock import patch
import xml.etree.ElementTree as ET
from docx import Document
from backend import docx_device as dd
from tests.test_mithi_assets import Handler

PARTS=['[Content_Types].xml','_rels/.rels','word/document.xml']
S='{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'
C='{http://schemas.openxmlformats.org/package/2006/content-types}'
R='{http://schemas.openxmlformats.org/package/2006/relationships}'
SPACE='{http://www.w3.org/XML/1998/namespace}space'
O='http://schemas.openxmlformats.org/officeDocument/2006/relationships'
MIME='application/vnd.openxmlformats-officedocument.wordprocessingml.document'


def verify_document(raw,lines):
    """Independent ZIP32/CRC/XML exact layout and real python-docx paragraph reader."""
    assert 22<len(raw)<=2097152
    e=struct.unpack_from('<I4H2IH',raw,len(raw)-22)
    assert e[:5]==(0x06054b50,0,0,3,3) and e[-1]==0 and e[5]+e[6]==len(raw)-22,e
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        assert z.namelist()==PARTS and z.testzip() is None and not z.comment
        previous=0;central=e[6]
        for i in z.infolist():
            assert i.compress_type==zipfile.ZIP_STORED and i.flag_bits==0 and not i.extra and not i.comment
            assert i.compress_size==i.file_size and i.header_offset==previous and i.date_time==(1980,1,1,0,0,0)
            h=struct.unpack_from('<I5H3I2H',raw,previous)
            assert h[:6]==(0x04034b50,20,0,0,0,33) and h[6:9]==(i.CRC,i.file_size,i.file_size),h
            nl,xl=h[-2:];assert xl==0 and raw[previous+30:previous+30+nl]==i.filename.encode()
            ch=struct.unpack_from('<I6H3I5H2I',raw,central)
            assert ch[0]==0x02014b50 and ch[1:7]==(20,20,0,0,0,33) and ch[7:10]==(i.CRC,i.file_size,i.file_size) and ch[10:15]==(nl,0,0,0,0) and ch[15:]==(0,previous),ch
            assert raw[central+46:central+46+nl]==i.filename.encode()
            previous+=30+nl+i.file_size;central+=46+nl
        assert previous==e[6] and central==len(raw)-22
        types=ET.fromstring(z.read(PARTS[0]));assert types.tag==C+'Types' and len(types)==2
        assert types[0].tag==C+'Default' and types[0].attrib=={'Extension':'rels','ContentType':'application/vnd.openxmlformats-package.relationships+xml'}
        assert types[1].tag==C+'Override' and types[1].attrib=={'PartName':'/word/document.xml','ContentType':MIME+'.main+xml'}
        rel=ET.fromstring(z.read(PARTS[1]));assert rel.tag==R+'Relationships' and len(rel)==1 and rel[0].tag==R+'Relationship' and rel[0].attrib=={'Id':'rId1','Type':O+'/officeDocument','Target':'word/document.xml'}
        root=ET.fromstring(z.read(PARTS[2]));assert root.tag==S+'document' and not root.attrib and len(root)==1 and root[0].tag==S+'body'
        assert len(root[0])==len(lines)
        for p,line in zip(root[0],lines):
            assert p.tag==S+'p' and not p.attrib
            if not line:assert len(p)==0;continue
            assert len(p)==1 and p[0].tag==S+'r' and not p[0].attrib
            stored=''
            for n in p[0]:
                assert len(n)==0
                if n.tag==S+'tab':assert not n.attrib and not n.text;stored+='\t'
                else:assert n.tag==S+'t' and n.attrib=={SPACE:'preserve'};stored+=n.text or ''
            assert stored==line,(stored,line)
    doc=Document(io.BytesIO(raw));assert [p.text for p in doc.paragraphs]==lines and not doc.tables


class TextDocxTests(unittest.TestCase):
    def test_exact_bundle_static_policy_old_route_unchanged(self):
        suffix=dd.TEXT_WORKER.read_bytes();self.assertEqual((len(suffix),hashlib.sha256(suffix).hexdigest()),dd.TEXT_PINS[dd.TEXT_WORKER]);self.assertIn(dd.TEXT_URL,(dd.ROOT/'web/js/text-docx-tools.js').read_text());self.assertIn('web/text_docx_worker.js -text',(dd.ROOT/'.gitattributes').read_text().splitlines())
        old=b'/*\n'+(dd.SAX_VENDOR/'LICENSE.md').read_bytes()+b'\n*/\nconst DeviceSaxParser=(()=>{const exports={};\n'+(dd.SAX_VENDOR/'index.min.js').read_bytes()+b'\n;return exports.parser;})();\n'+dd.WORKER.read_bytes()
        expected=old+b'\n;\n'+suffix;self.assertEqual((len(expected),hashlib.sha256(expected).hexdigest()),(dd.TEXT_BUNDLE_BYTES,dd.TEXT_BUNDLE_SHA))
        for method,path,body in [('GET',dd.TEXT_URL,expected),('HEAD',dd.TEXT_URL,b''),('GET',dd.URL,old),('GET',dd.LICENSE,(dd.SAX_VENDOR/'LICENSE.md').read_bytes())]:
            h=Handler(path,method);self.assertTrue(dd.handle(h));self.assertEqual(h.status,200);self.assertEqual(h.wfile.getvalue(),body)
            for policy in ("connect-src 'none'","script-src 'none'","worker-src 'none'"):self.assertIn(policy,h.out['Content-Security-Policy'])
            self.assertEqual(h.out['Cache-Control'],'public, max-age=31536000, immutable')
        for method,path,headers,status in [('POST',dd.TEXT_URL,{},405),('GET',dd.TEXT_URL+'?data=private',{},404),('GET',dd.TEXT_URL,{'Content-Length':'2'},400),('GET',dd.TEXT_URL,{'Transfer-Encoding':'chunked'},400),('GET',dd.TEXT_URL,{'Content-Encoding':'gzip'},400),('GET',dd.TEXT_URL,{'Origin':'https://untrusted.invalid'},403),('GET',dd.TEXT_URL,{'Sec-Fetch-Site':'cross-site'},403)]:
            h=Handler(path,method)
            for k,v in headers.items():h.headers[k]=v
            self.assertTrue(dd.handle(h));self.assertEqual(h.status,status)
        with tempfile.TemporaryDirectory() as temp:
            p=Path(temp)/'worker.js';p.write_bytes(bytes([suffix[0]^1])+suffix[1:])
            with patch.multiple(dd,TEXT_WORKER=p,TEXT_PINS={p:dd.TEXT_PINS[dd.TEXT_WORKER]}):
                h=Handler(dd.TEXT_URL);dd.handle(h);self.assertEqual(h.status,503);h=Handler(dd.URL);dd.handle(h);self.assertEqual(h.wfile.getvalue(),old)
        with patch.object(dd,'TEXT_BUNDLE_SHA','0'*64):
            h=Handler(dd.TEXT_URL);dd.handle(h);self.assertEqual(h.status,503);h=Handler(dd.URL);dd.handle(h);self.assertEqual(h.status,200)

    def test_actual_fixed_worker_literal_and_bounds(self):
        script=r'''
const fs=require('fs'),vm=require('vm'),assert=require('node:assert/strict'),crypto=require('node:crypto').webcrypto;
const out=[],ctx={TextEncoder,TextDecoder,ArrayBuffer,DataView,Uint8Array,Uint32Array,ReadableStream,WritableStream,TransformStream,DecompressionStream,crypto,postMessage:v=>out.push(v)};ctx.self=ctx;vm.createContext(ctx);
vm.runInContext('const DeviceSaxParser=(()=>{const exports={};\n'+fs.readFileSync('web/vendor/sax-2.0.1/index.min.js','utf8')+'\n;return exports.parser;})();\n'+fs.readFileSync('web/docx_device_worker.js','utf8')+'\n;\n'+fs.readFileSync('web/text_docx_worker.js','utf8'),ctx);
let id=0;const hash=b=>require('node:crypto').createHash('sha256').update(Buffer.from(b)).digest('hex');
async function send(s,type='txt',extra={}){const buffer=typeof s==='string'?new TextEncoder().encode(s).buffer:s,input=hash(buffer);await ctx.onmessage({data:{id:++id,action:'convert',buffer,type,...extra}});const v=out.pop();assert.equal(v.id,id);assert(new Uint8Array(buffer).every(x=>x===0));if(v.ok){assert.equal(v.sourceSha256,input);assert.equal(v.outputSha256,hash(v.output));assert.equal(v.verified,true);}return v;}
async function good(s,type='txt'){const v=await send(s,type);assert.equal(v.ok,true,JSON.stringify(v));return v;}
async function bad(s,type='txt',extra={}){const v=await send(s,type,extra);assert.equal(v.ok,false,JSON.stringify(v));assert(!v.output);}
(async()=>{
 const source='\ufeff  # Heading **literal**  \r\n\r\nதமிழ்\tالعربية\t日本語 😀\r\n<x>&"\' [link](https://example.invalid) \r\n \t  \r\n';const a=await good(source);assert.equal(a.bom,true);assert.equal(a.lineEnding,'CRLF');assert.equal(a.finalNewline,true);assert.equal(a.paragraphs,6);assert.equal(a.tabs,3);assert.deepEqual(Array.from(a.lines),['  # Heading **literal**  ','','தமிழ்\tالعربية\t日本語 😀','<x>&"\' [link](https://example.invalid) ',' \t  ','']);
 const b=await good('```\n# Heading\n\t**  00** & < > ]]>'+'\n\u202eabc\u200d\nA\u0301','md');assert.equal(b.bom,false);assert.equal(b.lineEnding,'LF');assert.equal(b.finalNewline,false);assert.equal(b.paragraphs,5);
 const same=await good(source);assert.equal(a.outputSha256,same.outputSha256);assert(Buffer.from(a.output).equals(Buffer.from(same.output)));
 assert.equal((await good('x')).lineEnding,'none');assert.equal((await good('\ufeff\ufeffT')).lines[0],'\ufeffT');
 const maxLine=await good('&'.repeat(4096));assert.equal(maxLine.lines[0].length,4096);
 const maxPara=await good(Array(1000).fill('a').join('\n'));assert.equal(maxPara.paragraphs,1000);
 const maxText=Array(25).fill('x'.repeat(3999)).join('\n')+'x';assert.equal(maxText.length,100000);await good(maxText);
 const maxTabs=Array(4).fill('x'+'\t'.repeat(4000)).join('\n');assert.equal((await good(maxTabs)).tabs,16000);
 for(const s of ['', ' \t\n','\u200b','a\r1','a\r\nb\nc','\ufeff','x\x00','x\u0085','x\uFFFF','x\uFDD0','x\u{1FFFE}',new Uint8Array([0xff,0xff]).buffer,new Uint8Array([0xed,0xa0,0x80]).buffer,new ArrayBuffer(262145),'x'.repeat(4097),Array(1001).fill('x').join('\n'),maxText+'x',maxTabs+'\t'])await bad(s);
 await bad('x','docx');await bad('x','txt',{extra:1});await bad('x','txt',{action:'read'});await bad('x','txt',{action:'open'});
 console.log(JSON.stringify({a:Buffer.from(a.output).toString('base64'),b:Buffer.from(b.output).toString('base64')}));
})().catch(e=>{console.error(e);process.exitCode=1});
'''
        result=subprocess.run(['node','-e',script],cwd=dd.ROOT,capture_output=True,text=True,timeout=45);self.assertEqual(result.returncode,0,result.stdout+result.stderr);out=json.loads(result.stdout)
        verify_document(base64.b64decode(out['a']),['  # Heading **literal**  ','','தமிழ்\tالعربية\t日本語 😀','<x>&"\' [link](https://example.invalid) ',' \t  ',''])
        verify_document(base64.b64decode(out['b']),['```','# Heading','\t**  00** & < > ]]>','\u202eabc\u200d','A\u0301'])
