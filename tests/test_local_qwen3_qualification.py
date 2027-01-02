"""Offline-only contract tests: never fetch, start Ollama or run CI."""
import hashlib
import io
import json
import os
import tarfile
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from scripts import qualify_local_qwen3 as q


class Response(io.BytesIO):
    status = 200
    def __init__(self, body, url, headers=None):
        super().__init__(body)
        self.url = url
        self.headers = headers if headers is not None else {'Content-Length':str(len(body))}


def fixture_reply(text, **kw):
    return dict(dict(model=q.MODEL, done=True, done_reason='stop',
                     message={'role':'assistant','content':text},total_duration=3,
                     load_duration=1,prompt_eval_count=20,prompt_eval_duration=1,
                     eval_count=4,eval_duration=1), **kw)


class LocalCiQualification(unittest.TestCase):
    def test_exact_publisher_locks_match_managed_manifest_and_only_one_model(self):
        raw=q.read_manifest()
        self.assertEqual(hashlib.sha256(raw).hexdigest(),'8f68893c685c3ddff2aa3fffce2aa60a30bb2da65ca488b61fff134a4d1730e7')
        self.assertEqual(len(q.BLOBS),5)
        self.assertEqual(sum(n for n,_ in q.BLOBS),1359293444)
        self.assertEqual(q.BLOBS[1][0],1359279776)
        self.assertEqual(q.ARCHIVE,(1757318934,'af4d3fd9162092b20626fcf1c28903d45fffe4b32a58a10343121467122a802d'))
        self.assertEqual(q.MODEL,'qwen3:1.7b')
        with patch.object(q,'BLOBS',q.BLOBS[:-1]), self.assertRaises(q.Refusal):
            q.read_manifest()

    def test_only_pinned_urls_and_one_trusted_archive_redirect(self):
        self.assertTrue(q.allowed_url(q.ARCHIVE_URL))
        self.assertTrue(all(q.allowed_url(q.BLOB_BASE + d) for _,d in q.BLOBS))
        for url in ('https://registry.ollama.ai/v2/library/qwen3/manifests/latest',
                    q.BLOB_BASE+'0'*64, 'http://github.com/ollama/ollama', q.ARCHIVE_URL+'?other',
                    'https://github.com.evil.invalid/ollama','https://user@github.com/ollama'):
            self.assertFalse(q.allowed_url(url))
        target='https://release-assets.githubusercontent.com/example?signed=x'
        self.assertTrue(q.allowed_url(target,redirect=True))
        self.assertFalse(q.allowed_url(target))
        self.assertFalse(q.allowed_url('https://release-assets.githubusercontent.com.evil.invalid/example',redirect=True))
        red=q.PublisherRedirect()
        req=q.urllib.request.Request(q.ARCHIVE_URL)
        self.assertEqual(red.redirect_request(req,None,302,'Found',{},target).full_url,target)
        for origin in (target,q.BLOB_BASE+q.BLOBS[0][1]):
            with self.assertRaises(q.Refusal):
                red.redirect_request(q.urllib.request.Request(origin),None,302,'Found',{},target)

    def test_fetch_exact_rejects_altered_length_digest_pin_and_response(self):
        data=b'public synthetic fixture'
        pin=(len(data),hashlib.sha256(data).hexdigest())
        url=q.BLOB_BASE+pin[1]
        with tempfile.TemporaryDirectory() as folder, patch.object(q,'BLOBS',(pin,)):
            folder=Path(folder)
            for i,response in enumerate((Response(data,url),Response(data[:-1],url,{}),
                   Response(data+b'!',url,{}),Response(b'!'*len(data),url),
                   Response(data,url,{'Content-Length':'1'}),Response(data,'https://example.invalid/other'),
                   Response(data,url,{'Content-Encoding':'gzip'}))):
                with patch.object(q.urllib.request,'build_opener') as make, patch('builtins.print'):
                    make.return_value.open.return_value=response
                    path=folder/str(i)
                    if i==0:
                        q.fetch_exact(url,path,pin); self.assertEqual(path.read_bytes(),data)
                        q.verify_file(path,pin)
                    else:
                        with self.assertRaises(q.Refusal): q.fetch_exact(url,path,pin)
            with patch.object(q.urllib.request,'build_opener') as make, self.assertRaises(q.Refusal):
                q.fetch_exact(url,folder/'bad',(1,'0'*64))
            make.assert_not_called()
            with self.assertRaises(q.Refusal): q.verify_file(folder/'0',(len(data),'0'*64))

    def test_archive_path_device_and_link_guards(self):
        with tempfile.TemporaryDirectory() as tmp:
            dst=Path(tmp)/'runtime'; dst.mkdir()
            self.assertEqual(q.allow_member(tarfile.TarInfo('bin/ollama'),dst).name,'bin/ollama')
            for name in ('../escape','x/'*13+'entry'):
                with self.assertRaises((q.Refusal,tarfile.FilterError)):
                    q.allow_member(tarfile.TarInfo(name),dst)
            link=tarfile.TarInfo('lib/libbad'); link.type=tarfile.SYMTYPE; link.linkname='../../../escape'
            with self.assertRaises(tarfile.FilterError): q.allow_member(link,dst)
            device=tarfile.TarInfo('device'); device.type=tarfile.CHRTYPE
            with self.assertRaises(q.Refusal): q.allow_member(device,dst)

    def test_preflight_fails_before_download_and_route_is_exact(self):
        with patch.object(q,'available_ram_bytes',return_value=6*q.GIB), \
                patch.object(q,'fetch_exact') as fetch, self.assertRaises(q.Refusal):
            q.prepare(Path('/tmp'))
        fetch.assert_not_called()
        with tempfile.TemporaryDirectory() as root:
            work=Path(root)/'chattpg-local-qa-fixture'; work.mkdir()
            env={'GITHUB_REPOSITORY':'UMARMUKTHAR03/ai-assistant','GITHUB_REF':'refs/heads/main',
                 'GITHUB_EVENT_NAME':'workflow_dispatch','RUNNER_ENVIRONMENT':'github-hosted',
                 'RUNNER_OS':'Linux','RUNNER_TEMP':root}
            with patch.dict(os.environ,env,clear=True):
                q.require_ci_route(work)
                for key,bad in [('GITHUB_REPOSITORY','some/other'),('GITHUB_REF','refs/heads/preview'),
                                ('GITHUB_EVENT_NAME','push'),('RUNNER_ENVIRONMENT','self-hosted')]:
                    with patch.dict(os.environ,{key:bad}), self.assertRaises(q.Refusal):
                        q.require_ci_route(work)

    def test_cgroup_and_network_contract_refuse_not_mock_pass_inference(self):
        with tempfile.TemporaryDirectory() as root:
            cg=Path(root)
            values={'cpu.max':'400000 100000','memory.max':str(q.MEM_CAP),
                    'memory.swap.max':'0','pids.max':'64','memory.peak':'1234'}
            for name,val in values.items(): (cg/name).write_text(val)
            real_read=Path.read_text
            def controlled(path,*args,**kwargs):
                return 'NoNewPrivs: 1\n' if str(path)=='/proc/self/status' else real_read(path,*args,**kwargs)
            with patch.object(q,'read_cgroup',return_value=cg),patch.object(q.os,'getuid',return_value=1001), \
                 patch.object(q.socket,'if_nameindex',return_value=[(1,'lo')]), \
                 patch.object(Path,'read_text',controlled), patch.object(Path,'exists',return_value=False):
                self.assertEqual(q.require_sandbox(),cg)
                for name,bad in [('cpu.max','500000 100000'),('memory.max',str(q.MEM_CAP+1)),
                                ('memory.swap.max','1'),('pids.max','65')]:
                    (cg/name).write_text(bad)
                    with self.assertRaises(q.Refusal): q.require_sandbox()
                    (cg/name).write_text(values[name])
                with patch.object(q.socket,'if_nameindex',return_value=[(1,'lo'),(2,'eth0')]), self.assertRaises(q.Refusal):
                    q.require_sandbox()
                with patch.object(q.os,'getuid',return_value=0), self.assertRaises(q.Refusal):
                    q.require_sandbox()

    def test_four_fixed_cases_real_response_contract_metrics_and_exact_quality(self):
        self.assertEqual([c[0] for c in q.CASES],['en-context','ta-context','en-chat','ta-chat'])
        for case in q.CASES:
            request=q.request_for(case)
            self.assertEqual(request['options'],dict(num_ctx=512,num_predict=32,num_thread=4,num_gpu=0,temperature=0))
            self.assertEqual((request['model'],request['stream'],request['think'],request['keep_alive']),(q.MODEL,False,False,0))
            self.assertNotIn('tools',request)
            result=q.evaluate(case,fixture_reply(case[2]),.25)
            self.assertTrue(result['pass']); self.assertEqual(result['elapsed_ms'],250)
            self.assertFalse(q.evaluate(case,fixture_reply('wrong'),.25)['pass'])
            self.assertFalse(q.evaluate(case,fixture_reply(case[2],done_reason='length'),.25)['pass'])
            for response in (fixture_reply(case[2],model='other'),fixture_reply(case[2],eval_count=33),
                             fixture_reply(case[2],eval_duration=None),fixture_reply(case[2],done=False),
                             fixture_reply(case[2],message={'role':'assistant','content':case[2],'tool_calls':[{}]})):
                with self.assertRaises(q.Refusal): q.evaluate(case,response,.25)

    def test_static_workflow_scope_and_no_secrets_or_storage(self):
        text=(q.ROOT/'.github/workflows/qualify-local-qwen3.yml').read_text()
        self.assertEqual(text.split('on:\n',1)[1].split('permissions:',1)[0].strip(),'workflow_dispatch:')
        for phrase in ('runs-on: ubuntu-24.04','github.event.repository.private == false',
                       "github.ref == 'refs/heads/main'",'contents: read','persist-credentials: false',
                       'timeout-minutes: 12','PrivateNetwork=yes','NoNewPrivileges=yes',
                       'MemoryMax=8589934592','MemorySwapMax=0','CPUQuota=400%','TasksMax=64',
                       'RuntimeMaxSec=205s','--kill-after=5s 420s','--kill-after=5s 220s',
                       '--uid="$uid"','/usr/bin/env -i','trap cleanup EXIT'):
            self.assertIn(phrase,text)
        for forbidden in ('actions/cache@','actions/upload-artifact','secrets.','pull_request_target','cron:','permissions: write-all'):
            self.assertNotIn(forbidden,text)
        self.assertEqual(text.count('runs-on:'),1)
