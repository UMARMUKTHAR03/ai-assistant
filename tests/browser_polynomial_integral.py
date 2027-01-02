"""Actual automatic typed indefinite integral; keyless local/signed-in and synthetic ready chat."""
import hashlib,os,re,secrets
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from playwright.sync_api import sync_playwright,expect
from app import Chat,ThreadingHTTPServer
from backend.accounts import Accounts
from backend.transcribe import TestTranscriptionAdapter,TranscriptionJobs
from tests.browser_current_clock import Adapter
from tests.browser_workspace_entry import Quiet
from tests.test_polynomial_integral import EN,TA,ANSWER

RECIPIENT='integral-recipient-description'
ORDINARY=('Integrate GitHub with ChatTPG','Integrate the attached file into our app','Integrate function with API','Integrate DX with ChatTPG','Integrate the function from the method','Integrate between two services','Integrate from GitHub to ChatTPG','Integrate XDX with ChatTPG','How do I integrate x^2?','What is the integral of x^2?')


def exercise(browser,origin,width,height,touch,*,local=False,model_ready=False):
    ctx=browser.new_context(viewport={'width':width,'height':height},has_touch=touch,is_mobile=touch,service_workers='block',locale='en-US',reduced_motion='reduce')
    outside=[];ordinary=[];calls=[];other=[];errors=[];hold=[False];held=[]
    def guard(route):
        r=route.request;url=r.url
        if not url.startswith(origin+'/'):outside.append(url);return route.abort()
        if r.method=='POST':
            if url.endswith('/api/math-integral'):
                body=r.post_data_json;calls.append(body);assert set(body)=={'message','generation','requestId','threadId'} and 'x-oxygen-provider' not in r.headers
                if hold[0]:hold[0]=False;held.append(route);return
            elif url.endswith('/api/chat'):
                ordinary.append(r.post_data_json['message'])
                if not model_ready:return route.abort()
            elif any(url.endswith(x) for x in ('/api/attachments','/api/tts','/api/transcribe','/api/provider','/api/current-clock','/api/math-solve','/api/math-derivative')):
                other.append(url);return route.abort()
        return route.continue_()
    ctx.route('**/*',guard)
    if not local:
        r=ctx.request.post(origin+'/auth/register',headers={'Origin':origin},data={'name':'Synthetic integral fixture','email':secrets.token_hex(8)+'@example.test','password':secrets.token_urlsafe(20)});assert r.ok,r.text()
    p=ctx.new_page();p.on('pageerror',lambda e:errors.append(str(e)));p.goto(origin,wait_until='domcontentloaded');p.wait_for_function('()=>workspaceStatusResolved&&!input.disabled');assert p.evaluate('()=>chatReady') is model_ready
    field=p.locator('#message');send=p.get_by_role('button',name='Send message',exact=True);tap=lambda x:x.tap() if touch else x.click()
    assert p.evaluate('()=>exactToolRegistry.map(t=>[t.id,t.endpoint])')==[['local.current_clock','/api/current-clock'],['local.exact_algebra','/api/math-solve'],['local.polynomial_derivative','/api/math-derivative'],['local.polynomial_integral','/api/math-integral'],['local.unit_conversion','/api/unit-convert'],['local.linear_system','/api/math-system'],['local.matrix_operations','/api/math-matrix'],['local.descriptive_statistics','/api/math-statistics'],['local.combinatorial_probability','/api/math-probability']]
    for message in ORDINARY:
        field.fill(message);assert p.evaluate('()=>selectExactTool(input.value)===undefined');expect(send).not_to_have_attribute('aria-describedby',RECIPIENT)
        if not model_ready:expect(send).to_be_disabled()
        else:
            expect(send).to_be_enabled();tap(send);p.wait_for_function('m=>!activeSendingTurn()&&visibleMessages.at(-1)?.content===m',arg='Mock reply: '+message);p.evaluate("()=>switchThread('__draft__')");p.wait_for_function("()=>activeThreadId==='__draft__'&&!input.disabled")
    def ask(message,wanted,wrapped=False):
        raw='\n'+(' '*200)+message+(' '*200)+'\n' if wrapped else message
        field.fill(raw);assert field.input_value()==raw;expect(send).to_be_enabled();expect(send).to_have_attribute('aria-describedby',RECIPIENT);expect(send).to_have_accessible_description('Built-in polynomial integral calculator. No model or external Internet lookup.')
        before=len(calls);tap(send);p.wait_for_function('m=>!activeSendingTurn()&&visibleMessages.at(-1)?.role==="assistant"&&visibleMessages.at(-1).content.includes(m)',arg=wanted)
        assert len(calls)==before+1 and calls[-1]['message']==message
        result=p.evaluate('()=>visibleMessages.at(-1)');assert not result.get('sources');assert p.evaluate('()=>visibleMessages.at(-2).requestId')==calls[-1]['requestId'];return result
    first=ask(EN,'**Integral:** `'+ANSWER+'`',True);assert '(k+1)·Q[k+1] = P[k]' in first['content']
    expect(p.get_by_text('Built-in polynomial integration (indefinite integral in x).',exact=True).last).to_be_visible();tid=p.evaluate('()=>activeThreadId');assert re.fullmatch('[0-9a-f-]{36}',tid)
    p.reload(wait_until='domcontentloaded');p.wait_for_function('id=>activeThreadId===id&&visibleMessages.some(m=>m.role==="assistant"&&m.content.includes("x^3 − 2x^2 + 5x + C"))',arg=tid);assert p.evaluate('()=>visibleMessages.find(m=>m.role==="assistant").content')==first['content']
    ask(TA,'**தொகையீடு:** `(1/18)x^9 − (1/4)x^2 + C`',True)
    ask('Integrate x^0 + x^8 - x^8','**Integral:** `x + C`')
    ask('Integrate x^8-x^8','**Integral:** `C`')
    for bad in ('Integrate 1/2x','Integrate sin(x)','Integrate https://example.invalid','Integrate x^2 and upload','Integrate x⁹','Integrate x⁻¹','Integrate θ^2','Integrate sin θ','Integrate πx^2','Integrate ½x^2','Integrate x′','Integrate ∂x/∂t','Integrate x^2 dx','Integrate 2 x dy','Integrate from x=0 to x=1 x^2','Integrate x^2 from 0 to 1','∫x^2 dx','∫_0^1 x^2 dx','Integrate xdx','Integrate x dθ','Integrate x from a to b','Integrate x over [0,1]','Integrate by u-substitution x^2'):
        answer=ask(bad,'No answer was guessed');assert '**Integral:**' not in answer['content']
    for bad in ('Integrate x^2\nthen send','Integrate x\u200b^2','Integrate '+'9'*181):
        before=len(calls);field.fill(bad);expect(send).to_be_enabled();expect(send).to_have_attribute('aria-describedby',RECIPIENT);tap(send);expect(p.locator('#turn-status')).to_contain_text('Nothing uploaded or sent to a model');assert field.input_value()==bad and len(calls)==before
    # Direct file selection is never silently sent to a ready or keyless provider.
    if not local:
        raw=b'Synthetic selected data, not an operand';p.locator('#attachments').set_input_files({'name':'local.txt','mimeType':'text/plain','buffer':raw})
        for command in (EN,'Integrate the attached file','Integrate the attached polynomial','Integrate this attached equation','Integrate the selected expression','Integrate the selected file','Integrate this attachment','∫x^2 dx','Integrate xdx','Integrate xdy','Integrate x d x','Integrate x dθ','Integrate from a to b x^2','Integrate x from a to b','Integrate -x from 0 to 1','Integrate x over [0,1]','Integrate over 0 to 1','Integrate by u-substitution x^2'):
            field.fill(command);expect(send).to_be_enabled();expect(send).to_have_attribute('aria-describedby',RECIPIENT);before=len(calls);tap(send);expect(p.locator('#turn-status')).to_contain_text('Nothing uploaded or sent to a model');assert field.input_value()==command and len(calls)==before
        sha=p.evaluate('''async()=>Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',await selectedFiles[0].arrayBuffer())),x=>x.toString(16).padStart(2,'0')).join('')''');assert sha==hashlib.sha256(raw).hexdigest();p.evaluate('()=>clearAttachments()');field.fill('')
    else:field.fill('')
    assert p.evaluate('()=>document.documentElement.scrollWidth<=innerWidth+2')
    # A held unsent exact HTTP request is cancellable; no provider fallback,
    # stale answer or persist after Stop. Actual server commit fences also
    # have dedicated synthetic unit tests.
    if width==390:
        hold[0]=True;field.fill('Integrate 99x^8');tap(send);p.wait_for_function('()=>Boolean(activeSendingTurn())');expect(p.get_by_role('button',name='Stop',exact=True)).to_be_enabled()
        for i in range(200):
            if held:break
            p.wait_for_timeout(20)
        assert len(held)==1;tap(p.get_by_role('button',name='Stop',exact=True));p.wait_for_function('()=>!activeSendingTurn()')
        try:held.pop().abort()
        except Exception:pass
        assert not p.evaluate('()=>visibleMessages.some(m=>m.role==="assistant"&&m.content.includes("11x^9 + C"))')
        p.reload(wait_until='domcontentloaded');p.wait_for_function('id=>activeThreadId===id&&!input.disabled',arg=tid);assert not p.evaluate('()=>visibleMessages.some(m=>m.content.includes("99x^8"))')
    p.evaluate("()=>switchThread('__temp__')");p.wait_for_function("()=>activeThreadId==='__temp__'&&!input.disabled")
    before=ctx.request.get(origin+'/api/conversations').json()['conversations'];ask('Integrate 11x','**Integral:** `(11/2)x^2 + C`');assert ctx.request.get(origin+'/api/conversations').json()['conversations']==before
    p.evaluate('id=>switchThread(id)',tid);p.wait_for_function('id=>activeThreadId===id&&visibleMessages.some(m=>m.content.includes("x^3 − 2x^2 + 5x + C"))',arg=tid);assert not p.evaluate('()=>visibleMessages.some(m=>m.content.includes("Integrate 11x"))')
    assert p.evaluate('()=>!profile?.onlineResearch') and not outside and not other and not errors,(outside,other,errors)
    assert ordinary==(list(ORDINARY) if model_ready else []),ordinary
    assert len(calls)==28+(1 if width==390 else 0),calls
    print(f'PASS {browser.browser_type.name} {width} {"accountless" if local else "signed-in"} ready={model_ready}: actual exact integral EN/Tamil/ninth-degree/rational/zero/unsupported, saved UUID/reload, no-source/Temporary isolation, outer whitespace and local invalid/file refusal, STOP held request where tested, ordinary comparison route unchanged; zero provider (except explicit ready unrelated), upload or external.',flush=True);ctx.close()


