"""Generated-only outline PPTX: exact package, editable text, closed pinned worker."""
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
import xml.etree.ElementTree as ET
from pptx import Presentation
from backend import pptx_device as pd
from tests.test_mithi_assets import Handler

P="{http://schemas.openxmlformats.org/presentationml/2006/main}"
A="{http://schemas.openxmlformats.org/drawingml/2006/main}"
R="{http://schemas.openxmlformats.org/package/2006/relationships}"
C="{http://schemas.openxmlformats.org/package/2006/content-types}"
O="http://schemas.openxmlformats.org/officeDocument/2006/relationships"
XML_SPACE="{http://www.w3.org/XML/1998/namespace}space"
MIME="application/vnd.openxmlformats-officedocument.presentationml.presentation"
TITLE_BOX=(365760,365760,11460480,1280160)
BODY_BOX=(365760,1783080,11460480,4709160)
BASE=["[Content_Types].xml","_rels/.rels","ppt/presentation.xml","ppt/_rels/presentation.xml.rels",
      "ppt/slideMasters/slideMaster1.xml","ppt/slideMasters/_rels/slideMaster1.xml.rels",
      "ppt/slideLayouts/slideLayout1.xml","ppt/slideLayouts/_rels/slideLayout1.xml.rels","ppt/theme/theme1.xml"]
EN="Convert this outline to PowerPoint"
TA="இந்த குறிப்புக் கோப்பை PowerPoint ஆக மாற்று"
SLIDES=[
    ("  தமிழ் மற்றும் English — சோதனை  ",["  First line with **literal** spaces  ","தமிழ் மொழி ஒரு அழகான மொழி","<img src=x onerror=alert(1)> & literal","","مرحبا 日本語 हिन्दी",""]),
    ("Only title",[]),
    ("Final",["## Heading remains literal","  00 **text** [link](https://example.invalid)  ",""]),
]
MD_SLIDES=[("Slide α",["  literal  ","தமிழ் 😀","## heading"]),("Final",[" A\u0301 ",""])]
RENDER_SLIDES=[
    ("  தமிழ் மற்றும் English — சோதனை  ",["  First line with **literal** spaces  ","தமிழ் மொழி ஒரு அழகான மொழி",'<xml> & "quotes" [link](https://example.invalid)',"","مرحبا 日本語 हिन्दी",""]),
    ("W"*60,["W"*72 for _ in range(6)]),("界"*60,["界"*72 for _ in range(6)]),
    ("மிகவும் அழகான தமிழ் உரையின் நீண்ட தலைப்பு "+"அ"*10,["தமிழ் மொழி முக்கியமானது. "*2+"அ"*16 for _ in range(6)]),("Only title",[]),
]

def source(slides,ending="\n",bom=False):
    return (("\ufeff" if bom else "")+ending.join(line for t,b in slides for line in ["# "+t,*b])).encode()

TXT=source(SLIDES,"\r\n",True)
MD=source(MD_SLIDES)

