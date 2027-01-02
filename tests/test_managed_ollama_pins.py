"""Offline contract tests for the managed native launcher; no real model runs."""
import contextlib
import hashlib
import io
import json
import unittest
from pathlib import Path
from unittest.mock import patch

from backend.local_ollama_pins import PINS, pinned_catalog, pinned_show
from scripts import run_local as launcher

NAME = 'qwen3:1.7b'
DIGEST, SIZE = PINS[NAME]
ROW = dict(name=NAME, model=NAME, size=SIZE, digest=DIGEST)


def tags(*rows):
    return dict(models=list(rows))


def reply(text, **changes):
    return dict(dict(done=True, done_reason='stop', model=NAME,
                message=dict(content=text, role='assistant')), **changes)


class ManagedIdentities(unittest.TestCase):
    def test_raw_registry_bytes_match_all_six_pins(self):
        snapshots = json.loads((Path(__file__).parent/'fixtures'/'qwen3-ollama-reviewed-manifests.json').read_text())
        self.assertEqual(set(snapshots), set(launcher.ESTIMATED_SIZES))
        self.assertEqual(set(PINS), set(snapshots))
        for name, raw in snapshots.items():
            with self.subTest(name=name):
                manifest = json.loads(raw)
                self.assertEqual(manifest['schemaVersion'], 2)
                self.assertEqual(hashlib.sha256(raw.encode()).hexdigest(), PINS[name][0])
                self.assertEqual(sum(x['size'] for x in [manifest['config'], *manifest['layers']]), PINS[name][1])
                self.assertEqual([l['digest'] for l in manifest['layers'] if l['mediaType'].endswith('.license')],
                    ['sha256:d18a5cc71b84bc4af394a31116bd3932b42241de70c77d2b76d69a314ec8aa12'])

    def test_reject_missing_digest_short_digest_aliases_sizes_remote_and_duplicates(self):
        self.assertEqual(pinned_catalog(tags(ROW)), {NAME:SIZE})
        for bad in [dict(ROW,digest=DIGEST[:12]),dict(ROW,digest='0'*64),dict(ROW,digest=None),
                    dict(ROW,model='qwen3:latest'),dict(ROW,name='qwen3:remote'),dict(ROW,size=SIZE+1),
                    dict(ROW,size=float(SIZE)),dict(ROW,remote_model='remote'),
                    dict(ROW,details={'remoteHost':'remote'}), dict(name='qwen3:latest',size=SIZE,digest=DIGEST)]:
            with self.subTest(bad=bad):
                self.assertFalse(pinned_catalog(tags(bad)))
        self.assertFalse(pinned_catalog(tags(ROW,ROW)))
        self.assertFalse(pinned_catalog(tags(ROW,dict(ROW,digest='0'*64))))
        self.assertFalse(pinned_catalog(tags(dict(ROW,remote_host='x'), ROW)))
        self.assertFalse(pinned_catalog(tags(*([{}]*128),ROW)))
        self.assertFalse(pinned_catalog(None))

    def test_show_requires_local_format_family_quant_and_completion(self):
        good=dict(family='qwen3',format='gguf',quantization_level='Q4_K_M')
        self.assertTrue(pinned_show(dict(details=good,capabilities=['completion'])))
        for changes in [dict(format='other'),dict(family='other'),dict(quantization_level='F32'),dict(remote_host='x')]:
            self.assertFalse(pinned_show(dict(details=dict(good,**changes),capabilities=['completion'])))
        self.assertFalse(pinned_show(dict(details=good,capabilities=['embedding'])))
        self.assertFalse(pinned_show(dict(details=good,capabilities=['completion'],remoteModel='remote')))

    def test_lower_priority_verified_model_survives_bad_candidate(self):
        t=tags(ROW,dict(name='qwen3:4b',size=PINS['qwen3:4b'][1],digest='0'*64))
        details=dict(details=dict(format='gguf',family='qwen3',quantization_level='Q4_K_M'),capabilities=['completion'])
        with patch.object(launcher,'ollama_json',side_effect=[t,details]) as fetch:
            self.assertEqual(launcher.select_installed_chat_model(12345,32*launcher.GIB),NAME)
            self.assertEqual(fetch.call_args.args,(12345,'/api/show',{'model':NAME}))

    def test_synthetic_two_language_requests_and_no_fallback(self):
        with patch.object(launcher,'ollama_json',side_effect=[tags(ROW),reply('Blue'),tags(ROW),reply('நீலம்')]) as fetch, contextlib.redirect_stdout(io.StringIO()) as out:
            launcher.probe_managed_chat(11439,NAME)
        self.assertEqual(out.getvalue().count('exact synthetic recall passed.'),2)
        self.assertEqual([c.args[1] for c in fetch.call_args_list],['/api/tags','/api/chat','/api/tags','/api/chat'])
        for c in fetch.call_args_list[1::2]:
            req=c.args[2]
            self.assertEqual(req['model'],NAME)
            self.assertEqual((req['stream'],req['think'],req['keep_alive']), (False,False,0))
            self.assertEqual(req['options'],dict(num_ctx=512,num_predict=24,temperature=0))
            self.assertEqual([m['role'] for m in req['messages']],['user','assistant','user'])
            self.assertNotIn('tools',req); self.assertEqual(c.kwargs,dict(timeout=45,byte_limit=8192))

    def test_quota_error_drift_bad_answers_do_not_retry_or_report_success(self):
        for bad in [reply('red'), reply('blue',done_reason='length'), reply('blue',model='another'),
                    reply('blue',message=dict(role='assistant',content='blue',tool_calls=[{}])),
                    reply('blue',done=False), {},None]:
            with self.subTest(bad=bad),patch.object(launcher,'ollama_json',side_effect=[tags(ROW),bad]) as fetch, self.assertRaises(RuntimeError):
                launcher.probe_managed_chat(11439,NAME)
            self.assertEqual(fetch.call_count,2)
        with patch.object(launcher,'ollama_json',side_effect=[tags(ROW),reply('blue'),tags(dict(ROW,digest='0'*64))]) as fetch,contextlib.redirect_stdout(io.StringIO()), self.assertRaisesRegex(RuntimeError,'identity changed'):
            launcher.probe_managed_chat(11439,NAME)
        self.assertEqual(fetch.call_count,3)
        with patch.object(launcher,'ollama_json',side_effect=[tags(ROW),RuntimeError('service unavailable')]) as fetch, self.assertRaisesRegex(RuntimeError,'service unavailable'):
            launcher.probe_managed_chat(11439,NAME)
        self.assertEqual(fetch.call_count,2)

    def test_probe_only_in_explicit_prepared_mode_not_plan_or_auto_install(self):
        with patch.object(launcher,'plan') as plan,contextlib.redirect_stderr(io.StringIO()):
            for args in [['--probe-local-chat'],['--plan','--probe-local-chat','--no-downloads']]:
                with self.assertRaises(SystemExit): launcher.main(args)
            plan.assert_not_called()

    def test_dedicated_launcher_probe_uses_loopback_transport_and_stops(self):
        # Only Ollama is replaced by a local HTTP fixture. Exercise the real
        # launcher selection, identity checks, request serialization and cleanup.
        from http.server import BaseHTTPRequestHandler, HTTPServer
        from threading import Thread
        from unittest.mock import Mock
        calls = []
        class Handler(BaseHTTPRequestHandler):
            def log_message(self,*args): pass
            def send_json(self,payload):
                body=json.dumps(payload).encode()
                self.send_response(200)
                self.send_header('Content-Length',str(len(body)))
                self.end_headers(); self.wfile.write(body)
            def do_GET(self):
                calls.append(self.path)
                self.send_json({'version':'fixture'} if self.path=='/api/version' else tags(ROW))
            def do_POST(self):
                calls.append(self.path)
                payload=json.loads(self.rfile.read(int(self.headers['Content-Length'])))
                if self.path=='/api/show':
                    self.send_json(dict(details=dict(format='gguf',family='qwen3',quantization_level='Q4_K_M'),capabilities=['completion']))
                elif self.path=='/api/chat':
                    self.send_json(reply('blue' if payload['messages'][0]['content'].isascii() else 'நீலம்'))
                else: self.send_error(404)
        child=Mock(); child.poll.return_value=None
        with HTTPServer(('127.0.0.1',0), Handler) as server, contextlib.ExitStack() as scope:
            port=server.server_address[1]
            thread=Thread(target=server.serve_forever,daemon=True); thread.start()
            scope.callback(thread.join,3); scope.callback(server.shutdown)
            scope.enter_context(patch.dict(launcher.os.environ,{'BOT_HOSTED':'','RENDER':'','OXYGEN_UNIFIED_ENTRY':''}))
            scope.enter_context(patch.object(launcher,'plan',return_value=dict(model=None,python_supported=True,native_platform=True,ollama_installed=True)))
            for func,val in [('dependencies_prepared',True),('verify_whisper',True),('require_free_port',None),('free_port',port),
                             ('dependency_python',Path('/fixture/python')),('check_dependencies',None),('available_ram_bytes',8*launcher.GIB)]:
                scope.enter_context(patch.object(launcher,func,return_value=val))
            scope.enter_context(patch.object(launcher.shutil,'disk_usage',return_value=Mock(free=launcher.GIB)))
            scope.enter_context(patch.object(launcher.shutil,'which',return_value='/fixture/ollama'))
            popen=scope.enter_context(patch.object(launcher.subprocess,'Popen',return_value=child))
            for func in ['prepare_dependencies','prepare_whisper','ask_setup','preflight_speech','checked_run']:
                scope.enter_context(patch.object(launcher,func,side_effect=AssertionError(func)))
            with contextlib.redirect_stdout(io.StringIO()) as out:
                self.assertEqual(launcher.main(['--no-downloads','--probe-local-chat']),0)
            self.assertEqual(out.getvalue().count('exact synthetic recall passed.'),2)
            self.assertEqual(popen.call_args.kwargs['env']['OLLAMA_NO_CLOUD'],'1')
            self.assertEqual(popen.call_args.kwargs['env']['OLLAMA_HOST'],f'127.0.0.1:{port}')
            self.assertEqual(calls,['/api/version','/api/tags','/api/show','/api/tags','/api/show','/api/tags','/api/chat','/api/tags','/api/chat'])
            child.terminate.assert_called_once()
