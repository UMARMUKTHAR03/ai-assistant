"""Exact, bounded private edited copies. Synthetic files only."""
import base64
import io
import unittest
import zipfile
import sqlite3
from copy import copy
from hashlib import sha256
from unittest.mock import patch
from docx import Document
from openpyxl import Workbook,load_workbook
from pptx import Presentation
from backend import file_edits
from tests import test_accounts


def fixture(ext):
    out=io.BytesIO()
    if ext=="docx":
        d=Document()
        p=d.add_paragraph("Training: ")
        p.add_run("Original wording").bold=True
        p.add_run(" unchanged").italic=True
        d.add_table(rows=1,cols=1).cell(0,0).text="Keep this table"
        d.sections[0].header.paragraphs[0].text="Keep this header"
    elif ext=="pptx":
        d=Presentation()
        slide=d.slides.add_slide(d.slide_layouts[1])
        slide.shapes.title.text="Original wording"
        slide.placeholders[1].text="Keep this slide body"
        d.slides.add_slide(d.slide_layouts[1]).shapes.title.text="Keep slide two"
    else:
        d=Workbook()
        d.active.title="Budget"
        d.active["A1"]="Original wording"
        d.active["B1"]=125
        d.active["B2"]="=SUM(B1,10)"
        font=copy(d.active["A1"].font);font.bold=True;d.active["A1"].font=font
        other=d.create_sheet("Other")
        other["B1"]=125
    d.save(out)
    return out.getvalue()


def entries(raw):
    with zipfile.ZipFile(io.BytesIO(raw)) as z:return {i:z.read(i) for i in z.namelist()}


def patched_package(raw, changes):
    values=entries(raw);values.update(changes)
    out=io.BytesIO()
    with zipfile.ZipFile(out,"w",compression=zipfile.ZIP_DEFLATED) as z:
        for k,v in values.items():z.writestr(k,v)
    return out.getvalue()