def verify_deck(raw,slides):
    """Independent ZIP32 header/CRC/graph/XML + installed python-pptx reader."""
    assert 22<len(raw)<=524288
    parts=BASE+[n for i in range(1,len(slides)+1) for n in (f"ppt/slides/slide{i}.xml",f"ppt/slides/_rels/slide{i}.xml.rels")]
    e=struct.unpack_from("<I4H2IH",raw,len(raw)-22)
    assert e[:5]==(0x06054b50,0,0,len(parts),len(parts)) and e[-1]==0 and e[5]+e[6]==len(raw)-22
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        assert z.namelist()==parts and z.testzip() is None and not z.comment
        previous=0;central=e[6];nodes={}
        for i in z.infolist():
            assert i.compress_type==0 and i.flag_bits==0 and not i.extra and not i.comment
            assert i.compress_size==i.file_size and i.header_offset==previous and i.date_time==(1980,1,1,0,0,0)
            h=struct.unpack_from("<I5H3I2H",raw,previous)
            assert h[:6]==(0x04034b50,20,0,0,0,33) and h[6:9]==(i.CRC,i.file_size,i.file_size)
            nl,xl=h[-2:];assert xl==0 and raw[previous+30:previous+30+nl]==i.filename.encode()
            ch=struct.unpack_from("<I6H3I5H2I",raw,central)
            assert ch[0]==0x02014b50 and ch[1:7]==(20,20,0,0,0,33) and ch[7:10]==(i.CRC,i.file_size,i.file_size)
            assert ch[10:15]==(nl,0,0,0,0) and ch[15:]==(0,previous)
            assert raw[central+46:central+46+nl]==i.filename.encode()
            previous+=30+nl+i.file_size;central+=46+nl
            nodes[i.filename]=ET.fromstring(z.read(i.filename))
            assert not any(v.tag.split("}")[-1] in {"hlinkClick","hlinkMouseOver","fld","pic","graphicFrame","oleObj","extLst"} for v in nodes[i.filename].iter())
        assert previous==e[6] and central==len(raw)-22
        # Exactly the inert typed graph; no metadata, notes part, images,
        # templates, external URI or hyperlink relation in generated package.
        def rels(name,expected):
            n=nodes[name];assert n.tag==R+"Relationships" and not n.attrib
            assert all(x.tag==R+"Relationship" and len(x)==0 for x in n)
            assert [x.attrib for x in n]==[{"Id":i,"Type":O+"/"+typ,"Target":target} for i,typ,target in expected]
        rels("_rels/.rels",[("rId1","officeDocument","ppt/presentation.xml")])
        rels("ppt/_rels/presentation.xml.rels",[("rId1","slideMaster","slideMasters/slideMaster1.xml")]+[(f"rId{i+1}","slide",f"slides/slide{i}.xml") for i in range(1,len(slides)+1)])
        rels("ppt/slideMasters/_rels/slideMaster1.xml.rels",[("rId1","slideLayout","../slideLayouts/slideLayout1.xml"),("rId2","theme","../theme/theme1.xml")])
        rels("ppt/slideLayouts/_rels/slideLayout1.xml.rels",[("rId1","slideMaster","../slideMasters/slideMaster1.xml")])
        types=nodes["[Content_Types].xml"];assert types.tag==C+"Types" and not types.attrib
        assert [x.attrib for x in types[:2]]==[{"Extension":"rels","ContentType":"application/vnd.openxmlformats-package.relationships+xml"},{"Extension":"xml","ContentType":"application/xml"}]
        expected_types=[("ppt/presentation.xml","presentationml.presentation.main+xml"),("ppt/slideMasters/slideMaster1.xml","presentationml.slideMaster+xml"),("ppt/slideLayouts/slideLayout1.xml","presentationml.slideLayout+xml"),("ppt/theme/theme1.xml","theme+xml")]+[(f"ppt/slides/slide{i}.xml","presentationml.slide+xml") for i in range(1,len(slides)+1)]
        assert all(v.tag==C+"Override" for v in types[2:])
        assert [x.attrib for x in types[2:]]==[{"PartName":"/"+n,"ContentType":"application/vnd.openxmlformats-officedocument."+t} for n,t in expected_types]
        pres=nodes["ppt/presentation.xml"];assert pres.tag==P+"presentation"
        assert pres.find(P+"sldSz").attrib=={"cx":"12192000","cy":"6858000"}
        rid="{"+O+"}id"
        assert [x.attrib for x in pres.find(P+"sldIdLst")]==[{"id":str(255+i),rid:f"rId{i+1}"} for i in range(1,len(slides)+1)]
        for n in ("ppt/slideMasters/slideMaster1.xml","ppt/slideLayouts/slideLayout1.xml"):
            tree=nodes[n].find(P+"cSld").find(P+"spTree");assert [t.tag for t in tree]==[P+"nvGrpSpPr",P+"grpSpPr"]
            assert not list(nodes[n].iter(A+"t"))
        for i,(title,body) in enumerate(slides,1):
            rels(f"ppt/slides/_rels/slide{i}.xml.rels",[("rId1","slideLayout","../slideLayouts/slideLayout1.xml")])
            root=nodes[f"ppt/slides/slide{i}.xml"];assert root.tag==P+"sld" and not root.attrib
            tree=root.find(P+"cSld").find(P+"spTree");expected=[([title],TITLE_BOX,"Title",2600)]+([(body,BODY_BOX,"Body",1800)] if body else [])
            assert [x.tag for x in tree]==[P+"nvGrpSpPr",P+"grpSpPr"]+[P+"sp"]*len(expected)
            for j,(shape,(lines,(x,y,w,h),name,size)) in enumerate(zip(tree[2:],expected),2):
                nv=shape.find(P+"nvSpPr");assert nv.find(P+"cNvPr").attrib=={"id":str(j),"name":name}
                assert nv.find(P+"cNvSpPr").attrib=={"txBox":"1"} and not len(nv.find(P+"nvPr"))
                xf=shape.find(P+"spPr").find(A+"xfrm")
                assert xf.find(A+"off").attrib=={"x":str(x),"y":str(y)} and xf.find(A+"ext").attrib=={"cx":str(w),"cy":str(h)}
                tx=shape.find(P+"txBody");assert tx[0].attrib=={"wrap":"square","anchor":"t","lIns":"91440","rIns":"91440","tIns":"45720","bIns":"45720"}
                assert tx[0].find(A+"noAutofit") is not None and tx[1].tag==A+"lstStyle"
                assert len(tx[2:])==len(lines)
                for para,line in zip(tx[2:],lines):
                    assert para.tag==A+"p" and para[0].tag==A+"pPr" and para[-1].tag==A+"endParaRPr" and para[-1].attrib["sz"]==str(size)
                    if not line:assert len(para)==2
                    else:
                        assert len(para)==3 and para[1].tag==A+"r" and para[1][0].tag==A+"rPr" and para[1][0].attrib["sz"]==str(size)
                        assert para[1][1].tag==A+"t" and para[1][1].attrib=={XML_SPACE:"preserve"} and para[1][1].text==line
    # python-pptx must expose actual editable non-placeholder text boxes.
    deck=Presentation(io.BytesIO(raw))
    assert (deck.slide_width,deck.slide_height)==(12192000,6858000)
    assert len(deck.slide_masters)==1 and len(deck.slide_layouts)==1 and len(deck.slides)==len(slides)
    for slide,(title,body) in zip(deck.slides,slides):
        exp=[([title],TITLE_BOX)]+([(body,BODY_BOX)] if body else [])
        assert len(slide.shapes)==len(exp)
        for shape,(lines,box) in zip(slide.shapes,exp):
            assert shape.has_text_frame and not shape.is_placeholder
            assert (shape.left,shape.top,shape.width,shape.height)==box
            assert [p.text for p in shape.text_frame.paragraphs]==lines


