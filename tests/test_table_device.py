"""Pinned device parser, bounded exact arithmetic and saved-source authority."""
import base64
import hashlib
import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from backend import table_device as td
from tests.test_mithi_assets import Handler
from tests import test_accounts


class TableDeviceAssetsTests(unittest.TestCase):
    def test_pinned_full_notice_and_worker_policy(self):
        for path,(size,digest) in td.PINS.items():
            raw=path.read_bytes()
            self.assertEqual((len(raw),hashlib.sha256(raw).hexdigest()),(size,digest))
        self.assertIn(td.PREFIX,(td.ROOT/'web/js/table-tools.js').read_text())
        # The three pinned bytes must not be converted to CRLF by a Windows checkout.
        attrs=(td.ROOT/'.gitattributes').read_text().splitlines()
        for path in td.PINS:self.assertIn(path.relative_to(td.ROOT).as_posix()+' -text',attrs)
        for method in ('GET','HEAD'):
            h=Handler(td.URL,method);self.assertTrue(td.handle(h));self.assertEqual(h.status,200)
            for policy in ("connect-src 'none'","script-src 'none'","worker-src 'none'"):
                self.assertIn(policy,h.out['Content-Security-Policy'])
            self.assertEqual(h.out['Cache-Control'],'public, max-age=31536000, immutable')
            lic=(td.VENDOR/'LICENSE').read_bytes()
            expected=b'/*\n'+lic+b'\n*/\n'+(td.VENDOR/'papaparse.min.js').read_bytes()+b'\n;\n'+td.WORKER.read_bytes()
            self.assertEqual(h.wfile.getvalue(),expected if method=='GET' else b'')
        h=Handler(td.PREFIX+'LICENSE');td.handle(h);self.assertEqual(h.status,200);self.assertEqual(h.wfile.getvalue(),lic)
    def test_body_origin_query_and_tamper_denials(self):
        for method,path,headers,status in [
            ('POST',td.URL,{},405),('GET',td.URL+'?table=secret',{},404),
            ('GET',td.URL,{'Content-Length':'2'},400),('GET',td.URL,{'Transfer-Encoding':'chunked'},400),
            ('GET',td.URL,{'Content-Encoding':'gzip'},400),('GET',td.URL,{'Origin':'https://untrusted.invalid'},403),
            ('GET',td.URL,{'Sec-Fetch-Site':'cross-site'},403),('GET',td.PREFIX+'unlisted.js',{},404)]:
            h=Handler(path,method)
            for k,v in headers.items():h.headers[k]=v
            self.assertTrue(td.handle(h));self.assertEqual(h.status,status,(path,headers))
        # Actual same-length changed bytes in each independently pinned file.
        for target in td.PINS:
            with tempfile.TemporaryDirectory() as directory:
                root=Path(directory);vendor=root/'vendor';vendor.mkdir();worker=root/'worker.js'
                mapped={td.WORKER:worker,td.VENDOR/'papaparse.min.js':vendor/'papaparse.min.js',td.VENDOR/'LICENSE':vendor/'LICENSE'}
                pins={mapped[original]:pin for original,pin in td.PINS.items()}
                for original,dest in mapped.items():
                    raw=original.read_bytes()
                    dest.write_bytes(bytes([raw[0]^1])+raw[1:] if original==target else raw)
                with patch.multiple(td,WORKER=worker,VENDOR=vendor,PINS=pins):
                    h=Handler(td.URL);td.handle(h);self.assertEqual(h.status,503)