class EditEngineTests(unittest.TestCase):
    def test_word_preserves_other_runs_header_table(self):
        raw=fixture("docx")
        result,review=file_edits.prepare("lesson.docx",raw,"Original wording","Updated & தமிழ்")
        self.assertEqual(review["before"],"Original wording")
        self.assertEqual(review["after"],"Updated & தமிழ்")
        old,new=entries(raw),entries(result)
        self.assertEqual(old.keys(),new.keys())
        self.assertEqual([k for k in old if old[k]!=new[k]],["word/document.xml"])
        d=Document(io.BytesIO(result))
        self.assertEqual(d.paragraphs[0].runs[1].text,"Updated & தமிழ்")
        self.assertTrue(d.paragraphs[0].runs[1].bold)
        self.assertTrue(d.paragraphs[0].runs[2].italic)
        self.assertEqual(d.tables[0].cell(0,0).text,"Keep this table")
        self.assertEqual(d.sections[0].header.paragraphs[0].text,"Keep this header")
        self.assertEqual(result,file_edits.prepare("lesson.docx",raw,"Original wording","Updated & தமிழ்")[0])

    def test_xlsx_specific_sheet_cell_and_formula_preserved(self):
        raw=fixture("xlsx")
        with self.assertRaises(ValueError):file_edits.prepare("budget.xlsx",raw,"125","130")
        updated,review=file_edits.prepare("budget.xlsx",raw,"125","130","Budget!B1")
        self.assertEqual(review["location"],"Budget!B1")
        w=load_workbook(io.BytesIO(updated))
        self.assertEqual(w["Budget"]["B1"].value,130)
        self.assertEqual(w["Other"]["B1"].value,125)
        self.assertEqual(w["Budget"]["B2"].value,"=SUM(B1,10)")
        self.assertTrue(w["Budget"]["A1"].font.bold)
        with self.assertRaises(ValueError):file_edits.prepare("budget.xlsx",raw,"125","=1+2","Budget!B1")
        with self.assertRaises(ValueError):file_edits.prepare("budget.xlsx",raw,"=SUM(B1,10)","100","Budget!B2")
        updated,_=file_edits.prepare("budget.xlsx",raw,"Original wording","New title","Budget!A1")
        self.assertEqual(load_workbook(io.BytesIO(updated))["Budget"]["A1"].value,"New title")

    def test_pptx_preserves_other_slide_and_theme(self):
        raw=fixture("pptx")
        result,_=file_edits.prepare("deck.pptx",raw,"Original wording","New title")
        old,new=entries(raw),entries(result)
        self.assertEqual([k for k in old if old[k]!=new[k]],["ppt/slides/slide1.xml"])
        d=Presentation(io.BytesIO(result))
        self.assertEqual(d.slides[0].shapes.title.text,"New title")
        self.assertEqual(d.slides[0].placeholders[1].text,"Keep this slide body")
        self.assertEqual(d.slides[1].shapes.title.text,"Keep slide two")

    def test_text_and_bounded_data_guards(self):
        for ext,before,old,new,after in [
            ("txt",b"Alpha\r\nBeta","Beta","Gamma",b"Alpha\r\nGamma"),
            ("md",b"# Old title\n","Old title","New title",b"# New title\n"),
            ("csv",b"item,total\nA,42\n","42","44",b"item,total\nA,44\n"),
            ("tsv",b"item\ttotal\nA\t42\n","42","44",b"item\ttotal\nA\t44\n"),
            ("json",b'{"old":2}',"old","new",b'{"new":2}')]:
            self.assertEqual(file_edits.prepare("sample."+ext,before,old,new)[0],after)
        for name,raw,old,new in [
            ("bad.csv",b"x,2\n","2","=2+2"),
            ("bad.csv",b"x,2\n","2","2,3"),
            ("bad.json",b'{"a":2}',"2","invalid"),
            ("bad.json",b'{"a":1,"b":2}',"b","a"),
            ("bad.txt",b"x x","x","y"),
            ("bad.txt",b"x","x","x"),
            ("bad.pdf",b"%PDF-","PDF","DOC"),
            ("large.txt",b"x"*(file_edits.MAX_INPUT+1),"x","y")]:
            with self.subTest(name=name,old=old,new=new), self.assertRaises(ValueError):
                file_edits.prepare(name,raw,old,new)

    def test_structured_requests_ambiguity_and_complexity(self):
        self.assertEqual(file_edits.edit_fields({"request":'Replace "Old" with "New"'}),("Old","New",""))
        self.assertEqual(file_edits.edit_fields({"request":'In "Budget!B1", replace "125" with "130".'}),("125","130","Budget!B1"))
        self.assertEqual(file_edits.edit_fields({"request":'Replace "தமிழ்" with "English"'}),("தமிழ்","English",""))
        for request in ('Rewrite this presentation with impressive content','Replace all old values','Replace "one" with "two"; run a command','Replace "x" with "y" and "a" with "b"'):
            with self.assertRaises(ValueError):file_edits.edit_fields({"request":request})
        with self.assertRaises(ValueError):file_edits.edit_fields({"request":'Replace "x" with "y"',"find":"x"})
        with self.assertRaises(ValueError):file_edits.prepare("x.txt",b"aaa","aa","new")
        with self.assertRaises(ValueError):file_edits.safe_xml(b"<root>"+b"<n/>"*(file_edits.MAX_XML_NODES+1)+b"</root>")

    def test_ordinary_hyperlink_retained_orphan_slide_not_edited(self):
        from docx.opc.constants import RELATIONSHIP_TYPE
        d=Document()
        d.add_paragraph("Original wording")
        d.part.relate_to("https://example.org/",RELATIONSHIP_TYPE.HYPERLINK,is_external=True)
        out=io.BytesIO();d.save(out);raw=out.getvalue()
        edited,_=file_edits.prepare("report.docx",raw,"Original wording","Revised wording")
        self.assertEqual(entries(raw)["word/_rels/document.xml.rels"],entries(edited)["word/_rels/document.xml.rels"])
        slides=fixture("pptx")
        orphan=entries(slides)["ppt/slides/slide2.xml"].replace(b"Keep slide two",b"orphan text")
        with self.assertRaises(ValueError):
            file_edits.prepare("deck.pptx",patched_package(slides,{"ppt/slides/slide99.xml":orphan}),"orphan text","Edited")

    def test_reject_macros_external_resources_and_entity_declaration(self):
        raw=fixture("docx")
        rel=entries(raw)["_rels/.rels"]
        trigger=b'<Relationship Id="bad" Type="https://example.invalid/template" Target="https://example.invalid/evil.dotm" TargetMode="External"/>'
        for change in [
            {"word/vbaProject.bin":b"inactive fixture"},
            {"_rels/.rels":rel.replace(b"</Relationships>",trigger+b"</Relationships>")},
            {"word/document.xml":b'<!DOCTYPE test [<!ENTITY bad "hi">]>'+entries(raw)["word/document.xml"]},
            {"word/media/filler.bin":b"x"*(file_edits.MAX_PART+1)},
        ]:
            with self.assertRaises((ValueError,zipfile.BadZipFile)):
                file_edits.prepare("file.docx",patched_package(raw,change),"Original wording","New title")

    def test_existing_active_formulas_csv_and_office_relationship_targets(self):
        b=Workbook();b.active["A1"]="Original wording";b.active["B1"]='=WEBSERVICE("https://example.invalid")'
        out=io.BytesIO();b.save(out)
        with self.assertRaises(ValueError):
            file_edits.prepare("external.xlsx",out.getvalue(),"Original wording","New wording")
        with self.assertRaises(ValueError):
            file_edits.prepare("external.csv",b"value,total\n=1+2,42\n","42","44")
        raw=fixture("docx")
        rel=entries(raw)["_rels/.rels"]
        extra=b'<Relationship Id="bad" Type="https://example.invalid/part" Target="../../outside.xml"/>'
        with self.assertRaises(ValueError):
            file_edits.prepare("unsafe.docx",patched_package(raw,{"_rels/.rels":rel.replace(b"</Relationships>",extra+b"</Relationships>")}),"Original wording","New wording")
        from docx.oxml import OxmlElement
        d=Document(io.BytesIO(raw));d.sections[0].header.paragraphs[0].runs[0]._r.append(OxmlElement("w:fldChar"))
        f=io.BytesIO();d.save(f)
        with self.assertRaises(ValueError):file_edits.prepare("field.docx",f.getvalue(),"Original wording","New wording")

    def test_nonstandard_embedded_relationship_and_nested_archive_rejected(self):
        raw=fixture("docx");files=entries(raw)
        rel=files["word/_rels/document.xml.rels"]
        nested=io.BytesIO()
        with zipfile.ZipFile(nested,"w") as z:z.writestr("inert.txt",b"disposable embedded fixture")
        for kind in ("package","aFChunk","control"):
            extra=('<Relationship Id="embedded" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/'
                   +kind+'" Target="data.bin"/>').encode()
            altered=patched_package(raw,{"word/_rels/document.xml.rels":
                rel.replace(b"</Relationships>",extra+b"</Relationships>"),"word/data.bin":b"inert opaque bytes"})
            with self.subTest(kind=kind),self.assertRaisesRegex(ValueError,"active Office relationship"):
                file_edits.prepare("nested.docx",altered,"Original wording","New wording")
        with self.assertRaisesRegex(ValueError,"Embedded Office/archive"):
            file_edits.prepare("nested.docx",patched_package(raw,{"word/data.bin":nested.getvalue()}),
                               "Original wording","New wording")

    def test_csv_stream_bounds(self):
        import tracemalloc
        # Small byte length does not imply a small row-object count.
        raw=b"x,42\n"+b"\n"*250000
        tracemalloc.start()
        try:
            before=tracemalloc.get_traced_memory()[0]
            with self.assertRaisesRegex(ValueError,"row or cell budget"):
                file_edits.prepare("sparse.csv",raw,"42","43")
            peak=tracemalloc.get_traced_memory()[1]-before
        finally:tracemalloc.stop()
        self.assertLess(peak,8*1024*1024,peak)
        with self.assertRaisesRegex(ValueError,"row or cell budget"):
            file_edits.prepare("wide.csv",b"x,"+b","*(file_edits.MAX_CSV_COLUMNS+1),"x","y")
        # Do not let spreadsheet importer normalization hide markers.
        for prefix in ("\x00","\x01","\x7f","\x85","\ufeff","\u200b"," \ufeff\u200c "):
            raw=("item,total\n"+prefix+"=1+1,42\n").encode("utf-8")
            with self.subTest(prefix=repr(prefix)),self.assertRaises(ValueError):
                file_edits.prepare("normalized.csv",raw,"42","43")
        with self.assertRaises(ValueError):
            file_edits.prepare("long-prefix.csv",("a,b\n"+"\u200b"*100000+"=1+1,42").encode(),"42","43")
        tamil="பெயர்,எண்\nதமிழ்,42\n".encode("utf-8")
        self.assertEqual(file_edits.prepare("தமிழ்.csv",tamil,"42","43")[0],tamil.replace(b"42",b"43"))
        valid=b"item,total\n"+b"ordinary,1\n"*1000+b"special,42\n"
        output,_=file_edits.prepare("valid.csv",valid,"42","43")
        self.assertEqual(output,valid.replace(b"42",b"43"))