class OutlinePptxTests(unittest.TestCase):
    def test_pinned_asset_and_denials(self):
        raw=pd.OUTLINE_WORKER.read_bytes()
        self.assertEqual((len(raw),hashlib.sha256(raw).hexdigest()),pd.OUTLINE_PINS[pd.OUTLINE_WORKER])
        self.assertIn("web/outline_pptx_worker.js -text",(pd.ROOT/".gitattributes").read_text().splitlines())
        self.assertIn(pd.OUTLINE_URL,(pd.ROOT/"web/js/outline-pptx-tools.js").read_text())
        old=b"/*\n"+(pd.SAX_VENDOR/"LICENSE.md").read_bytes()+b"\n*/\nconst DeviceSaxParser=(()=>{const exports={};\n"+(pd.SAX_VENDOR/"index.min.js").read_bytes()+b"\n;return exports.parser;})();\n"+pd.WORKER.read_bytes()
        expected=old+b"\n;\n"+raw
        self.assertEqual((len(expected),hashlib.sha256(expected).hexdigest()),(pd.OUTLINE_BUNDLE_BYTES,pd.OUTLINE_BUNDLE_SHA))
        for method,path,body in [("GET",pd.OUTLINE_URL,expected),("HEAD",pd.OUTLINE_URL,b""),("GET",pd.URL,old),("GET",pd.LICENSE,(pd.SAX_VENDOR/"LICENSE.md").read_bytes())]:
            h=Handler(path,method);self.assertTrue(pd.handle(h));self.assertEqual(h.status,200);self.assertEqual(h.wfile.getvalue(),body)
            for policy in ("connect-src 'none'","script-src 'none'","worker-src 'none'"):self.assertIn(policy,h.out["Content-Security-Policy"])
            self.assertEqual(h.out["Cache-Control"],"public, max-age=31536000, immutable")
        for method,path,headers,status in [("POST",pd.OUTLINE_URL,{},405),("GET",pd.OUTLINE_URL+"?private=x",{},404),("GET",pd.OUTLINE_URL,{"Content-Length":"2"},400),("GET",pd.OUTLINE_URL,{"Transfer-Encoding":"chunked"},400),("GET",pd.OUTLINE_URL,{"Content-Encoding":"gzip"},400),("GET",pd.OUTLINE_URL,{"Origin":"https://untrusted.invalid"},403),("GET",pd.OUTLINE_URL,{"Sec-Fetch-Site":"cross-site"},403)]:
            h=Handler(path,method)
            for k,v in headers.items():h.headers[k]=v
            self.assertTrue(pd.handle(h));self.assertEqual(h.status,status)
        with tempfile.TemporaryDirectory() as tmp:
            f=Path(tmp)/"outline.js";f.write_bytes(bytes([raw[0]^1])+raw[1:])
            with patch.multiple(pd,OUTLINE_WORKER=f,OUTLINE_PINS={f:pd.OUTLINE_PINS[pd.OUTLINE_WORKER]}):
                h=Handler(pd.OUTLINE_URL);pd.handle(h);self.assertEqual(h.status,503)
                h=Handler(pd.URL);pd.handle(h);self.assertEqual(h.wfile.getvalue(),old)
        with patch.object(pd,"OUTLINE_BUNDLE_SHA","0"*64):
            h=Handler(pd.OUTLINE_URL);pd.handle(h);self.assertEqual(h.status,503)

    def test_actual_worker_literal_bounds_and_generated_graph(self):
        script=r'''
const fs=require('fs'),vm=require('vm'),assert=require('node:assert/strict'),crypto=require('node:crypto').webcrypto;
const out=[],ctx={TextEncoder,TextDecoder,ArrayBuffer,DataView,Uint8Array,Uint32Array,ReadableStream,WritableStream,TransformStream,DecompressionStream,crypto,postMessage:v=>out.push(v)};ctx.self=ctx;vm.createContext(ctx);
vm.runInContext('const DeviceSaxParser=(()=>{const exports={};\n'+fs.readFileSync('web/vendor/sax-2.0.1/index.min.js','utf8')+'\n;return exports.parser;})();\n'+fs.readFileSync('web/pptx_device_worker.js','utf8')+'\n;\n'+fs.readFileSync('web/outline_pptx_worker.js','utf8'),ctx);
let id=0;const good=[],sh=b=>require('node:crypto').createHash('sha256').update(Buffer.from(b)).digest('hex');
async function send(s,type='txt',extra={}){
 const buffer=typeof s==='string'?new TextEncoder().encode(s).buffer:s,sourceSize=buffer.byteLength,input=sh(buffer),source=Buffer.from(buffer).toString('base64');
 await ctx.onmessage({data:{id:++id,action:'convert',buffer,type,...extra}});
 const r=out.pop();assert.equal(r.id,id);assert(new Uint8Array(buffer).every(x=>x===0));
 if(r.ok){assert.equal(r.verified,true);assert.equal(r.sourceSize,sourceSize);assert.equal(r.sourceSha256,input);assert.equal(r.outputSha256,sh(r.output));assert.equal(r.outputSize,r.output.byteLength);good.push({source,type,meta:{bom:r.bom,lineEnding:r.lineEnding,finalNewline:r.finalNewline},slides:r.slides,output:Buffer.from(r.output).toString('base64')});}
 return r;
}
async function yes(...args){const r=await send(...args);assert.equal(r.ok,true,JSON.stringify(r));return r;}
async function no(...args){const r=await send(...args);assert.equal(r.ok,false,JSON.stringify(r));assert(!r.output);}
(async()=>{
 const from=s=>new TextDecoder('utf-8',{ignoreBOM:true}).decode(Buffer.from(s,'base64'));
 const a=await yes(from(process.argv[1]));assert.equal(a.bom,true);assert.equal(a.lineEnding,'CRLF');assert.equal(a.finalNewline,true);
 const b=await yes(from(process.argv[2]),'md');assert.equal(b.bom,false);assert.equal(b.lineEnding,'LF');
 const c=await yes(from(process.argv[3]),'md');assert.equal(c.slides.length,5);
 const same=await yes(from(process.argv[1]));assert.equal(a.outputSha256,same.outputSha256);
 await yes('# Only title');await yes('# Only title\n');await yes('#  Title spaces  \n ## indented\n## literal\n\n');
 const max=Array.from({length:12},(_,i)=>'# '+('界'.repeat(60))+'\n'+Array(6).fill('&'.repeat(72)).join('\n')).join('\n');
 const d=await yes(max);assert.equal(d.slides.length,12);assert.equal(d.paragraphs,84);assert.equal(d.shapes,24);
 await yes('# Tamil தமிழ்\nA\u0301 ZWJ\u200d ZWNJ\u200c 😀');
 for(const s of ['', '   ','Preamble\n# Valid','\n# Valid','#','#Title','# ', '# \u200b','# t\n#', '# t\n#No', '# t\n# ',
  '# '+'x'.repeat(61),'# t\n'+'x'.repeat(73),'# t\n'+Array(7).fill('body').join('\n'),Array(13).fill('# x').join('\n'),
  '# t\n'+Array(6).fill('body').join('\n')+'\n','# t\rbody','# t\r\na\nb','# t\n\ttext','# t\n\u0000','# t\n\u0085',
  '# t\n\u2028','# t\n\u2029','# t\n\u202e','# t\n\u200b','# t\n\uFEFF','# t\n\uFFFE','# t\n\uFDD0','# t\n\u{1FFFE}',
  '\uFEFF\uFEFF# t',new Uint8Array([255,255]).buffer,new Uint8Array([0xed,0xa0,0x80]).buffer,new ArrayBuffer(32769)])await no(s);
 await no('# title','pptx');await no('# title','txt',{action:'read'});await no('# title','txt',{url:'https://example.invalid'});
 console.log(JSON.stringify(good));
})().catch(e=>{console.error(e);process.exitCode=1;});
'''
        proc=subprocess.run(["node","-e",script,*[base64.b64encode(x).decode() for x in (TXT,MD,source(RENDER_SLIDES))]],cwd=pd.ROOT,capture_output=True,text=True,timeout=50)
        self.assertEqual(proc.returncode,0,proc.stdout+proc.stderr)
        rows=json.loads(proc.stdout);self.assertEqual(len(rows),9)
        for r in rows:
            slides=[(s["title"],s["body"]) for s in r["slides"]]
            reconstructed=source(slides,"\r\n" if r["meta"]["lineEnding"]=="CRLF" else "\n",r["meta"]["bom"])
            self.assertEqual(reconstructed,base64.b64decode(r["source"]))
            verify_deck(base64.b64decode(r["output"]),slides)
        self.assertEqual([(v["title"],v["body"]) for v in rows[0]["slides"]],SLIDES)
        self.assertEqual([(v["title"],v["body"]) for v in rows[1]["slides"]],MD_SLIDES)
        self.assertEqual([(v["title"],v["body"]) for v in rows[2]["slides"]],RENDER_SLIDES)
