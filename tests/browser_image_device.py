"""Real native device image transformations, privacy and scope in browser engines."""
import base64
import hashlib
import io
import os
import secrets
import re
import struct
import zlib
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from PIL import Image
from PIL.PngImagePlugin import PngInfo
from playwright.sync_api import sync_playwright,expect
from app import Chat,ThreadingHTTPServer
from backend.accounts import Accounts
from backend.model import MockAdapter
from backend.image_device import URL
from backend.transcribe import TestTranscriptionAdapter,TranscriptionJobs
from tests.browser_workspace_entry import Quiet

COLORS=[(255,0,0,255),(0,255,0,255),(0,0,255,255),(255,255,0,0)]

def variants():
    img=Image.new('RGBA',(80,60))
    for i,c in enumerate(COLORS):img.paste(c,((i%2)*40,(i//2)*30,(i%2+1)*40,(i//2+1)*30))
    out=io.BytesIO();meta=PngInfo();meta.add_text('private-fixture','fixture-only metadata');img.save(out,'PNG',pnginfo=meta);png=out.getvalue()
    out=io.BytesIO();exif=Image.Exif();exif[274]=6;exif[270]='private-fixture'
    rgb=img.convert('RGB');rgb.save(out,'JPEG',quality=100,subsampling=0,exif=exif);jpeg=out.getvalue()
    out=io.BytesIO();img.save(out,'WEBP',lossless=True,exif=exif);webp=out.getvalue()
    out=io.BytesIO();img.save(out,'WEBP',lossless=True);plain_webp=out.getvalue()
    out=io.BytesIO();img.save(out,'WEBP',quality=95);lossy_webp=out.getvalue()
    out=io.BytesIO();rgb.save(out,'JPEG',quality=100,subsampling=0,progressive=True);progressive=out.getvalue()
    indexed=img.quantize(colors=4);out=io.BytesIO();indexed.save(out,'PNG');palette=out.getvalue()
    out=io.BytesIO();img.save(out,'PNG',save_all=True,append_images=[Image.new('RGBA',(80,60),'white')],duration=100);apng=out.getvalue()
    out=io.BytesIO();img.save(out,'WEBP',save_all=True,append_images=[Image.new('RGBA',(80,60),'white')],duration=100,lossless=True);anim=out.getvalue()
    # Valid CRC over deliberately oversized IHDR; no decoder should see it.
    ihdr=bytearray(png[12:29]);ihdr[4:8]=struct.pack('>I',4097);oversize=png[:12]+ihdr+struct.pack('>I',zlib.crc32(ihdr)&0xffffffff)+png[33:]
    pixels=bytearray(png[12:29]);pixels[4:8]=struct.pack('>I',4096);pixels[8:12]=struct.pack('>I',4096)
    pixel_limit=png[:12]+pixels+struct.pack('>I',zlib.crc32(pixels)&0xffffffff)+png[33:]
    corrupt=bytearray(png);corrupt[29]^=1
    mpf=jpeg[:2]+b'\xff\xe2\x00\x06MPF\x00'+jpeg[2:]
    return dict(png=png,jpeg=jpeg,webp=webp,plain_webp=plain_webp,lossy_webp=lossy_webp,progressive=progressive,palette=palette,pixel_limit=pixel_limit,corrupt=bytes(corrupt),mpf=mpf,apng=apng,anim=anim,oversize=oversize,wrong=b'<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>',trailing=png+b'extra')

class RecordedQuiet(Quiet):
    def do_GET(self):
        if self.path.startswith('/image-device/'):self.server.image_asset_requests.append(self.path)
        return super().do_GET()

def decoded(raw,fmt,size,pixels=None,tolerance=0):
    with Image.open(io.BytesIO(raw)) as im:
        assert im.format==fmt and im.size==size and getattr(im,'n_frames',1)==1,(im.format,im.size)
        assert not im.getexif() and 'private-fixture' not in im.info,im.info
        if pixels:
            converted=im.convert('RGBA');w,h=size
            samples=[converted.getpixel((w//4,h//4)),converted.getpixel((3*w//4,h//4)),converted.getpixel((w//4,3*h//4)),converted.getpixel((3*w//4,3*h//4))]
            for a,e in zip(samples,pixels):
                if e[3]==0:assert a[3]==0,(samples,pixels)
                else:assert all(abs(b-c)<=tolerance for b,c in zip(a,e)),(samples,pixels)

def exercise(browser,origin,w,h,touch,local,fixtures,engine,srv):
    c=browser.new_context(viewport={'width':w,'height':h},has_touch=touch,is_mobile=touch,service_workers='block',accept_downloads=True)
    sent=[];outside=[];errors=[];dialogs=[];requests=[];local_blobs=[]
    def guard(route):
        u=route.request.url
        # WebKit native createImageBitmap uses browser-local blob: GETs.
        # The inspector intercepts them even though they never reach a
        # network origin. Preserve only exact same-origin UUID blob reads.
        if route.request.method=='GET' and re.fullmatch(re.escape('blob:'+origin+'/')+r'[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}',u):
            local_blobs.append(u);return route.continue_()
        if not u.startswith(origin+'/'):
            outside.append(u);return route.abort()
        if route.request.method=='POST' and any(x in u for x in ('/api/chat','/api/attachments','/api/image','/api/transcribe','/api/tts')):
            sent.append(u);return route.abort()
        return route.continue_()
    c.route('**/*',guard)
    if not local:
        r=c.request.post(origin+'/auth/register',headers={'Origin':origin},data={'name':'Image fixture','email':secrets.token_hex(8)+'@example.test','password':secrets.token_urlsafe(20)})
        assert r.status==200,r.text()
    p=c.new_page();p.on('pageerror',lambda e:errors.append(str(e)));p.on('dialog',lambda d:(dialogs.append(d.message),d.dismiss()));p.on('request',lambda r:requests.append((r.method,r.url,r.post_data if r.method=='POST' else None)))
    p.add_init_script('''(()=>{const create=URL.createObjectURL.bind(URL),revoke=URL.revokeObjectURL.bind(URL);window.imagePreviewBlobs=new Map();
    URL.createObjectURL=value=>{const u=create(value);if(value instanceof Blob&&value.type.startsWith('image/'))imagePreviewBlobs.set(u,value);return u;};
    URL.revokeObjectURL=u=>{imagePreviewBlobs.delete(u);return revoke(u);};const Real=window.Worker;window.imageWorkers={created:0,terminated:0};window.Worker=class extends Real{constructor(...args){super(...args);this.image=String(args[0]).includes('/image-device/');if(this.image)imageWorkers.created++;}terminate(){if(this.image){imageWorkers.terminated++;this.image=false;}return super.terminate();}};})();''')
    p.goto(origin,wait_until='domcontentloaded');p.wait_for_function('()=>workspaceStatusResolved&&!input.disabled&&imageDeviceAllowed()')
    tap=(lambda l:l.tap()) if touch else (lambda l:l.click())
    d=p.get_by_role('dialog',name='Edit image on device',exact=True)
    def space(action,**kw):
        r=c.request.post(origin+'/api/workspace',headers={'Origin':origin},data={'action':action,**kw});assert r.status==200,r.text();return r.json()
    def files():return space('list')['files']
    def open_tool():
        tap(p.get_by_role('button',name='Add files and more',exact=True));tap(p.locator('#image-device-file-tool'));expect(d).to_be_visible();fits();return d
    def fits():
        assert d.evaluate('d=>{const r=d.getBoundingClientRect();return r.left>=-1&&r.right<=innerWidth+1&&d.scrollWidth<=d.clientWidth+2}'),d.evaluate('d=>({w:d.clientWidth,scroll:d.scrollWidth,viewport:innerWidth})')
    def pick(name,buf,mime):
        d.get_by_label('Choose image').set_input_files({'name':name,'mimeType':mime,'buffer':buf})
    def start():
        tap(d.get_by_role('button',name='Open image',exact=True));expect(d.get_by_alt_text('Original image preview')).to_be_visible(timeout=24000)
        d.get_by_alt_text('Original image preview').evaluate('img=>img.decode()');fits()
    def render():
        tap(d.get_by_role('button',name='Preview changes',exact=True));expect(d.get_by_alt_text('Edited image preview')).to_be_visible(timeout=24000)
        d.get_by_alt_text('Edited image preview').evaluate('img=>img.decode()');fits()
    def download():
        with p.expect_download(timeout=15000) as dl:tap(d.get_by_role('button',name='Download edited copy',exact=True))
        name=dl.value.suggested_filename;raw=Path(dl.value.path()).read_bytes()
        # Browser may normalize spaces. Verify complete actual preview bytes.
        preview=p.evaluate('''async()=>{const b=await imagePreviewBlobs.get(document.querySelector('.image-device-result img').src).arrayBuffer();return Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',b)),x=>x.toString(16).padStart(2,'0')).join('')}''')
        assert hashlib.sha256(raw).hexdigest()==preview,(name,preview)
        assert name.endswith(('.png','.jpg','.webp')),name
        return raw,name
    def cancel():tap(d.get_by_role('button',name='Cancel',exact=True));expect(d).to_have_count(0)
    assert not srv.image_asset_requests and files()==[]
    open_tool();pick('quadrants.png',fixtures['png'],'image/png');assert not srv.image_asset_requests
    assert d.get_by_role('button',name='Download edited copy').is_disabled();start()
    # Actual drag crop with mouse on desktop; touch layouts have equivalent
    # exact numeric controls, not simulated pixel coordinates.
    if not touch:
        img=d.get_by_alt_text('Original image preview');img.scroll_into_view_if_needed();box=img.bounding_box()
        p.mouse.move(box['x']+1,box['y']+1);p.mouse.down();p.mouse.move(box['x']+box['width']/2,box['y']+box['height']/2,steps=5);p.mouse.up()
        assert 36<=int(d.get_by_label('Crop width').input_value())<=40 and 26<=int(d.get_by_label('Crop height').input_value())<=30
        tap(d.get_by_role('button',name='Reset crop',exact=True))
    # Crop via exact rectangle, then rotate and flip. Real output pixels.
    d.get_by_label('Crop aspect').select_option('1:1');assert d.get_by_label('Crop width').input_value()=='60'
    d.get_by_label('Rotate clockwise').select_option('90');render();raw,name=download();decoded(raw,'PNG',(60,60),[COLORS[2],COLORS[0],COLORS[3],COLORS[1]])
    d.get_by_label('Flip horizontally').check();assert d.get_by_role('button',name='Download edited copy').is_disabled();render();raw,_=download();decoded(raw,'PNG',(60,60),[COLORS[0],COLORS[2],COLORS[1],COLORS[3]])
    d.get_by_label('Output width').fill('40');d.get_by_label('Output height').fill('32');d.get_by_label('Export format').select_option('jpeg');render();raw,_=download();decoded(raw,'JPEG',(40,32),[COLORS[0],COLORS[2],COLORS[1],(255,255,255,255)],tolerance=35)
    # Actual same-device WebP encode; explicit unsupported message only if
    # native encoder proves unavailable, not an automatic PNG fallback.
    d.get_by_label('Export format').select_option('webp');tap(d.get_by_role('button',name='Preview changes',exact=True))
    expect(d.get_by_role('status')).to_have_text(re.compile('Review the edited image|cannot encode'),timeout=24000)
    if 'cannot encode' in d.get_by_role('status').inner_text():
        assert d.get_by_role('button',name='Download edited copy').is_disabled()
        # Independently establish native API returned non-WebP.
        capability=p.evaluate("""async()=>{try{return (await new OffscreenCanvas(1,1).convertToBlob({type:'image/webp'})).type}catch{return 'unavailable'}}""")
        assert capability!='image/webp',capability
        print(f'{engine} native WebP export unavailable ({capability}); explicit refusal',flush=True)
    else:raw,_=download();decoded(raw,'WEBP',(40,32),[COLORS[0],COLORS[2],COLORS[1],COLORS[3]],tolerance=50)
    cancel()
    # EXIF rotation is applied exactly once, across JPEG and WebP.
    for ext,key in [('jpg','jpeg'),('webp','webp')]:
        open_tool();pick('orientation.'+ext,fixtures[key],f'image/{key}');start();assert d.get_by_label('Crop width').input_value()=='60' and d.get_by_label('Crop height').input_value()=='80'
        d.get_by_label('Export format').select_option('png');render();raw,_=download()
        expected=[COLORS[2],COLORS[0],(255,255,0,255) if key=='jpeg' else COLORS[3],COLORS[1]]
        decoded(raw,'PNG',(60,80),expected,tolerance=15 if key=='jpeg' else 0);cancel()
    if engine=='chromium' and w==1363 and not local:
        for ext,key,tol,pixels in [('webp','lossy_webp',40,COLORS),('jpg','progressive',15,[*COLORS[:3],(255,255,0,255)]),('png','palette',0,COLORS)]:
            open_tool();pick('common.'+ext,fixtures[key],'image/jpeg' if ext=='jpg' else 'image/'+ext);start()
            d.get_by_label('Export format').select_option('png');render();raw,_=download();decoded(raw,'PNG',(80,60),pixels,tolerance=tol);cancel()
    # Explicit invalid source failures, no preview or export.
    for name,key,mime_type,notice in [('animation.png','apng','image/png','Animated'),('animation.webp','anim','image/webp','Animated'),('huge.png','oversize','image/png','4096'),('wrong.png','wrong','image/png','malformed'),('trailing.png','trailing','image/png','malformed'),('pixels.png','pixel_limit','image/png','8-megapixel'),('corrupt.png','corrupt','image/png','malformed'),('multi.jpg','mpf','image/jpeg','multi-picture')]:
        open_tool();pick(name,fixtures[key],mime_type);tap(d.get_by_role('button',name='Open image',exact=True));expect(d.get_by_role('status')).to_contain_text(notice,timeout=24000);assert d.get_by_role('button',name='Download edited copy').is_disabled();cancel()
    if engine=='chromium' and w==1363 and not local:
        open_tool();pick('large.png',b'x'*(8*1024*1024+1),'image/png');tap(d.get_by_role('button',name='Open image',exact=True));expect(d.get_by_role('status')).to_contain_text('8 MiB');cancel()
    # Automatic closed-grammar edit, actual composer attach before provider.
    p.locator('#attachments').set_input_files({'name':'auto.png','mimeType':'image/png','buffer':fixtures['png']})
    p.locator('#message').fill('rotate this image 90 degrees clockwise');tap(p.get_by_role('button',name='Send message',exact=True))
    expect(d.get_by_alt_text('Edited image preview')).to_be_visible(timeout=24000);raw,_=download();decoded(raw,'PNG',(60,80),[COLORS[2],COLORS[0],COLORS[3],COLORS[1]])
    assert p.locator('#message').input_value()=='rotate this image 90 degrees clockwise'
    assert p.evaluate('()=>selectedFiles[0].name')=='auto.png' and files()==[]
    tap(d.get_by_role('button',name='Replace selected image in draft',exact=True));expect(d).to_have_count(0)
    assert p.locator('#message').input_value()=='rotate this image 90 degrees clockwise'
    actual=p.evaluate("async()=>Array.from(new Uint8Array(await selectedFiles[0].arrayBuffer()))");assert bytes(actual)==raw
    # Ambiguous/mixed generative instructions do not upload or alter draft.
    p.locator('#message').fill('remove the background from this image');tap(p.get_by_role('button',name='Send message',exact=True))
    assert not d.count() and p.locator('#message').input_value()=='remove the background from this image'
    assert p.evaluate("()=>routeDeviceImageEdit('What colors are in this image?',selectedFiles)===false")
    assert p.evaluate("()=>routeDeviceImageEdit('crop this image to 1:1 and add text',selectedFiles)===true")
    assert p.evaluate("()=>routeDeviceImageEdit('could you remove the background from this picture?',selectedFiles)===true")
    assert p.evaluate("()=>routeDeviceImageEdit('convert this image to PDF',selectedFiles)===false")
    p.get_by_role('button',name='Remove auto - edited.png',exact=True).click();p.locator('#message').fill('')
    # Impossible auto aspect must not silently return an unchanged full image.
    tiny=io.BytesIO();Image.new('RGB',(8,6),'red').save(tiny,'PNG')
    p.locator('#attachments').set_input_files({'name':'tiny.png','mimeType':'image/png','buffer':tiny.getvalue()})
    p.locator('#message').fill('crop this image to 16:9');tap(p.get_by_role('button',name='Send message',exact=True))
    expect(d.get_by_role('status')).to_contain_text('does not fit this image',timeout=24000)
    assert d.get_by_role('button',name='Download edited copy').is_disabled() and not d.get_by_alt_text('Edited image preview').is_visible()
    d.get_by_label('Crop aspect').select_option('1:1');render();raw,_=download();decoded(raw,'PNG',(6,6));cancel()
    assert p.locator('#message').input_value()=='crop this image to 16:9'
    p.locator('#message').fill('இந்த படத்தை 90 டிகிரி சுழற்று');tap(p.get_by_role('button',name='Send message',exact=True))
    expect(d.get_by_alt_text('Edited image preview')).to_be_visible(timeout=24000);raw,_=download();decoded(raw,'PNG',(6,8));cancel()
    p.locator('#message').fill('இந்த படத்தை PNG ஆக மாற்று');tap(p.get_by_role('button',name='Send message',exact=True))
    expect(d.get_by_alt_text('Edited image preview')).to_be_visible(timeout=24000);raw,_=download();decoded(raw,'PNG',(8,6));cancel()
    assert p.evaluate("()=>routeDeviceImageEdit('இந்த படத்தின் பின்னணியை நீக்கு',selectedFiles)===true")
    assert p.evaluate("()=>routeDeviceImageEdit('இந்த படத்தில் என்ன நிறம் இருக்கிறது?',selectedFiles)===false")
    p.get_by_role('button',name='Remove tiny.png',exact=True).click();p.locator('#message').fill('')
    # Scope change, source worker cancellation, stale preview.
    open_tool();pick('cancel.png',fixtures['png'],'image/png');p.evaluate("async()=>{document.querySelector('.image-device-dialog .ws-primary').click();await switchThread('__temp__');}");expect(d).to_have_count(0)
    tap(p.get_by_role('button',name='Add files and more',exact=True));assert not p.locator('#image-device-file-tool').is_visible();p.evaluate("()=>setAttachmentMenu(false)")
    p.evaluate("async()=>await switchThread('__draft__')");p.wait_for_function("()=>activeThreadId==='__draft__'&&!input.disabled")
    open_tool();pick('review.png',fixtures['png'],'image/png');start();render();p.evaluate("async()=>await switchThread('__temp__')");expect(d).to_have_count(0)
    p.evaluate("async()=>await switchThread('__draft__')");p.wait_for_function("()=>activeThreadId==='__draft__'&&!input.disabled")
    # Saved Space source exact read and revalidation, no overwrite.
    fid=space('upload',name='saved.png',data=base64.b64encode(fixtures['png']).decode())['id']
    if touch:tap(p.locator('#sidebar-toggle'))
    tap(p.locator('#sidebar-space-btn'));expect(p.locator('#space-view')).to_be_visible();tap(p.locator('#space-view').get_by_role('button',name='All',exact=True))
    def saved(name):
        tap(p.get_by_role('button',name='More options for '+name,exact=True));tap(p.get_by_role('dialog',name=name,exact=True).get_by_role('button',name='Edit image on device',exact=True));expect(d).to_be_visible()
    saved('saved.png');start();render();raw,_=download();decoded(raw,'PNG',(80,60),COLORS)
    assert len(files())==1
    assert base64.b64decode(space('download',source='generated',id=fid)['data'])==fixtures['png']
    if engine=='chromium' and w==1363 and not local:
        # Real source-check response delayed only at the JSON-delivery point.
        # Verify settings snapshot and owner/thread scope at final download/add.
        dl_events=[];p.on('download',lambda dl:dl_events.append(dl.suggested_filename))
        p.evaluate("""()=>{const real=window.fetch;window.imageGate={mode:'idle'};window.fetch=async(url,opts)=>{
            let target=false;try{const b=JSON.parse(opts?.body||'{}');target=b.action==='image-device-source'&&b.includeBytes===false}catch{}
            const gate=window.imageGate;if(!target||gate.mode==='idle')return real(url,opts);
            const mode=gate.mode;gate.mode='idle';
            if(mode==='timeout')return new Promise((resolve,reject)=>{const stop=()=>reject(new DOMException('Abort','AbortError'));if(opts.signal.aborted)stop();else opts.signal.addEventListener('abort',stop,{once:true});});
            const response=await real(url,opts),read=response.json.bind(response);
            response.json=async()=>{const result=await read();await new Promise(resolve=>gate.release=resolve);return result;};return response;
        };}""")
        def arm(mode):p.evaluate("mode=>{window.imageGate={mode}}",mode)
        def gate():p.wait_for_function("()=>typeof window.imageGate.release==='function'")
        def release():p.evaluate("()=>window.imageGate.release()")
        arm('delay');tap(d.get_by_role('button',name='Download edited copy',exact=True));gate()
        assert d.get_by_label('Output width').is_disabled()
        d.get_by_label('Output width').evaluate("el=>{el.value='30';el.dispatchEvent(new Event('input',{bubbles:true}));}");release()
        expect(d.get_by_role('status')).to_contain_text('Settings changed');assert not dl_events and d.get_by_role('button',name='Download edited copy').is_disabled()
        d.get_by_label('Output width').fill('80');render()
        arm('timeout');tap(d.get_by_role('button',name='Download edited copy',exact=True));expect(d.get_by_role('status')).to_contain_text('timed out',timeout=15000)
        assert not dl_events and d.get_by_role('button',name='Download edited copy').is_enabled()
        arm('delay');tap(d.get_by_role('button',name='Attach edited copy to draft',exact=True));gate()
        p.evaluate("async()=>await switchThread('__temp__')");expect(d).to_have_count(0);release()
        assert p.evaluate("()=>selectedFiles.length") == 0 and not dl_events
        p.evaluate("async()=>await switchThread('__draft__')");p.wait_for_function("()=>activeThreadId==='__draft__'&&!input.disabled");p.evaluate("async()=>await window.openSpaceView('All')");saved('saved.png');start();render()
    space('rename',name='renamed.png',source='generated',id=fid);tap(d.get_by_role('button',name='Download edited copy',exact=True));expect(d.get_by_role('status')).to_contain_text('changed');assert d.get_by_role('button',name='Download edited copy').is_disabled();cancel()
    p.evaluate("async()=>await window.openSpaceView('All')");saved('renamed.png');start();render()
    tap(d.get_by_role('button',name='Attach edited copy to draft',exact=True));expect(d).to_have_count(0,timeout=10000)
    assert p.evaluate("()=>selectedFiles[0].name")=='renamed - edited.png' and len(files())==1
    assert not sent and not outside and not errors and not dialogs,(sent,outside,errors,dialogs)
    for method,u,b in requests:
        if method=='POST' and b and 'image-device-source' in b:
            import json
            assert set(json.loads(b))=={'action','id','source','includeBytes'}
    assert set(srv.image_asset_requests)=={URL}
    counters=p.evaluate('imageWorkers');assert counters['created']>0 and counters['created']==counters['terminated'],counters
    print(f'PASS {engine} {w}x{h} {"local" if local else "signed-in"}: real transform pixels and preview bytes, EXIF, transparency, encoding, invalid/animated, automatic routing, preserved draft, immutable saved source, scope/cancel, no upload, workers released; {len(local_blobs)} same-origin browser-local blob GETs',flush=True)
    c.close()

def exercise_message_reference(browser,origin,w,h,touch,local,srv,engine):
    """Real ordinary Send with duplicate image names, then saved image editing.
    No provider: fixture uses MockAdapter; all source and history APIs are real.
    """
    c=browser.new_context(viewport={'width':w,'height':h},has_touch=touch,is_mobile=touch,service_workers='block',accept_downloads=True)
    outside=[];posts=[];downloads=[];errors=[]
    def guard(route):
        u=route.request.url
        if route.request.method=='GET' and re.fullmatch(re.escape('blob:'+origin+'/')+r'[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}',u):return route.continue_()
        if not u.startswith(origin+'/'):outside.append(u);return route.abort()
        if route.request.method=='POST':posts.append(u)
        return route.continue_()
    c.route('**/*',guard)
    def register(ctx):
        r=ctx.request.post(origin+'/auth/register',headers={'Origin':origin},data={'name':'Message image fixture','email':secrets.token_hex(8)+'@example.test','password':secrets.token_urlsafe(20)})
        assert r.status==200,r.text()
    if not local:register(c)
    p=c.new_page();p.on('pageerror',lambda error:errors.append(str(error)));p.on('download',lambda download:downloads.append(download.suggested_filename))
    p.goto(origin);p.wait_for_function('()=>workspaceStatusResolved&&!input.disabled&&imageDeviceAllowed()')
    tap=(lambda loc:loc.tap()) if touch else (lambda loc:loc.click())
    raw=[]
    for color in ('red','blue'):
        f=io.BytesIO();Image.new('RGB',(16,12),color).save(f,'PNG');raw.append(f.getvalue())
    p.locator('#attachments').set_input_files([{'name':'same.png','mimeType':'image/png','buffer':data} for data in raw])
    p.locator('#message').fill('What colors are in these images?')
    with p.expect_response(lambda r:r.url==origin+'/api/chat') as sent:tap(p.get_by_role('button',name='Send message',exact=True))
    assert sent.value.ok;assert posts.count(origin+'/api/attachments')==2 and posts.count(origin+'/api/chat')==1
    p.wait_for_function('()=>!activeSendingTurn()&&!readingFiles')
    assert not p.locator('.image-device-dialog').count()
    thread=p.evaluate('activeThreadId')
    history=c.request.get(origin+'/api/history',params={'thread':thread,'route':'1'});assert history.ok
    msg=next(m for m in history.json()['messages'] if m['role']=='user')
    assert msg['attachments']==[{'name':'same.png'},{'name':'same.png'}],msg['attachments']
    key={'action':'image-device-source','source':'message-image','id':msg['id'],'thread':thread,'index':1,'name':'same.png','includeBytes':False}
    def api(ctx,path,data):return ctx.request.post(origin+path,headers={'Origin':origin},data=data)
    if not local:
        other=browser.new_context();register(other)
        assert api(other,'/api/workspace',key).status==400
        assert api(other,'/api/workspace',{**key,'includeBytes':True}).status==400
        other.close()
    # History contains no file IDs or contents even after ordinary Send;
    # reopening the actual saved conversation yields two distinct slot buttons.
    p.evaluate("async thread=>{await switchThread('__draft__');await switchThread(thread);}",thread)
    p.wait_for_function('()=>!input.disabled')
    d=p.get_by_role('dialog',name='Edit image on device',exact=True)
    card=p.get_by_role('button',name='Edit image on device: same.png',exact=True)
    expect(card).to_have_count(2)
    def reviewed(index):
        tap(card.nth(index));expect(d).to_be_visible()
        tap(d.get_by_role('button',name='Open image',exact=True));expect(d.get_by_alt_text('Original image preview')).to_be_visible(timeout=24000)
        tap(d.get_by_role('button',name='Preview changes',exact=True));expect(d.get_by_alt_text('Edited image preview')).to_be_visible(timeout=24000)
    def close():tap(d.get_by_role('button',name='Cancel',exact=True));expect(d).to_have_count(0)
    for index,color in enumerate([(255,0,0,255),(0,0,255,255)]):
        reviewed(index)
        with p.expect_download() as download:tap(d.get_by_role('button',name='Download edited copy',exact=True))
        decoded(Path(download.value.path()).read_bytes(),'PNG',(16,12),[color]*4);close()
    # Lock after review must retire the source, not expose the original or export.
    reviewed(0);prev=len(downloads);assert api(c,'/api/conversations',{'action':'lock','id':thread,'locked':True}).ok
    tap(d.get_by_role('button',name='Download edited copy',exact=True));expect(d.get_by_role('status')).to_contain_text('unavailable');assert len(downloads)==prev and d.get_by_role('button',name='Download edited copy').is_disabled();close()
    assert api(c,'/api/conversations',{'action':'lock','id':thread,'locked':False}).ok
    # Actual owner Space listing supplies file receipts; identify the exact
    # synthetic original by bytes (duplicate names cannot be guessed).
    listing=api(c,'/api/workspace',{'action':'list'});assert listing.ok
    f0=None
    for f in listing.json()['files']:
        if f['name']!='same.png':continue
        saved=api(c,'/api/workspace',{'action':'download','id':f['id'],'source':f['source']});assert saved.ok
        if base64.b64decode(saved.json()['data'])==raw[0]:f0=f
    assert f0 and f0['source']=='uploaded'
    reviewed(0);assert api(c,'/api/workspace',{'action':'delete','id':f0['id'],'source':f0['source']}).ok
    tap(d.get_by_role('button',name='Download edited copy',exact=True));expect(d.get_by_role('status')).to_contain_text('unavailable');assert len(downloads)==prev;close()
    # Remaining exact slot is still available, but a thread transition
    # invalidates review: no draft mutation, no output or hidden action.
    reviewed(1);p.evaluate("async()=>await switchThread('__temp__')");expect(d).to_have_count(0)
    p.evaluate("async thread=>await switchThread(thread)",thread);p.wait_for_function('()=>!input.disabled')
    if not local:
        reviewed(1);assert api(c,'/auth/logout',{}).ok
        tap(d.get_by_role('button',name='Download edited copy',exact=True))
        p.wait_for_function("()=>workspaceSessionBlocked||!document.querySelector('.image-device-dialog[open]')",timeout=10000)
        assert len(downloads)==prev
    else:
        reviewed(1);close()
        assert api(c,'/api/conversations',{'action':'delete','id':thread}).ok
        assert api(c,'/api/workspace',key).status==400
    assert posts.count(origin+'/api/attachments')==2 and posts.count(origin+'/api/chat')==1,posts
    assert not outside and not errors,(outside,errors)
    print(f'PASS {engine} {w} persisted message reference {"local" if local else "signed-in"}: ordinary image chat, name-only history, actual duplicate slot pixel downloads, owner isolation, lock/trash/thread/logout or deletion refusal; no added upload/provider',flush=True)
    c.close()


def warm_offline(browser,origin,srv,fixture):
    # Real HTTP cache enabled. Public worker code alone is cacheable, not file
    # data; second local selection occurs with network forced offline.
    c=browser.new_context(viewport={'width':390,'height':844},accept_downloads=True)
    p=c.new_page();p.goto(origin);p.wait_for_function('()=>workspaceStatusResolved&&!input.disabled&&imageDeviceAllowed()')
    def edit():
        p.get_by_role('button',name='Add files and more',exact=True).click();p.locator('#image-device-file-tool').click()
        d=p.get_by_role('dialog',name='Edit image on device',exact=True);d.get_by_label('Choose image').set_input_files({'name':'local.png','mimeType':'image/png','buffer':fixture})
        d.get_by_role('button',name='Open image',exact=True).click();expect(d.get_by_alt_text('Original image preview')).to_be_visible(timeout=24000)
        d.get_by_label('Rotate clockwise').select_option('90');d.get_by_role('button',name='Preview changes').click();expect(d.get_by_alt_text('Edited image preview')).to_be_visible(timeout=24000)
        return d
    d=edit();d.get_by_role('button',name='Cancel',exact=True).click();count=len(srv.image_asset_requests);c.set_offline(True)
    d=edit()
    with p.expect_download() as download:d.get_by_role('button',name='Download edited copy').click()
    decoded(Path(download.value.path()).read_bytes(),'PNG',(60,80),[COLORS[2],COLORS[0],COLORS[3],COLORS[1]])
    assert len(srv.image_asset_requests)==count
    print('PASS chromium warm local workspace network offline: real edited PNG, zero new worker requests; no private data cached',flush=True)
    c.close()


def main():
    fixtures=variants()
    with TemporaryDirectory() as tmp,sync_playwright() as pw:
        root=Path(tmp)
        for engine in ('chromium','webkit'):
            kwargs={'headless':True}
            if engine=='chromium' and os.getenv('OXYGEN_TEST_CHROMIUM'):kwargs['executable_path']=os.environ['OXYGEN_TEST_CHROMIUM']
            browser=getattr(pw,engine).launch(**kwargs)
            try:
                for local in (False,True) if engine=='chromium' else (False,):
                    srv=ThreadingHTTPServer(('127.0.0.1',0),partial(RecordedQuiet,chat=Chat(root/'local.sqlite3',MockAdapter()) if local else None,transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
                    srv.image_asset_requests=[]
                    if not local:srv.accounts=Accounts(root/(engine+'-accounts'),lambda path:Chat(path,MockAdapter()));srv.local_personal_keys=False
                    origin=f'http://127.0.0.1:{srv.server_port}';Thread(target=srv.serve_forever,daemon=True).start()
                    try:
                        sizes=[(1363,936,False),(390,844,True),(320,640,True)] if not local else [(1363,936,False)]
                        for w,h,touch in sizes:
                            srv.image_asset_requests=[];exercise(browser,origin,w,h,touch,local,fixtures,engine,srv)
                        if local and engine=='chromium':warm_offline(browser,origin,srv,fixtures['png'])
                        if local or engine=='chromium':
                            for w,h,touch in ([(1363,936,False)] if local else [(1363,936,False),(390,844,True)]):
                                exercise_message_reference(browser,origin,w,h,touch,local,srv,engine)
                        else:exercise_message_reference(browser,origin,390,844,True,False,srv,engine)
                    finally:srv.shutdown();srv.server_close()
            finally:browser.close()

if __name__=='__main__':main()
