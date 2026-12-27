"""Local voice security regression: mocked Windows, actual offline Linux WAV."""
import io
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch
import wave
from backend import files_gen as files
from backend import tts_engine as tts


def wave_fixture():
    out=io.BytesIO()
    with wave.open(out,"wb") as wav:
        wav.setparams((1,2,22050,0,"NONE",""))
        wav.writeframes(b"\x01\x01"*2205)
    return out.getvalue()


class WindowsRunnerTests(unittest.TestCase):
    def test_fixed_script_absolute_executable_no_bypass_no_interpolation(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            trusted=root/"WindowsPowerShell"/"powershell.exe"
            txt=root/"text; no execution.txt"
            dst=root/"output.wav"
            dangerous='"; Write-Output injected; #'
            txt.write_text(dangerous,encoding="utf-8")
            generated=[]
            def executed(argv,**kwargs):
                self.assertEqual(argv[:5],[str(trusted),"-NoLogo","-NoProfile","-NonInteractive","-File"])
                script=Path(argv[5])
                self.assertEqual(script.read_text(encoding="utf-8"),files._PS_TTS_WAV)
                generated.append(script)
                self.assertEqual(argv[6:],[str(txt),str(dst),"ta"])
                self.assertNotIn(dangerous,argv)
                self.assertFalse(kwargs["shell"])
                self.assertEqual(kwargs["stdin"],subprocess.DEVNULL)
                self.assertEqual(kwargs["timeout"],25)
                self.assertNotIn("Bypass",argv)
                return subprocess.CompletedProcess(argv,0,"","")
            with patch.object(files,"_system_powershell",return_value=trusted),patch.object(files.subprocess,"run",side_effect=executed):
                result=files._run_ps(files._PS_TTS_WAV,str(txt),str(dst),"ta",timeout=25)
                self.assertEqual(result.returncode,0)
            self.assertFalse(generated[0].exists()) # cleanup always

    def test_system_binary_resolved_from_windows_api_not_path(self):
        import ctypes
        from types import SimpleNamespace
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)/"System32"
            executable=root/"WindowsPowerShell"/"v1.0"/"powershell.exe"
            executable.parent.mkdir(parents=True)
            executable.touch()
            def system_directory(buffer,length):
                buffer.value=str(root)
                return len(str(root))
            fake=SimpleNamespace(kernel32=SimpleNamespace(GetSystemDirectoryW=system_directory))
            with patch.object(files,"_is_windows_os",return_value=True),patch.object(ctypes,"windll",fake,create=True), \
                    patch.dict(os.environ,{"PATH":"untrusted","SystemRoot":"untrusted"}):
                self.assertEqual(files._system_powershell(),executable)
                executable.unlink()
                with self.assertRaises(files.FileGenerationBlocked):
                    files._system_powershell()

    def test_policy_denial_and_invalid_script_fail_closed(self):
        with patch.object(files,"_system_powershell",return_value=Path("/trusted/powershell.exe")),patch.object(files.subprocess,"run",return_value=subprocess.CompletedProcess([],1,"","policy blocked")) as run:
            with patch.object(files,"_CACHED_TTS_LANGS",None):
                self.assertEqual(files.installed_tts_languages(),{})
                self.assertEqual(files.installed_tts_languages(),{})
            run.assert_called_once()
            with self.assertRaises(files.FileGenerationBlocked):
                files._run_ps("arbitrary; code")
            with self.assertRaises(files.FileGenerationBlocked):
                files._run_ps(files._PS_TTS_WAV,"relative.txt","relative.wav","ta")
            run.assert_called_once()

    def test_timeout_cleans_temp_script(self):
        seen=[]
        def denied(argv,**kwargs):
            seen.append(Path(argv[5]))
            raise subprocess.TimeoutExpired(argv,15)
        with patch.object(files,"_system_powershell",return_value=Path("/trusted/powershell.exe")),patch.object(files.subprocess,"run",side_effect=denied):
            with self.assertRaisesRegex(files.FileGenerationBlocked,"unavailable"):
                files._run_ps(files._PS_LIST_VOICES,timeout=15)
        self.assertFalse(seen[0].exists())


