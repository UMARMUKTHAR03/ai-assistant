"""Generate a disposable, loopback-only source copy; never run/install or modify a production build."""
import argparse
import json
from pathlib import Path
import shutil
import subprocess

SITE="https://bot-assistant-umarmukthar03.onrender.com"
LOCAL="http://127.0.0.1:38391"
ID="bakciggekpepahnceggcmgfklgjjjagc"
QA_ID="kfolbpagibemnacbepjgjjkhnboophkn"
QA_KEY="MIIBIjANBgkqhkiG9w0BAQEFAAOCAQ8AMIIBCgKCAQEA6RquQhB9vySxHBkaxwdv/K/pmFO0KY8gyzHyVXAI4JOYRe15qAJHvQ00xsf4idJCji12yScz9sZbIsel2mWq/2U8yF+xzRFhnNu6d7w7E4CNhNMnXAUUfbRHbHGD9ikF0WNL6KjWBfiTwf1EfbFbM5ig2szu5x9SQwxaO96+UkMnS48HPI7f3l+uR/Ym9C1fBtZY7c+ZKi483lhPw2HldQsOjIy4ii+zgDkE19bU3QJ8AOFVBlAKdAr9MWbvRHIXrOcwD6+YNQSW41dn/o8h21YmTbBbv1f19bRPmFgEbat6tcgRK3nTi2NTNCwPnvCvPc33vy40oDRWVTbmJP6/XQIDAQAB"


def prepare(repo,dst):
    repo=repo.resolve();dst=dst.resolve()
    if dst.exists() or dst.is_relative_to(repo):
        raise ValueError("Choose a NEW local directory outside the repository.")
    # Copy tracked app/build sources only: no .git, profiles, data/, env files, keys or build caches.
    names=subprocess.run(["git","-C",str(repo),"ls-files","-z"],capture_output=True,check=True).stdout
    files=[Path(n.decode("utf8")) for n in names.split(b"\0") if n]
    dirs={"backend","web","desktop","guest","public-preview-dist"}
    root={"app.py","requirements.txt","requirements-durable.txt"}
    chosen=[n for n in files if n.as_posix() in root or n.parts[0] in dirs]
    for rel in chosen:
        src=repo/rel
        if not src.is_file() or src.is_symlink() or src.resolve()!=src or rel.is_absolute() or ".." in rel.parts:
            raise ValueError("Refusing a non-regular or missing project source.")
    manifest=Path("desktop/bridge/chrome/manifest.json")
    if manifest not in chosen or Path("web/js/sky-companion.js") not in chosen:
        raise ValueError("Use the reviewed candidate that already contains the companion.")
    dst.mkdir(parents=False)
    for rel in chosen:
        to=dst/rel;to.parent.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(repo/rel,to)
    def change(rel,before,after):
        path=dst/rel
        text=path.read_text(encoding="utf8")
        if text.count(before)!=1: raise ValueError("Unexpected candidate; refuse this QA copy.")
        path.write_text(text.replace(before,after),encoding="utf8")
    data=json.loads((dst/manifest).read_text(encoding="utf8"))
    if data["externally_connectable"]["matches"]!=[SITE+"/*"]:raise ValueError("Invalid candidate origin.")
    data.update(name="ChatTPG Sky Dive · LOOPBACK QA ONLY",key=QA_KEY)
    # Match patterns omit port; the worker and webpage separately require the exact QA port.
    data["externally_connectable"]["matches"]=["http://127.0.0.1/*"]
    (dst/manifest).write_text(json.dumps(data,indent=2)+"\n",encoding="utf8")
    for f in ["desktop/bridge/protocol.py","desktop/bridge/chrome/worker.js","web/js/sky-companion.js"]:
        change(f,SITE,LOCAL)
    for f in ["desktop/bridge/protocol.py","web/js/sky-companion.js"]:change(f,ID,QA_ID)
    for f in ["desktop/bridge/protocol.py","desktop/bridge/chrome/worker.js"]:change(f,'"com.chattpg.skydive"','"com.chattpg.skydive.qa"')
    change("desktop/bridge/register_windows.py",'/"SkyDive"','/"SkyDiveQA"')
    return dst


if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("new_directory",type=Path)
    output=prepare(Path(__file__).resolve().parents[1],ap.parse_args().new_directory)
    print("Created isolated QA sources only:",output)
    print("Exact QA origin:",LOCAL,"; different extension and host IDs from production.")
