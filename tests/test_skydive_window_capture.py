"""Synthetic client-only HWND frame verification. No Windows desktop or input."""
from unittest import TestCase
from unittest.mock import Mock, patch
from PIL import Image, ImageDraw
from desktop.bridge.windows_editor import WindowsEditor,Target,NOTEPAD_NOTE
from desktop.bridge.protocol import Refused


class ClientCaptureTests(TestCase):
    def setUp(self):
        self.e=object.__new__(WindowsEditor)
        self.e.g=Mock();self.e.p=Mock()
        self.e.check_dpi=Mock();self.e.verify=Mock()
        self.t=Target(10,11,22,NOTEPAD_NOTE)
        self.e.g.GetClientRect.return_value=(0,0,300,150)
        # A real edit can have non-client border/scrollbar. The old code
        # expected these larger dimensions; Pillow's HWND capture doesn't.
        self.e.g.GetWindowRect.return_value=(98,197,418,353)
        self.e.g.ClientToScreen.side_effect=lambda hwnd,pt:(100+pt[0],200+pt[1])
        self.e.g.GetForegroundWindow.return_value=10
        self.e.g.GetAncestor.return_value=10
        self.e.g.WindowFromPoint.return_value=11
        self.e._msg=Mock(side_effect=lambda target,msg:20 if msg==0x000e else 0)
        self.frame=Image.new("RGB",(300,150),"white")
        ImageDraw.Draw(self.frame).text((20,20),"BLUEBIRD",fill="black")
    def test_bordered_editor_client_exact_capture(self):
        with patch("PIL.ImageGrab.grab",return_value=self.frame) as grab:
            rev,img=self.e.frame(self.t)
        self.assertEqual(rev.rect,(100,200,300,150))
        self.assertEqual(img.size,(300,150))
        self.assertEqual(img.tobytes(),self.frame.tobytes())
        grab.assert_called_once_with(window=self.t.edit)
        self.e.g.GetWindowRect.assert_not_called()
        self.assertEqual(self.e.verify.call_count,2)
        self.assertEqual(self.e._msg.call_count,4)
    def test_refuse_dimension_mismatch_no_resize_or_fallback(self):
        with patch("PIL.ImageGrab.grab",return_value=Image.new("RGB",(320,156))) as grab:
            with self.assertRaisesRegex(Refused,"client capture size"):
                self.e.frame(self.t)
        grab.assert_called_once_with(window=self.t.edit)
    def test_capture_error_is_fixed_redacted_reason(self):
        with patch("PIL.ImageGrab.grab",side_effect=OSError("private unknown OS path")) as grab:
            with self.assertRaisesRegex(Refused,"Selected editor client capture is unavailable"):
                self.e.frame(self.t)
        grab.assert_called_once_with(window=self.t.edit)
    def test_occlusion_and_unsupported_mapping_refuse_before_capture(self):
        with patch("PIL.ImageGrab.grab") as grab:
            self.e.g.GetAncestor.return_value=99
            self.e.p.GetWindowThreadProcessId.return_value=(1,-1)
            with self.assertRaises(Refused):self.e.frame(self.t)
            self.e.g.GetAncestor.return_value=10
            self.e.g.ClientToScreen.side_effect=lambda hwnd,p:(100+p[0]*2,200+p[1]*2)
            with self.assertRaisesRegex(Refused,"physical pixels"):self.e.frame(self.t)
        grab.assert_not_called()
    def test_changed_rect_or_selection_fails_closed_after_capture(self):
        with patch("PIL.ImageGrab.grab",return_value=self.frame):
            self.e.g.GetClientRect.side_effect=[(0,0,300,150),(0,0,310,150)]
            with self.assertRaisesRegex(Refused,"changed during review"):
                self.e.frame(self.t)
            self.e.g.GetClientRect.side_effect=None
            self.e._msg.side_effect=[20,0,20,1]
            with self.assertRaisesRegex(Refused,"changed during review"):
                self.e.frame(self.t)
    def test_blank_and_dpi_refuse(self):
        with patch("PIL.ImageGrab.grab",return_value=Image.new("RGB",(300,150),"white")):
            with self.assertRaisesRegex(Refused,"blank"):self.e.frame(self.t)
        self.e.check_dpi.side_effect=Refused("Per-monitor DPI mapping unavailable.")
        with patch("PIL.ImageGrab.grab") as grab:
            with self.assertRaisesRegex(Refused,"DPI"):self.e.frame(self.t)
        grab.assert_not_called()
