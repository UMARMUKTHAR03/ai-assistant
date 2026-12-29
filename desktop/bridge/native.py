"""Visible local consent and one-time proposals over Chrome's anonymous stdio pipes."""
import json
import os
import queue
import struct
import sys
import threading
from time import monotonic

from desktop.bridge.protocol import EXTENSION_ORIGIN, MAX_MESSAGE, Refused, Session
from desktop.bridge.windows_editor import NOTEPAD_NOTE, WindowsEditor
from desktop.bridge.native_text import locate_in_windows
from desktop.bridge.taskbar import VisibleGeneration, bind_window_lifecycle, hide_review, set_process_identity, set_window_icon


def read_exact(stream, n):
    out = bytearray()
    while len(out) < n:
        chunk = stream.read(n-len(out))
        if not chunk:
            raise EOFError
        out.extend(chunk)
    return bytes(out)


def read_message(stream):
    length, = struct.unpack("<I", read_exact(stream,4))
    if not 1 <= length <= MAX_MESSAGE:
        raise Refused("Invalid size.")
    def object_pairs(pairs):
        d = dict(pairs)
        if len(d) != len(pairs): raise Refused("Duplicate fields.")
        return d
    msg = json.loads(read_exact(stream,length).decode("utf-8"),object_pairs_hook=object_pairs)
    if not isinstance(msg,dict):
        raise Refused("Invalid message.")
    return msg


def write_message(stream, msg):
    data=json.dumps(msg,ensure_ascii=True).encode("ascii")
    stream.write(struct.pack("<I",len(data))+data)
    stream.flush()


