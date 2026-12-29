"""Context and local artifact outputs from actual private/local HTTP entry points."""
import io
import json
import os
import sqlite3
from backend.accounts import digest
import unittest
from unittest.mock import patch
import zipfile

import pypdf
import openpyxl
import docx
from pptx import Presentation

from backend import gemini_context as context
from backend.model import ModelError
from tests import test_unified_provider_keys as base

class GeminiContextHTTP(unittest.TestCase):
    setUp=base.UnifiedHTTP.setUp
    client=base.UnifiedHTTP.client
    signup=base.UnifiedHTTP.signup
    setup_pilot=base.UnifiedHTTP.setup_pilot
    configure=base.UnifiedHTTP.configure

    def setup_connection(self,hosted):
        self.configure(hosted)
        self.conn=base.UnifiedHTTP.connect(self,"gemini-typed","gemini-3.5-flash-lite")
        self.headers={"X-Oxygen-Provider":self.conn["revision"]}
        limiter=patch.object(self.accounts,"allow",return_value=True);limiter.start();self.addCleanup(limiter.stop)

    def send(self,message,thread="__draft__",consent=True,attachments=(),**kw):
        return self.a.post("/api/chat",headers=self.headers,json={"message":message,"threadId":thread,"geminiTextCurrentTurn":True,
                **({"geminiContextConsent":True} if consent else {}),"attachments":list(attachments),**kw})

    def upload(self,filename,data):
        r=self.a.post("/api/attachments",headers={"X-File-Name":filename,"X-Chat-Upload":"1"},content=data)
        self.assertEqual(r.status_code,200,r.text)
        return r.json()

    def exercise(self,hosted):
        self.setup_connection(hosted)
        calls=[]
        def reply(conn,prompt,cancelled):
            calls.append(prompt)
            self.assertEqual(conn.key,base.SECRET)
            self.assertNotIn(base.SECRET,prompt)
            self.assertLessEqual(len(prompt.encode()),8000)
            if prompt.startswith(context.HEADER):
                self.assertNotIn("OTHER CHAT PRIVATE",prompt)
                self.assertNotIn("OTHER OWNER",prompt)
            if "Create an XLSX" in prompt:return "name,value\nfixture,3\nformula,=HYPERLINK(\"evil\")"
            if "Create a PPTX" in prompt:return "## Slide 1\n- Fixture text"
            return "Fixture response"
        with patch("backend.verified_og_text.reply",side_effect=reply):
            r=self.send("OTHER CHAT PRIVATE",consent=False);self.assertEqual(r.status_code,200,r.text)
            # old unconsented message was current-only; never on later thread.
            calls.clear()
            if hosted:
                r=self.b.post("/api/chat",headers=self.headers,json={"message":"OTHER OWNER","geminiTextCurrentTurn":True,"geminiContextConsent":True})
                self.assertIn(r.status_code,(400,403,409))
            f=self.upload("fixture.txt",b"Selected document BLUEBIRD")
            r=self.send("Explain the document",attachments=[f],consent=False);self.assertEqual(r.status_code,400,r.text)
            self.assertFalse(calls)
            r=self.send("Explain the document",attachments=[f]);self.assertEqual(r.status_code,200,r.text)
            thread=r.json()["threadId"]
            env=json.loads(calls[-1].removeprefix(context.HEADER))
            self.assertEqual(env["selectedFileExcerpts"][0]["text"],"Selected document BLUEBIRD")
            r=self.send("What did I ask?",thread=thread);self.assertEqual(r.status_code,200,r.text)
            env=json.loads(calls[-1].removeprefix(context.HEADER))
            self.assertIn("Explain the document",str(env["recentChat"]))
            self.assertEqual(env["selectedFileExcerpts"],[])
            self.assertNotIn("BLUEBIRD",calls[-1])
            before=len(calls)
            r=self.send("Read that file",attachments=[f]);self.assertIn(r.status_code,(409,502));self.assertEqual(len(calls),before)
            for fmt in ("PDF","DOCX","XLSX","PPTX"):
                with self.subTest(fmt=fmt):
                    r=self.send(("Create an " if fmt=="XLSX" else "Create a ")+fmt+" about fixture",thread=thread)
                    self.assertEqual(r.status_code,200,r.text)
                    file=r.json()["messages"][-1]["files"][0]
                    self.assertEqual(file["name"],"document."+fmt.lower())
                    data=self.a.get("/api/files/"+file["id"]);self.assertEqual(data.status_code,200)
                    self.assertNotEqual(self.b.get("/api/files/"+file["id"]).status_code,200)
                    raw=data.content
                    if fmt=="PDF":self.assertGreater(len(pypdf.PdfReader(io.BytesIO(raw)).pages),0)
                    elif fmt=="DOCX":self.assertTrue(docx.Document(io.BytesIO(raw)).paragraphs)
                    elif fmt=="XLSX":
                        w=openpyxl.load_workbook(io.BytesIO(raw));self.assertEqual(w.active["B2"].value,3)
                        self.assertNotEqual(w.active["B3"].data_type,"f")
                    else:self.assertGreater(len(Presentation(io.BytesIO(raw)).slides),0)
                    # Re-upload the real locally generated document as a new
                    # selected input, exercise the actual extraction endpoint.
                    upload=self.upload(file["name"],raw)
                    r=self.send("Read this selected document",thread=thread,attachments=[upload])
                    self.assertEqual(r.status_code,200,r.text)
                    envelope=json.loads(calls[-1].removeprefix(context.HEADER))
                    self.assertIn("fixture",envelope["selectedFileExcerpts"][0]["text"].lower())
                    if fmt=="PDF":
                        with patch.dict(os.environ,{"BOT_HOSTED":"1","CHATTPG_HOSTED_PDF_BUDGET":""}):
                            unavailable=self.upload("blocked.pdf",raw)
                            before=len(calls)
                            r=self.send("Read this unavailable PDF",thread=thread,attachments=[unavailable])
                            self.assertEqual(r.status_code,502,r.text)
                            self.assertEqual(len(calls),before)
            before=len(calls)
            for args in (("Create an image",thread),("Create an audio file",thread),("do not create a PDF",thread),("Hello","dot")):
                r=self.send(*args);self.assertEqual(r.status_code,409,r.text)
            self.assertEqual(len(calls),before)

    def test_revoked_connection_during_context_never_publishes(self):
        self.setup_connection(False)
        with patch("backend.verified_og_text.reply",return_value="First fixture"):
            r=self.send("First");self.assertEqual(r.status_code,200,r.text)
        thread=r.json()["threadId"]
        session=digest(self.a.cookies.get("bot_session"))
        with sqlite3.connect(self.accounts.db) as db:owner,=db.execute("SELECT id FROM accounts WHERE email='first@example.org'").fetchone()
        def revoke(conn,prompt,cancelled):
            self.accounts.providers.revoke(session)
            self.assertTrue(cancelled())
            return "Must not publish"
        with patch("backend.verified_og_text.reply",side_effect=revoke):
            r=self.send("Create a PDF after session revoke",thread=thread)
            self.assertEqual(r.status_code,409,r.text)
        history=self.accounts.workspace(owner).history(thread)
        self.assertNotIn("Must not publish",str(history))
        self.assertEqual(len(history),2)

    def test_private_owner_context_files_and_real_downloads(self):self.exercise(True)
    def test_local_context_files_and_real_downloads(self):self.exercise(False)

class Bounds(unittest.TestCase):
    def test_secret_rejected_and_unicode_bound(self):
        with self.assertRaises(ModelError):context.envelope("hello",[],[{"name":"file.txt","content":base.SECRET}],base.SECRET)
        text=context.envelope("hello",[{"role":"user","content":"𐀀"*1800}],
                    [{"name":"file.txt","content":"𐀀"*6000}],base.SECRET)
        self.assertLessEqual(len(text.encode()),8000)
        self.assertIn("[Excerpt truncated]",text)

if __name__=="__main__":unittest.main()
