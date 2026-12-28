"""Process-local presentation for the optional Windows review window. No launcher or listener."""
import ctypes
import sys
from threading import Lock

from desktop.bridge.protocol import HOST

# IDs are project constants, not a window title, browser input or a user profile.
_APP_IDS = {
    "com.chattpg.skydive": "ChatTPG.SkyDive.DocumentReview",
    "com.chattpg.skydive.qa": "ChatTPG.SkyDive.DocumentReviewQA",
}
_ICON_SIZES = (16, 24, 32, 48, 64, 128, 256)


def set_process_identity():
    """Before creating any UI: identify this process only, never the parent Chrome process."""
    if sys.platform != "win32" or HOST not in _APP_IDS:
        return False
    try:
        # Only load the system copy of shell32.dll (LOAD_LIBRARY_SEARCH_SYSTEM32).
        shell = ctypes.WinDLL("shell32.dll", winmode=0x00000800)
        identify = shell.SetCurrentProcessExplicitAppUserModelID
        identify.argtypes = [ctypes.c_wchar_p]
        identify.restype = ctypes.c_long  # Windows HRESULT
        return identify(_APP_IDS[HOST]) == 0
    except (AttributeError, OSError):
        return False  # taskbar grouping is cosmetic, not an approval boundary


def app_mark():
    """Our own monochrome play badge, authored from basic shapes; independent of OS assets."""
    from PIL import Image, ImageDraw
    img = Image.new("RGBA", (256, 256))
    draw = ImageDraw.Draw(img)
    draw.rounded_rectangle((16, 16, 239, 239), radius=73, fill="#ecedf2",
                           outline="#454956", width=7)
    draw.polygon(((107, 80), (107, 176), (177, 128)), fill="#252837")
    return img


def set_window_icon(root):
    """The real mapped Tk toplevel supplies its icons to Windows, not to the webpage."""
    from PIL import Image, ImageTk
    mark = app_mark()
    photos = tuple(ImageTk.PhotoImage(mark.resize((s, s), Image.Resampling.LANCZOS),
                                       master=root) for s in _ICON_SIZES)
    root.iconphoto(False, *photos)
    root._chattpg_taskbar_icons = photos  # keep Tk images for the life of this window


def hide_review(root, pause):
    # Revoke locally before going off screen. Do not withdraw/destroy:
    # the ordinary Windows taskbar remains the restore mechanism.
    pause()
    root.iconify()


def bind_window_lifecycle(root, *, on_map, on_unmap, on_close):
    # A real Unmap invalidates the old generation even if a quick restore has
    # already made the window visible by the time Tk dispatches the event.
    root.bind("<Unmap>", lambda ev: on_unmap() if ev.widget is root else None)
    root.bind("<Map>", lambda ev: on_map() if ev.widget is root else None)
    root.protocol("WM_DELETE_WINDOW", on_close)
    root.bind("<Escape>", lambda ev: on_close())


class VisibleGeneration:
    """A queued request is eligible only in the same uninterrupted period of visibility."""
    def __init__(self):
        self._lock = Lock()
        self._number = 0
        self._shown = False

    def update(self, shown):
        with self._lock:
            if shown != self._shown:
                self._number += 1
                self._shown = shown

    def stamp(self):
        with self._lock:
            return self._number if self._shown else None

    def accepts(self, stamp):
        return stamp is not None and stamp == self.stamp()
