"""Native exact text diff, pinned worker, atomic owner/lock/source authority."""
import base64
import hashlib
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from backend import text_compare_device as tc
from tests.test_mithi_assets import Handler
from tests import test_accounts


class TextCompareAssets(unittest.TestCase):
    def test_worker_pin_and_policy(self):
        raw=tc.WORKER.read_bytes()
        self.assertEqual((len(raw),hashlib.sha256(raw).hexdigest()),(tc.WORKER_BYTES,tc.WORKER_SHA))
        self.assertIn(tc.URL,(tc.ROOT/'web/js/text-compare-tools.js').read_text())
        self.assertIn('web/text_compare_worker.js -text',(tc.ROOT/'.gitattributes').read_text().splitlines())
        for method in ('GET','HEAD'):
            h=Handler(tc.URL,method);self.assertTrue(tc.handle(h));self.assertEqual(h.status,200)
            self.assertEqual(h.wfile.getvalue(),raw if method=='GET' else b'')
            self.assertEqual(h.out['Cache-Control'],'public, max-age=31536000, immutable')
            for policy in ("connect-src 'none'","script-src 'none'","worker-src 'none'"):
                self.assertIn(policy,h.out['Content-Security-Policy'])
    def test_denials_and_same_length_tamper(self):
        for method,path,headers,status in [
            ('POST',tc.URL,{},405),('GET',tc.URL+'?text=x',{},404),('GET',tc.PREFIX+'extra.js',{},404),
            ('GET',tc.URL,{'Content-Length':'1'},400),('GET',tc.URL,{'Transfer-Encoding':'chunked'},400),
            ('GET',tc.URL,{'Content-Encoding':'gzip'},400),('GET',tc.URL,{'Origin':'https://untrusted.invalid'},403),
            ('GET',tc.URL,{'Sec-Fetch-Site':'cross-site'},403)]:
            h=Handler(path,method)
            for k,v in headers.items():h.headers[k]=v
            self.assertTrue(tc.handle(h));self.assertEqual(h.status,status,(path,headers))
        with tempfile.TemporaryDirectory() as tmp:
            file=Path(tmp)/'worker.js';raw=tc.WORKER.read_bytes();file.write_bytes(bytes([raw[0]^1])+raw[1:])
            with patch.object(tc,'WORKER',file):
                h=Handler(tc.URL);tc.handle(h);self.assertEqual(h.status,503)


