"""Optional built-in Windows UI Automation text guidance for the approved editor.

This module doesn't read document contents, invoke controls, or capture the desktop:
only the explicitly requested phrase is looked up, in visible text ranges, locally.
The input adapter independently checks the reviewed snapshot and target before acting.
"""
import math

from .protocol import Refused

TEXT_PATTERN = 10014
EDIT_DOCUMENT = (50004, 50030)


def verify_element(element, revision):
    target = revision.target
    actual = element.CurrentNativeWindowHandle
    actual = getattr(actual, "value", actual)
    if (actual != target.edit or element.CurrentProcessId != target.pid or
            element.CurrentControlType not in EDIT_DOCUMENT or
            element.CurrentIsPassword or element.CurrentIsOffscreen or
            not element.CurrentIsEnabled):
        raise Refused("Unsupported visible text control.")


def locate_visible(element, pattern, revision, query, hit):
    """Resolve one fully in-client, single visible text rectangle or fail closed.

    The arguments are from the *already* verified local editor and capture. Never
    traverse UIA's desktop tree or fetch a DocumentRange/GetText value.
    """
    verify_element(element, revision)
    regions = pattern.GetVisibleRanges()
    count = regions.Length
    if not 1 <= count <= 32:
        raise Refused("Could not identify a visible text range.")
    match = None
    for i in range(count):
        region = regions.GetElement(i)
        first = region.FindText(query, False, True)
        if not first:
            continue
        last = region.FindText(query, True, True)
        if not last or not first.Compare(last) or match is not None:
            raise Refused("More than one visible match. Use a unique label.")
        # Explicitly ensure the result is contained by this visible range.
        # UIA endpoints: 0=start, 1=end.
        if first.CompareEndpoints(0, region, 0) < 0 or first.CompareEndpoints(1, region, 1) > 0:
            raise Refused("The label is not fully in a visible text range.")
        match = first
    if match is None:
        raise Refused("No visible label match.")
    bounds = tuple(match.GetBoundingRectangles())
    # Refuse wraps, clipped/off-screen rectangles, or ambiguous geometry.
    if len(bounds) != 4 or not all(math.isfinite(v) for v in bounds):
        raise Refused("The visible label has no single usable rectangle.")
    left, top, width, height = bounds
    x,y,w,h = revision.rect
    if not (width >= 2 and height >= 2 and x+2 < left < left+width < x+w-2 and
            y+2 < top < top+height < y+h-2):
        raise Refused("Bring the whole label into the visible document.")
    # The screen-space rectangle must really be over the selected editor,
    # not the review window, another app, or a dialog. No fallback click.
    for fx, fy in ((.1,.1),(.9,.1),(.5,.5),(.1,.9),(.9,.9)):
        if not hit(round(left+width*fx), round(top+height*fy)):
            raise Refused("The visible label is covered. Move windows apart.")
    return {"label": query, "x": (left+width/2-x)*100/w, "y": (top+height/2-y)*100/h}


def locate_in_windows(editor, revision, query):
    """Read-only on a worker thread, after physical local snapshot review.

    COM's UIAutomationClient bindings are generated during the Windows build.
    If the optional binding or TextPattern is unavailable, do not try a global
    reader, shell, or OCR installer. Insertion and scroll are independent.
    """
    try:
        import comtypes
        import comtypes.client
        import comtypes.gen.UIAutomationClient as ui
    except ImportError as exc:
        raise Refused("Windows label guidance unavailable in this build.") from exc
    comtypes.CoInitialize()
    automation = element = raw = pattern = None
    try:
        editor.check_dpi()
        editor.verify(revision.target)
        automation = comtypes.client.CreateObject(ui.CUIAutomation, interface=ui.IUIAutomation,
                                                   clsctx=comtypes.CLSCTX_INPROC_SERVER)
        element = automation.ElementFromHandle(revision.target.edit)
        verify_element(element, revision)
        raw = element.GetCurrentPattern(TEXT_PATTERN)
        if not raw:
            raise Refused("This editor does not expose visible text guidance.")
        pattern = raw.QueryInterface(ui.IUIAutomationTextPattern)
        result = locate_visible(element, pattern, revision, query,
                                lambda x,y: editor.g.WindowFromPoint((x,y)) == revision.target.edit)
        editor.verify(revision.target)
        return result
    except Refused:
        raise
    except Exception as exc:
        raise Refused("Windows label guidance unavailable for this editor.") from exc
    finally:
        pattern = raw = element = automation = None
        comtypes.CoUninitialize()
