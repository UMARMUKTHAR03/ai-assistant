"""Offline protocol/target tests plus a real OCR run through the authenticated Sky Dive HTTP route."""
import base64
import hashlib
from io import BytesIO
import json
from pathlib import Path
import shutil
import struct
import unittest
from unittest.mock import Mock

from desktop.bridge import protocol as p
from desktop.bridge.native import read_message,write_message
from desktop.bridge.windows_editor import WindowsEditor, Revision, Target, NOTEPAD_NOTE, WORDPAD_NOTE, trusted_product
from tests import test_accounts
from tests.test_screen_guide import frame


class ProtocolTests(unittest.TestCase):
    def setUp(self):
        self.clock=10
        self.s=p.Session(now=lambda:self.clock)
    def packet(self,key,seq=1,kind="find",value="Account"):
        return dict(key=key,seq=seq,kind=kind,value=value)
    def test_pairing_is_local_only_and_stop_revokes(self):
        with self.assertRaises(p.Refused): self.s.submit({"pair":True})
        key=self.s.pair()
        with self.assertRaises(p.Refused): self.s.submit(self.packet("other"))
        a=self.s.submit(self.packet(key));self.s.stop()
        with self.assertRaises(p.Refused): self.s.consume(a)
        with self.assertRaises(p.Refused): self.s.submit(self.packet(key))
        self.assertNotEqual(self.s.pair(),key)
    def test_single_proposal_exact_sequence_and_expiration(self):
        key=self.s.pair()
        a=self.s.submit(self.packet(key))
        with self.assertRaises(p.Refused):self.s.submit(self.packet(key,2))
        self.s.consume(a)
        with self.assertRaises(p.Refused):self.s.consume(a)
        with self.assertRaises(p.Refused):self.s.submit(self.packet(key))
        b=self.s.submit(self.packet(key,2));self.clock+=31
        with self.assertRaises(p.Refused): self.s.consume(b)
        self.clock+=p.SESSION_SECONDS
        with self.assertRaises(p.Refused):self.s.submit(self.packet(key,3))
    def test_minimize_cancels_pending_and_restore_does_not_replay(self):
        key=self.s.pair(); expiry=self.s.expiry
        a=self.s.submit(self.packet(key)); self.assertIs(self.s.suspend(),a)
        self.assertTrue(self.s.suspended);self.assertIsNone(self.s.pending)
        with self.assertRaises(p.Refused):self.s.consume(a)
        self.assertIsNone(self.s.suspend())  # repeated OS unmap is harmless
        b=self.s.submit(self.packet(key,2))
        self.assertIsNone(self.s.pending)
        self.assertEqual(b.seq,2)
        with self.assertRaises(p.Refused):self.s.consume(b)
        self.s.resume();self.assertFalse(self.s.suspended)
        self.assertEqual(self.s.expiry,expiry);self.assertIsNone(self.s.pending)
        for seq in (1,2):
            with self.assertRaises(p.Refused):self.s.submit(self.packet(key,seq))
        c=self.s.submit(self.packet(key,3));self.assertIs(self.s.pending,c)
        self.s.consume(c);self.assertIsNone(self.s.pending)
    def test_queued_while_hidden_not_reviewed_after_restore(self):
        key=self.s.pair()
        self.s.suspend();self.s.resume()
        received_before_restore=self.s.submit(self.packet(key),received_hidden=True)
        self.assertIsNone(self.s.pending)
        with self.assertRaises(p.Refused):self.s.consume(received_before_restore)
        next_visible=self.s.submit(self.packet(key,2));self.assertIs(self.s.pending,next_visible)
    def test_hidden_does_not_relax_validation_or_extend_expiry(self):
        key=self.s.pair(); self.s.suspend()
        for packet in (self.packet("wrong"),self.packet(key,2),self.packet(key,1,"shell","bad")):
            with self.assertRaises(p.Refused):self.s.submit(packet)
        self.assertEqual(self.s.sequence,0);self.assertIsNone(self.s.pending)
        self.clock+=p.SESSION_SECONDS;self.s.resume()
        with self.assertRaises(p.Refused):self.s.submit(self.packet(key))
        self.assertFalse(self.s.active())
    def test_supported_grammar_and_bounded_framing(self):
        for k,v in [("shell","hello"),("enter","hello"),("click","-100,200"),("insert","a\nEnter"),("insert","\x00"),("insert","\u202eabc"),("scroll","123"),("insert","X"*121)]:
            with self.subTest(k=k,v=v),self.assertRaises(p.Refused):p.validate(k,v)
        for k,v in [("insert","தமிழ் test"),("find","Account settings"),("click","Chapter 2"),("scroll","up")]:
            self.assertEqual(p.validate(k,v),(k,v))
        m={"kind":"find","value":"Account"}
        buf=BytesIO();write_message(buf,m);buf.seek(0);self.assertEqual(read_message(buf),m)
        for raw in [struct.pack("<I",5000),struct.pack("<I",0),b"\x01",struct.pack("<I",9)+b"{}",struct.pack("<I",2)+b"[]",struct.pack("<I",13)+b'{"a":1,"a":1}']:
            with self.assertRaises((ValueError,EOFError)):read_message(BytesIO(raw))
    def test_extension_identity_and_scope(self):
        manifest=json.loads(Path("desktop/bridge/chrome/manifest.json").read_text())
        key=hashlib.sha256(base64.b64decode(manifest["key"])).hexdigest()[:32]
        self.assertEqual("".join(chr(97+int(n,16)) for n in key),p.EXTENSION)
        self.assertEqual(manifest["permissions"],["nativeMessaging","activeTab"])
        self.assertEqual(manifest["externally_connectable"]["matches"],[p.ORIGIN+"/*"])
        self.assertNotIn("content_scripts",manifest)
        self.assertNotIn("host_permissions",manifest)