def main():
    widths={int(x) for x in os.getenv('INTEGRAL_WIDTHS','1363,390,320').split(',')}
    with TemporaryDirectory() as tmp,sync_playwright() as pw:
        for engine in os.getenv('INTEGRAL_ENGINE','chromium,webkit').split(','):
            args={'headless':True};custom=os.getenv('OXYGEN_TEST_'+engine.upper())
            if custom:args['executable_path']=custom
            if engine=='chromium':args['args']=['--disable-background-networking']
            browser=getattr(pw,engine).launch(**args)
            try:
                for model_ready,local in [(False,False)]+([(False,True),(True,False)] if engine=='chromium' and 1363 in widths else []):
                    adapter=Adapter(model_ready);root=Path(tmp)/f'{engine}-{model_ready}-{local}';root.mkdir();server=ThreadingHTTPServer(('127.0.0.1',0),partial(Quiet,chat=Chat(root/'local.sqlite3',adapter) if local else None,transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
                    if not local:server.accounts=Accounts(root,lambda path:Chat(path,adapter));server.local_personal_keys=False
                    origin=f'http://127.0.0.1:{server.server_port}';Thread(target=server.serve_forever,daemon=True).start()
                    try:
                        rows=[(1363,936,False)] if model_ready or local else [(1363,936,False),(390,844,True),(320,640,True)]
                        for w,h,touch in rows:
                            if w in widths:exercise(browser,origin,w,h,touch,local=local,model_ready=model_ready)
                        assert adapter.calls==(list(ORDINARY) if model_ready else []),adapter.calls
                    finally:server.shutdown();server.server_close()
            finally:browser.close()
if __name__=='__main__':main()
