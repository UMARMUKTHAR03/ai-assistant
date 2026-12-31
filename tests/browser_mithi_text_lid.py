"""Focused real WASM worker proof. Invented text only; no claimed accuracy benchmark."""
import os,json,hashlib,threading
from pathlib import Path
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from playwright.sync_api import sync_playwright
ROOT=Path(__file__).resolve().parents[1]
STAGED=Path(os.environ['MITHI_AUTO_TEXT_ASSETS'])
M=json.loads((ROOT/'web/voice-install/manifest.json').read_text())
CASES=json.loads((ROOT/'tests/fixtures/speech/mithi-text-lid-synthetic.json').read_text())
NATURAL=json.loads((ROOT/'tests/fixtures/speech/mithi-text-lid-fleurs.json').read_text())
STATIC={path:(ROOT/meta['file'] if 'file' in meta else STAGED/path.rsplit('/',1)[-1],meta) for path,meta in M['assets'].items() if meta['group']=='textLid'}
def run():
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*args):pass
        def do_GET(self):
            if self.path=='/':data=b'<!doctype html><title>Local synthetic proof</title>';typ='text/html'
            elif self.path in STATIC:
                file,meta=STATIC[self.path];data=file.read_bytes()
                assert len(data)==meta['bytes'] and hashlib.sha256(data).hexdigest()==meta['sha256']
                typ='text/javascript' if self.path.endswith('.mjs') else 'application/wasm' if self.path.endswith('.wasm') else 'application/octet-stream'
            else:self.send_error(404);return
            self.send_response(200);self.send_header('Content-Type',typ);self.send_header('Content-Length',str(len(data)))
            self.send_header('X-Content-Type-Options','nosniff');self.send_header('Cache-Control','no-store')
            if self.path=='/voice-install/text-lid-worker.mjs':
                path=origin+'/voice-install/text-lid-assets/'
                core=path+'fasttext-core.mjs'
                self.send_header('Content-Security-Policy',f"default-src 'none'; script-src {core} 'wasm-unsafe-eval'; worker-src {core}; connect-src {path}fasttext-core.wasm {path}lid.176.ftz {path}devanagari.json; object-src 'none'; base-uri 'none'")
            self.end_headers();self.wfile.write(data)
    srv=ThreadingHTTPServer(('127.0.0.1',0),Handler)
    origin='http://127.0.0.1:'+str(srv.server_port);threading.Thread(target=srv.serve_forever,daemon=True).start()
    try:
        with sync_playwright() as pw:
            for engine in ('chromium','webkit') if os.getenv('MITHI_TEXT_WEBKIT')=='1' else ('chromium',):
                browser=getattr(pw,engine).launch(**({'executable_path':os.environ['OXYGEN_TEST_CHROMIUM'],'args':['--disable-background-networking']} if engine=='chromium' else {}))
                c=browser.new_context(viewport={'width':390,'height':844},is_mobile=True,has_touch=True)
                errors=[];remote=[]
                def route(r):
                    if r.request.url.startswith(origin+'/') and r.request.method=='GET':return r.continue_()
                    remote.append(r.request.url);return r.abort()
                c.route('**/*',route);p=c.new_page();p.on('pageerror',lambda e:errors.append(str(e)));p.goto(origin)
                result=p.evaluate("""async texts=>{
                    const results=[];for(const text of texts){
                        const response=await new Promise(resolve=>{const worker=new Worker('/voice-install/text-lid-worker.mjs',{type:'module'});
                        const timer=setTimeout(()=>{worker.terminate();resolve({type:'timeout'})},20000);
                        worker.onmessage=e=>{clearTimeout(timer);worker.terminate();resolve(e.data)};
                        worker.onerror=()=>{clearTimeout(timer);worker.terminate();resolve({type:'error'})};worker.postMessage({type:'classify',text});});
                        results.push(response);
                    }return results;
                }""",[r['text'] for r in CASES+NATURAL])
                for row,out in zip(CASES,result):
                    expected=row['code'] if row['classification']=='supported' and (row.get('size')!='short' or row['code'] in ('gu','kn','ml','or','pa','ta','te')) else ''
                    assert out=={'type':'result','language':expected},(row['classification'],row['code'],row.get('size'),out)
                natural=result[len(CASES):]
                for row,out in zip(NATURAL,natural):
                    assert out.get('type')=='result' and out.get('language') in ('',row['language']),(row['id'],out)
                print(engine,'natural',len(natural),'accepted',sum(bool(x.get('language')) for x in natural),'abstained',sum(not x.get('language') for x in natural),flush=True)
                assert not errors and not remote,(errors,remote)
                print(engine,len(CASES),'synthetic decisions passed; no external requests',flush=True);c.close();browser.close()
    finally:srv.shutdown();srv.server_close()
if __name__=='__main__':run()