class LocalBuildTests(unittest.TestCase):
    def test_separate_offline_pilot_identity_and_scope(self):
        from tempfile import TemporaryDirectory
        from scripts.skydive_prepare_local_qa import prepare, LOCAL, QA_ID
        with TemporaryDirectory() as temp:
            out=prepare(Path.cwd(),Path(temp)/"qa")
            self.assertFalse((out/".git").exists())
            self.assertFalse((out/".env").exists())
            self.assertFalse((out/"data").exists())
            manifest=json.loads((out/"desktop/bridge/chrome/manifest.json").read_text())
            self.assertEqual(manifest["externally_connectable"]["matches"],["http://127.0.0.1/*"])
            sha=hashlib.sha256(base64.b64decode(manifest["key"])).hexdigest()[:32]
            self.assertEqual("".join(chr(97+int(c,16)) for c in sha),QA_ID)
            self.assertNotEqual(QA_ID,p.EXTENSION)
            for f in ["desktop/bridge/protocol.py","desktop/bridge/chrome/worker.js","web/js/sky-companion.js"]:
                contents=(out/f).read_text()
                self.assertIn(LOCAL,contents);self.assertNotIn(p.ORIGIN,contents)
            self.assertIn('"com.chattpg.skydive.qa"',(out/"desktop/bridge/protocol.py").read_text())
            self.assertIn('SkyDiveQA',(out/"desktop/bridge/register_windows.py").read_text())
            with self.assertRaises(ValueError):prepare(Path.cwd(),out)


