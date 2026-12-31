"""Verify the exact GPL eSpeak binary/data subset against the published Echogarden build."""
import hashlib,json,re,urllib.request as u
from pathlib import Path
ROOT=Path(__file__).resolve().parent.parent
BASE="https://raw.githubusercontent.com/echogarden-project/espeak-ng-emscripten/ea36b43595facf07f1c5dc487b9f0de3340c1b5e/"
def get(name,expected,maximum):
    b=u.urlopen(BASE+name,timeout=90).read(maximum+1)
    if len(b)>maximum or hashlib.sha256(b).hexdigest()!=expected:raise ValueError(name)
    return b
def main():
    js=get("espeak-ng.js","3502d997af2640e54518a06845776c8507bfeebd8ff75f80176370e35de9896b",850000).decode()
    data=get("espeak-ng.data","f7f8eff5685c709db9dae81e88a0e0556867d60514f7308ae99e0579369397b5",24100000)
    m=re.search(r'files:\[(\{filename:"/usr/share/espeak-ng-data/.*?\})\],remote_package_size:(\d+)',js)
    keep=json.loads((ROOT/"scripts/mithi-espeak-file-list.json").read_text())
    lut={n:(int(a),int(b)) for n,a,b in re.findall(r'\{filename:"([^"]+)",start:(\d+),end:(\d+)\}',m[1])}
    result=bytearray();entries=[]
    for n in keep:
        a,b=lut[n];i=len(result);result.extend(data[a:b]);entries.append('{filename:"%s",start:%d,end:%d}'%(n,i,len(result)))
    rebuilt=js[:m.start()]+'files:['+','.join(entries)+'],remote_package_size:'+str(len(result))+js[m.end():]
    lock=json.loads((ROOT/"backend/mithi_assets.lock.json").read_text())
    for n,x in [('espeak-ng.js',rebuilt.encode()),('espeak-ng.data',result)]:
        assert hashlib.sha256(x).hexdigest()==lock['vendor/espeak/'+n]['sha256'],n
    print("Exact runtime+pruned speech data reproduced from pinned port; no changed interpreter instructions.")
if __name__=='__main__':main()
