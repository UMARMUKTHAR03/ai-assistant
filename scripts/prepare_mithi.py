"""Provision the opt-in browser pack by SHA-256. Never executes downloaded code."""
import concurrent.futures, hashlib, json, os, tempfile, urllib.request, io, zipfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
LOCK=json.loads((ROOT/"backend/mithi_assets.lock.json").read_text())
DIRECTORY=ROOT/"web/mithi"
def localize(path,data):
    if path=="decoder_worker.mjs":return b'import "./verified-fetch.mjs";'+data
    if path!="worker.mjs":return data
    # Replace upstream CacheStorage/decompression logic with the locked-fetch
    # module. Do not execute any fetched or cached executable data unchecked.
    start=data.index(b"async function getFile(")
    stop=data.index(b"async function loadEnglish(",start)
    data=b'import {verifiedFile as getFile} from "./verified-fetch.mjs";'+data[:start]+data[stop:]
    for old,new in [
        (b'"https://cdn.jsdelivr.net/pyodide/v0.26.4/full/"',b'new URL("./pyodide/",import.meta.url).href'),
        (b'"https://cdn.jsdelivr.net/npm/onnxruntime-web@1.20.1/dist/ort-wasm-simd-threaded.wasm"',b'here("./vendor/ort/ort-wasm-simd-threaded.wasm")'),
        (b',CACHE="mithi-tiny-1"',b''),
        (b'const decThreads=self.crossOriginIsolated?Math.max(2,Math.min(wanted||4,8))-1:1',b'const decThreads=1'),
        (b'await process(text,lang,engine.meta.inference.max_phonemes_per_piece)',b'await process(text,lang,Math.min(120,engine.meta.inference.max_phonemes_per_piece))'),
        (b'const est=.055*pieces.reduce',b'if(!pieces?.length||pieces.length>12||pieces.some(p=>!p.ids?.length||p.ids.length>128))throw Error("Voice segment limit");const est=.055*pieces.reduce'),
        # No concurrent warm-up. Do not speak or generate samples without explicit request.
        (b',frontend){const warm=',b',false){const warm='),
    ]:
        if data.count(old)!=1:raise ValueError("upstream worker does not match the reviewed version")
        data=data.replace(old,new)
    return data
def install(item):
    f,spec=item; out=DIRECTORY/f; url=spec["url"]; size=spec["bytes"];expected=spec["sha256"]
    if size<1 or size>24_000_000 or not url.startswith("https://"):raise ValueError(f)
    sha=lambda x:hashlib.sha256(x).hexdigest()
    if out.is_file():
        with out.open("rb") as f:ready=f.read(max(size,spec.get("installed_bytes",size))+1)
        if len(ready)==spec.get("installed_bytes",size) and sha(ready)==spec.get("installed_sha256",expected):return
        if len(ready)==size and sha(ready)==expected:blob=ready
        else:blob=None
    else:blob=None
    if blob is None:
        with urllib.request.urlopen(urllib.request.Request(url,headers={"Accept-Encoding":"identity","User-Agent":"ChatTPG-Mithi-build"}),timeout=60) as r:
            if not r.geturl().startswith("https://"):raise ValueError("Voice asset redirect must remain HTTPS")
            blob=r.read(size+1)
    if len(blob)!=size or sha(blob)!=expected:raise ValueError("source hash/size mismatch: "+f)
    # Exact compressed SHA and checked archive expansion bounds before any
    # Pyodide extraction. The worker verifies the same compressed digest.
    if "expanded_bytes" in spec:
        with zipfile.ZipFile(io.BytesIO(blob)) as z:
            entries=z.infolist()
            if (len(entries)!=spec["archive_entries"] or sum(x.file_size for x in entries)!=spec["expanded_bytes"]
                    or any(x.file_size>16_000_000 or x.filename.startswith(("/","\\")) or ".." in Path(x.filename).parts for x in entries)):
                raise ValueError("archive bounds mismatch: "+f)
    final=localize(f,blob)
    if len(final)!=spec.get("installed_bytes",size) or sha(final)!=spec.get("installed_sha256",expected):raise ValueError("installed hash mismatch: "+f)
    out.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=out.parent,delete=False) as tmp:tmp.write(final); tmpname=tmp.name
    os.chmod(tmpname,0o644); os.replace(tmpname,out)
def main():
    DIRECTORY.mkdir(parents=True,exist_ok=True)
    # A failed reinstallation must not advertise partial assets.
    (DIRECTORY/".verified").unlink(missing_ok=True)
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:list(pool.map(install,LOCK.items()))
    (DIRECTORY/".verified").write_text(hashlib.sha256((ROOT/"backend/mithi_assets.lock.json").read_bytes()).hexdigest()+"\n")
    print("Verified",len(LOCK),"Mithi browser assets.")
if __name__=="__main__":main()
