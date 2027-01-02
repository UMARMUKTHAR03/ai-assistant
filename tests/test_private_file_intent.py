"""Pure bounded refusal-only fallback: no files, DOM, operations or authority."""
import json,subprocess,unittest
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
# Actual specific unsupported examples spanning private file families. Every
# explicit source example is checked with no source, wrong source and selected
# source. None is a new executable command.
HOLDS=(
    ("Delete page 3 from this PDF","a.pdf"),
    ("Rotate the pages of this attached PDF","a.pdf"),
    ("Merge these two PDFs","a.pdf"),
    ("Split this PDF into individual pages","a.pdf"),
    ("Export this PDF as DOCX","a.pdf"),
    ("Redact names in this PDF","a.pdf"),
    ("OCR this scanned PDF","a.pdf"),
    ("Read text from this image","a.png"),
    ("Convert this attached DOCX to PDF","a.docx"),
    ("Insert a paragraph in this Word document","a.docx"),
    ("Remove the first heading from this DOCX","a.docx"),
    ("Reorder sections in this attached document","a.docx"),
    ("Compare these two PDFs","a.pdf"),
    ("Show changes between these two PDFs","a.pdf"),
    ("Diff these two spreadsheets","a.xlsx"),
    ("Find an exact phrase in this PDF","a.pdf"),
    ('Search "cancellation fee" in this attached PDF',"a.pdf"),
    ("Change the delimiter in this CSV to semicolon","a.csv"),
    ("Remove repeated values from this spreadsheet","a.csv"),
    ("Convert this local CSV to JSON","a.csv"),
    ("Create a pie chart from this TSV","a.tsv"),
    ("Fill missing cells in this workbook","a.xlsx"),
    ("Join these two CSV files by ID","a.csv"),
    ("Export this XLSX as CSV","a.xlsx"),
    ("Sort this spreadsheet by color","a.xlsx"),
    ("Delete the second slide from this PowerPoint","a.pptx"),
    ("Export this presentation as a PDF","a.pptx"),
    ("Convert this attached video to MP3","a.mp4"),
    ("Trim the first five seconds of this audio","a.wav"),
    ("Extract the soundtrack from this video","a.mp4"),
    ("Transcribe this MP3","a.mp3"),
    ("Compress this image","a.png"),
    ("Remove the watermark from this photo","a.png"),
    ("Convert this image to TIFF","a.png"),
    ("Encrypt these local files","a.txt"),
    ("Unpack this archive","a.txt"),
    ("Create a tar.gz from these files","a.txt"),
    ("Extract files from this TAR","a.txt"),
    ("Rename this attachment","a.txt"),
    ("Convert this PDF into Word, then upload it","a.pdf"),
    ("Write a short summary; then delete page 3 from this PDF","a.pdf"),
    ("What is this PDF about? Export this PDF as DOCX","a.pdf"),
    ("Explain the data and then convert this CSV to JSON","a.csv"),
    ("Convert this PDF to DOCX & upload it","a.pdf"),
    ("Delete page 3 from this PDF; then save it in Google Drive","a.pdf"),
    ("Delete page 3 from this PDF, then save it in Google Drive","a.pdf"),
    ("Delete page 3 from this PDF and then save it in Google Drive","a.pdf"),
    ("Delete page 3 from this PDF. Save it in Google Drive","a.pdf"),
    ("Delete page 3 from this PDF & save it in Google Drive","a.pdf"),
    ("Convert this attached DOCX to PDF, then save it in my Google Drive","a.docx"),
    ("Convert this local CSV to JSON, then show a guide in my website","a.csv"),
    ("Open a page on GitHub; export this PDF as DOCX","a.pdf"),
    ("Save a file in Google Drive, then delete page 3 from this PDF","a.pdf"),

    ('Replace "Delete this attachment" with "Keep it" in this DOCX',"a.docx"),
    ('Replace "from GitHub" with "in the file" in this DOCX',"a.docx"),
    ("இந்த PDF கோப்பில் முதல் பக்கத்தை நீக்கு","a.pdf"),
    ("இந்த CSV கோப்பில் உள்ள காலியான வரிசைகளை நீக்கு","a.csv"),
    ("இந்த Word கோப்பில் பத்தியை சேர்","a.docx"),
    ("இந்த படத்தை TIFF ஆக மாற்று","a.png"),
    ("இந்த வீடியோவை MP3 ஆக மாற்று","a.mp4"),
    ("இந்த கோப்புகளை காப்பகமாக மாற்று","a.txt"),
)
ROLE_HOLDS=(("Delete the first row","a.csv"),("Rename column header","a.xlsx"),
            ("Insert a paragraph","a.docx"),("Remove page 3","a.pdf"),
            ("Move the first slide","a.pptx"),("Remove the watermark","a.png"),
            ("Remove the audio track","a.mp4"))
