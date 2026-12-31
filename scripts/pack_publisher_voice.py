"""Build an exact browser-importable public model pack from previously verified local assets.
No network. Output must not exist; never overwrites. Link source/licenses with any distribution."""
import argparse
import hashlib
import json
from pathlib import Path
root=Path(__file__).resolve().parents[1]
manifest=json.loads((root/'web/voice-install/manifest.json').read_bytes())
def main():
    p=argparse.ArgumentParser()
    p.add_argument('--group',choices=('asr','mithi','lid','textLid'),required=True)
    p.add_argument('--language',help='Exact ASR catalog variant, e.g. en or ta')
    p.add_argument('--assets',type=Path,required=True,help='Directory of already staged exact public runtime assets')
    p.add_argument('--output',type=Path,required=True)
    a=p.parse_args()
    pack=manifest['languageToPack'].get(a.language) if a.group=='asr' else 'all'
    if not pack:p.error('Select a supported ASR language')
    if a.output.exists() or a.output.suffix!='.chattpg-voicepack':p.error('Use a new .chattpg-voicepack file')
    entries=[]
    for path,meta in manifest['assets'].items():
        if meta['group']!=a.group or (a.group=='asr' and path.endswith('.tzf.gz') and not path.endswith('/'+pack)):continue
        f=root/meta['file'] if 'file' in meta else a.assets/(path.rsplit('/',1)[-1] if a.group in ('asr','lid','textLid') else path.removeprefix('/mithi/'))
        if not f.is_file() or f.is_symlink():raise ValueError('Missing expected public asset')
        with f.open('rb') as fp:data=fp.read(meta['bytes']+1)
        if len(data)!=meta['bytes'] or hashlib.sha256(data).hexdigest()!=meta['sha256']:raise ValueError('Public asset integrity mismatch: '+path)
        entries.append(data)
    with a.output.open('xb') as out:
        for b in entries:out.write(b)
    print(f'{a.output.name}: {sum(map(len,entries))} verified bytes')
if __name__=='__main__':main()
