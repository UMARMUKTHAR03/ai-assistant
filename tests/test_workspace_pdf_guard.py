"""Ordinary local PDFs and controlled failure fixtures; no live sites or load tests."""
import io
import base64
import os
import struct
import subprocess
import sys
import unittest
from unittest.mock import patch
from pathlib import Path
import importlib

from pypdf import PdfWriter
from pypdf.generic import DictionaryObject, NameObject, DecodedStreamObject

from backend import workspace_pdf as guard


def ordinary_pdf():
    document=PdfWriter()
    page=document.add_blank_page(width=200,height=200)
    font=DictionaryObject({NameObject("/Type"):NameObject("/Font"),
        NameObject("/Subtype"):NameObject("/Type1"),NameObject("/BaseFont"):NameObject("/Helvetica")})
    page[NameObject("/Resources")]=DictionaryObject({NameObject("/Font"):
        DictionaryObject({NameObject("/F1"):document._add_object(font)})})
    body=DecodedStreamObject()
    body.set_data(b"BT /F1 10 Tf 10 40 Td (Ordinary review text) Tj ET")
    page[NameObject("/Contents")]=document._add_object(body)
    buffer=io.BytesIO()
    document.write(buffer)
    return buffer.getvalue()


class WorkspacePDFGuardTests(unittest.TestCase):
    def setUp(self):
        defaults=patch.dict(os.environ,{"BOT_HOSTED":"0","CHATTPG_HOSTED_PDF_BUDGET":""})
        defaults.start()
        self.addCleanup(defaults.stop)

    @unittest.skipUnless(sys.platform=="linux" and hasattr(os,"memfd_create"),"hosted Linux worker")
    def test_ordinary_pdf_text_and_images(self):
        pdf=ordinary_pdf()
        with patch.dict(os.environ,{"BOT_HOSTED":"1","CHATTPG_HOSTED_PDF_BUDGET":"signed-in-reviewed"}):
            self.assertIn("Ordinary review text",guard.text(pdf))
            pages=guard.images(pdf)
        self.assertEqual(len(pages),1)
        self.assertTrue(pages[0].startswith(b"\x89PNG\r\n\x1a\n"))

    @unittest.skipUnless(sys.platform=="linux" and hasattr(os,"memfd_create"),"hosted Linux worker")
    def test_deadline_and_worker_death_are_generic_and_release_slot(self):
        with patch.object(guard.subprocess,"run",side_effect=subprocess.TimeoutExpired("fixture",1)):
            with self.assertRaisesRegex(guard.PDFGuardError,"time limit"):
                guard.text(b"fixture")
        failed=subprocess.CompletedProcess([], -9)
        with patch.object(guard.subprocess,"run",return_value=failed):
            with self.assertRaisesRegex(guard.PDFGuardError,"processing limits"):
                guard.text(b"fixture")
        self.assertTrue(guard._SLOT.acquire(blocking=False))
        guard._SLOT.release()

    @unittest.skipUnless(sys.platform=="linux" and hasattr(os,"memfd_create"),"hosted Linux worker")
    def test_no_queue_or_inherited_credentials(self):
        def fake_run(args,**settings):
            self.assertEqual(args[-1],"text")
            self.assertEqual(settings["input"],b"fixture")
            self.assertNotIn("SYNTHETIC_SECRET",settings["env"])
            self.assertTrue(settings["close_fds"])
            self.assertEqual(settings["timeout"],guard.WALL_SECONDS)
            settings["stdout"].write(b"fixture")
            settings["stdout"].flush()
            return subprocess.CompletedProcess(args,0)
        with patch.dict(os.environ,{"SYNTHETIC_SECRET":"not-a-secret"}),patch.object(guard.subprocess,"run",side_effect=fake_run) as runner:
            self.assertTrue(guard._SLOT.acquire(blocking=False))
            try:
                with self.assertRaisesRegex(guard.PDFGuardError,"busy"):
                    guard.text(b"fixture")
            finally:
                guard._SLOT.release()
            runner.assert_not_called()
            self.assertEqual(guard.text(b"fixture"),"fixture")

    def test_unavailable_is_fail_closed(self):
        with patch.object(guard.sys,"platform","win32"),patch.object(guard.subprocess,"run") as run:
            with self.assertRaisesRegex(guard.PDFGuardError,"unavailable"):
                guard.text(b"fixture")
            run.assert_not_called()

    def test_worker_output_contract(self):
        with patch.object(guard,"_run",return_value=b"z"*(guard.TEXT_MAX+1)):
            with self.assertRaises(guard.PDFGuardError): guard.text(b"fixture")
        with patch.object(guard,"_run",return_value=struct.pack("!I",20)+b"\x89PNG\r\n\x1a\n"):
            with self.assertRaises(guard.PDFGuardError): guard.images(b"fixture")

    def test_hosted_callers_do_not_quietly_fall_back(self):
        from backend import attachments, files_gen
        with patch.dict(os.environ,{"BOT_HOSTED":"1","CHATTPG_HOSTED_PDF_BUDGET":"signed-in-reviewed"}):
            pdf=ordinary_pdf()
            with patch.object(guard,"text",side_effect=guard.PDFGuardError("Busy")),patch.object(attachments.pypdf,"PdfReader") as parser:
                with self.assertRaisesRegex(attachments.AttachmentError,"Busy"): attachments._extract_pdf("a.pdf",pdf)
                parser.assert_not_called()
            with patch.object(guard,"images",side_effect=guard.PDFGuardError("Busy")),patch.object(files_gen.pypdf,"PdfReader") as parser:
                with self.assertRaisesRegex(files_gen.FileGenerationBlocked,"Busy"): files_gen.convert_pdf_to_images("a.pdf",pdf)
                parser.assert_not_called()

    def test_unreviewed_hosted_pdf_preserves_attachment_not_text(self):
        from backend import attachments, files_gen
        pdf=ordinary_pdf()
        for config in ("","1","true","signed-in-reviewed "):
            with self.subTest(config=config),patch.dict(os.environ,{"BOT_HOSTED":"1","CHATTPG_HOSTED_PDF_BUDGET":config}),patch.object(guard.subprocess,"run") as run:
                data=attachments.extract_attachment("example.pdf",pdf)
                self.assertEqual(data,{"name":"example.pdf","content":guard.HOSTED_UNAVAILABLE})
                self.assertNotIn("Ordinary review text",data["content"])
                with self.assertRaises(attachments.AttachmentError):
                    attachments.extract_attachment("example.pdf",b"not a document")
                self.assertIn("text fixture",attachments.extract_attachment("example.txt",b"text fixture")["content"])
                with self.assertRaisesRegex(files_gen.FileGenerationBlocked,"unavailable"):
                    files_gen.convert_pdf_to_images("example.pdf",pdf)
                run.assert_not_called()

    @unittest.skipUnless(sys.platform=="linux" and hasattr(os,"memfd_create"),"hosted Linux worker")
    def test_strict_reviewed_text_only(self):
        from backend import attachments
        with patch.dict(os.environ,{"BOT_HOSTED":"1","CHATTPG_HOSTED_PDF_BUDGET":"signed-in-text-reviewed"}):
            pdf=ordinary_pdf()
            self.assertIn("Ordinary review text",attachments.extract_attachment("fixture.pdf",pdf)["content"])
            with self.assertRaisesRegex(guard.PDFGuardError,"unavailable"):
                guard.images(pdf)
            with self.assertRaisesRegex(guard.PDFGuardError,"processing limits"):
                guard.text(b"%PDF-1.7\ninvalid fixture")
            encrypted=PdfWriter()
            encrypted.add_blank_page(width=20,height=20)
            encrypted.encrypt("disposable")
            output=io.BytesIO()
            encrypted.write(output)
            with self.assertRaisesRegex(guard.PDFGuardError,"Password-protected"):
                guard.text(output.getvalue())

    @unittest.skipUnless(sys.platform=="linux" and hasattr(os,"memfd_create"),"hosted Linux worker")
    def test_strict_input_slot_timeout_and_rlimits(self):
        import resource
        with patch.dict(os.environ,{"BOT_HOSTED":"1","CHATTPG_HOSTED_PDF_BUDGET":"signed-in-text-reviewed"}):
            # Reject by byte length before admission or any parser subprocess.
            with patch.object(guard.subprocess,"run") as run:
                with self.assertRaisesRegex(guard.PDFGuardError,"up to 2 MiB"):
                    guard.text(b"x"*(guard.SMALL_INPUT_MAX+1))
                run.assert_not_called()
            def timeout(argv,**settings):
                self.assertEqual(argv[-1],"text-small")
                self.assertEqual(settings["timeout"],guard.SMALL_WALL_SECONDS)
                raise subprocess.TimeoutExpired(argv,settings["timeout"])
            with patch.object(guard.subprocess,"run",side_effect=timeout):
                with self.assertRaisesRegex(guard.PDFGuardError,"time limit"):
                    guard.text(ordinary_pdf())
            self.assertTrue(guard._SLOT.acquire(blocking=False))
            guard._SLOT.release()
            with patch.object(resource,"getrlimit",return_value=(resource.RLIM_INFINITY,resource.RLIM_INFINITY)),patch.object(resource,"setrlimit") as set_limit:
                guard._limits(guard.TEXT_MAX*4,small=True)
            recorded=dict((call.args[0],call.args[1]) for call in set_limit.call_args_list)
            self.assertEqual(recorded[resource.RLIMIT_AS],(96*1024*1024,)*2)
            self.assertEqual(recorded[resource.RLIMIT_CPU],(3,)*2)
            self.assertEqual(recorded[resource.RLIMIT_FSIZE],(guard.TEXT_MAX*4,)*2)
            self.assertEqual(recorded[resource.RLIMIT_CORE],(0,0))

    def test_preview_routes_owner_and_unavailable_preserve_bytes(self):
        from tests.test_accounts import HostedTests
        fixture=HostedTests()
        self.addCleanup(fixture.doCleanups)
        pdf=ordinary_pdf()
        with patch.dict(os.environ,{"BOT_HOSTED":"1","CHATTPG_HOSTED_PDF_BUDGET":""}),patch.object(guard.subprocess,"run") as worker:
            fixture.setUp()
            fixture.signup(fixture.a,"PreviewOwner")
            fixture.signup(fixture.b,"PreviewSecond")
            def space(client,action,**fields):
                return client.post("/api/workspace",json={"action":action,**fields})
            created=space(fixture.a,"upload",name="owner.pdf",data=base64.b64encode(pdf).decode())
            self.assertEqual(created.status_code,200,created.text)
            ident=created.json()["id"]
            response=space(fixture.a,"preview",id=ident)
            self.assertEqual(response.status_code,200,response.text)
            self.assertEqual(response.json()["text"],guard.HOSTED_UNAVAILABLE)
            self.assertEqual(base64.b64decode(space(fixture.a,"download",id=ident).json()["data"]),pdf)
            for action in ("preview","download"):
                refused=space(fixture.b,action,id=ident)
                self.assertNotEqual(refused.status_code,200)
                self.assertNotIn("Ordinary review text",refused.text)
            worker.assert_not_called()

    def test_guest_remains_separate_and_text_works(self):
        guest_dir=Path(__file__).resolve().parents[1]/"guest"/"public-text-backend"
        for budget in ("signed-in-reviewed","signed-in-text-reviewed"):
            with patch.dict(os.environ,{"BOT_HOSTED":"1","CHATTPG_HOSTED_PDF_BUDGET":budget}),patch.object(sys,"path",[str(guest_dir),*sys.path]):
                guest=importlib.import_module("guest_files")
                with patch.object(guard.subprocess,"run") as run:
                    with self.assertRaisesRegex(guest.GuestFeatureError,"Guest PDF text preview is unavailable"):
                        guest.parse_guest_file("example.pdf","application/pdf",ordinary_pdf())
                    self.assertIn("text fixture",guest.parse_guest_file("example.txt","text/plain",b"text fixture")["text"])
                    run.assert_not_called()

    def test_hosted_account_download_is_original_and_temporary_is_not_saved(self):
        from tests.test_accounts import HostedTests
        fixture=HostedTests()
        self.addCleanup(fixture.doCleanups)
        with patch.dict(os.environ,{"BOT_HOSTED":"1","CHATTPG_HOSTED_PDF_BUDGET":""}),patch.object(guard.subprocess,"run") as worker:
            fixture.setUp()
            fixture.signup(fixture.a,"PDFOwner")
            fixture.signup(fixture.b,"PDFSecond")
            pdf=ordinary_pdf()
            headers={"X-File-Name":"sample.pdf"}
            response=fixture.a.post("/api/attachments",content=pdf,headers=headers)
            self.assertEqual(response.status_code,200)
            self.assertEqual(response.json()["content"],guard.HOSTED_UNAVAILABLE)
            link="/api/blobs/"+response.json()["blobId"]
            downloaded=fixture.a.get(link)
            self.assertEqual(downloaded.content,pdf)
            self.assertIn("attachment",downloaded.headers["content-disposition"])
            self.assertEqual(fixture.b.get(link).status_code,404)
            temporary=fixture.a.post("/api/attachments",content=pdf,headers={**headers,"X-Temporary":"1"})
            self.assertEqual(temporary.status_code,200)
            self.assertNotIn("blobId",temporary.json())
            worker.assert_not_called()
