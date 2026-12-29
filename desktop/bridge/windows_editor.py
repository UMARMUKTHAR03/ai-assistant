"""Allowlisted, window-addressed Win32 document actions. Never use global SendInput, clipboard or hotkeys.

Capture only the text control selected in the physical companion, using Pillow's window
capture on Windows. If a control, scaling or offscreen capture is unsupported, fail closed.
"""
import hashlib
import os
import re
from dataclasses import dataclass
from pathlib import Path, PureWindowsPath

from .protocol import Refused

NOTEPAD_NOTE = "Notepad"
WORDPAD_NOTE = "WordPad (read only)"
TEXT_CLASSES = {"edit", "richeditd2dpt", "richedit50w", "richedit20w"}
GWL_STYLE = -16


def trusted_product(path, program_files, windows):
    path = str(PureWindowsPath(path)).casefold()
    pf, win = str(PureWindowsPath(program_files)).casefold(), str(PureWindowsPath(windows)).casefold()
    if path == win + r"\system32\notepad.exe":
        return NOTEPAD_NOTE
    if re.fullmatch(re.escape(pf) + r"\\windowsapps\\microsoft\.windowsnotepad_\d+(?:\.\d+){3}_(?:x64|x86|arm64)__8wekyb3d8bbwe\\notepad\\notepad\.exe", path):
        return NOTEPAD_NOTE
    if path == pf + r"\windows nt\accessories\wordpad.exe":
        return WORDPAD_NOTE
    return None


@dataclass(frozen=True)
class Target:
    window: int
    edit: int
    pid: int
    product: str


@dataclass(frozen=True)
class Revision:
    target: Target
    rect: tuple
    text_length: int
    selection: int
    pixels: bytes