class TextCompareWorker(unittest.TestCase):
    def test_native_worker_exact_oracle_replay_and_bounds(self):
        script=r'''
const fs=require('fs'),vm=require('vm'),assert=require('node:assert/strict'),crypto=require('crypto').webcrypto;
let out;
const ctx={crypto,TextDecoder,ArrayBuffer,Uint8Array,postMessage:v=>{out=JSON.parse(JSON.stringify(v))}};ctx.self=ctx;
vm.createContext(ctx);vm.runInContext(fs.readFileSync('web/text_compare_worker.js','utf8'),ctx);
const bytes=v=>typeof v==='string'?new TextEncoder().encode(v).buffer:v;
async function send(left,right){out=null;await ctx.onmessage({data:{original:bytes(left),revised:bytes(right)}});assert(out);return out;}
async function good(left,right){const r=await send(left,right);assert.equal(r.ok,true,JSON.stringify(r));return r.result;}
function replay(r,a,b){
    assert.deepEqual(r.rows.filter(x=>x.oldLine!==null).map(x=>x.text),a);
    assert.deepEqual(r.rows.filter(x=>x.newLine!==null).map(x=>x.text),b);
    assert.deepEqual(r.rows.filter(x=>x.oldLine!==null).map(x=>x.oldLine),a.map((_,i)=>i+1));
    assert.deepEqual(r.rows.filter(x=>x.newLine!==null).map(x=>x.newLine),b.map((_,i)=>i+1));
}
// Independent exhaustive subsequence oracle for small sequences, not another
// copy of the worker's DP.
function oracle(a,b){
    let best=0;
    for(let bits=0;bits<2**a.length;bits++){
        let pos=0,count=0,ok=true;
        for(let i=0;i<a.length;i++)if(bits&(1<<i)){let match=b.indexOf(a[i],pos);if(match<0){ok=false;break;}pos=match+1;count++;}
        if(ok)best=Math.max(best,count);
    }
    return best;
}
(async()=>{
let r=await good('one\nதமிழ்\n\nA \nend\n','one\nதமிழ்\n\nA\nextra\nend\n');
assert.deepEqual(r.counts,{equal:4,removed:1,added:2});
replay(r,['one','தமிழ்','','A ','end'],['one','தமிழ்','','A','extra','end']);
assert.equal(r.original.sha256,require('crypto').createHash('sha256').update('one\nதமிழ்\n\nA \nend\n').digest('hex'));
r=await good('\ufeffa\r\nb\r\n','a\nb');assert.deepEqual(r.counts,{equal:2,removed:0,added:0});
assert.equal(r.original.bom,true);assert.equal(r.revised.bom,false);assert.equal(r.original.lineEnding,'CRLF');assert.equal(r.revised.lineEnding,'LF');
assert.equal(r.original.finalNewline,true);assert.equal(r.revised.finalNewline,false);assert.equal(r.byteIdentical,false);
r=await good('','');assert.equal(r.byteIdentical,true);assert.equal(r.rows.length,0);
r=await good('','\n');replay(r,[],['']);assert.equal(r.revised.finalNewline,true);assert.equal(r.revised.lineCount,1);
r=await good('x\ny','y\nx');assert.deepEqual(r.rows.map(v=>v.kind),['removed','equal','added']);replay(r,['x','y'],['y','x']);
r=await good('é\nA\t\n\u202e<img x>\n😀','e\u0301\na\t\n\u202e<img x>\n😀');assert.deepEqual(r.counts,{equal:2,removed:2,added:2});
replay(r,['é','A\t','\u202e<img x>','😀'],['e\u0301','a\t','\u202e<img x>','😀']);
let seed=0x12345678;
const prng=n=>{seed=(Math.imul(seed,1664525)+1013904223)>>>0;return seed%n};
for(let i=0;i<130;i++){
    const choices=['x','y','z','தமிழ்',''],a=Array.from({length:prng(8)},()=>choices[prng(choices.length)]),b=Array.from({length:prng(8)},()=>choices[prng(choices.length)]);
    const toText=l=>l.length?l.join('\n')+'\n':'';
    const result=await good(toText(a),toText(b));replay(result,a,b);const n=oracle(a,b);assert.deepEqual(result.counts,{equal:n,removed:a.length-n,added:b.length-n});
    const again=await good(toText(a),toText(b));assert.deepEqual(result,again);
}
const a=Array.from({length:1500},(_,i)=>'L'+i+'a'.repeat(330)),b=Array.from({length:1500},(_,i)=>'R'+i+'b'.repeat(330));
r=await good(a.join('\n'),b.join('\n'));replay(r,a,b);assert.deepEqual(r.counts,{equal:0,removed:1500,added:1500});assert.equal(r.rows.length,3000);
const max=('x'.repeat(4095)+'\n').repeat(128);r=await good(max,max);assert.equal(r.original.size,524288);assert.equal(r.byteIdentical,true);
for(const bad of ['a\r\nb\nc','a\rb','\0x','\u0085','x\x7f','x'.repeat(4097),'x\n'.repeat(1501),new Uint8Array([0xc0,0xaf]).buffer,new ArrayBuffer(524289)]){
    const v=await send('ok',bad);assert.equal(v.ok,false,JSON.stringify(v));
}
r=await good('x'.repeat(4096),'x'.repeat(4096));assert.equal(r.counts.equal,1);
console.log('PASS native worker exact property oracle, deterministic ties, raw hash, metadata and resource bounds.');
})().catch(e=>{console.error(e);process.exitCode=1});
'''
        r=subprocess.run(['node','-e',script],cwd=tc.ROOT,capture_output=True,text=True,timeout=30)
        self.assertEqual(r.returncode,0,r.stdout+r.stderr)


