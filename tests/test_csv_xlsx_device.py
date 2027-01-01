"""Exact generated-only workbook worker, literal grid and ZIP32 verification."""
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
from openpyxl import load_workbook
from backend import table_device as td
from tests.test_mithi_assets import Handler

PARTS=["[Content_Types].xml","_rels/.rels","xl/workbook.xml","xl/_rels/workbook.xml.rels","xl/worksheets/sheet1.xml"]
S="{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
SPACE="{http://www.w3.org/XML/1998/namespace}space"


def verify_workbook(raw,grid):
    """Independent actual ZIP, XML and openpyxl all-text interpretation."""
    assert 22<len(raw)<=2*1024*1024
    e=struct.unpack_from('<I4H2IH',raw,len(raw)-22)
    assert e[:5]==(0x06054b50,0,0,5,5) and e[-1]==0 and e[5]+e[6]==len(raw)-22,e
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        assert z.namelist()==PARTS and z.testzip() is None and z.comment==b''
        previous=0
        for i in z.infolist():
            assert i.compress_type==zipfile.ZIP_STORED and i.flag_bits==0 and not i.extra and not i.comment
            assert i.compress_size==i.file_size and i.header_offset==previous
            header=struct.unpack_from('<I5H3I2H',raw,i.header_offset)
            assert header[0]==0x04034b50 and header[1:4]==(20,0,0) and header[6:9]==(i.CRC,i.file_size,i.file_size),header
            name_len,extra_len=header[-2:];assert extra_len==0 and raw[previous+30:previous+30+name_len]==i.filename.encode()
            previous+=30+name_len+i.file_size
        assert previous==e[6]
        sheet=z.read(PARTS[-1]);root=ET.fromstring(sheet)
        assert root.tag==S+'worksheet' and [x.tag for x in root]==[S+'sheetData']
        for i,row in enumerate(root[0],start=1):
            assert row.tag==S+'row' and row.attrib=={'r':str(i)} and len(row)==len(grid[i-1])
            for j,c in enumerate(row,start=1):
                col=chr(64+j) if j<=26 else 'A'+chr(64+j-26)
                assert c.tag==S+'c' and c.attrib=={'r':col+str(i),'t':'inlineStr'}
                assert len(c)==1 and c[0].tag==S+'is' and len(c[0])==1
                t=c[0][0];assert t.tag==S+'t' and t.attrib=={SPACE:'preserve'} and (t.text or '')==grid[i-1][j-1]
        assert len(root[0])==len(grid)
        assert b'<f>' not in sheet and b'\r' not in sheet
    w=load_workbook(io.BytesIO(raw),data_only=False,keep_links=False)
    assert w.sheetnames==['Data'] and not w._external_links
    s=w.active;assert (s.max_row,s.max_column)==(len(grid),len(grid[0]))
    assert [[c.value for c in row] for row in s.rows]==grid
    assert all(c.data_type=='s' for row in s.rows for c in row)
    w.close()


