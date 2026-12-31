#!/usr/bin/env python3
"""Explicit offline copying or build-time download of pinned browser speech assets.

Never call this from a server request or at app startup. Destination must not
exist. A failed verification leaves no reusable partial asset directory.
"""
import argparse
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from backend.tinyasr_assets import REVISION, load_manifest, TinyASRAssets  # noqa E402

UPSTREAM = f"https://raw.githubusercontent.com/dkaraush/tinyasr/{REVISION}/"


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise ValueError("Unexpected asset download redirect")


def _copy_verified(stream, dest, info):
    sha = hashlib.sha256()
    remaining = info["bytes"]
    with dest.open("xb") as out:
        while remaining:
            chunk = stream.read(min(remaining, 256 * 1024))
            if not chunk:
                raise ValueError("Truncated asset")
            out.write(chunk)
            sha.update(chunk)
            remaining -= len(chunk)
        if stream.read(1) or sha.hexdigest() != info["sha256"]:
            raise ValueError("TinyASR asset digest or size mismatch")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--source", type=Path, help="Existing pinned upstream Git checkout (no network).")
    mode.add_argument("--download", action="store_true", help="Explicit one-time build/bootstrap download from upstream.")
    mode.add_argument("--verify-only", action="store_true", help="Check staged directory, without network or writes.")
    parser.add_argument("--dest", required=True, type=Path, help="Absolute asset staging directory outside this repository.")
    args = parser.parse_args()
    static = ROOT / "web" / "tinyasr"
    manifest, _, _ = load_manifest(static)
    dest = args.dest
    if (not dest.is_absolute() or not dest.parent.is_dir() or dest.parent.resolve() != dest.parent
            or dest.is_relative_to(ROOT) or dest == dest.parent):
        parser.error("Use an absolute ordinary directory outside the app checkout.")
    if args.verify_only:
        TinyASRAssets(dest, static)
        print("All TinyASR runtime assets verified.")
        return
    if dest.exists() or dest.is_symlink():
        parser.error("Destination already exists; choose a new directory or use --verify-only.")
    source = args.source.resolve(strict=True) if args.source else None
    if source:
        revision = subprocess.check_output(
            ["git", "-C", str(source), "rev-parse", "HEAD"], text=True, timeout=20).strip()
        if revision != REVISION:
            raise ValueError("Upstream checkout is not the pinned TinyASR revision")
    opener = urllib.request.build_opener(NoRedirect())
    # Temporary child in same parent filesystem; no partial public directory.
    with tempfile.TemporaryDirectory(prefix=".tinyasr-preparing-", dir=dest.parent) as tmp:
        staged = Path(tmp) / "assets"
        staged.mkdir()
        count = len(manifest["assets"])
        for i, (name, info) in enumerate(manifest["assets"].items(), 1):
            rel = ("web/" if name.endswith(".wasm") else "models/") + name
            if source:
                path = source / rel
                if path.resolve(strict=True) != path or not path.is_file():
                    raise ValueError("Invalid source asset path")
                with path.open("rb") as body:
                    _copy_verified(body, staged / name, info)
            else:
                req = urllib.request.Request(UPSTREAM + rel,
                      headers={"User-Agent": "ChatTPG-TinyASR-build", "Accept-Encoding": "identity"})
                with opener.open(req, timeout=90) as body:
                    if body.status != 200:
                        raise ValueError("Unexpected upstream response")
                    _copy_verified(body, staged / name, info)
            print(f"Verified {i}/{count}: {name}", flush=True)
        TinyASRAssets(staged, static)
        # Do not replace pre-existing operator files.
        if dest.exists() or dest.is_symlink():
            raise ValueError("Staging destination already exists")
        staged.rename(dest)
    print("All TinyASR runtime assets verified and staged. Set BOT_TINYASR_ASSET_DIR to this directory before app startup.")


if __name__ == "__main__":
    main()
