"""Build-time only: generate Python wrappers from the installed Windows UIA type library."""
import os


def main():
    if os.name != "nt":
        raise SystemExit("Windows only.")
    import ctypes
    from pathlib import Path
    import comtypes.client
    buf = ctypes.create_unicode_buffer(32768)
    n = ctypes.windll.kernel32.GetSystemDirectoryW(buf, len(buf))
    if not 0 < n < len(buf):
        raise SystemExit("Could not identify the Windows system directory.")
    library = Path(buf.value) / "UIAutomationCore.dll"
    if not library.is_file():
        raise SystemExit("Windows UI Automation is unavailable.")
    comtypes.client.GetModule(str(library))
    from comtypes.gen import UIAutomationClient as ui
    if not all(hasattr(ui, name) for name in ("CUIAutomation", "IUIAutomation", "IUIAutomationTextPattern")):
        raise SystemExit("Windows UI Automation binding is unavailable.")
    print("Generated Windows system UI Automation bindings for this build.")


if __name__ == "__main__":
    main()
