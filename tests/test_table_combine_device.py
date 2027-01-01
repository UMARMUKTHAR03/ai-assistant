"""Exact private combine worker, byte limits, literal round trip and pinned endpoint."""
import hashlib
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from backend import table_device as td
from tests.test_mithi_assets import Handler


class TableCombineTests(unittest.TestCase):
    def test_exact_worker_and_existing_policy(self):
        worker=td.COMBINE_WORKER
        raw=worker.read_bytes()
        self.assertEqual((len(raw),hashlib.sha256(raw).hexdigest()),td.COMBINE_PINS[worker])
        self.assertIn(worker.relative_to(td.ROOT).as_posix()+' -text',(td.ROOT/'.gitattributes').read_text().splitlines())
        self.assertIn(td.COMBINE_URL,(td.ROOT/'web/js/table-combine-tools.js').read_text())
        expected=b'/*\n'+(td.VENDOR/'LICENSE').read_bytes()+b'\n*/\n'+(td.VENDOR/'papaparse.min.js').read_bytes()+b'\n;\n'+raw
        for method in ('GET','HEAD'):
            h=Handler(td.COMBINE_URL,method);self.assertTrue(td.handle(h));self.assertEqual(h.status,200)
            self.assertEqual(h.wfile.getvalue(),expected if method=='GET' else b'')
            for policy in ("connect-src 'none'","script-src 'none'","worker-src 'none'"):
                self.assertIn(policy,h.out['Content-Security-Policy'])
            self.assertEqual(h.out['Cache-Control'],'public, max-age=31536000, immutable')
        for method,path,headers,status in [
            ('POST',td.COMBINE_URL,{},405),('GET',td.COMBINE_URL+'?data=test',{},404),
            ('GET',td.COMBINE_URL,{'Content-Length':'2'},400),('GET',td.COMBINE_URL,{'Transfer-Encoding':'chunked'},400),
            ('GET',td.COMBINE_URL,{'Origin':'https://untrusted.invalid'},403),
            ('GET',td.COMBINE_URL,{'Sec-Fetch-Site':'cross-site'},403)]:
            h=Handler(path,method)
            for k,v in headers.items():h.headers[k]=v
            self.assertTrue(td.handle(h));self.assertEqual(h.status,status)
        with tempfile.TemporaryDirectory() as root:
            changed=Path(root)/'combine.js';changed.write_bytes(bytes([raw[0]^1])+raw[1:])
            with patch.multiple(td,COMBINE_WORKER=changed,COMBINE_PINS={changed:td.COMBINE_PINS[worker]}):
                h=Handler(td.COMBINE_URL);td.handle(h);self.assertEqual(h.status,503)

    def test_actual_worker_roundtrip_and_refusal_matrix(self):
        script=r'''
const fs=require('fs'),vm=require('vm'),assert=require('node:assert/strict'),crypto=require('node:crypto').webcrypto;
const out=[],ctx={TextEncoder,TextDecoder,ArrayBuffer,Uint8Array,crypto,postMessage:v=>out.push(v)};ctx.self=ctx;
vm.createContext(ctx);vm.runInContext(fs.readFileSync('web/vendor/papaparse-5.7.2/papaparse.min.js','utf8')+'\n;\n'+fs.readFileSync('web/table_combine_worker.js','utf8'),ctx);
const enc=s=>new TextEncoder().encode(s).buffer,dec=b=>new TextDecoder('utf8',{ignoreBOM:true}).decode(b);
const sh=b=>require('node:crypto').createHash('sha256').update(new Uint8Array(b)).digest('hex');
let id=0;
async function send(a,b,format='csv',extra={}){
 const buffers=[typeof a==='string'?enc(a):a,typeof b==='string'?enc(b):b],hashes=buffers.map(sh);
 await ctx.onmessage({data:{id:++id,action:'combine',format,buffers,...extra}});
 const r=out.pop();assert.equal(r.id,id);assert(buffers.every(b=>new Uint8Array(b).every(x=>x===0)));
 if(r.ok){assert.equal(r.data.sources[0].sha256,hashes[0]);assert.equal(r.data.sources[1].sha256,hashes[1]);assert.equal(r.data.outputSha256,sh(r.data.output));}
 return r;
}
async function good(a,b,expected,format='csv'){
 const r=await send(a,b,format);assert.equal(r.ok,true,JSON.stringify(r));assert.equal(dec(r.data.output),expected);assert.equal(r.data.verified,true);
 return r.data;
}
async function bad(a,b,format='csv',extra={}){const r=await send(a,b,format,extra);assert.equal(r.ok,false,JSON.stringify(r));assert(!r.data);}
(async()=>{
 let r=await good('name,id\n"தமிழ், ""ஒன்று""",00012\nA,-1.5\nA,-1.5\n','\ufeffname,id\r\n"multi\r\nline",""\r\n',
 '\ufeff"name","id"\r\n"தமிழ், ""ஒன்று""","00012"\r\n"A","-1.5"\r\n"A","-1.5"\r\n"multi\r\nline",""\r\n');
 assert.equal(r.rows,4);assert.equal(r.columns,2);assert.equal(r.sourceCells,12);assert.equal(r.sources[1].bom,true);assert.equal(r.sources[0].lineEnding,'LF');assert.equal(r.sources[1].lineEnding,'CRLF');
 await good('பெயர்\tமதிப்பு\r\n"செல்\t1"\t2','பெயர்\tமதிப்பு\n"\u{1F600}"\t"3,4"','\ufeff"பெயர்"\t"மதிப்பு"\r\n"செல்\t1"\t"2"\r\n"\u{1F600}"\t"3,4"\r\n','tsv');
 await good('h','"h"\r\n','\ufeff"h"\r\n');
 await good('h\n""\n','h\n0','\ufeff"h"\r\n""\r\n"0"\r\n');
 await good('a,b\n,','a,b\n"",x\n','\ufeff"a","b"\r\n"",""\r\n"","x"\r\n');
 await good('h\n<img src=x onerror=alert(1)>','h\n0','\ufeff"h"\r\n"<img src=x onerror=alert(1)>"\r\n"0"\r\n');
 for(const a of ['h\n','\ufeffh\r\n','"h"']){await good(a,'h\n1','\ufeff"h"\r\n"1"\r\n');}
 for(const a of ['h\n\n','h\r1','h\r\n1\n2','h\n"unclosed','h\nquote"mid','h\n"x" y','h\n1,2','h\n\u0000','h\n=1+1','h\n"\t=1+1"','h\n\u200b=1+1','h\n\uff1d1+1','h\n@x','h\n-foo','h\n+0001','h\n\u0085','\ufeff\ufeffh\n1','h\n'+'x'.repeat(2001),'h'.repeat(161),'h\n'+Array(2001).fill('1').join('\n'),new Uint8Array([255,255]).buffer,new ArrayBuffer(2097153),'h,h\n1,2','h,\u200b\n1,2','h,\n1,2',' =bad\n1']){
   await bad(a,'h\n2');
 }
 await bad('a,b\n1,2','b,a\n3,4');await bad('Header\n1','header\n2');await bad('h \n1','h\n2');
 await bad('h\n'+Array(1001).fill('1').join('\n'),'h\n'+Array(1000).fill('2').join('\n'));
 const h=Array.from({length:40},(_,i)=>'h'+i).join(','),row=Array(40).fill('1').join(',');
 await bad(h+'\n'+Array(500).fill(row).join('\n'),h+'\n'+Array(499).fill(row).join('\n'));
 const huge='h\n'+Array(524).fill('x'.repeat(1999)).join('\n');
 await bad(huge,huge); // raw aggregate fits, canonical quote+CRLF expansion exceeds cap
 await bad(new ArrayBuffer(1048577),new ArrayBuffer(1048576));
 await bad('h\n1','h\n2','xls');await bad('h\n1','h\n2','csv',{url:'https://example.invalid'});
 const exact=await good('h\n1','h\n1','\ufeff"h"\r\n"1"\r\n"1"\r\n');assert.equal(exact.rows,2);
 console.log('Private exact literal combination worker matrix passed.');
})().catch(e=>{console.error(e);process.exitCode=1;});
'''
        result=subprocess.run(['node','-e',script],cwd=td.ROOT,capture_output=True,text=True,timeout=45)
        self.assertEqual(result.returncode,0,result.stdout+result.stderr)
