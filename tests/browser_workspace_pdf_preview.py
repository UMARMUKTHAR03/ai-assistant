"""Signed-in guarded PDF preview/download and stale-response owner boundary."""
import base64
import os
from unittest.mock import patch
from playwright.sync_api import expect
from tests import browser_workspace_entry as entry
from tests.test_workspace_pdf_guard import ordinary_pdf
from backend.workspace_pdf import HOSTED_UNAVAILABLE


def exercise(page, width, height, touch):
    page.set_default_timeout(15000)
    page.wait_for_function("() => window.account && !document.querySelector('#message').disabled")
    page.evaluate("window.prefsReady")
    ctx, origin = page.context, page.url.rstrip("/")
    payload=base64.b64encode(ordinary_pdf()).decode()
    file_id=page.evaluate("""async data=>(await request('/api/workspace',{method:'POST',
        headers:{'Content-Type':'application/json'},body:JSON.stringify({action:'upload',name:'Owner fixture.pdf',data})})).id""",payload)
    actions=[]
    def observe(req):
        if req.url.endswith("/api/workspace"):
            actions.append(req.post_data_json.get("action"))
    page.on("request",observe)
    page.locator("#sidebar-space-btn").click()
    space=page.locator("#space-view")
    space.get_by_role("button",name="All",exact=True).click()
    pdf=space.get_by_role("button",name="Owner fixture.pdf",exact=True)
    pdf.click()
    dialog=page.get_by_role("dialog",name="Owner fixture.pdf",exact=True)
    expect(dialog.locator("pre")).to_have_text(HOSTED_UNAVAILABLE)
    expect(dialog.locator("iframe,embed,object")).to_have_count(0)
    assert "preview" in actions and "download" not in actions
    with page.expect_download() as downloaded:
        dialog.get_by_role("button",name="Download",exact=True).click()
    assert downloaded.value.path().read_bytes()==base64.b64decode(payload)
    dialog.get_by_role("button",name="Close",exact=True).click()
    # Local process-only opt-in. Neither deployed config nor a provider.
    with patch.dict(os.environ,{"CHATTPG_HOSTED_PDF_BUDGET":"signed-in-text-reviewed"}):
        space.get_by_role("button",name="All",exact=True).click()
        pdf.click()
        expect(dialog.locator("pre")).to_contain_text("Ordinary review text")
        expect(dialog.locator("iframe,embed,object")).to_have_count(0)
        dialog.get_by_role("button",name="Close",exact=True).click()
        page.evaluate("""() => {
            const fetchOriginal=window.fetch.bind(window);
            window.fetch=(url,options)=>{
                const action=options?.body && new URL(url,location.href).pathname==='/api/workspace'
                    ? JSON.parse(options.body).action : null;
                const result=fetchOriginal(url,options);
                if(action==='preview')return result.then(response=>new Promise(resolve=>{
                    window.releasePDF=()=>resolve(response);
                }));
                return result;
            };
        }""")
        space.get_by_role("button",name="All",exact=True).click()
        pdf.click()
        page.wait_for_function("()=>typeof window.releasePDF==='function'")
        # Switch this synthetic context's account while old preview is held.
        switched=ctx.request.post(origin+"/auth/register",headers={"Origin":origin},
          data={"name":"Second fixture","email":"pdf-second@example.test","password":"disposable-fixture-password"})
        assert switched.ok,switched.text()
        with page.expect_response(lambda r:r.url==origin+"/api/workspace" and r.status==401):
            page.evaluate("""()=>{void request('/api/workspace',{method:'POST',headers:{'Content-Type':'application/json'},
            body:JSON.stringify({action:'download',id:%s})}).catch(()=>{});}""" % repr(file_id))
        recovery=page.locator("#workspace-session-recovery")
        expect(recovery).to_be_visible()
        page.evaluate("window.releasePDF()")
        expect(dialog).to_have_count(0)
        expect(page.get_by_text("Ordinary review text",exact=False)).to_have_count(0)
        recovery.get_by_role("link",name="Reload workspace").click()
        page.wait_for_function("()=>window.account?.name==='Second fixture'&&!document.querySelector('#message').disabled")
        assert page.evaluate("""async()=> (await request('/api/workspace',{method:'POST',
          headers:{'Content-Type':'application/json'},body:'{"action":"list"}'})).files.length""")==0
    print("PASS: guarded text-only preview, no eager original fetch or viewer, exact explicit download, stale owner rejected and second account empty",flush=True)


if __name__=="__main__":
    entry.exercise=exercise
    with patch.dict(os.environ,{"BOT_HOSTED":"1","CHATTPG_HOSTED_PDF_BUDGET":""}):
        entry.run(((1363,936,False),))