class TargetTests(unittest.TestCase):
    def test_verified_installed_apps_only(self):
        pf,win=r"C:\Program Files",r"C:\Windows"
        for suffix,product in [(r"WindowsApps\Microsoft.WindowsNotepad_11.1.20.100_x64__8wekyb3d8bbwe\Notepad\Notepad.exe",NOTEPAD_NOTE),(r"Windows NT\Accessories\wordpad.exe",WORDPAD_NOTE)]:
            self.assertEqual(trusted_product(pf+"\\"+suffix,pf,win),product)
        self.assertEqual(trusted_product(win+r"\System32\notepad.exe",pf,win),NOTEPAD_NOTE)
        for path in [r"C:\Temp\notepad.exe",r"C:\Windows\System32\cmd.exe",r"\\server\docs\notepad.exe",pf+r"\WindowsApps\fake\notepad.exe"]:
            self.assertIsNone(trusted_product(path,pf,win))
    def setUp(self):
        self.e=object.__new__(WindowsEditor);self.e.g=Mock();self.e.g.GetWindowLong.return_value=0
        self.e._msg=Mock()
        self.t=Target(101,111,222,NOTEPAD_NOTE)
        self.r=Revision(self.t,(0,0,350,150),15,0,b"fixture")
        self.img=Mock(size=(350,150));self.e.frame=Mock(return_value=(self.r,self.img))
    def test_physical_notepad_launch_fixed_system_path_no_shell_or_remote_protocol(self):
        from tempfile import TemporaryDirectory
        from unittest.mock import patch
        with TemporaryDirectory() as tmp:
            system=Path(tmp)/"System32";system.mkdir();exe=system/"notepad.exe";exe.write_bytes(b"fixture")
            self.e.a=Mock();self.e.a.GetSystemDirectory.return_value=str(system)
            with patch("subprocess.Popen") as launch:
                self.e.open_notepad(lambda:True)
                launch.assert_called_once_with([str(exe.resolve())],cwd=str(system.resolve()),shell=False,close_fds=True)
                launch.reset_mock()
                with self.assertRaises(p.Refused):self.e.open_notepad(lambda:False)
                exe.unlink();other=Path(tmp)/"other.exe";other.write_bytes(b"fixture");exe.symlink_to(other)
                with self.assertRaises(p.Refused):self.e.open_notepad(lambda:True)
                launch.assert_not_called()
        with self.assertRaises(p.Refused):p.validate("launch","notepad")
    def op(self,kind,value):return p.Proposal(1,kind,value,123)
    def test_revoked_changed_and_selected_text_no_input(self):
        for revision,guard in [(self.r,False),(Revision(self.t,(0,0,350,150),14,0,b"different"),True)]:
            with self.assertRaises(p.Refused):self.e.apply(self.op("insert","abc"),revision,None,lambda:guard)
        self.e._msg.assert_not_called()
        bad=Revision(self.t,self.r.rect,15,0x00010003,b"fixture")
        self.e.frame.return_value=(bad,self.img)
        with self.assertRaises(p.Refused):self.e.apply(self.op("insert","abc"),bad,None,lambda:True)
        self.e._msg.assert_not_called()
    def test_scoped_mouse_scroll_and_literal_insert(self):
        self.e.apply(self.op("click","Chapter"),self.r,{"x":50,"y":50},lambda:True)
        self.assertEqual([c.args[:2] for c in self.e._msg.call_args_list],[(self.t,0x201),(self.t,0x202)])
        self.e.apply(self.op("scroll","down"),self.r,None,lambda:True)
        self.assertIn(((self.t,0x115,1),{}),self.e._msg.call_args_list)
        self.e._msg.side_effect=lambda target,msg,*args:20 if msg==0x000e else 0
        self.e.apply(self.op("insert","hello"),self.r,None,lambda:True)
        self.assertIn((self.t,0x00c2,1),[x.args[:3] for x in self.e._msg.call_args_list])
    def test_wordpad_cannot_click_or_insert(self):
        wp=Target(100,121,222,WORDPAD_NOTE)
        r=Revision(wp,self.r.rect,15,0,b"fixture");self.e.frame.return_value=(r,self.img)
        for kind in ("click","insert"):
            with self.assertRaises(p.Refused):self.e.apply(self.op(kind,"abc"),r,{"x":50,"y":50},lambda:True)
        self.e._msg.assert_not_called()


class ScreenHTTPAcceptance(unittest.TestCase):
    setUp=test_accounts.HostedTests.setUp
    client=test_accounts.HostedTests.client
    signup=test_accounts.HostedTests.signup

    @unittest.skipUnless(shutil.which("tesseract"),"Tesseract required")
    def test_real_ocr_http_no_credentials_or_saved_image(self):
        self.signup(self.a,"OCRfixture")
        payload=frame()
        resp=self.a.post("/api/skydive",json={"question":"Find Settings","frame":payload})
        self.assertEqual(resp.status_code,200,resp.text)
        body=resp.json()
        self.assertEqual(body["engine"],"Text recognition",body)
        self.assertEqual(len(body["points"]),1,body)
        marker=body["points"][0]
        self.assertEqual(marker["label"],"Settings")
        self.assertTrue(30<marker["x"]<60 and 30<marker["y"]<50)
        self.assertIn("Settings",body["answer"])
        self.assertFalse(self.a.get("/api/history").json()["messages"])
        for f in self.root.rglob("*"):
            if f.is_file():
                data=f.read_bytes();self.assertNotIn(payload.encode(),data)
                self.assertNotIn(base64.b64decode(payload),data)