class TableDeviceWorkerTests(unittest.TestCase):
    def test_actual_pinned_worker_fixture_matrix(self):
        # Same exact public bundle executed in a classic worker-like VM with
        # no require/network/DOM. Real engine and PNG covered in browser test.
        script=r'''
const fs=require('fs'),vm=require('vm'),assert=require('node:assert/strict');
const out=[];const ctx={TextEncoder,TextDecoder,ArrayBuffer,Uint8Array,postMessage:v=>out.push(JSON.parse(JSON.stringify(v)))};ctx.self=ctx;
vm.createContext(ctx);vm.runInContext(fs.readFileSync('web/vendor/papaparse-5.7.2/papaparse.min.js','utf8')+'\n;\n'+fs.readFileSync('web/table_device_worker.js','utf8'),ctx);
let id=0;
function send(data){ctx.onmessage({data:{id:++id,...data}});const r=out.pop();assert.equal(r.id,id);return r;}
const load=(v,delimiter=',')=>send({action:'load',buffer:typeof v==='string'?new TextEncoder().encode(v).buffer:v,delimiter});
const calc=(numeric=1,category=0)=>send({action:'analyze',numeric,category});
function good(v,cols=1,group=0,delimiter=','){const l=load(v,delimiter);assert.equal(l.ok,true,JSON.stringify(l));const r=calc(cols,group);assert.equal(r.ok,true,JSON.stringify(r));return r.data;}
let r=good('category,amount\nA,1.25\nA,-0.25\nB,2.50\nB,\n');
assert.deepEqual([r.rows,r.valid,r.missing,r.invalid,r.min,r.max,r.sum,r.mean,r.meanRounded,r.median],[4,3,1,0,'-0.25','2.5','3.5','1.166667',true,'1.25']);
assert.deepEqual(r.groups,[{label:'A',kind:'category',sum:'1',count:2},{label:'B',kind:'category',sum:'2.5',count:1}]);
r=good('\ufeffபெயர்\tதொகை\r\n"தமிழ்\r\nவரி"\t-0.000001\r\n"இரண்டு\tசெல்"\t0\r\n',1,0,'\t');
assert.equal(r.median,'-0.0000005');assert.equal(r.mean,'-0.000001');assert.equal(r.groups[0].label,'தமிழ்\r\nவரி');
r=good('name,name\n"a, ""b""",0.000001\nplain,0');assert.equal(r.numericColumn.index,2);assert.equal(r.categoryColumn.index,1);assert.equal(r.groups[0].label,'a, "b"');assert.equal(r.mean,'0.000001');assert.equal(r.median,'0.0000005');
r=good('category,amount\nFormula,=1+1\nID,001\nMoney,1.20 USD\nUnicode,\ufeff1\nBlank,\nValid,+1');assert.deepEqual([r.valid,r.invalid,r.missing,r.invalidRows],[1,4,1,[2,3,4,5]]);
r=good('a,b\n'+Array(900).fill('X,a'+' '.repeat(1998)+'b').join('\n'));assert.equal(r.invalid,900);
r=good('x,y\n,2\n"(Blank category)",3\n'+Array.from({length:13},(_,i)=>'G'+i+','+(i+1)).join('\n'));
assert.equal(r.groups.length,13);assert.equal(r.groups[0].kind,'blank');assert.equal(r.groups[1].label,'(Blank category)');assert.equal(r.groups[12].kind,'other');assert.equal(r.groups[12].groups,3);assert.equal(r.groups[12].sum,'36');
r=good('a,b\n<img src=x onerror=alert(1)>,1');assert.equal(r.groups[0].label,'<img src=x onerror=alert(1)>');
r=good('a\n'+Array(2000).fill('999999999999.999999').join('\n'),0,null);
assert.equal(r.sum,'1999999999999999.998');assert.equal(r.mean,'999999999999.999999');assert.equal(r.meanRounded,false);
r=good('x\n""',0,null);assert.equal(r.missing,1);assert.equal(r.valid,0);
for(const v of ['a,b\n"oops,1','a,b\nx"y,1','a,b\n"x" y,1','a,b\n1','a,b\n1,2,3','a,\n1,2','a\n\n','a\r1','a\r\n1\n2','a,b\n\u0000,1','a\n'+Array(2001).fill('1').join('\n'),'a\n'+'x'.repeat(2001),'a'.repeat(161)+'\n1','\ufeff\ufeffa\n1',','.repeat(1000000), '\n'.repeat(2000000),new Uint8Array([255,255]).buffer,new ArrayBuffer(2097153)]){
 const l=load(v);assert.equal(l.ok,false,JSON.stringify(v).slice(0,100));assert.equal(calc().ok,false);
}
const h=Array.from({length:40},(_,i)=>'h'+i).join(','),row=Array(40).fill('1').join(',');
assert.equal(load(h+'\n'+Array(1000).fill(row).join('\n')).ok,true);
assert.equal(load(h+'\n'+Array(1001).fill(row).join('\n')).ok,false);
assert.equal(load(Array(41).fill('h').join(',')+'\n'+Array(41).fill('1').join(',')).ok,false);
console.log('Pinned Papa Parse worker matrix passed: exact arithmetic, bounds, syntax, literal groups.');
'''
        result=subprocess.run(['node','-e',script],cwd=td.ROOT,capture_output=True,text=True,timeout=20)
        self.assertEqual(result.returncode,0,result.stdout+result.stderr)


