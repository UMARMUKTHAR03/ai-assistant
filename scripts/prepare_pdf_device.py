#!/usr/bin/env python3
"""Build the exact PDF.js text-only pack. No package installation/execution.

Only the reviewed archive and individually pinned ordinary members are copied.
Run once for a local source installation, or during Docker/CI builds.
"""
import argparse
import base64
import hashlib
import io
import json
from pathlib import Path
import shutil
import struct
import tarfile
import tempfile
import urllib.request

ROOT=Path(__file__).resolve().parents[1]
LOCK_BYTES=(ROOT/'backend/pdf_device.lock.json').read_bytes()
LOCK=json.loads(LOCK_BYTES)
DEST=ROOT/'web/pdf-device-assets'

def prepare(archive=None):
    size=LOCK['tarball_bytes']
    if archive:
        with Path(archive).open('rb') as file: raw=file.read(size+1)
    else:
        request=urllib.request.Request(LOCK['tarball'],headers={'User-Agent':'ChatTPG-pinned-PDF-build/1'})
        with urllib.request.urlopen(request,timeout=45) as resp:
            if resp.geturl()!=LOCK['tarball']:raise ValueError('Unexpected PDF.js archive redirect.')
            raw=resp.read(size+1)
    if (len(raw)!=size or hashlib.sha256(raw).hexdigest()!=LOCK['tarball_sha256'] or
        base64.b64encode(hashlib.sha512(raw).digest()).decode()!=LOCK['tarball_sha512_base64']):
        raise ValueError('PDF.js package integrity check failed.')
    with tempfile.TemporaryDirectory(prefix='pdf-device-',dir=DEST.parent) as directory:
        stage=Path(directory)/'pack';stage.mkdir()
        with tarfile.open(fileobj=io.BytesIO(raw),mode='r:gz') as source:
            members={}
            for entry in source:
                if entry.name in members:raise ValueError('Duplicate archive path.')
                members[entry.name]=entry
                if len(members)>1000:raise ValueError('Too many archive members.')
            for name,pin in LOCK['files'].items():
                member=members.get(pin['member'])
                if not member or not member.isfile() or member.size!=pin['bytes']:raise ValueError('Pinned asset unavailable.')
                with source.extractfile(member) as file: data=file.read(pin['bytes']+1)
                if len(data)!=pin['bytes'] or hashlib.sha256(data).hexdigest()!=pin['sha256']:raise ValueError('PDF.js asset integrity check failed.')
                path=stage/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(data)
        # Load a single immutable resource URL before handing a PDF to the
        # parser. Its embedded font names can never become network URLs.
        index={};parts=[];offset=0
        for name in sorted(LOCK['files']):
            if not name.endswith(('.bcmap','.pfb')):continue
            path=stage/name;data=path.read_bytes();index[name]=[offset,len(data)];parts.append(data);offset+=len(data)
        header=json.dumps(index,separators=(',',':'),sort_keys=True,ensure_ascii=True).encode('ascii')
        bundle=struct.pack('>I',len(header))+header+b''.join(parts)
        meta=LOCK['resource_bundle']
        if len(bundle)!=meta['bytes'] or len(index)!=meta['entries'] or hashlib.sha256(bundle).hexdigest()!=meta['sha256']:
            raise ValueError('PDF resource bundle integrity check failed.')
        (stage/'resources.bin').write_bytes(bundle)
        for name in index:(stage/name).unlink()
        (stage/'.verified').write_bytes((hashlib.sha256(LOCK_BYTES).hexdigest()+'\n').encode('ascii'))
        if DEST.is_symlink():raise ValueError('Unexpected PDF pack path.')
        if DEST.exists():shutil.rmtree(DEST)
        stage.rename(DEST)
    print(f"Verified PDF.js {LOCK['version']}: {len(LOCK['files'])} files, {sum(x['bytes'] for x in LOCK['files'].values())} bytes.")

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--archive',type=Path,help='Use the exact previously downloaded official archive.')
    prepare(parser.parse_args().archive)