class TextCompareSources(unittest.TestCase):
    setUp=test_accounts.HostedTests.setUp
    client=test_accounts.HostedTests.client
    signup=test_accounts.HostedTests.signup
    def action(self,c,action,**kw):return c.post('/api/workspace',json={'action':action,**kw})
    def upload(self,c,name,raw):
        r=self.action(c,'upload',name=name,data=base64.b64encode(raw).decode());self.assertEqual(r.status_code,200,r.text)
        return {'id':r.json()['id'],'source':'generated','name':name}
    def compare(self,c,sources,include=True,**kw):return self.action(c,'text-compare-sources',sources=sources,includeBytes=include,**kw)
    def test_ordered_pair_same_name_and_immutable_originals(self):
        self.signup(self.a,'CompareOwner');self.signup(self.b,'CompareOther')
        a=self.upload(self.a,'notes.md',b'one\nold');b=self.upload(self.a,'notes.md','one\nதமிழ்'.encode());foreign=self.upload(self.b,'notes.md',b'foreign')
        raw=[b'one\nold','one\nதமிழ்'.encode()]
        for refs,values in (([a,b],raw),([b,a],raw[::-1]),([b],raw[1:])):
            full=self.compare(self.a,refs);self.assertEqual(full.status_code,200,full.text)
            records=full.json()['sources'];self.assertEqual([base64.b64decode(r['data']) for r in records],values)
            metas=self.compare(self.a,refs,False).json()['sources']
            self.assertEqual(metas,[{'name':'notes.md','size':len(v),'sha256':hashlib.sha256(v).hexdigest()} for v in values])
        for refs in ([b,a,foreign],[a,a],[a,foreign],[foreign,a],[a,dict(b,name='other.md')],[],[a,dict(b,source='uploaded')],[a,dict(b,extra=True)]):
            r=self.compare(self.a,refs);self.assertEqual(r.status_code,400,r.text);self.assertNotIn('sources',r.json())
        self.assertEqual(self.compare(self.b,[a,b]).status_code,400)
        self.assertEqual(self.compare(self.a,[a,b],'yes').status_code,400)
        self.assertEqual(self.compare(self.a,[a,b],raw='not allowed').status_code,400)
        self.assertEqual(len(self.action(self.a,'list').json()['files']),2)
        self.assertEqual(self.action(self.a,'rename',**{**b,'name':'renamed.md'}).status_code,200)
        self.assertEqual(self.compare(self.a,[a,b],False).status_code,400)
        renamed={**b,'name':'renamed.md'}
        self.assertEqual(self.compare(self.a,[a,renamed],False).status_code,200)
        self.assertEqual(self.action(self.a,'delete',**a).status_code,200)
        r=self.compare(self.a,[renamed,a]);self.assertEqual(r.status_code,400);self.assertNotIn('sources',r.json())
    def test_pending_bound_locked_and_limits(self):
        self.signup(self.a,'CompareOrigin')
        a=self.upload(self.a,'baseline.txt',b'a')
        reply=self.a.post('/api/attachments',headers={'X-File-Name':'other.txt','X-Chat-Upload':'1'},content=b'old text')
        self.assertEqual(reply.status_code,200,reply.text);attach=reply.json()
        b={'id':attach['blobId'],'source':'uploaded','name':'other.txt'}
        self.assertEqual(self.compare(self.a,[a,b]).status_code,400)
        sent=self.a.post('/api/chat',json={'threadId':'__draft__','message':'Inspect synthetic notes','attachments':[attach]})
        self.assertEqual(sent.status_code,200,sent.text);cid=sent.json()['threadId']
        self.assertEqual(self.compare(self.a,[a,b],False).status_code,200)
        project=self.a.post('/api/conversations',json={'action':'project-create','name':'Independent'}).json()['projects'][0]['id']
        self.assertEqual(self.action(self.a,'project-file-add',projectId=project,source='uploaded',id=b['id']).status_code,200)
        self.assertEqual(self.a.post('/api/conversations',json={'action':'lock','id':cid,'locked':True}).status_code,200)
        self.assertEqual(self.action(self.a,'project-file-download',projectId=project,source='uploaded',id=b['id']).status_code,200)
        r=self.compare(self.a,[a,b]);self.assertEqual(r.status_code,400);self.assertNotIn('sources',r.json())
        c=self.upload(self.a,'big.md',b'x'*(512*1024+1));self.assertEqual(self.compare(self.a,[a,c]).status_code,400)
        d=self.upload(self.a,'table.csv',b'x,y\n1,2');self.assertEqual(self.compare(self.a,[a,d]).status_code,400)
