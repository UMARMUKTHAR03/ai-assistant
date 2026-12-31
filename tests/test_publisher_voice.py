"""Public installer manifest, explicit activation and narrow HTTP policy; no network."""
import hashlib,io,json,unittest
from email.message import Message
from types import SimpleNamespace
from unittest.mock import patch
from backend import voice_install as v

class Handler:
    def __init__(self,path,method='GET'):
        self.path=path;self.command=method;self.server=SimpleNamespace(server_address=('127.0.0.1',3000),server_port=3000)
        self.headers=Message();self.headers['Host']='127.0.0.1:3000';self.wfile=io.BytesIO();self.out={};self.close_connection=False
    def send_response(self,status):self.status=status
    def send_header(self,k,val):self.out[k]=val
    def end_headers(self):pass

class PublisherVoice(unittest.TestCase):
    def test_every_original_pin(self):
        cat=json.loads((v.ROOT/'web/tinyasr/catalog.json').read_bytes())
        lock=json.loads((v.ROOT/'backend/mithi_assets.lock.json').read_bytes())
        self.assertEqual(v.DOC['languageToPack'],cat['languageToPack'])
        for n,m in cat['assets'].items():
            x=v.DOC['assets']['/tinyasr/assets/'+cat['upstream']+'/'+n]
            self.assertEqual((x['bytes'],x['sha256']),(m['bytes'],m['sha256']))
        for n,m in lock.items():
            if n.startswith('licenses/') or n=='vendor/espeak/COPYING':
                self.assertEqual(v.DOC['licenses'][n]['sha256'],m['sha256']);continue
            x=v.DOC['assets']['/mithi/'+n]
            self.assertEqual((x['bytes'],x['sha256']),(m.get('installed_bytes',m['bytes']),m.get('installed_sha256',m['sha256'])))
        for path,entry in v.SEEDS.items():self.assertEqual(hashlib.sha256(v._read_seed(entry)).hexdigest(),entry[1]['sha256'])
    def test_disabled_default(self):
        with patch.dict('os.environ',{},clear=True):
            self.assertFalse(v.enabled());self.assertEqual(v.sw_prefix(),b'');self.assertFalse(v.handle(Handler('/voice-install/installer.js')));h=Handler('/voice-install/status');self.assertTrue(v.handle(h));self.assertEqual(h.status,503)
    def test_only_small_bootstrap(self):
        with patch.object(v,'enabled',return_value=True):
            status=Handler('/voice-install/status');self.assertTrue(v.handle(status));self.assertEqual(status.status,200);self.assertEqual(status.wfile.getvalue(),v.VERSION.encode())
            h=Handler('/voice-install/installer.js');self.assertTrue(v.handle(h));self.assertEqual(h.status,200)
            self.assertIn('worker-src \'none\'',h.out['Content-Security-Policy']);self.assertIn('connect-src http://127.0.0.1:3000/voice-install/seed/',h.out['Content-Security-Policy'])
            self.assertNotIn("'unsafe-eval'",h.out['Content-Security-Policy'])
            self.assertFalse(v.handle(Handler('/mithi/vendor/ort/ort-wasm-simd-threaded.wasm')))
            self.assertFalse(v.handle(Handler('/tinyasr/assets/'+v.ASR_REV+'/en-ru-uk.tzf.gz')))
            for method,path,status in [('POST','/voice-install/installer.js',405),('GET','/voice-install/installer.js?x=1',404),('GET','/voice-install/seed/unknown',404)]:
                h=Handler(path,method);v.handle(h);self.assertEqual(h.status,status)
            h=Handler('/voice-install/installer.js');h.headers['Origin']='https://example.invalid';v.handle(h);self.assertEqual(h.status,403)
    def test_tinylid_pins_and_origin_disabled(self):
        assets=v.DOC['assets']
        lid={k:m for k,m in assets.items() if m['group']=='lid'}
        self.assertEqual(len(lid),4)
        self.assertEqual(lid['/voice-install/lid-assets/tinylid.bin.gz']['bytes'],3878012)
        self.assertEqual(lid['/voice-install/lid-assets/tinylid.bin.gz']['sha256'],'3c5a84e8ef21c8245f07a9fe1f3ea2c0bf1366b2a2db7ecc26668d491ecf8e79')
        self.assertLess(sum(m['bytes'] for m in lid.values()),7*1024*1024)
        with patch.object(v,'enabled',return_value=True):
            for path in lid:
                h=Handler(path,'HEAD');self.assertTrue(v.handle(h));self.assertEqual(h.status,404)
            h=Handler('/voice-install/seed/lid-worker');self.assertTrue(v.handle(h));self.assertEqual(h.status,200)
            self.assertIn("default-src 'none'",h.out['Content-Security-Policy'])
    def test_unchanged_groups_keep_exact_legacy_namespace(self):
        import copy,zipfile
        fixture=v.ROOT/"tests/fixtures/speech/legacy-public-voice-cache.zip"
        with zipfile.ZipFile(fixture) as z:
            names=("manifest.json","common.js","installer.js","sw.js")
            self.assertEqual(set(z.namelist()),set(names))
            self.assertEqual(hashlib.sha256(b"".join(z.read(name) for name in names)).hexdigest(),v.LEGACY_NAMESPACE)
            old=json.loads(z.read("manifest.json"))
            self.assertEqual(v.group_fingerprint(old,"asr"),v.LEGACY_GROUPS["asr"])
            self.assertEqual(v.group_fingerprint(old,"mithi"),v.LEGACY_GROUPS["mithi"])
        self.assertEqual(v.group_fingerprint(v.DOC,"asr"),v.LEGACY_GROUPS["asr"])
        self.assertEqual(v.group_fingerprint(v.DOC,"mithi"),v.LEGACY_GROUPS["mithi"])
        self.assertEqual(v.GROUP_VERSIONS["asr"],v.LEGACY_NAMESPACE)
        self.assertEqual(v.GROUP_VERSIONS["mithi"],v.LEGACY_NAMESPACE)
        self.assertNotEqual(v.GROUP_VERSIONS["lid"],v.LEGACY_NAMESPACE)
        self.assertNotEqual(v.VERSION,v.LEGACY_NAMESPACE)
        changed=copy.deepcopy(v.DOC)
        path=next(k for k,m in changed["assets"].items() if m["group"]=="lid")
        changed["assets"][path]["sha256"]="0"*64
        self.assertEqual(v.group_version(changed,"asr"),v.LEGACY_NAMESPACE)
        self.assertEqual(v.group_version(changed,"mithi"),v.LEGACY_NAMESPACE)
        self.assertNotEqual(v.group_version(changed,"lid"),v.GROUP_VERSIONS["lid"])
        path=next(k for k,m in changed["assets"].items() if m["group"]=="asr")
        changed["assets"][path]["sha256"]="0"*64
        self.assertNotEqual(v.group_version(changed,"asr"),v.LEGACY_NAMESPACE)
        self.assertEqual(v.group_version(changed,"mithi"),v.LEGACY_NAMESPACE)
        self.assertIn(b"const VOICE_GROUP_VERSIONS=",v.JS_BASE)
    def test_text_lid_pins_and_independent_namespace(self):
        entries={p:m for p,m in v.DOC["assets"].items() if m["group"]=="textLid"}
        self.assertEqual(sum("file" not in m for m in entries.values()),2)
        self.assertLess(sum(m["bytes"] for m in entries.values()),2*1024*1024)
        self.assertEqual(entries["/voice-install/text-lid-assets/lid.176.ftz"]["sha256"],"8f3472cfe8738a7b6099e8e999c3cbfae0dcd15696aac7d7738a8039db603e83")
        self.assertEqual(entries["/voice-install/text-lid-assets/fasttext-core.wasm"]["sha256"],"eaaba4481d3bc9763a82de0600da4b17c527ad9e247456986c805ae9ba40eb41")
        import copy
        changed=copy.deepcopy(v.DOC)
        changed["assets"]["/voice-install/text-lid-assets/lid.176.ftz"]["sha256"]="0"*64
        for group in ("asr","mithi","lid"):
            self.assertEqual(v.group_version(changed,group),v.GROUP_VERSIONS[group])
        self.assertNotEqual(v.group_version(changed,"textLid"),v.GROUP_VERSIONS["textLid"])
        with patch.object(v,"enabled",return_value=True):
            for path in entries:
                h=Handler(path,"HEAD");self.assertTrue(v.handle(h));self.assertEqual(h.status,404)
            h=Handler("/voice-install/source/text-lid/NOTICE.txt");self.assertTrue(v.handle(h));self.assertEqual(h.status,200)
            self.assertIn(b"CC BY-SA 3.0",h.wfile.getvalue())
    def test_exact_redirect_scope(self):
        self.assertTrue(any('/api/resolve-cache/models/Oomni/mithi-tiny/' in x for x in v.REMOTE_SOURCES))
        self.assertTrue(any('/api/resolve-cache/spaces/Oomni/mithi-tiny-demo/' in x for x in v.REMOTE_SOURCES))
        self.assertNotIn('https://huggingface.co/',v.REMOTE_SOURCES)
        self.assertNotIn('https:',v.REMOTE_SOURCES)
if __name__=='__main__':unittest.main()
