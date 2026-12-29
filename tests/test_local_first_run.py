"""Synthetic local setup: no downloads, inference, secrets, provider calls or microphones."""
import contextlib
import hashlib
import io
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
from scripts import run_local as first

class LocalFirstRun(unittest.TestCase):
    def test_hardware(self):
        g=first.GIB
        for ram,disk,tag in [(4,5,'0.6b'),(8,10,'1.7b'),(32,20,'8b'),(64,12,'14b'),(128,40,'32b'),(64,3,'0.6b')]:
            self.assertEqual(first.choose_model(ram*g,disk*g),'qwen3:'+tag)
        self.assertIsNone(first.choose_model(None,100*g))
        self.assertIsNone(first.choose_model(2*g,100*g))
        self.assertIsNone(first.choose_model(32*g,g))

    def test_private_environment(self):
        with patch.dict(os.environ,{'BOT_PROVIDER':'openai','BOT_OPENAI_API_KEY':'DONT_READ','BOT_OLLAMA_HOST':'remote.invalid',
                'TRANSCRIPTION_PROVIDER':'openai','TRANSCRIPTION_API_KEY':'DONT_READ','OXYGEN_UNIFIED_ENTRY':'pilot',
                'HTTPS_PROXY':'http://remote.invalid','PYTHONPATH':'/untrusted'}):
            env=first.local_environment(54321,8000,'qwen3:4b')
        for key,value in {'BOT_PROVIDER':'ollama','BOT_OLLAMA_HOST':'127.0.0.1','BOT_MODELS':'qwen3:4b',
            'BOT_ORIGIN':'http://127.0.0.1:8000','TRANSCRIPTION_PROVIDER':'local','OLLAMA_NO_CLOUD':'1',
            'OXYGEN_LOCAL_TEXT_BYOK':'1','OXYGEN_LOCAL_AUDIO_BYOK':'1'}.items(): self.assertEqual(env[key],value)
        self.assertNotIn('DONT_READ',str(env))
        for key in ('OXYGEN_UNIFIED_ENTRY','HTTPS_PROXY','PYTHONPATH','TRANSCRIPTION_API_KEY'): self.assertNotIn(key,env)

    def test_compose_local_provider_ui_enabled_only_on_loopback(self):
        from app import local_personal_keys_allowed
        from backend.personal_audio import enabled
        root = Path(__file__).resolve().parents[1]
        compose = (root / "compose.yaml").read_text(encoding="utf8")
        # Docker Compose config validation runs in the CI shard; check the
        # exact loopback-published service and its default/opt-out expressions.
        self.assertIn('ports: ["127.0.0.1:3000:3000"]', compose)
        self.assertIn('BOT_ORIGIN: ${BOT_ORIGIN:-http://127.0.0.1:3000}', compose)
        self.assertIn('OXYGEN_LOCAL_TEXT_BYOK: ${OXYGEN_LOCAL_TEXT_BYOK:-1}', compose)
        self.assertIn('OXYGEN_LOCAL_AUDIO_BYOK: ${OXYGEN_LOCAL_AUDIO_BYOK:-1}', compose)
        env = {"BOT_HOSTED": "1", "BOT_ORIGIN": "http://127.0.0.1:3000",
               "OXYGEN_LOCAL_TEXT_BYOK": "1", "OXYGEN_LOCAL_AUDIO_BYOK": "1"}
        self.assertTrue(local_personal_keys_allowed("0.0.0.0", env))
        for override in ({"RENDER": "true"}, {"OXYGEN_UNIFIED_ENTRY": "pilot"},
                         {"BOT_ORIGIN": "https://example.invalid"}):
            self.assertFalse(local_personal_keys_allowed("0.0.0.0", {**env, **override}))
        with patch.dict(os.environ, env, clear=True):
            self.assertTrue(enabled(None, False, False, True))
            self.assertFalse(enabled(None, False, False, False))
            self.assertFalse(enabled(None, True, False, True))
        with patch.dict(os.environ, {**env, "OXYGEN_LOCAL_AUDIO_BYOK": "0"}, clear=True):
            self.assertFalse(enabled(None, False, False, True))

    def test_whisper_integrity(self):
        data=b'fixture-whisper'
        class Fixture(io.BytesIO):
            def geturl(self): return 'https://fixture.invalid/test'
        with tempfile.TemporaryDirectory() as folder, patch.object(first,'WHISPER_SHA1',hashlib.sha1(data).hexdigest()):
            model=Path(folder)/'ggml-base.bin'
            with patch.object(first.urllib.request,'urlopen',return_value=Fixture(data)) as request:
                first.prepare_whisper(model); first.prepare_whisper(model); request.assert_called_once()
            self.assertTrue(first.verify_whisper(model)); model.write_bytes(b'wrong')
            with patch.object(first.urllib.request,'urlopen',side_effect=AssertionError('no overwrite')):
                with self.assertRaisesRegex(RuntimeError,'integrity'): first.prepare_whisper(model)
            model.unlink()
            with patch.object(first.urllib.request,'urlopen',return_value=Fixture(b'bad')):
                with self.assertRaisesRegex(RuntimeError,'integrity'): first.prepare_whisper(model)
            self.assertEqual(list(Path(folder).iterdir()),[])

    def test_reject_remote_or_unfit_metadata(self):
        good={'models':[{'name':'qwen3:4b','size':2*first.GIB}]}
        with patch.object(first,'ollama_json',side_effect=[good,{'capabilities':['completion']}]): first.verify_chat_model(12345,'qwen3:4b',24*first.GIB)
        with patch.object(first,'ollama_json',side_effect=[good,{'capabilities':['completion'],'remote_host':'cloud.invalid'}]):
            with self.assertRaisesRegex(RuntimeError,'verified local'): first.verify_chat_model(12345,'qwen3:4b',24*first.GIB)
        with patch.object(first,'ollama_json',return_value=good):
            with self.assertRaisesRegex(RuntimeError,'memory'): first.verify_chat_model(12345,'qwen3:4b',4*first.GIB)

    def test_fresh_start_entrypoint(self):
        report={'model':'qwen3:4b','python_supported':True,'ollama_installed':True,'native_platform':True,'project_disk_ok':True}
        child=Mock(); child.poll.return_value=None
        with contextlib.ExitStack() as s:
            s.enter_context(patch.dict(os.environ,{'RENDER':'','OXYGEN_UNIFIED_ENTRY':''}))
            s.enter_context(patch.object(first,'plan',return_value=report))
            s.enter_context(patch.object(first,'require_free_port'))
            s.enter_context(patch.object(first,'dependencies_prepared',return_value=False))
            consent=s.enter_context(patch.object(first,'ask_setup',return_value=False))
            s.enter_context(patch.object(first,'free_port',return_value=45678))
            deps=s.enter_context(patch.object(first,'prepare_dependencies',return_value=Path('/fixture/python')))
            whisper=s.enter_context(patch.object(first,'prepare_whisper'))
            s.enter_context(patch.object(first.shutil,'which',return_value='/fixture/ollama'))
            popen=s.enter_context(patch.object(first.subprocess,'Popen',return_value=child))
            s.enter_context(patch.object(first,'wait_for_ollama'))
            s.enter_context(patch.object(first,'ollama_json',return_value={'models':[]}))
            verified=s.enter_context(patch.object(first,'verify_chat_model'))
            speech=s.enter_context(patch.object(first,'preflight_speech'))
            run=s.enter_context(patch.object(first,'checked_run'))
            s.enter_context(contextlib.redirect_stdout(io.StringIO()))
            self.assertEqual(first.main(['--plan']),0)
            consent.assert_not_called(); deps.assert_not_called(); popen.assert_not_called()
            self.assertEqual(first.main([]),2); deps.assert_not_called(); popen.assert_not_called()
            consent.return_value=True; self.assertEqual(first.main(['--yes']),0)
            deps.assert_called_once(); whisper.assert_called_once(); verified.assert_called_once(); speech.assert_called_once()
            self.assertEqual(popen.call_args.args[0],['/fixture/ollama','serve'])
            self.assertEqual(popen.call_args.kwargs['env']['OLLAMA_NO_CLOUD'],'1')
            self.assertEqual(run.call_args_list[0].args[0],['/fixture/ollama','pull','qwen3:4b'])
            app=run.call_args_list[1].args[0]
            self.assertIn('--accounts',app); self.assertIn('qwen3:4b',app); self.assertIn('127.0.0.1',app)
            child.terminate.assert_called_once()

if __name__=='__main__': unittest.main()