def main():
    if os.name!="nt" or len(sys.argv)<2 or sys.argv[1]!=EXTENSION_ORIGIN:
        return 2
    set_process_identity()  # must precede creation of any native UI
    import msvcrt
    import tkinter as tk
    from tkinter import ttk
    from PIL import ImageDraw, ImageTk
    for stream in (sys.stdin,sys.stdout):
        msvcrt.setmode(stream.fileno(),os.O_BINARY)
    inbox=queue.Queue(maxsize=1)
    results=queue.Queue(maxsize=1)
    ended=threading.Event()
    visibility=VisibleGeneration()
    worker_slot=threading.Lock()
    def reader():
        try:
            while not ended.is_set():
                packet=read_message(sys.stdin.buffer)
                if packet=={"stop":True}:
                    break
                inbox.put_nowait((packet,visibility.stamp()))
        except Exception:
            pass
        finally:
            ended.set()
    threading.Thread(target=reader,daemon=True).start()
    editor=WindowsEditor()
    root=tk.Tk()
    try:
        set_window_icon(root)
    except (tk.TclError, OSError):
        pass  # icon failure must not affect the review/stop controls
    root.title("ChatTPG Sky Dive • Local document review")
    root.attributes("-topmost",True)
    box=ttk.Frame(root,padding=14); box.pack(fill="both",expand=True)
    ttk.Label(box,text="ChatTPG desktop pilot",font=("Segoe UI",14,"bold")).pack(anchor="w")
    ttk.Label(box,text="Pick a non-sensitive plain document. Only its editor can be inspected.\nNo passwords, dialogs, background capture or control of other apps.").pack(anchor="w")
    picker=ttk.Combobox(box,state="readonly",width=54);picker.pack(fill="x",pady=5)
    status=tk.StringVar(value="Open a plain document with visible text, then select it here.")
    ttk.Label(box,textvariable=status,wraplength=460).pack(anchor="w",pady=5)
    preview=ttk.Label(box); preview.pack()
    bar=ttk.Frame(box);bar.pack(fill="x")
    state=Session()
    windows=[]; target=None; revision=None; point=None
    opened=monotonic()
    def reply(msg):
        try: write_message(sys.stdout.buffer,msg)
        except (EOFError,OSError,ValueError): ended.set()
    def stop():
        ended.set(); state.stop(); root.destroy()
    def reset():
        nonlocal revision,point
        revision=point=None
        preview.configure(image="");preview.photo=None
        review.configure(state="disabled");approve.configure(state="disabled");deny.configure(state="disabled")
    def finish(text,ok=False):
        seq=state.sequence
        state.cancel();reset()
        status.set(text)
        reply({"seq":seq,"ok":ok,"status":text})
    def review_visible():
        return root.state() in ("normal", "zoomed") and root.winfo_viewable()
    def pause():
        if ended.is_set() or state.suspended: return
        visibility.update(False)
        item=state.suspend(); reset()
        status.set("Paused. Restore this window from the taskbar to request a fresh local review.")
        if item is not None:
            reply({"seq":item.seq,"ok":False,"status":"Review canceled because the local window was minimized. Nothing executed."})
    def sync_visibility():
        if ended.is_set(): return
        if not review_visible(): pause()
        else:
            visibility.update(True)
            if state.suspended:
                state.resume()
                status.set("Restored. Request a fresh local review; nothing resumes automatically." if target else
                           "Restored. Select a non-sensitive document to pair.")
    def minimize():
        # The OS owns the ordinary taskbar entry. Cancel before calling iconify,
        # and also watch the real window state for the title-bar minimize control.
        hide_review(root, pause)
    def refresh():
        nonlocal windows
        windows=editor.targets()
        picker.configure(values=[w.product+" · "+editor.local_caption(w) for w in windows])
        picker.set(""); pair.configure(state="disabled")
        status.set("Select the exact document. It must not contain private information." if windows else "No supported visible plain-text editor. Open a test note and refresh.")
    def launch_notepad():
        # Native-only control. Nothing in reader(), Session.submit(), or the
        # extension protocol can invoke the launcher. Keep review explicit.
        if target is not None or ended.is_set() or state.suspended or not review_visible():return
        try:
            editor.open_notepad(lambda:target is None and not ended.is_set() and not state.suspended and review_visible())
            status.set("Notepad launch requested. Wait for the actual editor, then Refresh windows and select the intended non-sensitive document.")
        except Refused as exc:status.set(str(exc)+" Nothing else was done.")
    def allow():
        nonlocal target
        i=picker.current()
        if not 0<=i<len(windows) or ended.is_set() or state.suspended or not review_visible(): return
        try: target=editor.verify(windows[i])
        except Refused:
            refresh();return
        reply({"paired":state.pair(),"product":target.product})
        picker.configure(state="disabled"); pair.configure(state="disabled"); reload_button.configure(state="disabled"); launch_button.configure(state="disabled")
        status.set("Paired for 3 minutes. Each request needs separate local review. Esc stops everything.")
    def start_worker(action):
        # A canceled/slow COM request must not create concurrent readers.
        if not worker_slot.acquire(blocking=False):
            raise Refused("Previous local review is still finishing. Stop and reconnect.")
        def work():
            try: action()
            finally: worker_slot.release()
        try: threading.Thread(target=work,daemon=True).start()
        except Exception:
            worker_slot.release()
            raise
    def inspect():
        if not review_visible(): pause(); return
        item=state.pending
        try:
            state.check(item)
            if ended.is_set(): return
            if item.kind in ("insert","click") and target.product!=NOTEPAD_NOTE:
                raise Refused("This document supports finding labels and scrolling only.")
            version,frame=editor.frame(target)  # a physical local 'Review snapshot' click grants one capture
            review.configure(state="disabled")
            status.set("Reviewing this document only. Stop or Esc cancels.")
            def locate_one():
                try:
                    match=locate_in_windows(editor,version,item.value) if item.kind in ("find","click") else None
                    data=(version,frame,match)
                    error=None
                except Refused as exc:
                    data=None; error=str(exc)
                except Exception:
                    data=None; error="Windows label guidance unavailable."
                if not ended.is_set():
                    try: results.put_nowait((item,"preview",data,error))
                    except queue.Full: ended.set()
            start_worker(locate_one)
        except Refused as exc:
            # Refused messages are fixed application-authored reason strings,
            # never OS exception text, document content or screenshots.
            finish(str(exc)+" No action taken.")
        except Exception:
            finish("Could not review that document (Windows snapshot setup). No action taken.")
    def execute():
        if not review_visible(): pause(); return
        item=state.pending
        try:
            state.check(item)
            if ended.is_set() or revision is None: return
            if item.kind in ("find","click"):
                # Re-resolve the exact visible phrase on approval. COM is isolated
                # on a worker so local Stop/expiry remains effective if UIA hangs.
                approved_revision,approved_point=revision,point
                approve.configure(state="disabled")
                status.set("Verifying the visible label again. Stop or Esc cancels.")
                def check_again():
                    try:
                        same = locate_in_windows(editor,approved_revision,item.value)==approved_point
                        data=(approved_revision,approved_point) if same else None
                    except Exception:
                        data=None
                    if not ended.is_set():
                        try: results.put_nowait((item,"approved",data,None))
                        except queue.Full: ended.set()
                start_worker(check_again)
            else:
                apply_approved(item,revision,point)
        except Exception:
            finish("Document changed, unavailable or operation not permitted. No new attempt made.")

    def apply_approved(item,version,marker):
        if not review_visible(): pause(); return
        try:
            state.check(item)
            if ended.is_set(): return
            state.consume(item)
            # Only a result of the local Approve button reaches apply.
            msg=editor.apply(item,version,marker,guard=lambda: not ended.is_set() and not state.suspended and review_visible() and state.active() and state.now()<item.until)
            if item.kind=="find":
                x,y=marker["x"],marker["y"]
                msg="Found the requested label near the "+("top","middle","bottom")[min(int(y*3/100),2)]+" "+("left","center","right")[min(int(x*3/100),2)]+"."
            finish(msg,True)
        except Exception:
            finish("Document changed, unavailable or operation not permitted. Inspect the document before retrying.")
    launch_button=ttk.Button(box,text="Open installed Notepad (local approval)",command=launch_notepad)
    launch_button.pack(fill="x",pady=(3,0),before=bar)
    reload_button=ttk.Button(bar,text="Refresh windows",command=refresh);reload_button.pack(side="left")
    pair=ttk.Button(bar,text="Allow selected document",command=allow,state="disabled");pair.pack(side="left")
    picker.bind("<<ComboboxSelected>>",lambda ev:pair.configure(state="normal"))
    review=ttk.Button(bar,text="Review snapshot",command=inspect);review.pack(side="left")
    approve=ttk.Button(bar,text="Approve once",command=execute);approve.pack(side="left")
    deny=ttk.Button(bar,text="Decline",command=lambda:stop() if worker_slot.locked() else finish("Declined. Nothing executed."));deny.pack(side="left")
    ttk.Button(box,text="Stop and hide review (taskbar)",command=minimize).pack(fill="x",pady=(8,0))
    ttk.Button(box,text="STOP & disconnect (Esc)",command=stop).pack(fill="x",pady=8)
    bind_window_lifecycle(root, on_map=sync_visibility, on_unmap=pause, on_close=stop)
    reset();refresh()
    def tick():
        nonlocal revision,point
        if ended.is_set() or (not target and monotonic()-opened>=60) or (target and not state.active()):
            stop();return
        sync_visibility()
        if state.pending and state.now()>=state.pending.until:
            if worker_slot.locked():
                stop();return
            finish("Review expired. Nothing executed.")
        try: item,stage,data,error=results.get_nowait()
        except queue.Empty: pass
        else:
            if item is state.pending:
                if data is None: finish((error or "The visible label changed or is unavailable.")+" Nothing executed.")
                elif stage=="approved":
                    apply_approved(item,*data)
                else:
                    revision,img,point=data
                    if point:
                        x,y=img.width*point["x"]/100,img.height*point["y"]/100
                        ImageDraw.Draw(img).ellipse((x-11,y-11,x+11,y+11),outline="#ff3030",width=3)
                    img.thumbnail((480,240))
                    photo=ImageTk.PhotoImage(img);preview.configure(image=photo);preview.photo=photo
                    status.set(f"Target: {target.product}. {item.kind}: {item.value!r}. Approve only if this is the intended non-sensitive document.")
                    approve.configure(state="normal")
        try: packet,stamp=inbox.get_nowait()
        except queue.Empty: pass
        else:
            received_hidden = not visibility.accepts(stamp)
            try: item=state.submit(packet,received_hidden=received_hidden)
            except Refused:
                # Fail closed on protocol, concurrency, replay or unpaired input.
                stop();return
            if state.suspended or received_hidden:
                reply({"seq":item.seq,"ok":False,"status":"Local review paused. Restore the window from the taskbar and request a fresh review."})
                root.after(70,tick); return
            reset()
            status.set(f"Requested {item.kind}: {item.value!r}. Review one local snapshot, or decline.")
            review.configure(state="normal");deny.configure(state="normal")
        root.after(70,tick)
    root.after(70,tick);root.mainloop()
    return 0


if __name__=="__main__":
    raise SystemExit(main())
