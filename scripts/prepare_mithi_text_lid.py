"""Stage only the two exact public text-LID binaries for optional local QA/pack.
No provider credentials, implicit startup, or user data. Model license/source:
web/voice-install/seed/text-lid/NOTICE.txt.
"""
import argparse,hashlib,json,os,tempfile
from pathlib import Path
from urllib.request import Request,urlopen,build_opener,HTTPRedirectHandler
ROOT=Path(__file__).resolve().parents[1]
DOC=json.loads((ROOT/'web/voice-install/manifest.json').read_bytes())
class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):return None
def stage(dest):
    dest.mkdir(parents=True,exist_ok=True)
    opener=build_opener(NoRedirect())
    files=[(p,m) for p,m in DOC['assets'].items() if m['group']=='textLid' and 'file' not in m]
    if len(files)!=2:raise ValueError('Unexpected text-LID asset set')
    for path,meta in files:
        name=path.rsplit('/',1)[-1];out=dest/name
        if not meta['url'].startswith('https://cdn.jsdelivr.net/npm/fasttext.wasm.js@1.0.0/') or not 0<meta['bytes']<=1024*1024:raise ValueError('Unexpected source or size')
        if out.exists():
            if not out.is_file() or out.is_symlink():raise ValueError('Invalid existing asset')
            with out.open('rb') as f:data=f.read(meta['bytes']+1)
        else:
            with opener.open(Request(meta['url'],headers={'Accept-Encoding':'identity'}),timeout=20) as r:
                if r.status!=200 or r.geturl()!=meta['url']:raise ValueError('Source changed')
                data=r.read(meta['bytes']+1)
        if len(data)!=meta['bytes'] or hashlib.sha256(data).hexdigest()!=meta['sha256']:raise ValueError('Text-LID pin mismatch: '+name)
        if not out.exists():
            with out.open('xb') as f:f.write(data)
        print(name,len(data),meta['sha256'])
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--assets',type=Path,required=True);a=p.parse_args();stage(a.assets)
