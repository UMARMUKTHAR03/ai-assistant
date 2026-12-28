"""Offline source-level native window acceptance. Does not exercise the Windows shell or mic."""
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from PIL import Image

from desktop.bridge import taskbar
from desktop.bridge.protocol import Session


class TaskbarIdentityTests(unittest.TestCase):
    def test_process_identity_system_library_and_distinct_qa_build(self):
        with patch.object(taskbar.sys, "platform", "win32"), \
             patch.object(taskbar.ctypes, "WinDLL", create=True) as load:
            api = load.return_value.SetCurrentProcessExplicitAppUserModelID
            api.return_value = 0
            for host, appid in [("com.chattpg.skydive", "ChatTPG.SkyDive.DocumentReview"),
                                ("com.chattpg.skydive.qa", "ChatTPG.SkyDive.DocumentReviewQA")]:
                with patch.object(taskbar, "HOST", host):
                    self.assertTrue(taskbar.set_process_identity())
                api.assert_called_with(appid)
            load.assert_called_with("shell32.dll", winmode=0x800)
            api.return_value = 1
            self.assertFalse(taskbar.set_process_identity())
            load.side_effect = OSError()
            self.assertFalse(taskbar.set_process_identity())

    def test_unknown_build_or_other_os_never_loads_shell(self):
        with patch.object(taskbar.ctypes, "WinDLL", create=True) as load:
            with patch.object(taskbar.sys, "platform", "linux"):
                self.assertFalse(taskbar.set_process_identity())
            with patch.object(taskbar.sys, "platform", "win32"), patch.object(taskbar, "HOST", "unrecognized"):
                self.assertFalse(taskbar.set_process_identity())
            load.assert_not_called()

    def test_embedded_icon_and_runtime_window_share_mark_in_all_sizes(self):
        icon = Path(__file__).resolve().parents[1] / "desktop" / "bridge" / "assets" / "chattpg-review.ico"
        mark = taskbar.app_mark()
        self.assertEqual(mark.getpixel((0, 0))[3], 0)
        self.assertEqual(mark.getpixel((115, 128))[:3], (37,40,55))
        sizes = [(s, s) for s in taskbar._ICON_SIZES]
        with Image.open(icon) as f:
            self.assertEqual(f.ico.sizes(), set(sizes))
            for size in sizes:
                self.assertEqual(f.ico.getimage(size).convert("RGBA").tobytes(),
                                 mark.resize(size, Image.Resampling.LANCZOS).tobytes())
        root = Mock()
        with patch("PIL.ImageTk.PhotoImage", side_effect=lambda img, master: (img.size, master)):
            taskbar.set_window_icon(root)
        root.iconphoto.assert_called_once_with(False, *((sz, root) for sz in sizes))
        self.assertEqual(len(root._chattpg_taskbar_icons), len(sizes))


class VisibilityTests(unittest.TestCase):
    def test_restore_cannot_revive_queued_request_from_before_or_during_hide(self):
        v=taskbar.VisibleGeneration(); self.assertIsNone(v.stamp())
        s=Session(now=lambda: 10); key=s.pair()
        pkt=lambda seq: dict(key=key, seq=seq, kind="find", value="Blue")
        v.update(True); before=v.stamp()
        v.update(False); s.suspend(); during=v.stamp()
        v.update(True); s.resume()
        for seq,stamp in [(1,before),(2,during)]:
            rejected=s.submit(pkt(seq),received_hidden=not v.accepts(stamp))
            self.assertEqual(rejected.seq,seq)
            self.assertIsNone(s.pending)
        after=v.stamp()
        v.update(True)  # normal visibility polls must not bump the generation
        self.assertTrue(v.accepts(after))
        fresh=s.submit(pkt(3), received_hidden=not v.accepts(after))
        self.assertIs(s.pending, fresh)
        self.assertEqual(s.expiry,190)

    def test_hide_pauses_before_iconify_and_never_destroys_or_withdraws(self):
        root=Mock(); events=[]
        root.iconify.side_effect=lambda: events.append("iconify")
        taskbar.hide_review(root, lambda: events.append("pause"))
        self.assertEqual(events, ["pause", "iconify"])
        root.withdraw.assert_not_called(); root.destroy.assert_not_called()

    def test_window_manager_events_separate_hide_restore_and_close(self):
        root=Mock();shown=Mock();hidden=Mock();stop=Mock()
        taskbar.bind_window_lifecycle(root,on_map=shown,on_unmap=hidden,on_close=stop)
        bindings={c.args[0]:c.args[1] for c in root.bind.call_args_list}
        for kind in ("<Unmap>", "<Map>"):
            bindings[kind](SimpleNamespace(widget=object()))
        shown.assert_not_called();hidden.assert_not_called()
        bindings["<Unmap>"](SimpleNamespace(widget=root))
        hidden.assert_called_once();shown.assert_not_called();stop.assert_not_called()
        bindings["<Map>"](SimpleNamespace(widget=root))
        shown.assert_called_once();stop.assert_not_called()
        root.protocol.assert_called_once_with("WM_DELETE_WINDOW",stop)
        bindings["<Escape>"](SimpleNamespace(widget=root))
        stop.assert_called_once()


if __name__ == "__main__":
    unittest.main()