class WindowsEditor:
    def __init__(self):
        if os.name != "nt":
            raise Refused("Windows only.")
        import win32api, win32gui, win32process, win32con
        import ctypes as c
        from ctypes import wintypes as w
        self.g, self.p, self.a = win32gui, win32process, win32api
        self.process_access = 0x1000  # PROCESS_QUERY_LIMITED_INFORMATION
        self.dpi = c.WinDLL("user32",use_last_error=True)
        self.pf = os.environ["ProgramW6432"] if "ProgramW6432" in os.environ else os.environ["ProgramFiles"]
        self.windows = os.environ["SystemRoot"]
        # The input and capture points must use the same physical client pixels.
        try:
            self.dpi.SetProcessDpiAwarenessContext.argtypes=[c.c_void_p]
            self.dpi.SetProcessDpiAwarenessContext.restype=w.BOOL
            self.dpi.GetThreadDpiAwarenessContext.argtypes=[]
            self.dpi.GetThreadDpiAwarenessContext.restype=c.c_void_p
            self.dpi.GetAwarenessFromDpiAwarenessContext.argtypes=[c.c_void_p]
            self.dpi.GetAwarenessFromDpiAwarenessContext.restype=c.c_int
            # An application manifest may already have established awareness.
            # Check the actual context instead of assuming this call succeeded.
            self.dpi.SetProcessDpiAwarenessContext(c.c_void_p(-4))
        except (OSError, AttributeError):
            raise Refused("Per-monitor DPI support is required.")

    def check_dpi(self):
        context=self.dpi.GetThreadDpiAwarenessContext()
        if not context or self.dpi.GetAwarenessFromDpiAwarenessContext(context)!=2:
            raise Refused("Per-monitor DPI mapping unavailable. No action taken.")

    def _path(self, pid):
        import ctypes as c
        from ctypes import wintypes as w
        kernel = c.WinDLL("kernel32", use_last_error=True)
        query = kernel.QueryFullProcessImageNameW
        query.argtypes = [w.HANDLE,w.DWORD,w.LPWSTR,c.POINTER(w.DWORD)]
        handle = self.a.OpenProcess(self.process_access, False, pid)
        try:
            n = w.DWORD(32768)
            buf = c.create_unicode_buffer(n.value)
            if not query(int(handle),0,buf,c.byref(n)):
                raise Refused("Could not verify application identity.")
            return buf.value
        finally:
            handle.Close()

    def open_notepad(self, guard):
        """Open only the installed Windows Notepad from a physical local button.

        The web protocol cannot invoke this function. No arguments, shell,
        paths supplied by the browser, elevated execution or automatic target
        selection are permitted. Packaged Notepad may reuse a window: the
        operator must still select and review the exact visible document.
        """
        import subprocess
        try:
            system=Path(self.a.GetSystemDirectory()).resolve(strict=True)
            executable=system / "notepad.exe"
            resolved=executable.resolve(strict=True)
            if (resolved != executable or not resolved.is_file() or
                    system.name.casefold() not in ("system32","syswow64") or not guard()):
                raise Refused("Installed Notepad could not be safely opened.")
            # Windows' fixed system directory is obtained from the OS, not
            # the command, PATH, browser, document or environment.
            subprocess.Popen([str(resolved)], cwd=str(system), shell=False, close_fds=True)
        except Refused:
            raise
        except Exception:
            raise Refused("Installed Notepad could not be safely opened.") from None

    def targets(self):
        g = self.g
        out = []
        def add(hwnd, _):
            try:
                if not g.IsWindowVisible(hwnd) or g.IsIconic(hwnd):
                    return True
                cls = g.GetClassName(hwnd).casefold()
                if cls not in ("notepad","wordpadclass"):
                    return True
                pid = self.p.GetWindowThreadProcessId(hwnd)[1]
                product = trusted_product(self._path(pid), self.pf, self.windows)
                if (cls,product) not in (("notepad",NOTEPAD_NOTE),("wordpadclass",WORDPAD_NOTE)):
                    return True
                valid = []
                def child(h, _):
                    if (g.IsWindowVisible(h) and g.IsWindowEnabled(h) and
                        self.p.GetWindowThreadProcessId(h)[1] == pid and
                        g.GetClassName(h).casefold() in TEXT_CLASSES and
                        not g.GetWindowLong(h,GWL_STYLE) & 0x20): # ES_PASSWORD
                        valid.append(h)
                    return True
                g.EnumChildWindows(hwnd, child, None)
                # Do not guess between find boxes, multiple visible editors or dialogs.
                if len(valid)==1 and g.IsWindowEnabled(hwnd) and g.GetAncestor(hwnd,3)==hwnd:  # GA_ROOTOWNER
                    out.append(Target(hwnd,valid[0],pid,product))
            except Exception:
                pass
            return True
        g.EnumWindows(add,None)
        return out

    def verify(self,target):
        if target not in self.targets():
            raise Refused("Window changed or unavailable. Nothing executed.")
        return target

    def local_caption(self,target):
        self.verify(target)
        # Visible ONLY in physical picker; never returned to the website.
        return self.g.GetWindowText(target.window)[:100] or "(untitled)"

    def _msg(self,target,msg,w=0,l=0):
        import ctypes as c
        from ctypes import wintypes as t
        send = c.WinDLL("user32",use_last_error=True).SendMessageTimeoutW
        send.argtypes=[t.HWND,t.UINT,t.WPARAM,t.LPARAM,t.UINT,t.UINT,c.POINTER(c.c_size_t)]
        send.restype=c.c_ssize_t
        ret=c.c_size_t()
        if not send(target.edit,msg,w,l,2|0x20,250,c.byref(ret)): # abort hung, fail on destroyed target
            raise Refused("The selected editor is busy or no longer available.")
        return ret.value

    def visible_client_rect(self, target):
        self.check_dpi()
        self.verify(target)
        g=self.g
        left,top,w,h=g.GetClientRect(target.edit)
        if (left,top)!=(0,0) or not (40<=w<=4096 and 20<=h<=2400) or w*h>5_500_000:
            raise Refused("Unsupported text area size.")
        x,y=g.ClientToScreen(target.edit,(0,0))
        if g.ClientToScreen(target.edit,(w,h))!=(x+w,y+h):
            raise Refused("Window client coordinates do not map to physical pixels.")
        foreground=g.GetForegroundWindow()
        if not foreground or (g.GetAncestor(foreground,2)!=target.window and
                self.p.GetWindowThreadProcessId(foreground)[1]!=os.getpid()):
            raise Refused("Put the selected document and the local review window in view.")
        seen=False
        for fx,fy in ((.1,.1),(.5,.1),(.9,.1),(.1,.5),(.5,.5),(.9,.5),(.1,.9),(.5,.9),(.9,.9)):
            hit=g.WindowFromPoint((x+int(fx*w),y+int(fy*h)))
            if not hit: raise Refused("Selected document is not fully on screen.")
            if g.GetAncestor(hit,2)==target.window: seen=True
            elif self.p.GetWindowThreadProcessId(hit)[1]!=os.getpid():
                raise Refused("Another application covers the selected document.")
        if not seen: raise Refused("Keep the selected document visible beside the review window.")
        return x,y,w,h

    def frame(self, target):
        from PIL import ImageGrab
        rect=self.visible_client_rect(target)
        x,y,w,h=rect
        # Pillow's Windows HWND capture uses GetDC(hwnd) and GetClientRect(hwnd).
        # It returns client pixels, NOT the window rectangle/non-client border.
        # Never fall back to a desktop/primary display capture or infer offsets.
        before=(self._msg(target,0x000e),self._msg(target,0x00b0))
        try:
            frame=ImageGrab.grab(window=target.edit)
        except Exception as exc:
            raise Refused("Selected editor client capture is unavailable.") from exc
        if frame.size!=(w,h):
            raise Refused("Window client capture size does not match physical client coordinates.")
        frame=frame.convert("RGB")
        if max(hi-lo for lo,hi in frame.getextrema())<12:
            raise Refused("The document capture is blank. Use a non-sensitive test document with visible text.")
        if self.visible_client_rect(target)!=rect or (self._msg(target,0x000e),self._msg(target,0x00b0))!=before:
            raise Refused("Document or selection changed during review.")
        return Revision(target,rect,*before,hashlib.sha256(frame.tobytes()).digest()),frame

    def apply(self, proposal, revision, point, guard):
        current, frame = self.frame(revision.target)
        if not guard() or current != revision:
            raise Refused("Document or selection changed. Make a fresh request.")
        target=revision.target
        if proposal.kind=="find":
            return  # marker already located; no input
        if proposal.kind=="scroll":
            # Single line scroll in this edit control only; no global wheel.
            line=self._msg(target,0x00ce)  # EM_GETFIRSTVISIBLELINE
            self._msg(target,0x0115,0 if proposal.value=="up" else 1)
            return "Scrolled the selected document one line." if self._msg(target,0x00ce)!=line else "The document did not scroll; it may already be at the edge."
        if target.product != NOTEPAD_NOTE or self.g.GetWindowLong(target.edit,GWL_STYLE)&0x800: # ES_READONLY
            raise Refused("This document is read-only.")
        if proposal.kind=="insert":
            import ctypes as c
            selection = current.selection
            if current.text_length >= 65534 or (selection & 0xffff) != ((selection >> 16)&0xffff):
                raise Refused("Put a single caret in a short note first; replacing selections is not allowed.")
            # EM_REPLACESEL is an edit-control message, not a keyboard event. Literal text only.
            value=c.create_unicode_buffer(proposal.value)
            self._msg(target,0x00c2,1,c.addressof(value))
            expected=current.text_length + len(proposal.value.encode("utf-16-le"))//2
            if self._msg(target,0x000e)!=expected:
                raise Refused("Insert not confirmed; inspect the document before retrying.")
            return "Inserted the reviewed line in the selected document."
        if proposal.kind=="click" and point:
            width,height=frame.size
            x,y=round(point["x"]*width/100),round(point["y"]*height/100)
            if not 2<=x<width-2 or not 2<=y<height-2:
                raise Refused("The marked point is not inside the document.")
            lp=(y<<16)|x
            self._msg(target,0x0201,1,lp)
            self._msg(target,0x0202,0,lp)
            return "Delivered one click inside the selected document."
        raise Refused("Nothing executed.")