class LocalVoiceTests(unittest.TestCase):
    def test_windows_opt_in_only_and_native_voice_preserved(self):
        with patch.object(tts,"_is_windows",return_value=True),patch.object(tts,"installed_tts_languages",return_value={"en":"Windows English"}),patch.object(tts,"_windows_espeak_voice",return_value=True) as probe:
            with patch.dict(os.environ,{"OXYGEN_WINDOWS_ESPEAK_LOCAL":"0"}):
                self.assertEqual(tts._local_languages(),{"en":"Windows English"})
                probe.assert_not_called()
            with patch.dict(os.environ,{"OXYGEN_WINDOWS_ESPEAK_LOCAL":"1"}):
                self.assertEqual(tts._local_languages(),{"en":"Windows English","ta":"espeak-ng-ta"})
                probe.assert_called_once_with("ta")

    def test_windows_voice_discovery_is_bounded_without_synthesis(self):
        tts._windows_espeak_voice.cache_clear()
        self.addCleanup(tts._windows_espeak_voice.cache_clear)
        with patch.object(tts,"_is_windows",return_value=True),patch.object(tts.importlib.util,"find_spec",return_value=object()), \
                patch.object(tts.subprocess,"run",return_value=subprocess.CompletedProcess([],0,b"",b"")) as run:
            self.assertTrue(tts._windows_espeak_voice("ta"))
            self.assertTrue(tts._windows_espeak_voice("ta"))
            self.assertFalse(tts._windows_espeak_voice("bad"))
            run.assert_called_once()
            self.assertEqual(run.call_args.args[0][-2:],["--check-language","ta"])
            self.assertEqual(run.call_args.kwargs["stdin"],subprocess.DEVNULL)
            self.assertEqual(run.call_args.kwargs["timeout"],5)
            self.assertFalse(run.call_args.kwargs["shell"])
    def test_windows_local_worker_fixed_language_and_stripped_secrets(self):
        fixture=wave_fixture()
        with patch.dict(os.environ,{"OXYGEN_WINDOWS_ESPEAK_LOCAL":"1","OPENAI_API_KEY":"private-fixture","PYTHONPATH":"untrusted"}),patch.object(tts,"_is_windows",return_value=True),patch.object(tts,"installed_tts_languages",return_value={"en":"English"}),patch.object(tts,"_windows_espeak_voice",return_value=True),patch.object(tts.subprocess,"run",return_value=subprocess.CompletedProcess([],0,fixture,b"")) as run:
            text="இது சோதனை."
            self.assertEqual(tts.synthesize_speech(text,config={"tts_mode":"auto","openai_api_key":"fixture"})[:2],("audio/wav",fixture))
        argv=run.call_args.args[0]; opts=run.call_args.kwargs
        self.assertEqual(argv[-1],"ta")
        self.assertEqual(argv[1],"-I")
        self.assertTrue(Path(argv[2]).is_absolute())
        self.assertTrue(argv[2].endswith("espeak_worker.py"))
        self.assertEqual(opts["input"],text.encode())
        self.assertFalse(opts["shell"])
        self.assertNotIn("OPENAI_API_KEY",opts["env"])
        self.assertNotIn("PYTHONPATH",opts["env"])
        self.assertNotIn(text,argv)

    def test_failed_voice_probe_not_advertised_and_auto_never_cloud(self):
        with patch.dict(os.environ,{"OXYGEN_WINDOWS_ESPEAK_LOCAL":"1"}),patch.object(tts,"_is_windows",return_value=True),patch.object(tts,"installed_tts_languages",return_value={"en":"English"}),patch.object(tts,"_windows_espeak_voice",return_value=False),patch.object(tts,"_synthesize_openai_tts") as paid,patch.object(tts,"_synthesize_edge_tts") as edge:
            self.assertNotIn("ta",tts.tts_capabilities()["localLanguages"])
            with self.assertRaisesRegex(files.FileGenerationBlocked,"Tamil"):
                tts.synthesize_speech("இது சோதனை.",config={"tts_mode":"auto","openai_api_key":"fixture","allow_cloud_tts":True})
            with self.assertRaisesRegex(files.FileGenerationBlocked,"Tamil"):
                tts.synthesize_speech("இது சோதனை.",config={"tts_mode":"local","openai_api_key":"fixture"})
            paid.assert_not_called()
            edge.assert_not_called()

    def test_explicit_remote_modes_remain_separate(self):
        with patch.object(tts,"_synthesize_openai_tts",return_value=("audio/mpeg",b"provider","openai:fixture")) as paid,patch.object(tts,"_synthesize_edge_tts",return_value=("audio/mpeg",b"provider","edge:fixture")) as edge:
            self.assertEqual(tts.synthesize_speech("Hello",config={"tts_mode":"openai","openai_api_key":"fixture"})[2],"openai:fixture")
            self.assertEqual(tts.synthesize_speech("Hello",config={"tts_mode":"edge"})[2],"edge:fixture")
            paid.assert_called_once()
            edge.assert_called_once()
            with self.assertRaises(files.FileGenerationBlocked):
                tts.synthesize_speech("Hello",config={"tts_mode":"openai"})

    def test_checked_wav_rejects_truncated(self):
        self.assertEqual(tts._checked_wav(wave_fixture()),wave_fixture())
        for data in (b"RIFF"+b"x"*100,wave_fixture()[:-50],b""):
            with self.assertRaises(files.FileGenerationBlocked):
                tts._checked_wav(data)

    @unittest.skipIf(os.name=="nt","Linux/Compose local eSpeak QA; physical Windows pending")
    def test_actual_local_english_tamil_wavs(self):
        for text,lang in (("Local voice test.","en"),("இது உள்ளூர் குரல் சோதனை.","ta")):
            with self.subTest(language=lang),patch("backend.tts_engine.httpx.post",side_effect=AssertionError("no provider call")):
                mime,wav,label=tts.synthesize_speech(text,config={"tts_mode":"local"})
                self.assertEqual((mime,label),("audio/wav","local:espeak-ng-"+lang))
                self.assertEqual(tts._checked_wav(wav),wav)
                with wave.open(io.BytesIO(wav),"rb") as audio:
                    self.assertTrue(any(audio.readframes(audio.getnframes())))