ORDINARY=(
    "What is in this file?", "Summarize this PDF in one sentence.",
    "Save this text as Word", "Replace this word with another", "Create a PDF from this text",
    "Convert this outline to PDF", "Edit this photo on Instagram",
    "Translate this document into English", "What is the cancellation fee in this PDF?",
    "Compare the arguments in these two documents", "Compare these two images",
    "Explain how to convert this PDF to Word", "How do I remove duplicate rows from this CSV?",
    "Write Python code to convert this PDF to Word", "Create a report about these ZIP files",
    "Create a guide about this PDF", "Create a tutorial for converting this CSV",
    "Create a tar road from these images", "Create a ZIP code for Abu Dhabi",
    "Create a ZIP archive in Python", "Create a TAR archive from my GitHub repository",
    "Sort by date in my email", "Sort by date from my calendar", "Sort by date from my contacts",
    "Add a column to a PowerPoint slide", "Add columns to the website table",
    "Delete a database row", "Delete my LinkedIn profile", "Open my GitHub files",
    "Edit the page on my website", "Sort contacts by name", "Remove the header on my profile",
    "Convert this PDF from Google Drive", "Create a ZIP from my GitHub repository",
    "Export this PDF as DOCX, from Google Drive",
    "Export this PDF as DOCX from Google Drive",
    "Export this PDF as DOCX; from Google Drive",
    'Explain "delete page 3 from this PDF; then save it in Google Drive"',

    "Rename the file in my Google Drive", "Create a report about these TAR files",
    'Find "convert this PDF to Word; delete these files" online',
    'Explain "Delete page 3 from this PDF"', '"Delete page 3 from this PDF"',
    "Discuss 'Delete this file; convert this PDF to Word'",
    "Explain how to use \u0060convert this PDF, then delete it\u0060",
    "What does “Convert this PDF to Word” mean?",
    'Show an example using "Delete page 3 from this PDF"',
    "Unpack this argument", "Tar this road", "Differentiate these images",
    "Solve 2x+5=13","Integrate 3x^2","What time is it in Abu Dhabi?",
    "இந்த PDF கோப்பின் பொருள் என்ன?", "இந்த CSV கோப்பை எப்படி மாற்றுவது?",
    "இந்த படத்தைப் பற்றி விளக்கு", "இந்த கோப்பை மாற்று என்ற கட்டளையை விளக்கு",
)
class PrivateFileIntentTests(unittest.TestCase):
    def test_closed_pure_refusal_corpus_and_bounds(self):
        cases=[]
        for prompt,name in HOLDS:
            for names in ([],[name],["wrong.bin"]):
                cases.append([prompt,names,True])
            cases.append(["\n "+prompt+"\n",[name],True])
        for prompt,name in ROLE_HOLDS:
            cases.extend([[prompt,[name],True],[prompt,[],False],[prompt,["unknown.bin"],False]])
        for prompt in ORDINARY:
            for names in ([],["a.csv"],["a.pdf"],["a.docx"],["a.png"],["a.pptx"],["a.mp3"]):
                cases.append([prompt,names,False])
        cases.extend([
            ["Delete page 3 from this PDF"+" x"*5000,[],True],
            ['Explain "'+"x"*4000+"; delete this file"+'"',[],False],
            ["x"*4096+"Delete page 3 from this PDF",[],False],
            [None,["a.csv"],False],[{},["a.csv"],False],
            ["Delete the first row",["a.csv"]*9,False],
            ["The data is interesting",["a.csv","a.pdf"],False],
        ])
        js=r"""
const fs=require("fs"),vm=require("vm"),assert=require("assert");
const ctx={window:{}};vm.createContext(ctx);
vm.runInContext(fs.readFileSync("web/js/private-file-intent.js","utf8"),ctx);
const f=ctx.window.privateFileMustHold,rows=JSON.parse(fs.readFileSync(0,"utf8"));
assert.deepEqual(Object.keys(ctx.window),[]);
for(const [prompt,names,expected] of rows)assert.strictEqual(f(prompt,names),expected,JSON.stringify([prompt,names]).slice(0,300));
assert.equal(typeof f("Delete page 3 from this PDF",[]),"boolean");
console.log(rows.length+" bounded pure decisions");
"""
        p=subprocess.run(["node","-e",js],input=json.dumps(cases),text=True,capture_output=True,cwd=ROOT,timeout=20)
        self.assertEqual(p.returncode,0,p.stderr[:3000]);print(p.stdout.strip())

    def test_only_existing_submit_fallback_and_static_wiring(self):
        source=(ROOT/"web/js/chat.js").read_text()
        submit=source.split('form.addEventListener("submit", async (event) => {',1)[1].split("function closeSidebarPopovers",1)[0]
        order=["stopPendingTurn();","window.delegatedTaskPending?.()","activeCall?.localToolPilot","window.routeDelegatedTask?.(",
               "window.localDerivativeIntent?.(","window.localIntegralIntent?.(","window.routeDeviceSpeechFile?.(",
               "window.routeDeviceTextDocx?.(","window.routeDeviceOutlinePptx?.(","window.routeDeviceDocumentSearch?.(",
               "window.routeDeviceImagePdf?.(","window.routeDeviceImageEdit?.(","window.routeDevicePdf?.(",
               "window.routeDeviceCsvXlsx?.(","window.routeDeviceLineChart?.(","window.routeDeviceTableDedup?.(",
               "window.routeDeviceTableTransform?.(","window.routeDeviceTableCombine?.(","window.routeDeviceTableAnalysis?.(",
               "window.routeDeviceTextCompare?.(","window.routeDeviceDocx?.(","window.routeDevicePptx?.(","window.routeDeviceZip?.(","window.routeDeviceDocxParagraphEdit?.(",
               "const exactTool=selectExactTool(rawMessage)","const privateFileDecision=privateFileFallback(rawMessage,files)",
               "if(window.sharedDemoSelected())","geminiContextForThread(activeThreadId)","requestSharedRecipientReview()",
               "await loadAttachments(files, owner.signal)"]
        offsets=[submit.index(x) for x in order];self.assertEqual(offsets,sorted(offsets))
        self.assertEqual(submit.count("const privateFileDecision=privateFileFallback("),1)
        self.assertIn("privateFileFallback(composerCommand(),selectedFiles)",source)
        self.assertIn('else if(privateFileHold)send.setAttribute("aria-describedby",privateFileRecipientDesc.id)',source)
        index=(ROOT/"web/index.html").read_text()
        self.assertLess(index.index('src="/private-file-intent.js"'),index.index('src="/chat.js"'))
        self.assertIn('"private-file-intent", "chat"',(ROOT/"app.py").read_text())