class WorkspaceEditTests(unittest.TestCase):
    setUp=test_accounts.HostedTests.setUp
    client=test_accounts.HostedTests.client
    signup=test_accounts.HostedTests.signup
    def space(self,c,action,**kw):return c.post("/api/workspace",json={"action":action,**kw})
    def test_owner_review_and_copy_download(self):
        self.signup(self.a,"Alice");self.signup(self.b,"Bob")
        raw=fixture("docx")
        upload=self.space(self.a,"upload",name="sample.docx",data=base64.b64encode(raw).decode())
        self.assertEqual(upload.status_code,200,upload.text)
        key=dict(id=upload.json()["id"],source="generated",find="Original wording",replace="Edited wording")
        self.assertEqual(self.space(self.b,"edit-copy-preview",**key).status_code,400)
        self.assertEqual(self.space(self.a,"edit-copy-save",**key,confirm=True,token="fake").status_code,400)
        preview=self.space(self.a,"edit-copy-preview",**key)
        self.assertEqual(preview.status_code,200,preview.text)
        token=preview.json()["token"]
        self.assertEqual(self.space(self.a,"edit-copy-save",**key,token=token).status_code,400)
        self.assertEqual(len(self.space(self.a,"list").json()["files"]),1)
        stale=dict(key);stale["replace"]="Not reviewed"
        self.assertEqual(self.space(self.a,"edit-copy-save",**stale,token=token,confirm=True).status_code,400)
        saved=self.space(self.a,"edit-copy-save",**key,token=token,confirm=True)
        self.assertEqual(saved.status_code,200,saved.text)
        file=saved.json()["file"];self.assertNotEqual(file["id"],key["id"])
        self.assertNotEqual(self.b.get(file["url"]).status_code,200)
        original=self.a.get("/api/files/"+key["id"]).content
        self.assertEqual(sha256(original).hexdigest(),sha256(raw).hexdigest())
        result=self.a.get(file["url"])
        self.assertEqual(result.status_code,200)
        self.assertEqual(Document(io.BytesIO(result.content)).paragraphs[0].runs[1].text,"Edited wording")
        self.assertEqual(len(self.space(self.a,"list").json()["files"]),2)
        self.space(self.a,"delete",id=key["id"],source=key["source"]).raise_for_status()
        self.assertEqual(self.space(self.a,"edit-copy-preview",**key).status_code,400)

    def test_natural_request_receipt_replay_expiry_and_stale_original(self):
        self.signup(self.a,"Alice");self.signup(self.b,"Bob")
        raw=b"Client report: Old wording"
        fid=self.space(self.a,"upload",name="report.txt",data=base64.b64encode(raw).decode()).json()["id"]
        key=dict(id=fid,source="generated",request='Replace "Old wording" with "New wording"')
        p=self.space(self.a,"edit-copy-preview",**key)
        self.assertEqual(p.status_code,200,p.text)
        token=p.json()["token"]
        tampered=dict(key,request='Replace "Old wording" with "Unreviewed"')
        self.assertEqual(self.space(self.a,"edit-copy-save",**tampered,token=token,confirm=True).status_code,400)
        self.assertEqual(self.space(self.b,"edit-copy-save",**key,token=token,confirm=True).status_code,400)
        first=self.space(self.a,"edit-copy-save",**key,token=token,confirm=True)
        self.assertEqual(first.status_code,200,first.text)
        duplicate=self.space(self.a,"edit-copy-save",**key,token=token,confirm=True)
        self.assertEqual(duplicate.status_code,200,duplicate.text)
        self.assertTrue(duplicate.json()["alreadySaved"])
        self.assertEqual(first.json()["file"]["id"],duplicate.json()["file"]["id"])
        self.assertEqual(len(self.space(self.a,"list").json()["files"]),2)
        second=self.space(self.a,"edit-copy-preview",**key).json()["token"]
        self.space(self.a,"rename",id=fid,source="generated",name="renamed.txt").raise_for_status()
        self.assertEqual(self.space(self.a,"edit-copy-save",**key,token=second,confirm=True).status_code,400)
        third=self.space(self.a,"edit-copy-preview",**key).json()["token"]
        chat=next(iter(self.accounts.workspaces.values()))
        with sqlite3.connect(chat.database) as db:db.execute("UPDATE space_edit_reviews SET expires='2000-01-01T00:00:00Z' WHERE token=?",(third,))
        self.assertEqual(self.space(self.a,"edit-copy-save",**key,token=third,confirm=True).status_code,400)

    def test_chat_uploaded_origin_locked_and_copy_hidden(self):
        self.signup(self.a,"Alice");self.signup(self.b,"Bob")
        raw=b"Meeting agenda draft"
        upload=self.a.post("/api/attachments",headers={"X-File-Name":"agenda.txt","X-Chat-Upload":"1"},content=raw)
        self.assertEqual(upload.status_code,200,upload.text)
        att=upload.json()
        turn=self.a.post("/api/chat",json={"threadId":"__draft__","message":"Here is a fixture agenda","attachments":[att]})
        self.assertEqual(turn.status_code,200,turn.text)
        thread=turn.json()["threadId"]
        key=dict(id=att["blobId"],source="uploaded",request='Replace "draft" with "reviewed"')
        review=self.space(self.a,"edit-copy-preview",**key)
        self.assertEqual(review.status_code,200,review.text)
        output=self.space(self.a,"edit-copy-save",**key,token=review.json()["token"],confirm=True)
        self.assertEqual(output.status_code,200,output.text)
        url=output.json()["file"]["url"]
        self.assertEqual(self.a.get(url).content,b"Meeting agenda reviewed")
        self.assertEqual(self.a.get("/api/blobs/"+att["blobId"]).content,raw)
        self.a.post("/api/conversations",json={"action":"lock","id":thread,"locked":True}).raise_for_status()
        self.assertEqual(self.a.get(url).status_code,404)
        self.assertEqual(self.space(self.a,"edit-copy-preview",**key).status_code,400)
        self.assertEqual(self.space(self.a,"edit-copy-save",**key,token=review.json()["token"],confirm=True).status_code,400)
        self.assertEqual(self.b.get(url).status_code,404)

if __name__=="__main__":unittest.main()
