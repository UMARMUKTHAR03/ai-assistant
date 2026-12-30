"""A delayed same-origin attachment result may only affect its submitting draft."""
import os
import secrets
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread

from playwright.sync_api import expect, sync_playwright
from app import Chat, ThreadingHTTPServer
from backend.accounts import Accounts
from backend.model import MockAdapter
from backend.transcribe import TestTranscriptionAdapter, TranscriptionJobs
from tests.browser_assistant_controls import ready
from tests.browser_workspace_entry import Quiet


# Hold an already-read local response. Deliberately ignore abort in this shim
# so an old completion can arrive even after the real signal has been retired.
HOLD = """(() => {
    const original = window.fetch.bind(window);
    window.heldReads = {};
    window.fileRequests = [];
    window.fetch = async (url, opts) => {
        const path = new URL(typeof url === 'string' ? url : url.url, location.href).pathname;
        if (path !== '/api/attachments') return original(url, opts);
        const name = opts.headers.get('X-File-Name');
        fileRequests.push(name);
        const res = await original(url, opts);
        const body = await res.text();
        if (name !== 'first.txt' && name !== 'fresh.txt')
            return new Response(body, {status:res.status, headers:res.headers});
        return new Promise(resolve => {
            heldReads[name] = {signal:opts.signal, release:(fail=false) => resolve(fail
                ? new Response(JSON.stringify({error:'Retired fixture error'}), {status:503})
                : new Response(body, {status:res.status, headers:res.headers}))};
        });
    };
})();"""


def run():
    with TemporaryDirectory() as tmp, sync_playwright() as pw:
        srv = ThreadingHTTPServer(('127.0.0.1', 0), partial(Quiet, chat=None,
            transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
        origin = f'http://127.0.0.1:{srv.server_port}'
        srv.accounts = Accounts(Path(tmp), lambda p: Chat(p, MockAdapter()))
        srv.accounts.origin = origin
        srv.local_personal_keys = False
        Thread(target=srv.serve_forever, daemon=True).start()
        try:
            browser = pw.chromium.launch(executable_path=os.getenv('OXYGEN_TEST_CHROMIUM'),
                                         args=['--disable-background-networking'])
            for w,h in [(1363,936), (390,844)]:
                ctx = browser.new_context(viewport={'width':w,'height':h}, is_mobile=w<672,
                                          has_touch=w<672, service_workers='block')
                errors, outside, sends = [], [], []
                ctx.route('**/*', lambda r: r.continue_() if r.request.url.startswith(origin+'/')
                          else outside.append(r.request.url) or r.abort())
                assert ctx.request.post(origin+'/auth/register', headers={'Origin':origin},
                    data={'name':'Attachment fixture','email':secrets.token_hex(8)+'@example.test',
                          'password':secrets.token_urlsafe(18)}).ok
                ctx.add_init_script(HOLD)
                page = ctx.new_page()
                page.set_default_timeout(15000)
                page.on('pageerror', lambda e: errors.append(str(e)))
                page.on('request', lambda r: sends.append(r.post_data_json) if
                        r.url==origin+'/api/chat' and r.method=='POST' else None)
                page.goto(origin)
                ready(page, "window.account && !document.querySelector('#message').disabled")
                loc = page.locator
                editor = loc('#message')
                def pick(names):
                    loc('#attachments').set_input_files([{'name':name,'mimeType':'text/plain',
                        'buffer':('fixture '+name).encode()} for name in names])
                def new_chat():
                    if w<672:loc('#sidebar-toggle').click()
                    loc('#new-chat-btn').click()
                new_chat()
                editor.fill('Owner of first attachment batch')
                loc('#send').click()
                ready(page, "pendingTextTurns.size===0 && activeThreadId!=='__draft__'")
                sends.clear()
                editor.fill('Do not submit the retired batch')
                pick(['first.txt', 'second.txt'])
                loc('#send').click()
                page.wait_for_function("()=>!!heldReads['first.txt']")
                expect(editor).to_have_js_property('readOnly', True)
                new_chat()
                # The destination must be immediately usable, even if the
                # first read never settles. No second file should be uploaded.
                expect(editor).to_be_editable(timeout=2200)
                assert page.evaluate("heldReads['first.txt'].signal.aborted")
                expect(loc('#selected-files > *')).to_have_count(0)
                editor.fill('New draft only')
                if w<672:
                    pick(['fresh.txt'])
                    loc('#send').click()
                    page.wait_for_function("()=>!!heldReads['fresh.txt']")
                    expect(editor).to_have_js_property('readOnly', True)
                else:
                    loc('#attach').focus()
                page.evaluate(f"heldReads['first.txt'].release({str(w<672).lower()})")
                page.evaluate("new Promise(requestAnimationFrame)")
                assert not sends and 'second.txt' not in page.evaluate('fileRequests')
                expect(loc('#turn-status')).not_to_contain_text('Retired fixture error')
                expect(editor).to_have_value('New draft only')
                if w<672:
                    expect(editor).to_have_js_property('readOnly', True)
                    expect(loc('#selected-files')).to_contain_text('fresh.txt')
                    page.evaluate("heldReads['fresh.txt'].release()")
                    ready(page, "pendingTextTurns.size===0 && activeThreadId!=='__draft__'")
                    assert len(sends)==1 and sends[0]['message']=='New draft only', sends
                    assert [f['name'] for f in sends[0]['attachments']]==['fresh.txt']
                else:
                    expect(loc('#attach')).to_be_focused()
                assert not errors and not outside, (errors,outside)
                print(f'PASS {w}: retired attachment batch aborted; destination draft, '
                      'focus and successor ownership preserved', flush=True)
                ctx.close()
            browser.close()
        finally:
            srv.shutdown()
            srv.server_close()


if __name__=='__main__':
    run()
