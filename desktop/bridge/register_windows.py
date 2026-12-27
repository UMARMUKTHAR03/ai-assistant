"""Register/unregister a separately built, owner-reviewed executable for the current Chrome user."""
import argparse
import json
import os
from pathlib import Path
from desktop.bridge.protocol import EXTENSION_ORIGIN, HOST


def main():
    if os.name!="nt": raise SystemExit("Windows Chrome only.")
    import winreg
    ap=argparse.ArgumentParser()
    mx=ap.add_mutually_exclusive_group(required=True)
    mx.add_argument("--register",type=Path,metavar="LOCAL_EXE");mx.add_argument("--unregister",action="store_true")
    args=ap.parse_args()
    key=r"Software\Google\Chrome\NativeMessagingHosts" + "\\" + HOST
    root=Path(os.environ["LOCALAPPDATA"])/"ChatTPG"/"SkyDive"
    manifest=root/"native-host.json"
    if args.unregister:
        try: winreg.DeleteKey(winreg.HKEY_CURRENT_USER,key)
        except FileNotFoundError: pass
        manifest.unlink(missing_ok=True); return
    exe=args.register.resolve(strict=True)
    if not exe.is_file() or exe.suffix.lower()!=".exe" or not exe.drive or str(exe).startswith("\\\\"):
        raise SystemExit("Choose an installed, locally built Windows .exe, not a network share.")
    root.mkdir(parents=True,exist_ok=True)
    manifest.write_text(json.dumps({"name":HOST,"description":"Sky Dive document helper","path":str(exe),"type":"stdio","allowed_origins":[EXTENSION_ORIGIN]},indent=2),encoding="utf-8")
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER,key) as k:
        winreg.SetValueEx(k,"",0,winreg.REG_SZ,str(manifest))
    print("Registered only for your current Windows Chrome user. No service or listener installed.")


if __name__=="__main__": main()
