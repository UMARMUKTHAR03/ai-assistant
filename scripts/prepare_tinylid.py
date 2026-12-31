"""Prepare the small official TinyLID file for enabled voice CI proof.
It is never staged in the default Render image. No credentials, redirects, retries,
or provider inference; original pinned WASM/VAD are staged separately."""
import argparse,hashlib,json,urllib.request
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
META=json.loads((ROOT/'web/voice-install/manifest.json').read_text())['assets']['/voice-install/lid-assets/tinylid.bin.gz']
class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):
        return None
def main():
    p=argparse.ArgumentParser()
    p.add_argument('--assets',type=Path,required=True)
    a=p.parse_args()
    out=a.assets/'tinylid.bin.gz';n=META['bytes']
    def verified(data):
        return len(data)==n and hashlib.sha256(data).hexdigest()==META['sha256']
    if out.is_file() and not out.is_symlink():
        with out.open('rb') as fp:existing=fp.read(n+1)
        if verified(existing):print('Verified existing TinyLID public bytes');return
    if out.exists():raise ValueError('Refuse to replace an unverified existing file')
    req=urllib.request.Request(META['url'],headers={'User-Agent':'ChatTPG verified browser speech CI','Accept-Encoding':'identity'})
    with urllib.request.build_opener(NoRedirect).open(req,timeout=90) as response:
        data=response.read(n+1)
        if response.geturl()!=META['url'] or not verified(data):raise ValueError('TinyLID integrity check failed')
    with out.open('xb') as fp:fp.write(data)
    print('Verified TinyLID public bytes:',n)
if __name__=='__main__':main()
