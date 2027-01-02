"""Same-owner pending algebra task and private XLSX dispatch integration."""
import os
import re
import secrets
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from time import monotonic, sleep

from playwright.sync_api import expect, sync_playwright

from app import Chat, ThreadingHTTPServer
from backend.accounts import Accounts
from backend.delegated_tasks import TaskPump
from backend.transcribe import TestTranscriptionAdapter, TranscriptionJobs
from tests.browser_current_clock import Adapter
from tests.browser_csv_xlsx_device import CSV, CSV_GRID, EN, file
from tests.browser_delegated_tasks import COMMAND
from tests.browser_workspace_entry import Quiet
from tests.test_csv_xlsx_device import verify_workbook
from tests.browser_text_docx_device import TXT, TXT_LINES, EN as WORD_COMMAND, file as word_file
from tests.test_text_docx_device import verify_document
from tests.browser_table_line_device import CSV as CHART_CSV, EN as CHART_COMMAND, file as chart_file, download_chart
from tests.browser_outline_pptx_device import TXT as OUTLINE_TXT, SLIDES as OUTLINE_SLIDES, EN as OUTLINE_COMMAND, file as outline_file, download_deck
from tests.browser_document_search_device import TXT as SEARCH_TXT, QUERY as SEARCH_QUERY, EN as SEARCH_COMMAND, file as search_file, install_observer, verify_review
from tests.test_pdf_literal_search import PAGES as PDF_SEARCH_PAGES, generated_pdf, pdf_result
from backend.pdf_device import SEARCH_NAME as PDF_SEARCH_WORKER
from tests.browser_table_dedup_device import CSV as DEDUP_CSV, EN as DEDUP_COMMAND, file as dedup_file, install_observer as install_dedup_observer, verify_review as verify_dedup_review
from tests.browser_table_transform_device import CSV as TRANSFORM_CSV, EN as TRANSFORM_COMMAND, file as transform_file, install_observer as install_transform_observer, verify_review as verify_transform_review
from tests.test_table_transform_device import filt as transform_filter
from tests.test_table_calculated_device import CSV as CALCULATED_CSV, EN_SUB as CALCULATED_COMMAND, calculate
from backend.table_device import CALCULATED_URL
from tests.browser_zip_device import ATTACHED as ZIP_ITEMS, file as zip_file, install_zip_observer, verify_review as verify_zip_review
from tests.test_zip_device import EN as ZIP_COMMAND
from backend.zip_device import URL as ZIP_WORKER



