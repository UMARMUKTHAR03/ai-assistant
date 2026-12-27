"""Windows OCR/audio helper boundary. Every Windows execution is mocked."""
import ctypes
import io
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from PIL import Image
from backend import attachments as mod


class AttachmentWindowsRunnerTests(unittest.TestCase):
    def test_system_directory_comes_from_os_not_environment(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            def system_directory(buffer, size):
                self.assertEqual(size, 32768)
                buffer.value = str(root)
                return len(buffer.value)
            getter = Mock(side_effect=system_directory)
            dll = Mock(GetSystemDirectoryW=getter)
            with patch.object(mod.sys, 'platform', 'win32'), \
                    patch.object(ctypes, 'WinDLL', return_value=dll, create=True) as load, \
                    patch.dict(mod.os.environ, {'SystemRoot':'untrusted', 'PATH':'untrusted'}):
                self.assertEqual(mod._windows_system_directory(), root)
                load.assert_called_once_with('kernel32.dll',use_last_error=True)
                self.assertEqual(getter.restype, ctypes.c_uint)
                getter.side_effect = lambda buffer,size: size
                self.assertIsNone(mod._windows_system_directory())
                load.side_effect = OSError('fixture unavailable')
                self.assertIsNone(mod._windows_system_directory())
        with patch.object(mod.sys,'platform','linux'), patch.object(ctypes,'WinDLL',create=True) as load:
            self.assertIsNone(mod._windows_system_directory());load.assert_not_called()

    def test_exact_system_executable_no_path_fallback(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); exe=root/'WindowsPowerShell'/'v1.0'/'powershell.exe'
            exe.parent.mkdir(parents=True)
            with patch.object(mod,'_windows_system_directory', return_value=root), patch.object(mod.shutil,'which') as which:
                self.assertIsNone(mod._windows_powershell())
                exe.write_bytes(b'synthetic filename; never executed')
                self.assertEqual(mod._windows_powershell(),exe)
                which.assert_not_called()
            with patch.object(mod,'_windows_system_directory',return_value=Path('relative')):
                self.assertIsNone(mod._windows_powershell())

    def test_fixed_script_arguments_no_policy_override_and_cleanup(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); helper=root/'powershell.exe'; src=root/'image fixture & punctuation.png'
            src.write_bytes(b'fixture'); dest=root/'audio fixture.wav'; seen=[]
            def run(argv,**kw):
                script=Path(argv[5]);seen.append(script)
                self.assertEqual(argv[:5],[str(helper),'-NoLogo','-NoProfile','-NonInteractive','-File'])
                self.assertNotIn('-ExecutionPolicy',argv); self.assertNotIn('Bypass',argv)
                self.assertEqual(kw['stdin'],subprocess.DEVNULL)
                self.assertFalse(kw['shell']);self.assertTrue(kw['capture_output'])
                self.assertEqual(Path(kw['cwd']),script.parent)
                self.assertIn("$ErrorActionPreference = 'Stop'",script.read_text())
                if kw['timeout']==25:
                    self.assertEqual(script.read_text(),mod._PS_OCR)
                    self.assertEqual(argv[6:],[str(src)])
                else:
                    self.assertEqual(kw['timeout'],45)
                    self.assertEqual(script.read_text(),mod._PS_TRANSCODE_WAV)
                    self.assertEqual(argv[6:],[str(src),str(dest)])
                return subprocess.CompletedProcess(argv,0,'fixture','')
            with patch.object(mod,'_windows_powershell',return_value=helper),patch.object(mod.subprocess,'run',side_effect=run) as call:
                self.assertEqual(mod._run_ps_script(mod._PS_OCR,str(src),timeout=25).returncode,0)
                self.assertEqual(mod._run_ps_script(mod._PS_TRANSCODE_WAV,str(src),str(dest),timeout=45).returncode,0)
                self.assertEqual(call.call_count,2)
                for script in seen:self.assertFalse(script.parent.exists())
                # No arbitrary code, injected switch, relative or malformed path,
                # wrong arity, or excessive timeout can launch the helper.
                cases=[('custom code',(str(src),),25),(mod._PS_OCR,('-ExecutionPolicy',),25),
                       (mod._PS_OCR,('relative.png',),25),(mod._PS_OCR,(str(src)+'\x00',),25),
                       (mod._PS_OCR,(str(src),str(dest)),25),(mod._PS_TRANSCODE_WAV,(str(src),),45),
                       (mod._PS_OCR,(str(src),),46),(mod._PS_OCR,(str(src),),False)]
                for script,args,timeout in cases:
                    with self.subTest(script=script[:15],args=args,timeout=timeout):
                        self.assertIsNone(mod._run_ps_script(script,*args,timeout=timeout))
                self.assertEqual(call.call_count,2)

    def test_policy_block_missing_helper_and_timeout_never_retry(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); helper=root/'powershell.exe'; src=root/'fixture.png'; src.write_bytes(b'fixture')
            temp_scripts=[]
            def timeout(argv,**kw):
                temp_scripts.append(Path(argv[5]));raise subprocess.TimeoutExpired(argv,kw['timeout'])
            with patch.object(mod,'_windows_powershell',return_value=helper),patch.object(mod.subprocess,'run',side_effect=timeout) as call:
                self.assertIsNone(mod._run_ps_script(mod._PS_OCR,str(src),timeout=25));self.assertEqual(call.call_count,1)
                self.assertFalse(temp_scripts[0].parent.exists())
            with patch.object(mod,'_windows_powershell',return_value=helper),patch.object(mod.subprocess,'run',side_effect=OSError('fixture denied')) as call:
                self.assertIsNone(mod._run_ps_script(mod._PS_OCR,str(src),timeout=25)); self.assertEqual(call.call_count,1)
            with patch.object(mod,'_windows_powershell',return_value=None),patch.object(mod.subprocess,'run') as call:
                self.assertIsNone(mod._run_ps_script(mod._PS_OCR,str(src),timeout=25));call.assert_not_called()
            with patch.object(mod,'_windows_powershell',return_value=helper),patch.object(mod.subprocess,'run',return_value=subprocess.CompletedProcess([],1,'','Policy denied')) as call:
                self.assertEqual(mod._run_ps_script(mod._PS_OCR,str(src),timeout=25).returncode,1);self.assertEqual(call.call_count,1)

    def test_unavailable_windows_ocr_and_transcode_report_honestly(self):
        buf=io.BytesIO();Image.new('RGB',(8,8),'red').save(buf,format='PNG')
        raw=buf.getvalue()
        with tempfile.TemporaryDirectory() as tmp:
            destination=Path(tmp)/'fixture.wav'
            for failed in (None,subprocess.CompletedProcess([],1,'','policy denied')):
                with patch.object(mod.sys,'platform','win32'),patch.object(mod,'_run_ps_script',return_value=failed) as helper:
                    out=mod.extract_attachment('fixture.png',raw)['content']
                    self.assertIn('Local OCR unavailable',out);self.assertNotIn('none detected',out)
                    self.assertFalse(mod._transcode_to_wav(b'synthetic','.mp4',destination))
                    self.assertEqual(helper.call_count,2)
                    input_paths=[Path(c.args[1]) for c in helper.call_args_list]
                    self.assertTrue(all(not p.parent.exists() for p in input_paths))
            with patch.object(mod.sys,'platform','win32'),patch.object(mod,'_run_ps_script',return_value=subprocess.CompletedProcess([],0,'  OCR\n text ','') ):
                self.assertEqual(mod._ocr_png_bytes(raw),'OCR text')

    def test_nonwindows_unavailable_never_falls_back_to_powershell(self):
        with tempfile.TemporaryDirectory() as tmp:
            destination=Path(tmp)/'fixture.wav'
            with patch.object(mod.sys,'platform','linux'),patch.object(mod.shutil,'which',return_value=None), \
                    patch.object(mod,'_run_ps_script') as powershell,patch.object(mod.subprocess,'run') as run:
                self.assertIsNone(mod._ocr_png_bytes(b'synthetic'));self.assertFalse(mod._transcode_to_wav(b'synthetic','.mp4',destination))
                powershell.assert_not_called();run.assert_not_called()
            with patch.object(mod.sys,'platform','linux'),patch.object(mod.shutil,'which',return_value='/fixture/tool'), \
                    patch.object(mod,'_run_ps_script') as powershell,patch.object(mod.subprocess,'run',side_effect=subprocess.TimeoutExpired(['/fixture/tool'],25)) as run:
                self.assertIsNone(mod._ocr_png_bytes(b'synthetic'));self.assertFalse(mod._transcode_to_wav(b'synthetic','.mp4',destination))
                powershell.assert_not_called();self.assertEqual(run.call_count,2)
                self.assertEqual(run.call_args_list[0].args[0][0],'/fixture/tool')

if __name__=='__main__': unittest.main()