class TableDeviceSourceTests(unittest.TestCase):
    setUp=test_accounts.HostedTests.setUp
    client=test_accounts.HostedTests.client
    signup=test_accounts.HostedTests.signup
    def action(self,c,action,**kw):return c.post('/api/workspace',json={'action':action,**kw})
    def test_owner_bounded_original_immutable(self):
        self.signup(self.a,'TableOwnerA');self.signup(self.b,'TableOwnerB');raw=b'a,b\n1,2\n'
        r=self.action(self.a,'upload',name='table.csv',data=base64.b64encode(raw).decode());self.assertEqual(r.status_code,200,r.text)
        key={'id':r.json()['id'],'source':'generated'}
        self.assertEqual(self.action(self.b,'table-device-source',includeBytes=True,**key).status_code,400)
        r=self.action(self.a,'table-device-source',includeBytes=True,**key)
        self.assertEqual(r.status_code,200,r.text);self.assertEqual(base64.b64decode(r.json()['data']),raw)
        r=self.action(self.a,'table-device-source',includeBytes=False,**key)
        self.assertEqual(r.json(),{'name':'table.csv','size':len(raw),'sha256':hashlib.sha256(raw).hexdigest()})
        for extra in ({'includeBytes':'true'},{'includeBytes':True,'unexpected':1}):
            self.assertEqual(self.action(self.a,'table-device-source',**key,**extra).status_code,400)
        with patch('backend.workspace_api._device_table_cap',return_value=len(raw)-1):
            self.assertEqual(self.action(self.a,'table-device-source',includeBytes=True,**key).status_code,400)
        self.assertEqual(len(self.action(self.a,'list').json()['files']),1)
        self.assertEqual(self.action(self.a,'rename',name='again.csv',**key).status_code,200)
        self.assertEqual(self.action(self.a,'table-device-source',includeBytes=False,**key).json()['name'],'again.csv')
        self.assertEqual(self.action(self.a,'delete',**key).status_code,200)
        self.assertEqual(self.action(self.a,'table-device-source',includeBytes=True,**key).status_code,400)
    def test_pending_locked_and_unsupported_sources(self):
        self.signup(self.a,'TableOrigin')
        raw=b'a,b\n1,2'
        r=self.a.post('/api/attachments',headers={'X-File-Name':'source.csv','X-Chat-Upload':'1'},content=raw)
        self.assertEqual(r.status_code,200,r.text);attach=r.json();key={'id':attach['blobId'],'source':'uploaded'}
        self.assertEqual(self.action(self.a,'table-device-source',includeBytes=True,**key).status_code,400)
        sent=self.a.post('/api/chat',json={'threadId':'__draft__','message':'Inspect synthetic table','attachments':[attach]})
        self.assertEqual(sent.status_code,200,sent.text);cid=sent.json()['threadId']
        self.assertEqual(self.action(self.a,'table-device-source',includeBytes=False,**key).status_code,200)
        self.assertEqual(self.a.post('/api/conversations',json={'action':'lock','id':cid,'locked':True}).status_code,200)
        self.assertEqual(self.action(self.a,'table-device-source',includeBytes=True,**key).status_code,400)
        r=self.action(self.a,'upload',name='notes.txt',data=base64.b64encode(raw).decode());self.assertEqual(r.status_code,200)
        self.assertEqual(self.action(self.a,'table-device-source',source='generated',id=r.json()['id'],includeBytes=True).status_code,400)