def exercise(browser, server, origin, engine):
    ctx = browser.new_context(viewport={"width": 390, "height": 844},
                              has_touch=True, is_mobile=True, service_workers="block",
                              accept_downloads=True)
    outside, forbidden, posts, errors, workers = [], [], [], [], []
    word_workers=[];chart_workers=[];outline_workers=[];search_workers=[];pdf_search_workers=[];dedup_workers=[];transform_workers=[];calculated_workers=[];zip_workers=[]
    pdf_search_source=generated_pdf(PDF_SEARCH_PAGES)
    def guard(route):
        r = route.request
        if r.method == "GET" and re.fullmatch(re.escape("blob:" + origin + "/") + r"[0-9a-fA-F-]{36}", r.url):
            return route.continue_()
        if not r.url.startswith(origin + "/"):
            outside.append("external")
            return route.abort()
        if r.method == "POST":
            posts.append(r.url.removeprefix(origin))
            if r.url.endswith("/api/delegated-tasks"):
                assert "x-oxygen-provider" not in r.headers
            elif not (r.url.endswith("/api/workspace") and r.post_data_json.get("action") in {"list", "favorite-state"}):
                forbidden.append(r.url.removeprefix(origin))
                return route.abort()
        if "/csv-xlsx-" in r.url and r.url.endswith(".js") and "/table-device/" in r.url:
            workers.append("bundle")
        if "/text-docx-" in r.url and r.url.endswith(".js") and "/docx-device/" in r.url:word_workers.append("bundle")
        if "/line-" in r.url and r.url.endswith(".js") and "/table-device/" in r.url:chart_workers.append("bundle")
        if "/outline-pptx-" in r.url and r.url.endswith(".js") and "/pptx-device/" in r.url:outline_workers.append("bundle")
        if "/literal-search-" in r.url and r.url.endswith(".js") and "/docx-device/" in r.url:search_workers.append("bundle")
        if r.url.endswith("/"+PDF_SEARCH_WORKER):pdf_search_workers.append("bundle")
        if "/dedup-" in r.url and r.url.endswith(".js") and "/table-device/" in r.url:dedup_workers.append("bundle")
        if "/transform-" in r.url and r.url.endswith(".js") and "/table-device/" in r.url:transform_workers.append("bundle")
        if r.url==origin+CALCULATED_URL:calculated_workers.append("bundle")
        if r.url==origin+ZIP_WORKER:zip_workers.append("bundle")
        return route.continue_()
    ctx.route("**/*", guard)
    registration = ctx.request.post(origin + "/auth/register", headers={"Origin": origin},
        data={"name": "Synthetic task and workbook", "email": secrets.token_hex(8) + "@example.test",
              "password": secrets.token_urlsafe(20)})
    assert registration.status == 200
    page = ctx.new_page()
    install_observer(page);install_dedup_observer(page);install_transform_observer(page);install_zip_observer(page)
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto(origin, wait_until="domcontentloaded")
    page.wait_for_function("()=>workspaceStatusResolved&&!input.disabled&&csvXlsxAllowed()")
    assert not page.evaluate("()=>chatReady")
    field = page.locator("#message")
    send = page.get_by_role("button", name="Send message", exact=True)
    xlsx = page.get_by_role("dialog", name="Create XLSX from table on device", exact=True)
    task_dialog = page.get_by_role("dialog", name="Review separate task")
    card = page.get_by_role("region", name="Separate task status")
    # The task prefix owns its route even with a local CSV. It cannot fall
    # through to any file worker, task preview, model or upload.
    page.locator("#attachments").set_input_files(file("synthetic.csv", CSV))
    field.fill(COMMAND)
    expect(send).to_have_attribute("aria-describedby", "delegated-task-recipient-description")
    before = (len(posts), len(workers))
    page.evaluate("()=>form.dispatchEvent(new Event('submit',{bubbles:true,cancelable:true}))")
    expect(page.locator("#turn-status")).to_contain_text("Separate algebra tasks do not take files")
    expect(task_dialog).to_have_count(0)
    expect(xlsx).to_have_count(0)
    assert before == (len(posts), len(workers))
    page.evaluate("()=>{clearAttachments();syncSendButton();}")
    expect(send).to_be_enabled()
    send.tap()
    expect(task_dialog.get_by_text("Solve 2x+5=13", exact=True)).to_be_visible()
    task_dialog.get_by_role("button", name="Create task", exact=True).tap()
    expect(task_dialog).to_have_count(0)
    page.wait_for_function("()=>activeThreadId!=='dot'&&activeThreadId!=='__draft__'&&delegatedTaskPending()")
    tid = page.evaluate("()=>activeThreadId")
    _, workspace = server.accounts.workspaces_snapshot()[0]
    def assert_pending(state, status):
        expect(card.get_by_role("status")).to_contain_text(status)
        expect(field).to_be_disabled()
        expect(send).to_be_disabled()
        assert workspace.delegated_tasks.status(tid)["state"] == state
        assert not page.evaluate("()=>currentClockScope()||csvXlsxAllowed()")
        # A typed derivative and direct submit cannot evade this pending task.
        before_derivative=len(posts)
        assert page.evaluate("""()=>{input.disabled=false;input.value='Differentiate x^3';
            const denied=submitTextTurn({id:crypto.randomUUID(),message:input.value,attachments:[],files:[]})===false;
            form.dispatchEvent(new Event('submit',{bubbles:true,cancelable:true}));syncLockState();return denied;}""")
        expect(page.locator("#turn-status")).to_contain_text("Wait for the separate task or cancel it first")
        expect(field).to_be_disabled();assert len(posts)==before_derivative
        # The independent integral route also cannot evade the task guard.
        assert page.evaluate("""()=>{input.disabled=false;input.value='Integrate x^2';
            const denied=submitTextTurn({id:crypto.randomUUID(),message:input.value,attachments:[],files:[]})===false;
            form.dispatchEvent(new Event('submit',{bubbles:true,cancelable:true}));syncLockState();return denied;}""")
        expect(page.locator("#turn-status")).to_contain_text("Wait for the separate task or cancel it first")
        expect(field).to_be_disabled();assert len(posts)==before_derivative
        page.locator("#attach").tap()
        expect(page.locator("#csv-xlsx-file-tool")).to_be_hidden()
        page.evaluate("()=>setAttachmentMenu(false)")
        before = (len(posts), len(workers))
        # Simulate stale enabled composer and a programmatic submit; both the
        # direct local API and form dispatch must fail even in this window.
        assert page.evaluate("""command=>{
            input.disabled=false;input.value=command;
            const denied=!csvXlsxAllowed() && openCsvXlsxDevice()===false &&
                         routeDeviceCsvXlsx(command,[])===true;
            form.dispatchEvent(new Event('submit',{bubbles:true,cancelable:true}));
            syncLockState();
            return denied;
        }""", EN)
        expect(page.locator("#turn-status")).to_contain_text("Wait for the separate task or cancel it first")
        expect(xlsx).to_have_count(0)
        expect(field).to_be_disabled()
        assert before == (len(posts), len(workers))
        # The new local Word converter must not escape the task boundary even
        # with an intentionally stale, programmatically enabled composer.
        before_word=(len(posts),len(word_workers));page.evaluate('()=>{input.disabled=false;}')
        page.locator("#attachments").set_input_files(word_file("source.txt",TXT))
        assert page.evaluate("()=>selectedFiles.length===0")
        assert page.evaluate("""command=>{input.value=command;
            const f=new File(['synthetic'],'source.txt',{type:'text/plain'}),tr=new DataTransfer();tr.items.add(f);
            const paste=new Event('paste',{bubbles:true,cancelable:true});Object.defineProperty(paste,'clipboardData',{value:tr});input.dispatchEvent(paste);
            const drop=new Event('drop',{bubbles:true,cancelable:true});Object.defineProperty(drop,'dataTransfer',{value:tr});chatRootEl.dispatchEvent(drop);
            const denied=!textDocxAllowed()&&!textDocxSelection([f])&&selectedFiles.length===0&&openTextDocxDevice()===false&&routeDeviceTextDocx(command,[f])===true;
            form.dispatchEvent(new Event('submit',{bubbles:true,cancelable:true}));syncLockState();return denied;
        }""",WORD_COMMAND)
        expect(page.locator("#turn-status")).to_contain_text("Wait for the separate task or cancel it first")
        expect(page.get_by_role("dialog",name="Create Word from text on device")).to_have_count(0)
        assert before_word==(len(posts),len(word_workers));expect(field).to_be_disabled()
        # A recognized ordered chart is also denied on the exact queued /
        # paused target, even for stale-enabled direct/forced/paste/drop.
        before_chart=(len(posts),len(chart_workers));page.evaluate("()=>{input.disabled=false;}")
        page.locator("#attachments").set_input_files(chart_file("synthetic.csv",CHART_CSV))
        assert page.evaluate("()=>selectedFiles.length===0")
        assert page.evaluate("""command=>{input.value=command;
            const f=new File(['Month,Revenue\\nA,1\\nB,2'],'source.csv',{type:'text/csv'}),tr=new DataTransfer();tr.items.add(f);
            const paste=new Event('paste',{bubbles:true,cancelable:true});Object.defineProperty(paste,'clipboardData',{value:tr});input.dispatchEvent(paste);
            const drop=new Event('drop',{bubbles:true,cancelable:true});Object.defineProperty(drop,'dataTransfer',{value:tr});chatRootEl.dispatchEvent(drop);
            const denied=!lineChartAllowed()&&selectedFiles.length===0&&routeDeviceLineChart(command,[f])===true;
            form.dispatchEvent(new Event('submit',{bubbles:true,cancelable:true}));syncLockState();return denied;
        }""",CHART_COMMAND)
        expect(page.locator("#turn-status")).to_contain_text("Wait for the separate task or cancel it first")
        expect(page.get_by_role("dialog",name="Create line chart on device")).to_have_count(0)
        assert before_chart==(len(posts),len(chart_workers));expect(field).to_be_disabled()
        before_outline=(len(posts),len(outline_workers));page.evaluate("()=>{input.disabled=false;}")
        page.locator("#attachments").set_input_files(outline_file("synthetic.txt",OUTLINE_TXT))
        assert page.evaluate("()=>selectedFiles.length===0")
        assert page.evaluate("""command=>{input.value=command;
            const f=new File(['# Synthetic title'],'outline.txt',{type:'text/plain'}),tr=new DataTransfer();tr.items.add(f);
            const paste=new Event('paste',{bubbles:true,cancelable:true});Object.defineProperty(paste,'clipboardData',{value:tr});input.dispatchEvent(paste);
            const drop=new Event('drop',{bubbles:true,cancelable:true});Object.defineProperty(drop,'dataTransfer',{value:tr});chatRootEl.dispatchEvent(drop);
            const denied=!outlinePptxAllowed()&&selectedFiles.length===0&&routeDeviceOutlinePptx(command,[f])===true;
            form.dispatchEvent(new Event('submit',{bubbles:true,cancelable:true}));syncLockState();return denied;
        }""",OUTLINE_COMMAND)
        expect(page.locator("#turn-status")).to_contain_text("Wait for the separate task or cancel it first")
        expect(page.get_by_role("dialog",name="Create PowerPoint from outline on device")).to_have_count(0)
        assert before_outline==(len(posts),len(outline_workers));expect(field).to_be_disabled()
        before_search=(len(posts),len(search_workers));page.evaluate("()=>{input.disabled=false;}")
        page.locator("#attachments").set_input_files(search_file("synthetic.txt",SEARCH_TXT))
        assert page.evaluate("()=>selectedFiles.length===0")
        assert page.evaluate("""command=>{input.value=command;
            const f=new File(['cancellation fee'],'source.txt',{type:'text/plain'}),tr=new DataTransfer();tr.items.add(f);
            const paste=new Event('paste',{bubbles:true,cancelable:true});Object.defineProperty(paste,'clipboardData',{value:tr});input.dispatchEvent(paste);
            const drop=new Event('drop',{bubbles:true,cancelable:true});Object.defineProperty(drop,'dataTransfer',{value:tr});chatRootEl.dispatchEvent(drop);
            const denied=!documentSearchAllowed()&&selectedFiles.length===0&&routeDeviceDocumentSearch(command,[f])===true;
            form.dispatchEvent(new Event('submit',{bubbles:true,cancelable:true}));syncLockState();return denied;
        }""",SEARCH_COMMAND)
        expect(page.locator("#turn-status")).to_contain_text("Wait for the separate task or cancel it first")
        expect(page.get_by_role("dialog",name="Find exact text on device")).to_have_count(0)
        assert before_search==(len(posts),len(search_workers));expect(field).to_be_disabled()
        before_pdf=(len(posts),len(pdf_search_workers));page.evaluate("()=>{input.disabled=false;}")
        page.locator("#attachments").set_input_files(search_file("synthetic.pdf",pdf_search_source));assert page.evaluate("()=>selectedFiles.length===0")
        assert page.evaluate("""([command,bytes])=>{input.value=command;
            const f=new File([new Uint8Array(bytes)],'synthetic.pdf',{type:'application/pdf'});
            const denied=!documentSearchAllowed()&&selectedFiles.length===0&&routeDeviceDocumentSearch(command,[f])===true;
            form.dispatchEvent(new Event('submit',{bubbles:true,cancelable:true}));syncLockState();return denied;
        }""",[SEARCH_COMMAND,list(pdf_search_source)])
        expect(page.locator("#turn-status")).to_contain_text("Wait for the separate task or cancel it first")
        expect(page.get_by_role("dialog",name="Find exact text on device")).to_have_count(0);expect(field).to_be_disabled()
        assert before_pdf==(len(posts),len(pdf_search_workers))
        before_dedup=(len(posts),len(dedup_workers));page.evaluate("()=>{input.disabled=false;}")
        page.locator("#attachments").set_input_files(dedup_file("synthetic.csv",DEDUP_CSV));assert page.evaluate("()=>selectedFiles.length===0")
        assert page.evaluate("""command=>{input.value=command;const f=new File(['synthetic'],'synthetic.csv',{type:'text/csv'});
            const denied=!tableDedupAllowed()&&selectedFiles.length===0&&routeDeviceTableDedup(command,[f])===true;
            form.dispatchEvent(new Event('submit',{bubbles:true,cancelable:true}));syncLockState();return denied;
        }""",DEDUP_COMMAND)
        expect(page.locator("#turn-status")).to_contain_text("Wait for the separate task or cancel it first");expect(page.get_by_role("dialog",name="Remove duplicate rows on device")).to_have_count(0);expect(field).to_be_disabled();assert before_dedup==(len(posts),len(dedup_workers))
        before_transform=(len(posts),len(transform_workers));page.evaluate("()=>{input.disabled=false;}")
        page.locator("#attachments").set_input_files(transform_file("synthetic.csv",TRANSFORM_CSV));assert page.evaluate("()=>selectedFiles.length===0")
        assert page.evaluate("""command=>{input.value=command;
            const f=new File(['Department\\nSales'],'synthetic.csv',{type:'text/csv'}),tr=new DataTransfer();tr.items.add(f);
            const paste=new Event('paste',{bubbles:true,cancelable:true});Object.defineProperty(paste,'clipboardData',{value:tr});input.dispatchEvent(paste);
            const drop=new Event('drop',{bubbles:true,cancelable:true});Object.defineProperty(drop,'dataTransfer',{value:tr});chatRootEl.dispatchEvent(drop);
            const denied=!tableTransformAllowed()&&selectedFiles.length===0&&routeDeviceTableTransform(command,[f])===true;
            form.dispatchEvent(new Event('submit',{bubbles:true,cancelable:true}));syncLockState();return denied;
        }""",TRANSFORM_COMMAND)
        expect(page.locator("#turn-status")).to_contain_text("Wait for the separate task or cancel it first")
        expect(page.get_by_role("dialog",name="Transform table on device")).to_have_count(0);expect(field).to_be_disabled()
        assert before_transform==(len(posts),len(transform_workers))
        before_calc=(len(posts),len(calculated_workers));page.evaluate("()=>{input.disabled=false;}")
        page.locator("#attachments").set_input_files(transform_file("calculated.csv",CALCULATED_CSV));assert page.evaluate("()=>selectedFiles.length===0")
        assert page.evaluate("""command=>{input.value=command;
            const f=new File(['Income,Expense\\n1,2'],'calculated.csv',{type:'text/csv'}),tr=new DataTransfer();tr.items.add(f);
            const paste=new Event('paste',{bubbles:true,cancelable:true});Object.defineProperty(paste,'clipboardData',{value:tr});input.dispatchEvent(paste);
            const drop=new Event('drop',{bubbles:true,cancelable:true});Object.defineProperty(drop,'dataTransfer',{value:tr});chatRootEl.dispatchEvent(drop);
            const denied=!tableTransformAllowed()&&selectedFiles.length===0&&routeDeviceTableTransform(command,[f])===true;
            form.dispatchEvent(new Event('submit',{bubbles:true,cancelable:true}));syncLockState();return denied;
        }""",CALCULATED_COMMAND)
        expect(page.locator("#turn-status")).to_contain_text("Wait for the separate task or cancel it first")
        expect(page.get_by_role("dialog",name="Transform table on device")).to_have_count(0);expect(field).to_be_disabled()
        assert before_calc==(len(posts),len(calculated_workers))
        before_zip=(len(posts),len(zip_workers));page.evaluate("()=>{input.disabled=false;}")
        page.locator("#attachments").set_input_files([zip_file(n,b) for n,b in ZIP_ITEMS]);assert page.evaluate("()=>selectedFiles.length===0")
        assert page.evaluate("""command=>{input.value=command;
            const f=new File(['synthetic'],'source.txt',{type:'text/plain'}),g=new File(['a,b'],'source.csv',{type:'text/csv'}),tr=new DataTransfer();
            tr.items.add(f);tr.items.add(g);
            const paste=new Event('paste',{bubbles:true,cancelable:true});Object.defineProperty(paste,'clipboardData',{value:tr});input.dispatchEvent(paste);
            const drop=new Event('drop',{bubbles:true,cancelable:true});Object.defineProperty(drop,'dataTransfer',{value:tr});chatRootEl.dispatchEvent(drop);
            const denied=!zipDeviceAllowed()&&selectedFiles.length===0&&routeDeviceZip(command,[f,g])===true;
            form.dispatchEvent(new Event('submit',{bubbles:true,cancelable:true}));syncLockState();return denied;
        }""",ZIP_COMMAND)
        expect(page.locator("#turn-status")).to_contain_text("Wait for the separate task or cancel it first")
        expect(page.get_by_role("dialog",name="Create ZIP on device")).to_have_count(0);expect(field).to_be_disabled()
        assert before_zip==(len(posts),len(zip_workers))
    assert_pending("queued", "Queued")
    card.get_by_role("button", name="Pause task").tap()
    assert_pending("paused", "Task paused")

    def convert():
        page.wait_for_function("()=>workspaceStatusResolved&&!input.disabled&&csvXlsxAllowed()")
        assert not page.evaluate("()=>chatReady")
        field.fill(EN)
        page.locator("#attachments").set_input_files(file("synthetic.csv", CSV))
        expect(send).to_have_attribute("aria-describedby", "csv-xlsx-recipient-description")
        expect(send).to_be_enabled()
        before = len(posts)
        send.tap()
        expect(xlsx).to_be_visible()
        xlsx.get_by_role("button", name="Create XLSX", exact=True).tap()
        expect(xlsx.get_by_text("Verified values-as-text XLSX", exact=True)).to_be_visible(timeout=30000)
        with page.expect_download(timeout=20000) as event:
            xlsx.get_by_role("button", name="Download XLSX", exact=True).tap()
        dl = event.value
        assert dl.suggested_filename == "table-values.xlsx"
        verify_workbook(Path(dl.path()).read_bytes(), CSV_GRID)
        xlsx.get_by_role("button", name="Cancel", exact=True).tap()
        expect(xlsx).to_have_count(0)
        assert len(posts) == before
        page.evaluate("()=>clearAttachments()")
        field.fill("")
        # Independent actual Word conversion in the same ordinary chat and
        # again after the terminal receipt; no model or new chat messages.
        before_word=len(posts);field.fill(WORD_COMMAND);page.locator("#attachments").set_input_files(word_file("source.txt",TXT))
        expect(send).to_have_attribute("aria-describedby","text-docx-recipient-description");expect(send).to_be_enabled();send.tap()
        word=page.get_by_role("dialog",name="Create Word from text on device",exact=True);expect(word).to_be_visible();word.get_by_role("button",name="Create DOCX",exact=True).tap();expect(word.get_by_text("Verified literal-text DOCX",exact=True)).to_be_visible(timeout=30000)
        with page.expect_download(timeout=20000) as event:word.get_by_role("button",name="Download DOCX",exact=True).tap()
        assert event.value.suggested_filename=="text-document.docx";verify_document(Path(event.value.path()).read_bytes(),TXT_LINES)
        word.get_by_role("button",name="Cancel",exact=True).tap();expect(word).to_have_count(0);assert len(posts)==before_word;page.evaluate("()=>clearAttachments()");field.fill("")

        before_chart=len(posts);field.fill(CHART_COMMAND);page.locator("#attachments").set_input_files(chart_file("source.csv",CHART_CSV))
        expect(send).to_have_attribute("aria-describedby","line-chart-recipient-description");expect(send).to_be_enabled();send.tap()
        chart=page.get_by_role("dialog",name="Create line chart on device",exact=True)
        expect(chart.get_by_text("Verified ordered line chart",exact=True)).to_be_visible(timeout=30000)
        download_chart(page,chart,lambda x:x.tap(),CHART_CSV)
        chart.get_by_role("button",name="Cancel",exact=True).tap();expect(chart).to_have_count(0);assert len(posts)==before_chart;page.evaluate("()=>clearAttachments()");field.fill("")

        before_outline=len(posts);field.fill(OUTLINE_COMMAND);page.locator("#attachments").set_input_files(outline_file("outline.txt",OUTLINE_TXT))
        expect(send).to_have_attribute("aria-describedby","outline-pptx-recipient-description");expect(send).to_be_enabled();send.tap()
        deck=page.get_by_role("dialog",name="Create PowerPoint from outline on device",exact=True)
        expect(deck.get_by_text("Verified editable outline PPTX",exact=True)).to_be_visible(timeout=30000)
        download_deck(page,deck,lambda x:x.tap(),OUTLINE_TXT,OUTLINE_SLIDES)
        deck.get_by_role("button",name="Cancel",exact=True).tap();expect(deck).to_have_count(0);assert len(posts)==before_outline;page.evaluate("()=>clearAttachments()");field.fill("")

        before_search=len(posts);field.fill(SEARCH_COMMAND);page.locator("#attachments").set_input_files(search_file("source.txt",SEARCH_TXT))
        expect(send).to_have_attribute("aria-describedby","document-search-recipient-description");expect(send).to_be_enabled();send.tap()
        search=page.get_by_role("dialog",name="Find exact text on device",exact=True)
        assert verify_review(page,search,SEARCH_TXT,"txt",SEARCH_QUERY,"source.txt")["total"]==3
        search.get_by_role("button",name="Cancel",exact=True).tap();expect(search).to_have_count(0);assert len(posts)==before_search;page.evaluate("()=>clearAttachments()");field.fill("")

        before_pdf=len(posts);field.fill(SEARCH_COMMAND);page.locator("#attachments").set_input_files(search_file("contract.pdf",pdf_search_source))
        expect(send).to_have_attribute("aria-describedby","document-search-recipient-description");expect(send).to_be_enabled();send.tap()
        expect(search.get_by_text("Verified literal search",exact=True)).to_be_visible(timeout=30000)
        result=page.evaluate("()=>searchTestResult");pdf_result(pdf_search_source,PDF_SEARCH_PAGES,SEARCH_QUERY,result);assert result["total"]==3
        search.get_by_role("button",name="Cancel",exact=True).tap();expect(search).to_have_count(0);assert len(posts)==before_pdf;page.evaluate("()=>clearAttachments()");field.fill("")

        before_dedup=len(posts);field.fill(DEDUP_COMMAND);page.locator("#attachments").set_input_files(dedup_file("input.csv",DEDUP_CSV));expect(send).to_have_attribute("aria-describedby","table-dedup-recipient-description");expect(send).to_be_enabled();send.tap()
        dedup=page.get_by_role("dialog",name="Remove duplicate rows on device",exact=True);result=verify_dedup_review(page,dedup,DEDUP_CSV,"csv",lambda x:x.tap());assert len(result["removed"])==4
        dedup.get_by_role("button",name="Cancel",exact=True).tap();expect(dedup).to_have_count(0);assert len(posts)==before_dedup;page.evaluate("()=>clearAttachments()");field.fill("")

        before_transform=len(posts);field.fill(TRANSFORM_COMMAND);page.locator("#attachments").set_input_files(transform_file("input.csv",TRANSFORM_CSV))
        expect(send).to_have_attribute("aria-describedby","table-transform-recipient-description");expect(send).to_be_enabled();send.tap()
        transform=page.get_by_role("dialog",name="Transform table on device",exact=True)
        result=verify_transform_review(page,transform,TRANSFORM_CSV,"csv",transform_filter("Department","Sales"),lambda x:x.tap())
        assert result["rowMap"] and result["droppedRows"]
        transform.get_by_role("button",name="Cancel",exact=True).tap();expect(transform).to_have_count(0)
        page.wait_for_function("()=>transformWorkers.created===transformWorkers.terminated")
        assert len(posts)==before_transform;page.evaluate("()=>clearAttachments()");field.fill("")

        before_calc=len(posts);field.fill(CALCULATED_COMMAND);page.locator("#attachments").set_input_files(transform_file("calculated.csv",CALCULATED_CSV))
        expect(send).to_have_attribute("aria-describedby","table-transform-recipient-description");expect(send).to_be_enabled();send.tap()
        calc=page.get_by_role("dialog",name="Transform table on device",exact=True)
        result=verify_transform_review(page,calc,CALCULATED_CSV,"csv",calculate("Net",operator="subtract"),lambda x:x.tap())
        assert result["derivedColumn"]["name"]=="Net" and not result["droppedRows"] and not result["droppedColumns"]
        calc.get_by_role("button",name="Cancel",exact=True).tap();expect(calc).to_have_count(0)
        page.wait_for_function("()=>transformWorkers.created===transformWorkers.terminated")
        assert len(posts)==before_calc;page.evaluate("()=>clearAttachments()");field.fill("")

        before_zip=len(posts);field.fill(ZIP_COMMAND);page.locator("#attachments").set_input_files([zip_file(n,b) for n,b in ZIP_ITEMS])
        expect(send).to_have_attribute("aria-describedby","zip-recipient-description");expect(send).to_be_enabled();send.tap()
        zip_modal=page.get_by_role("dialog",name="Create ZIP on device",exact=True)
        result,_=verify_zip_review(page,zip_modal,ZIP_ITEMS,lambda x:x.tap());assert len(result["members"])==2
        zip_modal.get_by_role("button",name="Cancel",exact=True).tap();expect(zip_modal).to_have_count(0)
        page.wait_for_function("()=>zipWorkers.created===zipWorkers.terminated")
        assert len(posts)==before_zip;page.evaluate("()=>clearAttachments()");field.fill("")

    # A distinct ordinary saved chat for the same owner remains usable while
    # the first task is paused. Fixture creates the thread, real UI opens it.
    other = workspace.state.create_conversation("Synthetic unrelated ordinary chat")["id"]
    page.goto(origin + "/?thread=" + other, wait_until="domcontentloaded")
    page.wait_for_function("id=>activeThreadId===id&&!workspaceThreadHistoryBlocked()", arg=other)
    convert()
    assert workspace.delegated_tasks.status(tid)["state"] == "paused"
    assert not page.evaluate("()=>visibleMessages.length")
    # No cross-thread receipt or output. Resume exact task, close the page,
    # and allow one bounded app-owned pump to produce a unique result.
    page.goto(origin + "/?thread=" + tid, wait_until="domcontentloaded")
    page.wait_for_function("id=>activeThreadId===id&&delegatedTaskPending()", arg=tid)
    card.get_by_role("button", name="Resume task").tap()
    expect(card.get_by_role("status")).to_contain_text("Queued")
    assert workspace.delegated_tasks.status(tid)["state"] == "queued"
    page.close()
    server.delegated_task_pump.start()
    until = monotonic() + 8
    while monotonic() < until and workspace.delegated_tasks.status(tid)["state"] != "completed":
        sleep(0.03)
    assert workspace.delegated_tasks.status(tid)["state"] == "completed"
    page = ctx.new_page()
    install_observer(page);install_dedup_observer(page);install_transform_observer(page);install_zip_observer(page)
    page.on("pageerror", lambda e: errors.append(str(e)))
    field = page.locator("#message")
    send = page.get_by_role("button", name="Send message", exact=True)
    xlsx = page.get_by_role("dialog", name="Create XLSX from table on device", exact=True)
    page.goto(origin + "/?thread=" + tid, wait_until="domcontentloaded")
    page.wait_for_function("id=>activeThreadId===id&&visibleMessages.some(m=>m.role==='assistant'&&m.content.includes('x = 4'))", arg=tid)
    expect(page.get_by_role("region", name="Separate task status").get_by_role("status")).to_contain_text("Task completed")
    # Same target may now convert a private workbook, without adding any
    # ordinary chat messages or duplicating the completed task result.
    convert()
    assert page.evaluate("()=>visibleMessages.length===2&&visibleMessages.filter(m=>m.role==='assistant'&&m.content.includes('x = 4')).length===1")
    assert len(workers) >= 2 and len(word_workers)>=2 and len(chart_workers)>=2 and len(outline_workers)>=2 and len(search_workers)>=2 and len(pdf_search_workers)>=2 and len(dedup_workers)>=2 and len(transform_workers)>=4 and len(calculated_workers)>=2 and len(zip_workers)>=2 and not outside and not forbidden and not errors, (workers, outside, forbidden, errors)
    assert workspace.delegated_tasks.status(tid)["state"] == "completed"
    ctx.close()
    print(f"PASS {engine} 390: pending queued/paused all-submit and XLSX deny, task prefix precedence, other saved chat private exact XLSX, terminal task XLSX + unique x=4; private Word, ordered line-chart, outline PPTX TXT/PDF literal search, dedup, table transform, calculated column and private ZIP deny/other/terminal also verified; zero provider/upload/external.", flush=True)


def main():
    engine = os.getenv("TASK_CSV_XLSX_ENGINE", "chromium")
    with TemporaryDirectory() as tmp, sync_playwright() as pw:
        args = {"headless": True}
        custom = os.getenv("OXYGEN_TEST_" + engine.upper())
        if custom: args["executable_path"] = custom
        if engine == "chromium": args["args"] = ["--disable-background-networking"]
        browser = getattr(pw, engine).launch(**args)
        adapter = Adapter(False)
        server = ThreadingHTTPServer(("127.0.0.1", 0), partial(Quiet, chat=None, transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
        server.accounts = Accounts(Path(tmp), lambda path: Chat(path, adapter))
        server.local_personal_keys = False
        server.delegated_task_pump = TaskPump(server.accounts, lambda: True)
        origin = f"http://127.0.0.1:{server.server_port}"
        Thread(target=server.serve_forever, daemon=True).start()
        try:
            exercise(browser, server, origin, engine)
            assert adapter.calls == []
        finally:
            server.delegated_task_pump.stop()
            server.shutdown()
            server.server_close()
            browser.close()


if __name__ == "__main__":
    main()