class CsvXlsxTests(unittest.TestCase):
    def test_exact_composition_asset_unchanged_other_worker_policy(self):
        raw=td.CONVERT_WORKER.read_bytes()
        self.assertEqual((len(raw),hashlib.sha256(raw).hexdigest()),td.CONVERT_PINS[td.CONVERT_WORKER])
        self.assertIn(td.CONVERT_URL,(td.ROOT/'web/js/csv-xlsx-tools.js').read_text())
        self.assertIn('web/csv_xlsx_worker.js -text',(td.ROOT/'.gitattributes').read_text().splitlines())
        expected=(b'/*\n'+(td.SAX_VENDOR/'LICENSE.md').read_bytes()+b'\n*/\nconst DeviceSaxParser=(()=>{const exports={};\n'
                  +(td.SAX_VENDOR/'index.min.js').read_bytes()+b'\n;return exports.parser;})();\n'+td.XLSX_WORKER.read_bytes()+b'\n;\n/*\n'+(td.VENDOR/'LICENSE').read_bytes()+b'\n*/\n'
                  +(td.VENDOR/'papaparse.min.js').read_bytes()+b'\n;\n'+raw)
        self.assertEqual((len(expected),hashlib.sha256(expected).hexdigest()),(td.CONVERT_BUNDLE_BYTES,td.CONVERT_BUNDLE_SHA))
        for method in ('GET','HEAD'):
            h=Handler(td.CONVERT_URL,method);self.assertTrue(td.handle(h));self.assertEqual(h.status,200)
            self.assertEqual(h.wfile.getvalue(),expected if method=='GET' else b'')
            for policy in ("connect-src 'none'","script-src 'none'","worker-src 'none'"):self.assertIn(policy,h.out['Content-Security-Policy'])
            self.assertEqual(h.out['Cache-Control'],'public, max-age=31536000, immutable')
        for method,path,headers,status in [
            ('POST',td.CONVERT_URL,{},405),('GET',td.CONVERT_URL+'?data=secret',{},404),('GET',td.CONVERT_URL,{'Content-Length':'2'},400),
            ('GET',td.CONVERT_URL,{'Transfer-Encoding':'chunked'},400),('GET',td.CONVERT_URL,{'Content-Encoding':'gzip'},400),
            ('GET',td.CONVERT_URL,{'Origin':'https://untrusted.invalid'},403),('GET',td.CONVERT_URL,{'Sec-Fetch-Site':'cross-site'},403)]:
            h=Handler(path,method)
            for k,v in headers.items():h.headers[k]=v
            self.assertTrue(td.handle(h));self.assertEqual(h.status,status)
        with tempfile.TemporaryDirectory() as tmp:
            changed=Path(tmp)/'worker.js';changed.write_bytes(bytes([raw[0]^1])+raw[1:])
            with patch.multiple(td,CONVERT_WORKER=changed,CONVERT_PINS={changed:td.CONVERT_PINS[td.CONVERT_WORKER]}):
                h=Handler(td.CONVERT_URL);td.handle(h);self.assertEqual(h.status,503)
                old=Handler(td.XLSX_URL);td.handle(old);self.assertEqual(old.status,200)
        with patch.object(td,'CONVERT_BUNDLE_SHA','0'*64):
            h=Handler(td.CONVERT_URL);td.handle(h);self.assertEqual(h.status,503)
            old=Handler(td.XLSX_URL);td.handle(old);self.assertEqual(old.status,200)


    def test_actual_pinned_worker_literal_grid_and_bounds(self):
        script=r'''
const fs=require('fs'),vm=require('vm'),assert=require('node:assert/strict'),crypto=require('node:crypto').webcrypto;
const out=[],ctx={TextEncoder,TextDecoder,ArrayBuffer,DataView,Uint8Array,Uint32Array,ReadableStream,WritableStream,DecompressionStream,crypto,postMessage:v=>out.push(v)};ctx.self=ctx;vm.createContext(ctx);
vm.runInContext('const DeviceSaxParser=(()=>{const exports={};\n'+fs.readFileSync('web/vendor/sax-2.0.1/index.min.js','utf8')+'\n;return exports.parser;})();\n'+fs.readFileSync('web/xlsx_device_worker.js','utf8')+'\n;\n'+fs.readFileSync('web/vendor/papaparse-5.7.2/papaparse.min.js','utf8')+'\n;\n'+fs.readFileSync('web/csv_xlsx_worker.js','utf8'),ctx);
const hash=b=>require('node:crypto').createHash('sha256').update(new Uint8Array(b)).digest('hex');let id=0;
async function send(s,type='csv',extra={}){
 const buffer=typeof s==='string'?new TextEncoder().encode(s).buffer:s,input=hash(buffer);
 await ctx.onmessage({data:{id:++id,action:'convert',buffer,type,...extra}});
 const r=out.pop();assert.equal(r.id,id);assert(new Uint8Array(buffer).every(x=>x===0));
 if(r.ok){assert.equal(r.sourceSha256,input);assert.equal(r.outputSha256,hash(r.output));assert.equal(r.verified,true);}
 return r;
}
async function good(s,type='csv'){const r=await send(s,type);assert.equal(r.ok,true,JSON.stringify(r));return r;}
async function bad(s,type='csv',extra={}){const r=await send(s,type,extra);assert.equal(r.ok,false,JSON.stringify(r));assert(!r.output);}
(async()=>{
 const fixture=await good('\ufeffname,value,blank\r\n"தமிழ் 😀"," 001\r\nnext & < > ",""\r\ndate,2027-01-01,12345678901234567890\r\n');
 assert.equal(fixture.range,'A1:C3');assert.equal(fixture.cells,9);assert.equal(fixture.bom,true);assert.equal(fixture.lineEnding,'CRLF');assert.equal(fixture.finalNewline,true);
 const tsv=await good('பெயர்\tஎண்\tமதிப்பு\n"செல்\t1"\t-1.25\t"அ\rஆ\nஈ"\n"\u{1F600}"\t001\t"  ""quoted""  "', 'tsv');
 assert.equal(tsv.cells,9);assert.equal(tsv.bom,false);assert.equal(tsv.finalNewline,false);
 await good('h\n""\n');await good('H,h\n1,2');await good('h\n<sheet><f>evil</f></sheet>');await good('h\n+123.456789\n-0\n0.001\n000123');
 for(const s of ['h','h\n','h\n\n','h\r1','h\r\n1\n2','h\n"unclosed','h\nquote"mid','h\n"x" y','h\n1,2','h\n\u0000','h\n\u0085','h\n\uFFFF','h\n\uFDD0','h\n=1+1','h\n"\t=1+1"','h\n\u200b=1+1','h\n\uff1d1+1','h\n@x','h\n−foo','h\n+0001','h\n_x000D_','h\n_X0041_','\ufeff\ufeffh\n1','h\n'+'x'.repeat(2001),'h'.repeat(161),'h\n'+Array(1001).fill('1').join('\n'),new Uint8Array([255,255]).buffer,new ArrayBuffer(524289),'h,h\n1,2','h,\u200b\n1,2','h,\n1,2',' =bad\n1']){
   await bad(s);
 }
 const h=Array.from({length:40},(_,i)=>'h'+i).join(','),row=Array(40).fill('1').join(',');
 const edge=await good(h+'\n'+Array(499).fill(row).join('\n'));assert.equal(edge.cells,20000);
 await bad(h+'\n'+Array(500).fill(row).join('\n'));
 await bad(Array.from({length:41},(_,i)=>'h'+i).join(',')+'\n'+Array(41).fill('1').join(','));
 const over='h\n'+Array(260).fill('&'.repeat(2000)).join('\n');assert(new TextEncoder().encode(over).length<524288);await bad(over);
 // Worksheet size 2,096,801 bytes fits alone, but five fixed ZIP parts and
 // local/central/EOCD overhead exceed 2 MiB. Final serialization must refuse.
 const finalOver='h\n'+[...Array(207).fill('&'.repeat(2000)),'&'.repeat(1775)].join('\n');
 assert(new TextEncoder().encode(finalOver).length<524288);
 const bound=await send(finalOver);assert.equal(bound.ok,false);assert.match(bound.message,/Narrow the source/);assert(!bound.output);

 await bad('h\n1','xlsx');await bad('h\n1','csv',{extra:true});
 for(const action of ['load','analyze','open-workbook','load-sheet']){const r=await send('h\n1','csv',{action});assert.equal(r.ok,false);}
 console.log(JSON.stringify({csv:Buffer.from(fixture.output).toString('base64'),tsv:Buffer.from(tsv.output).toString('base64')}));
})().catch(e=>{console.error(e);process.exitCode=1;});
'''
        result=subprocess.run(['node','-e',script],cwd=td.ROOT,capture_output=True,text=True,timeout=45)
        self.assertEqual(result.returncode,0,result.stdout+result.stderr)
        out=json.loads(result.stdout)
        verify_workbook(base64.b64decode(out['csv']),[['name','value','blank'],['தமிழ் 😀',' 001\r\nnext & < > ',''],['date','2027-01-01','12345678901234567890']])
        verify_workbook(base64.b64decode(out['tsv']),[['பெயர்','எண்','மதிப்பு'],['செல்\t1','-1.25','அ\rஆ\nஈ'],['😀','001','  "quoted"  ']])
