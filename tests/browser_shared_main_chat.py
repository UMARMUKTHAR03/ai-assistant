import re
"""Actual native hosted HTTPS main composer, desktop/mobile, mock upstream only."""
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from types import SimpleNamespace
from unittest.mock import patch
import os,secrets,sqlite3,ssl,subprocess,time,sys
from playwright.sync_api import expect,sync_playwright
from app import Chat
from backend.accounts import Accounts,digest
from backend.firebase_native import NativeFirebaseExchange
from backend.guest_static import GuestStatic
from backend.model import MockAdapter
from backend.providers import HostedPersonalAPI
from backend.transcribe import TestTranscriptionAdapter,TranscriptionJobs
from backend.unified_entry import UnifiedEntry
from backend.shared_free_text import SharedFreeText
from backend.general_free_text import GeneralFreeText
from tests.browser_workspace_boot_navigation import TLSFixtureServer,Quiet,ROOT
from tests.browser_assistant_controls import ready
sys.path.insert(0,str(ROOT/'guest/public-text-backend'))
from guest_api import GuestAPI
from groq_adapter import GroqAdapter,MODEL

def run_case(browser,width,height):
    with TemporaryDirectory() as tmp:
        path=Path(tmp)
        subprocess.run(['openssl','req','-x509','-newkey','rsa:2048','-nodes','-days','1','-subj','/CN=localhost','-keyout',str(path/'tls.key'),'-out',str(path/'tls.crt')],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,check=True)
        tls=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);tls.load_cert_chain(path/'tls.crt',path/'tls.key')
        server=TLSFixtureServer(('127.0.0.1',0),partial(Quiet,chat=None,transcriber=TranscriptionJobs(TestTranscriptionAdapter())),tls)
        server.accounts=Accounts(path/'data',lambda p:Chat(p,MockAdapter()))
        origin=server.accounts.origin=f'https://127.0.0.1:{server.server_port}'
        server.local_personal_keys=False;server.hosted_verified_text_api=None
        server.hosted_personal_api=HostedPersonalAPI(origin,'first@example.org')
        project='fixture-project';server.oxygen_unified=UnifiedEntry(guest=GuestStatic(ROOT/'public-preview-dist'),exchange=None,origin=origin)
        server.oxygen_unified.signup_exchange=SimpleNamespace(project=project,extended_sessions=True,verify_workspace_session=lambda *_:None)
        api=GuestAPI(origin,provider=GroqAdapter('synthetic-server-key'),trusted_https_proxy=True);server.oxygen_unified.guest_api=api
        NativeFirebaseExchange.initialize(server.accounts.db)
        token='v2.'+secrets.token_hex(32);session=digest(token);owner='0'*31+'1';now=int(time.time())
        with sqlite3.connect(server.accounts.db) as db:
            db.execute('CREATE TABLE oxygen_verified_workspace_session (digest TEXT PRIMARY KEY,project TEXT NOT NULL,uid TEXT NOT NULL,issued INTEGER NOT NULL,qr_until INTEGER NOT NULL)')
            db.execute('INSERT INTO accounts VALUES(?,?,?,?,?,?)',(owner,'first@example.org','First',b'',b'',now))
            db.execute('INSERT INTO sessions VALUES(?,?,?)',(session,owner,now+3600))
            db.execute('INSERT INTO oxygen_firebase_native_identity VALUES(?,?,?)',(project,'first',owner))
            db.execute('INSERT INTO oxygen_verified_workspace_session VALUES(?,?,?,?,?)',(session,project,'first',now-1,0))
        env={'BOT_ORIGIN':origin,'OXYGEN_SHARED_FREE_TEXT_TEST_EMAILS':'first@example.org',**{flag:'1' for flag in ('OXYGEN_SHARED_FREE_TEXT_PILOT','OXYGEN_GENERAL_FREE_TEXT_PILOT','OXYGEN_GENERAL_FREE_TEXT_ABUSE_REVIEWED','OXYGEN_GROQ_FREE_PLAN_REVIEWED','OXYGEN_GROQ_NO_SPEND_CONFIRMED','OXYGEN_HOSTED_SHARED_DEMO','OXYGEN_HOSTED_SHARED_DEMO_REVIEWED','OXYGEN_PUBLIC_GROQ_DEMO_KEY_DEDICATED')}}
        outside=[];errors=[];payloads=[];personal=[];posts=[];source_calls=[]
        def mock_shared(prompt,turn,progress):
            turn.check();payloads.append(prompt);return {'reply':'Qwen fixture: '+prompt[-1]['content'],'model':MODEL}
        def mock_personal(_self,messages,**kw):
            personal.append(messages);return 'Own fixture reply: '+messages[-1]['content']
        try:
            with patch('backend.storage.production_ready',return_value=True),patch.object(api.state.provider,'complete',side_effect=mock_shared),patch('backend.providers.discover',return_value=('deepseek-chat','deepseek-reasoner')),patch('backend.providers.PersonalAdapter.reply',autospec=True,side_effect=mock_personal):
                server.shared_free_text=SharedFreeText.from_env(env,server.oxygen_unified,server.accounts)
                server.general_free_text=GeneralFreeText.from_env(env,server.oxygen_unified,server.shared_free_text)
                assert server.general_free_text
                Thread(target=server.serve_forever,daemon=True).start()
                ctx=browser.new_context(ignore_https_errors=True,service_workers='block',viewport={'width':width,'height':height});ctx.add_cookies([{'name':'bot_session','value':token,'url':origin,'secure':True,'httpOnly':True}])
                ctx.route('**/*',lambda r:r.continue_() if r.request.url.startswith(origin+'/') or (r.request.method=='GET' and re.fullmatch(re.escape('blob:'+origin+'/')+r'[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}',r.request.url)) else outside.append(r.request.url) or r.abort())
                from tests.browser_document_search_device import install_observer
                from tests.browser_table_dedup_device import install_observer as install_dedup_observer
                page=ctx.new_page();install_observer(page);install_dedup_observer(page);page.on('pageerror',lambda e:errors.append(str(e)));page.on("request",lambda req:posts.append(req.url) if req.method=="POST" else None);page.goto(origin)
                ready(page,'(document.querySelector("#message")?.disabled===false) && window.sharedDemoSelected?.() && chatReady')
                expect(page.locator('#composer-model-label')).to_have_text('Qwen');expect(page.locator('.shared-main-notice')).to_have_count(0);expect(page.locator('#general-free-text-dialog')).to_have_count(0)
                # Current time is a local factual tool, not consent to send
                # the question to the selected shared model. The next ordinary
                # message still requires the original explicit recipient review.
                page.locator('#message').fill('Time in Abu Dhabi')
                expect(page.locator('#send')).to_have_accessible_description('Current time only. No model or Internet lookup.')
                page.locator('#send').click()
                ready(page,"document.body.innerText.includes('Abu Dhabi, UAE') && !pendingTextTurns.size")
                expect(page.get_by_role('dialog',name='Free demo',exact=True)).to_have_count(0)
                assert len(payloads)==0 and not personal and not source_calls and page.evaluate('!profile?.onlineResearch')
                assert posts[-1]==origin+'/api/current-clock'
                # Algebra is another deterministic lane. The first ordinary
                # recipient disclosure is still required after the result.
                page.locator('#message').fill('Solve 2x+5=13')
                expect(page.locator('#send')).to_have_accessible_description('Built-in algebra calculator. No model or external Internet lookup.')
                page.locator('#send').click()
                ready(page,"document.body.innerText.includes('LHS = 13, RHS = 13') && !pendingTextTurns.size")
                expect(page.get_by_role('dialog',name='Free demo',exact=True)).to_have_count(0)
                assert posts[-1]==origin+'/api/math-solve' and not payloads and not personal and not source_calls and page.evaluate('!profile?.onlineResearch')
                # Sky Dive reuses those same pure tools without selecting a
                # shared model or creating an ordinary message/receipt.
                prior_messages=page.evaluate("()=>visibleMessages.map(x=>[x.role,x.content])")
                page.locator('#message').fill('Keep shared-model draft')
                old_sky_speech=page.evaluate("()=>window.prefs.skySpeech")
                page.evaluate("()=>{window.prefs.skySpeech=true;window.openSkydive();}")
                sky=page.locator('#skydive');control=sky.get_by_role('textbox',name='Control computer',exact=True)
                expect(control).to_be_visible()
                control.fill('Solve 3x+2=14');control.press('Enter')
                expect(sky.locator('.sky-result')).to_contain_text('x = 4')
                expect(sky.locator('.sky-result')).to_contain_text('not saved')
                assert posts[-2:]==[origin+'/api/local-tool-preview',origin+'/api/local-tool-preview-scope'] and not payloads and not personal and not source_calls
                assert page.evaluate("()=>window.sharedDemoSelected()&&!profile?.onlineResearch")
                assert page.evaluate("()=>visibleMessages.map(x=>[x.role,x.content])")==prior_messages
                expect(page.locator('#message')).to_have_value('Keep shared-model draft')
                page.evaluate("value=>{window.closeSkydive();window.prefs.skySpeech=value;}",old_sky_speech)
                # The new deterministic derivative is not a shared model turn.
                page.locator('#message').fill('Differentiate 3x^4 - 2x^2 + 5x - 7')
                expect(page.locator('#send')).to_have_accessible_description('Built-in polynomial derivative calculator. No model or external Internet lookup.')
                page.locator('#send').click()
                ready(page,"visibleMessages.at(-1)?.content.includes('12x^3 − 4x + 5') && !pendingTextTurns.size")
                expect(page.get_by_role('dialog',name='Free demo',exact=True)).to_have_count(0)
                assert posts[-1]==origin+'/api/math-derivative' and not payloads and not personal and not source_calls and page.evaluate('!profile?.onlineResearch&&window.sharedDemoSelected()')
                page.locator('#message').fill('Integrate 3x^2 - 4x + 5')
                expect(page.locator('#send')).to_have_accessible_description('Built-in polynomial integral calculator. No model or external Internet lookup.')
                page.locator('#send').click()
                ready(page,"visibleMessages.at(-1)?.content.includes('x^3 − 2x^2 + 5x + C') && !pendingTextTurns.size")
                expect(page.get_by_role('dialog',name='Free demo',exact=True)).to_have_count(0)
                assert posts[-1]==origin+'/api/math-integral' and not payloads and not personal and not source_calls and page.evaluate('!profile?.onlineResearch&&window.sharedDemoSelected()')
                for invalid in ('Integrate x^2 dx','Integrate from 0 to 1 x^2','∫x^2 dx','Integrate θ^2'):
                    page.locator('#message').fill(invalid);page.locator('#send').click()
                    page.wait_for_function("m=>!pendingTextTurns.size&&visibleMessages.at(-2)?.content===m&&visibleMessages.at(-1)?.content.includes('No answer was guessed')",arg=invalid)
                    expect(page.get_by_role('dialog',name='Free demo',exact=True)).to_have_count(0)
                    assert posts[-1]==origin+'/api/math-integral' and not payloads and not personal and not source_calls
                # Clearly mathematical unsupported Unicode forms stay in
                # the local lane rather than silently consuming shared quota.
                for invalid in ('Differentiate x⁹','Differentiate x⁻¹','Differentiate θ^2','Differentiate sin θ','Differentiate πx^2','Differentiate ½x^2','Differentiate x′','Differentiate ∂x/∂t','Differentiate K^2','Differentiate ſ^3'):
                    page.locator('#message').fill(invalid);page.locator('#send').click()
                    page.wait_for_function("m=>!pendingTextTurns.size&&visibleMessages.at(-2)?.content===m&&visibleMessages.at(-1)?.content.includes('No answer was guessed')",arg=invalid)
                    expect(page.get_by_role('dialog',name='Free demo',exact=True)).to_have_count(0)
                    assert posts[-1]==origin+'/api/math-derivative' and not payloads and not personal and not source_calls
                # An explicit attached mathematical/file reference cannot
                # fall through to the selected shared provider or upload.
                page.locator('#attachments').set_input_files({'name':'local.txt','mimeType':'text/plain','buffer':b'synthetic derivative operand'});before=len(posts)
                for invalid in ('Differentiate the attached polynomial','Differentiate this attached equation','Differentiate the selected expression','Differentiate the selected file','Differentiate this attachment','Integrate the attached polynomial','Integrate the selected file','Integrate this attachment','∫x^2 dx','Integrate xdx','Integrate xdy','Integrate x d x','Integrate x dθ','Integrate from a to b x^2','Integrate x from a to b','Integrate -x from 0 to 1','Integrate x over [0,1]','Integrate over 0 to 1','Integrate by u-substitution x^2'):
                    page.locator('#message').fill(invalid);page.locator('#send').click();expect(page.locator('#turn-status')).to_contain_text('Nothing uploaded or sent to a model');expect(page.locator('#message')).to_have_value(invalid);assert len(posts)==before and not payloads and not personal
                page.evaluate('()=>clearAttachments()');page.locator('#message').fill('')
                # These are clear ordinary noun comparisons, not derivative
                # commands. Original explicit shared recipient review remains.
                before=len(posts)
                for ordinary in ('Differentiate the function from the method','Differentiate function from method','Differentiate the attached image from the reference photo','Integrate GitHub with ChatTPG','Integrate the attached file into our app','Integrate the function from the method','Integrate from GitHub to ChatTPG','Integrate XDX with ChatTPG'):
                    page.locator('#message').fill(ordinary);expect(page.locator('#send')).not_to_have_attribute('aria-describedby','derivative-recipient-description')
                    expect(page.locator('#send')).not_to_have_attribute('aria-describedby','integral-recipient-description')
                    expect(page.locator('#send')).to_have_accessible_description(re.compile('Groq.*public sources.*No|Groq.*public sources.*no chat history',re.I))
                    page.locator('#send').click();choice=page.get_by_role('dialog',name='Free demo',exact=True);expect(choice).to_be_visible();choice.get_by_role('button',name='Cancel',exact=True).click();expect(choice).to_have_count(0);expect(page.locator('#message')).to_have_value(ordinary);assert len(posts)==before and not payloads and not personal
                page.locator('#message').fill('')
                # This selected Qwen demo is a provider, not a shared
                # conversation. A local table combination consumes no quota,
                # never shows provider consent and never sends selected bytes.
                before=len(posts)
                page.locator('#attachments').set_input_files([
                    {'name':'first.csv','mimeType':'text/csv','buffer':b'h\n001'},
                    {'name':'second.csv','mimeType':'text/csv','buffer':b'h\n002'}])
                page.locator('#message').fill('Combine these two CSV files')
                expect(page.locator('#send')).to_have_accessible_description('On-device table combination. No model or upload.')
                page.locator('#send').click()
                local_tool=page.get_by_role('dialog',name='Combine tables on device',exact=True)
                expect(local_tool).to_be_visible()
                local_tool.get_by_role('button',name='Combine',exact=True).click()
                expect(local_tool.get_by_text('Verified combined copy',exact=True)).to_be_visible(timeout=20000)
                with page.expect_download() as event:local_tool.get_by_role('button',name='Download combined table',exact=True).click()
                assert Path(event.value.path()).read_bytes()==b'\xef\xbb\xbf"h"\r\n"001"\r\n"002"\r\n'
                local_tool.get_by_role('button',name='Cancel',exact=True).click()
                expect(local_tool).to_have_count(0,timeout=10000);page.evaluate('()=>clearAttachments()')
                assert len(posts)==before and not payloads and not personal and not source_calls and page.evaluate('!profile?.onlineResearch&&window.sharedDemoSelected()')
                # The image-PDF tool uses only a local selected image, not
                # the chosen shared provider's history, quota, or upload.
                from tests.browser_image_device import variants
                from tests.browser_image_pdf_device import verify_pdf
                before=len(posts)
                page.locator('#attachments').set_input_files({'name':'private.png','mimeType':'image/png','buffer':variants()['png']})
                page.locator('#message').fill('Convert this image to PDF')
                expect(page.locator('#send')).to_have_accessible_description('Create PDF on this device. No model or upload.')
                page.locator('#send').click()
                image_pdf=page.get_by_role('dialog',name='Create PDF from images on device',exact=True)
                expect(image_pdf).to_be_visible()
                image_pdf.get_by_role('button',name='Create PDF',exact=True).click()
                expect(image_pdf.get_by_text('Verified image-only PDF',exact=True)).to_be_visible(timeout=30000)
                with page.expect_download() as event:image_pdf.get_by_role('button',name='Download PDF',exact=True).click()
                verify_pdf(Path(event.value.path()).read_bytes(),['png'])
                image_pdf.get_by_role('button',name='Cancel',exact=True).click()
                expect(image_pdf).to_have_count(0,timeout=10000);page.evaluate('()=>clearAttachments()')
                assert len(posts)==before and not payloads and not personal and not source_calls and page.evaluate('!profile?.onlineResearch&&window.sharedDemoSelected()')
                # Automatic private one-table literal XLSX creation under the
                # normal shared-demo provider selection: no quota/POST.
                from tests.browser_csv_xlsx_device import CSV,CSV_GRID
                from tests.test_csv_xlsx_device import verify_workbook
                before=len(posts)
                page.locator('#attachments').set_input_files({'name':'private.csv','mimeType':'text/csv','buffer':CSV})
                page.locator('#message').fill('Convert this CSV to XLSX')
                expect(page.locator('#send')).to_have_accessible_description('Create text-only XLSX on this device. No model or upload.')
                page.locator('#send').click()
                local_xlsx=page.get_by_role('dialog',name='Create XLSX from table on device',exact=True)
                expect(local_xlsx).to_be_visible()
                local_xlsx.get_by_role('button',name='Create XLSX',exact=True).click()
                expect(local_xlsx.get_by_text('Verified values-as-text XLSX',exact=True)).to_be_visible(timeout=30000)
                with page.expect_download() as event:local_xlsx.get_by_role('button',name='Download XLSX',exact=True).click()
                verify_workbook(Path(event.value.path()).read_bytes(),CSV_GRID)
                local_xlsx.get_by_role('button',name='Cancel',exact=True).click()
                expect(local_xlsx).to_have_count(0,timeout=10000);page.evaluate('()=>clearAttachments()')
                assert len(posts)==before and not payloads and not personal and not source_calls and page.evaluate('!profile?.onlineResearch&&window.sharedDemoSelected()')
                # A private selected WAV request with the existing shared
                # *provider* selected has its own on-device recipient. A
                # missing engine/pack offers setup only; never trigger Groq
                # disclosure, consume quota, upload WAV or change provider.
                before=len(posts)
                page.locator('#attachments').set_input_files({'name':'recording.wav','mimeType':'audio/wav','buffer':bytes(48)})
                page.locator('#message').fill('Transcribe this WAV recording')
                expect(page.locator('#send')).to_have_accessible_description('Choose TinyASR and a language in Voice settings. Nothing uploaded.')
                page.locator('#send').click()
                wav=page.get_by_role('dialog',name='Transcribe audio on this device',exact=True)
                expect(wav).to_be_visible();expect(wav.get_by_role('button',name='Open Voice settings')).to_be_visible();expect(wav.get_by_role('button',name='Transcribe on device')).to_be_disabled()
                wav.get_by_role('button',name='Cancel',exact=True).click();expect(wav).to_have_count(0);assert page.evaluate('()=>selectedFiles.length===1&&selectedFiles[0].name==="recording.wav"')
                page.evaluate('()=>clearAttachments()')
                assert len(posts)==before and not payloads and not personal and not source_calls and page.evaluate('!profile?.onlineResearch&&window.sharedDemoSelected()')
                # Exact private Word conversion does not use the selected
                # shared provider, its consent or its quota (nor upload).
                from tests.browser_text_docx_device import TXT, TXT_LINES, EN as WORD_COMMAND, file as word_file
                from tests.test_text_docx_device import verify_document
                before=len(posts);page.locator('#attachments').set_input_files(word_file('private.txt',TXT));page.locator('#message').fill(WORD_COMMAND)
                expect(page.locator('#send')).to_have_accessible_description('Create literal DOCX on this device. No model or upload.');page.locator('#send').click()
                word=page.get_by_role('dialog',name='Create Word from text on device',exact=True);expect(word).to_be_visible();word.get_by_role('button',name='Create DOCX',exact=True).click();expect(word.get_by_text('Verified literal-text DOCX',exact=True)).to_be_visible(timeout=30000)
                with page.expect_download() as event:word.get_by_role('button',name='Download DOCX',exact=True).click()
                verify_document(Path(event.value.path()).read_bytes(),TXT_LINES);word.get_by_role('button',name='Cancel',exact=True).click();expect(word).to_have_count(0);page.evaluate('()=>clearAttachments()')
                assert len(posts)==before and not payloads and not personal and not source_calls and page.evaluate('!profile?.onlineResearch&&window.sharedDemoSelected()')
                # Explicit ordered line chart remains keyless/private even
                # with a selected shared provider; its quota and consent untouched.
                from tests.browser_table_line_device import CSV as CHART_CSV, EN as CHART_COMMAND, file as chart_file, download_chart
                before=len(posts);page.locator('#attachments').set_input_files(chart_file('private.csv',CHART_CSV));page.locator('#message').fill(CHART_COMMAND)
                expect(page.locator('#send')).to_have_accessible_description('Create ordered line chart on this device. No model or upload.');page.locator('#send').click()
                chart=page.get_by_role('dialog',name='Create line chart on device',exact=True);expect(chart.get_by_text('Verified ordered line chart',exact=True)).to_be_visible(timeout=30000)
                download_chart(page,chart,lambda x:x.click(),CHART_CSV)
                chart.get_by_role('button',name='Cancel',exact=True).click();expect(chart).to_have_count(0);page.evaluate('()=>clearAttachments()')
                assert len(posts)==before and not payloads and not personal and not source_calls and page.evaluate('!profile?.onlineResearch&&window.sharedDemoSelected()')
                # Exact outline PPTX stays on device even with a selected
                # shared default text provider. Real editable bytes, no quota.
                from tests.browser_outline_pptx_device import TXT as OUTLINE_TXT, SLIDES as OUTLINE_SLIDES, EN as OUTLINE_COMMAND, file as outline_file, download_deck
                before=len(posts);page.locator('#attachments').set_input_files(outline_file('outline.txt',OUTLINE_TXT));page.locator('#message').fill(OUTLINE_COMMAND)
                expect(page.locator('#send')).to_have_accessible_description('Create editable outline PPTX on this device. No model or upload.');page.locator('#send').click()
                deck=page.get_by_role('dialog',name='Create PowerPoint from outline on device',exact=True);expect(deck.get_by_text('Verified editable outline PPTX',exact=True)).to_be_visible(timeout=30000)
                download_deck(page,deck,lambda x:x.click(),OUTLINE_TXT,OUTLINE_SLIDES)
                deck.get_by_role('button',name='Cancel',exact=True).click();expect(deck).to_have_count(0);page.evaluate('()=>clearAttachments()')
                assert len(posts)==before and not payloads and not personal and not source_calls and page.evaluate('!profile?.onlineResearch&&window.sharedDemoSelected()')
                # Exact literal citations use no selected shared model,
                # consent/quota, raw upload or generated semantic answer.
                from tests.browser_document_search_device import TXT as SEARCH_TXT, QUERY as SEARCH_QUERY, EN as SEARCH_COMMAND, file as search_file, verify_review
                before=len(posts);page.locator('#attachments').set_input_files(search_file('source.txt',SEARCH_TXT));page.locator('#message').fill(SEARCH_COMMAND)
                expect(page.locator('#send')).to_have_accessible_description('Find exact text on this device. No model or upload.');page.locator('#send').click()
                search=page.get_by_role('dialog',name='Find exact text on device',exact=True)
                assert verify_review(page,search,SEARCH_TXT,'txt',SEARCH_QUERY,'source.txt')['total']==3
                search.get_by_role('button',name='Cancel',exact=True).click();expect(search).to_have_count(0);page.evaluate('()=>clearAttachments()')
                assert len(posts)==before and not payloads and not personal and not source_calls and page.evaluate('!profile?.onlineResearch&&window.sharedDemoSelected()')
                # Complete local dedup review with a selected shared text provider.
                from tests.browser_table_dedup_device import CSV as DEDUP_CSV, EN as DEDUP_COMMAND, file as dedup_file, verify_review as verify_dedup_review
                before=len(posts);page.locator('#attachments').set_input_files(dedup_file('input.csv',DEDUP_CSV));page.locator('#message').fill(DEDUP_COMMAND)
                expect(page.locator('#send')).to_have_accessible_description('Review exact duplicate rows on this device. No model or upload.');page.locator('#send').click()
                dedup=page.get_by_role('dialog',name='Remove duplicate rows on device',exact=True);result=verify_dedup_review(page,dedup,DEDUP_CSV,'csv',lambda x:x.click());assert len(result['removed'])==4
                dedup.get_by_role('button',name='Cancel',exact=True).click();expect(dedup).to_have_count(0);page.evaluate('()=>clearAttachments()')
                assert len(posts)==before and not payloads and not personal and not source_calls and page.evaluate('!profile?.onlineResearch&&window.sharedDemoSelected()')
                page.locator('#message').fill('Main first')
                expect(page.locator('.shared-main-notice')).to_have_count(0)
                expect(page.locator('#send')).to_have_accessible_description(re.compile('Groq.*public sources.*No|Groq.*public sources.*no chat history',re.I))
                page.locator('#send').click()
                review=page.get_by_role('dialog',name='Free demo',exact=True)
                expect(review).to_contain_text('Text replies use Groq')
                expect(review).to_contain_text('public sources')
                expect(review).to_contain_text('no paid fallback')
                assert not payloads
                review.get_by_role('button',name='Cancel',exact=True).click()
                expect(page.locator('#message')).to_have_value('Main first')
                assert not payloads
                page.locator('#send').click()
                review.get_by_role('button',name='Send message',exact=True).click()
                ready(page,"document.body.innerText.includes('Qwen fixture: Main first') && !pendingTextTurns.size")

                thread=page.evaluate('activeThreadId');assert thread!='__draft__'
                assert page.evaluate("new URL(location.href).searchParams.get('thread')")==thread
                # Explicit source consent is separately toggleable even on
                # Qwen. A factual response uses no Qwen turn or paid fallback.
                indicator=page.locator('#research-indicator');expect(indicator).to_be_hidden()
                page.locator('#attach').click();page.locator('#more-composer-tools').click();expect(indicator).to_be_visible()
                indicator.click();rd=page.get_by_role('dialog',name='Online research')
                expect(rd).to_be_visible()
                if not page.evaluate('Boolean(profile?.onlineResearch)'):
                    rd.get_by_role('button',name='Enable online research').click()
                    expect(rd.get_by_role('button',name='Disable online research')).to_be_visible()
                rd.get_by_role('button',name='Close').click()
                weather={"publisher":"Open-Meteo","title":"Current weather · Abu Dhabi","url":"https://api.open-meteo.com/v1/forecast?latitude=24.45118&longitude=54.39696","published":"2026-12-29T12:00:00+00:00","detail":"Synthetic source: Abu Dhabi 24.5°C."}
                def source(topic,message,**kw):
                    assert topic=="weather" and kw.get("fixed_only") is True
                    source_calls.append(message);return [weather]
                with patch('app.find_sources',side_effect=source):
                    page.locator('#message').fill('What is the weather in Abu Dhabi now?');expect(page.locator('.shared-main-notice')).to_have_count(0);page.locator('#send').click();expect(review).to_have_count(0)
                    ready(page,"document.body.innerText.includes('Synthetic source: Abu Dhabi 24.5°C.') && !pendingTextTurns.size")
                assert len(source_calls)==1 and len(payloads)==1 and not personal
                assert page.get_by_text('Open-Meteo',exact=False).count()
                # Excluded form actions do not upload, append a private quote,
                # dispatch a provider request, or offer a task before rejection.
                before=len(posts);page.locator('#message').fill('Keep draft');page.locator('#attachments').set_input_files({'name':'private.txt','mimeType':'text/plain','buffer':b'PRIVATE'});page.evaluate('form.requestSubmit()');expect(page.locator('#message')).to_have_value('Keep draft');assert len(posts)==before
                page.evaluate("clearAttachments();activeReplyQuote='Private prior quote';form.requestSubmit()");expect(page.locator('#message')).to_have_value('Keep draft');assert len(posts)==before
                page.evaluate("clearReplyQuote();window.offerDotTask=()=>{window.taskOffered=true;return true};window.taskOffered=false;activeThreadId='dot';form.requestSubmit()");assert not page.evaluate('window.taskOffered');assert len(posts)==before
                expect(page.locator('#turn-status')).to_contain_text("For TOD")
                expect(page.locator('#message')).to_have_value('Keep draft')
                page.locator('#turn-status').get_by_role('button',name='Choose model').click()
                expect(page.locator('#configured-model-menu')).to_be_visible()
                assert page.evaluate('window.sharedDemoSelected()') and len(posts)==before
                page.locator('#composer-model-pill').click()
                page.evaluate(f"activeThreadId='{thread}'");page.locator('#message').fill('')
                # Independent audio overrides are never implicitly used.
                assert page.evaluate("async()=>{window.personalSpeech={stt:{revision:'fixture'}};try{await workspaceFetch('/api/transcribe',{method:'POST'});return false}catch(e){return e.message.includes('does not use your key')}finally{window.personalSpeech={}}}")
                page.locator('#composer-model-pill').click();menu=page.locator('#configured-model-menu');expect(menu.get_by_role('button',name='Qwen · Free demo')).to_be_visible();expect(menu.get_by_label('Response effort')).to_have_count(0)
                menu.get_by_role('button',name='Manage providers').click();d=page.get_by_role('dialog',name='Model & API');expect(d).to_be_visible()
                d.get_by_label('Provider',exact=True).select_option('deepseek');d.get_by_label('Choose model',exact=True).fill('deepseek-chat');d.get_by_placeholder('Paste your API key').fill('synthetic-own-key');expect(d.get_by_role('checkbox')).to_have_count(0);expect(d.get_by_role('button',name='Get models',exact=True)).to_have_count(0);d.get_by_role('button',name='Connect',exact=True).click();ready(page,"window.personalProvider?.model==='deepseek-chat' && !window.sharedDemoSelected() && (document.querySelector('#message')?.disabled===false)");expect(d.get_by_text("Connected",exact=True)).to_be_visible();d.get_by_role('button',name='Close',exact=True).click()
                rev=page.evaluate('window.personalProvider.revision')
                page.locator('#composer-model-pill').click();expect(menu.locator('.compact-model-capability')).to_have_count(0);assert "Groq" not in menu.inner_text() and "public sources" not in menu.inner_text();menu.get_by_role('button',name='Qwen · Free demo').click();ready(page,'window.sharedDemoRetained()');assert page.evaluate('window.personalProvider.revision')==rev
                # Re-select the already-connected own model via the actual
                # settings form, without rediscovering or reusing another key.
                page.locator('#composer-model-pill').click()
                menu.get_by_role('button',name='Manage providers').click()
                expect(d.get_by_role('button',name='Connect',exact=True)).to_be_visible()
                expect(d.get_by_label('Choose model',exact=True)).to_have_value('deepseek-chat')
                expect(d.get_by_text('Connected',exact=True)).to_be_visible()
                n_posts=len(posts)
                connect=d.get_by_role('button',name='Connect',exact=True)
                connect.dispatch_event('click')  # not an explicit user choice
                assert page.evaluate('window.sharedDemoSelected()') and len(posts)==n_posts
                connect.click()
                expect(d.get_by_role('status')).to_contain_text('Connected for this login.')
                assert not page.evaluate('window.sharedDemoSelected()'), 'Own-model Connect incorrectly retains Shared Demo mode'
                assert page.evaluate('window.personalProvider.revision')==rev
                assert len(posts)==n_posts and len(payloads)==1 and not personal
                d.get_by_role('button',name='Close',exact=True).click()
                expect(page.locator('#composer-model-label')).to_have_text('deepseek-chat')
                page.reload();ready(page,"!window.sharedDemoSelected() && window.personalProvider?.revision===%r && chatReady" %rev)
                page.locator('#message').fill('Time in Chennai');page.locator('#send').click()
                ready(page,"document.body.innerText.includes('Chennai, India') && !pendingTextTurns.size")
                assert posts[-1]==origin+'/api/current-clock' and len(payloads)==1 and not personal
                assert page.evaluate('window.personalProvider.revision')==rev
                page.locator('#message').fill('தீர்க்கவும்: x/2=7');page.locator('#send').click()
                ready(page,"document.body.innerText.includes('LHS = 7, RHS = 7') && !pendingTextTurns.size")
                assert posts[-1]==origin+'/api/math-solve' and len(payloads)==1 and not personal and page.evaluate('window.personalProvider.revision')==rev
                page.locator('#message').fill('வகையிடு: (1/2)x^8 - x/2');page.locator('#send').click()
                ready(page,"visibleMessages.at(-1)?.content.includes('4x^7 − 1/2') && !pendingTextTurns.size")
                assert posts[-1]==origin+'/api/math-derivative' and len(payloads)==1 and not personal and page.evaluate('window.personalProvider.revision')==rev
                page.locator('#message').fill('தொகையிடு: (1/2)x^8 - x/2');page.locator('#send').click()
                ready(page,"visibleMessages.at(-1)?.content.includes('(1/18)x^9 − (1/4)x^2 + C') && !pendingTextTurns.size")
                assert posts[-1]==origin+'/api/math-integral' and len(payloads)==1 and not personal and page.evaluate('window.personalProvider.revision')==rev
                page.locator('#message').fill('Use retained key');page.locator('#send').click()
                ready(page,"document.body.innerText.includes('Own fixture reply: Use retained key') && !pendingTextTurns.size")
                reselected=[[{"role":"user","content":"Use retained key"}]]
                assert personal==reselected and len(payloads)==1 and page.evaluate('activeThreadId')==thread
                page.locator('#composer-model-pill').click();menu.get_by_role('button',name='Qwen · Free demo').click()
                ready(page,'window.sharedDemoRetained()')
                assert page.evaluate("async()=>{try{await workspaceFetch('/api/tts',{method:'POST',body:'{}'});return false;}catch(e){return e.message.includes('does not use your key')}}")
                page.evaluate("callOpen.click()");assert page.evaluate("!activeCall && !pendingCallSetup")
                # A passive loss, stale revision and reload never select the
                # retained key. User must explicitly select a model again.
                page.evaluate('window.updateSharedDemoStatus({})');assert page.evaluate('window.sharedDemoSelected()&&!window.sharedDemoReady()')
                page.locator('#message').fill('Do not send');page.locator('#send').click();expect(page.locator('#message')).to_have_value('Do not send');assert len(payloads)==1 and personal==reselected
                general=server.general_free_text;server.general_free_text=None;page.reload();ready(page,'window.sharedDemoSelected()&&!window.sharedDemoReady()');expect(page.locator('#composer-model-label')).to_have_text('Qwen')
                server.general_free_text=general;page.goto(origin+'?thread='+thread);ready(page,'window.sharedDemoReady()&&window.sharedDemoRetained()')
                page.evaluate("window.setPersonalProvider({...window.personalProvider,revision:'stale-fixture'})");assert page.evaluate('window.sharedDemoSelected()&&!window.sharedDemoReady()')
                page.goto(origin+'?thread='+thread);ready(page,'window.sharedDemoReady()&&window.sharedDemoRetained()')
                mixed='Explain solar energy in three bullet points, find one current reliable online source with its link, and could you also generate a simple illustration of a solar panel if supported? Clearly identify any unavailable feature.'
                page.locator('#message').fill(mixed);page.locator('#send').click();expect(review).to_be_visible();assert len(payloads)==1
                review.get_by_role('button',name='Cancel',exact=True).click();expect(page.locator('#message')).to_have_value(mixed);assert len(payloads)==1
                page.locator('#send').click();review.get_by_role('button',name='Send message',exact=True).click();expect(review).to_have_count(0)
                ready(page,"document.body.innerText.includes('Qwen fixture: Explain solar energy in three bullet points') && document.body.innerText.includes('no link was retrieved') && document.body.innerText.includes('no image was generated') && !pendingTextTurns.size")
                assert page.evaluate('activeThreadId')==thread and payloads[-1][1:]==[{'role':'user','content':'Explain solar energy in three bullet points'}] and personal==reselected
                page.locator('#composer-model-pill').click();menu.get_by_role('button',name='deepseek-reasoner').click();ready(page,"!window.sharedDemoSelected() && window.personalProvider?.model==='deepseek-reasoner'");expect(page.locator('#composer-model-label')).to_have_text('deepseek-reasoner');expect(page.locator('#composer-model-pill')).to_have_attribute('aria-label','Choose DeepSeek model: deepseek-reasoner');assert page.evaluate('window.personalProvider.revision')!=rev
                page.locator('#message').fill('Own typed');page.locator('#send').click();ready(page,"document.body.innerText.includes('Own fixture reply: Own typed') && !pendingTextTurns.size")
                assert personal==reselected+[[{"role":"user","content":"Own typed"}]] and len(payloads)==2 and page.evaluate('activeThreadId')==thread
                if width>400:
                    # Another tab changes the retained connection while this
                    # form is open. Never clear Qwen based on its stale field.
                    page.locator('#composer-model-pill').click();menu.get_by_role('button',name='Qwen · Free demo').click()
                    ready(page,'window.sharedDemoRetained()')
                    page.locator('#composer-model-pill').click();menu.get_by_role('button',name='Manage providers').click()
                    expect(d.get_by_label('Choose model',exact=True)).to_have_value('deepseek-reasoner')
                    previous=page.evaluate('window.personalProvider.revision')
                    changed=ctx.request.post(origin+'/api/provider',
                        headers={'Origin':origin,'X-Oxygen-Workspace-Context':page.evaluate('workspaceSessionContext')},
                        data={'action':'select-model','activeRevision':previous,'model':'deepseek-chat'})
                    assert changed.ok and changed.json()['personal']['revision']!=previous
                    n_posts=len(posts);n_personal=len(personal)
                    d.get_by_role('button',name='Connect',exact=True).click()
                    expect(d.get_by_role('status')).to_contain_text('Refresh workspace before sending')
                    assert page.evaluate('window.sharedDemoSelected() && !chatReady && !workspaceStatusResolved')
                    assert len(posts)==n_posts and len(personal)==n_personal and len(payloads)==2
                # A renewed account session cannot inherit the previous tab's
                # review, even for the same owner/account. No request on Cancel.
                next_token='v2.'+secrets.token_hex(32);next_session=digest(next_token)
                with sqlite3.connect(server.accounts.db) as db:
                    db.execute('INSERT INTO sessions VALUES(?,?,?)',(next_session,owner,now+3600))
                    db.execute('INSERT INTO oxygen_verified_workspace_session VALUES(?,?,?,?,?)',(next_session,project,'first',now-1,0))
                ctx.add_cookies([{'name':'bot_session','value':next_token,'url':origin,'secure':True,'httpOnly':True}])
                page.goto(origin+'?thread='+thread)
                ready(page,'(document.querySelector("#message")?.disabled===false)&&window.sharedDemoReady?.()&&chatReady')
                count=len(payloads);before_posts=list(posts)
                page.locator('#message').fill('New-session fixture');page.locator('#send').click()
                # Previous real synthetic shared reservations apply to this
                # same owner in the new login. The new advisory guard must
                # retain the draft without offering stale recipient consent.
                expect(page.locator('#turn-status')).to_contain_text('App quota temporarily limited')
                expect(review).to_have_count(0);expect(page.locator('#message')).to_have_value('New-session fixture')
                assert len(payloads)==count and posts==before_posts
                # Advance only the isolated fixture reservations beyond the
                # verified burst/hourly windows. Keep the original new-session
                # consent check, now after a real explicit read-only recheck.
                with sqlite3.connect(server.accounts.db) as db:
                    for table in ('oxygen_shared_text_reservations_v1','oxygen_public_text_demo_reservations_v1'):
                        db.execute(f'UPDATE {table} SET at=at-3700')
                page.locator('#turn-status').get_by_role('button',name='Recheck availability',exact=True).click()
                expect(page.locator('#turn-status')).to_contain_text('Send your draft explicitly when ready',timeout=12000)
                assert len(payloads)==count and posts==before_posts
                expect(page.locator('#message')).to_have_value('New-session fixture')
                page.locator('#send').click();expect(review).to_be_visible();review.get_by_role('button',name='Cancel',exact=True).click()
                assert len(payloads)==count and posts==before_posts;expect(page.locator('#message')).to_have_value('New-session fixture')
                assert not outside and not errors,(outside,errors);ctx.close()
                print(f'PASS {width}x{height}: hosted Qwen main chat, one clear disclosure, same conversation, retained key switch/revision and explicit own route; no external requests',flush=True)
        finally:server.shutdown();server.server_close()

if __name__=='__main__':
    with sync_playwright() as p:
        browser=p.chromium.launch(executable_path=os.getenv('OXYGEN_TEST_CHROMIUM'),args=['--disable-background-networking'])
        for w,h in ((1363,936),(390,844)):run_case(browser,w,h)
        browser.close()
