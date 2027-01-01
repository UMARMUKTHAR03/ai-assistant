"""Account-scoped Space and coding operations. All file identifiers are opaque."""
import base64
import hashlib
import io
import json
import mimetypes
import os
import re
import sqlite3
from backend import storage, file_privacy, file_trash, space_drafts, space_pages, workspace_pdf, file_edits
import subprocess
from contextlib import closing
from datetime import datetime, timezone, timedelta
from pathlib import Path
from uuid import uuid4

from PIL import Image
from backend.attachments import (validate_filename, validate_archive, validate_pdf_container, extract_attachment, TEXT_EXTENSIONS,
                         IMAGE_EXTENSIONS, SUPPORTED_EXTENSIONS, DOC_EXTENSIONS, MAX_UPLOAD_BYTES, MAX_ATTACHMENTS)
from backend.files_gen import build_document, FileGenerationError


def check(condition, message):
    if not condition:
        raise ValueError(message)


def validate(name, data):
    suffix = Path(validate_filename(name)).suffix.lower()
    check(suffix in SUPPORTED_EXTENSIONS, "Unsupported file type.")
    check(0 < len(data) <= MAX_UPLOAD_BYTES, "Choose a non-empty file up to 25 MiB.")
    if suffix in TEXT_EXTENSIONS:
        data.decode("utf-8-sig")
        return "text/plain"
    if suffix in IMAGE_EXTENSIONS:
        with Image.open(io.BytesIO(data)) as img:
            check(img.width * img.height < 40000000, "Image dimensions too large.")
            img.verify()
    elif suffix == ".pdf":
        validate_pdf_container(data)
    elif suffix in DOC_EXTENSIONS:
        validate_archive(data, suffix)
    else:
        check(data.startswith((b"RIFF", b"ID3", b"fLaC", b"OggS", b"\x1aE\xdf\xa3",
                               b"\x30\x26\xb2\x75", b"\xff")) or data[4:8] in (b"ftyp", b"moov", b"mdat"),
              "Unsupported media container.")
    return mimetypes.guess_type(name)[0] or "application/octet-stream"


def _pdf_text_preview(raw):
    # PDF document bytes are never sent to an inline viewer by these preview
    # routes. On unsupported/disabled hosts the original remains downloadable;
    # never fall back to the unbounded local attachment parser.
    validate_pdf_container(raw)
    unavailable = workspace_pdf.text_unavailable(raw)
    if unavailable:
        return unavailable
    return workspace_pdf.text(raw)


def _device_pdf_cap():
    return min(5*1024*1024,storage.REMOTE_BLOB_MAX if storage.remote_enabled() else 5*1024*1024)


def _device_image_cap():
    return min(8*1024*1024,storage.REMOTE_BLOB_MAX if storage.remote_enabled() else 8*1024*1024)


def _device_table_cap():
    return min(2*1024*1024,storage.REMOTE_BLOB_MAX if storage.remote_enabled() else 2*1024*1024)


def text_compare_sources(db, d, *, docx=False):
    """All selected saved slots resolve together under the workspace lock/DB
    transaction. Metadata first, then bounded bytes; never return a partial pair.
    Local file contents and chat history identifiers are not part of this API.
    """
    unavailable = ("One selected saved DOCX is unavailable or its original chat is locked." if docx else
                   "One selected saved text file is unavailable or its original chat is locked.")
    formats, selection = ({".docx"}, "DOCX") if docx else ({".txt",".md"}, "TXT or MD")
    check(set(d)=={"action","sources","includeBytes"} and type(d["includeBytes"]) is bool
          and isinstance(d["sources"],list) and 1<=len(d["sources"])<=2,
          f"Choose one or two explicit saved {selection} files.")
    limit = 2*1024*1024 if docx else 512*1024
    cap=min(limit,storage.REMOTE_BLOB_MAX if storage.remote_enabled() else limit)
    seen=set()
    rows=[]
    for item in d["sources"]:
        check(isinstance(item,dict) and set(item)=={"id","source","name"} and
              isinstance(item["id"],str) and 0<len(item["id"])<=64 and
              item["source"] in ("uploaded","generated") and
              isinstance(item["name"],str) and 0<len(item["name"])<=160 and
              Path(item["name"]).suffix.lower() in formats,
              f"Choose a saved {selection} file.")
        fid,source,name=item["id"],item["source"],item["name"]
        check((source,fid) not in seen,"Choose distinct saved file references.")
        seen.add((source,fid))
        check(not file_privacy.hidden(db,source,fid),unavailable)
        # Do not inherit the linked-project exception for a locked source.
        origin=db.execute("""SELECT o.thread_id,o.kind,c.id,c.locked FROM chat_file_origins o
            LEFT JOIN conversations c ON c.id=o.thread_id WHERE o.source=? AND o.file_id=?""",(source,fid)).fetchone()
        # Unknown legacy provenance is not enough to establish an unlocked
        # original for this new two-source capability. Existing preview and
        # download paths keep their prior policies.
        check(origin and origin[1] in ("uploaded","created") and
              (not origin[0] or origin[2] and not origin[3]),unavailable)
        table="attachment_blobs" if source=="uploaded" else "generated_files"
        meta=db.execute(f"SELECT filename,length(data) FROM {table} WHERE id=?",(fid,)).fetchone()
        check(meta and meta[0]==name and (1 if docx else 0)<=meta[1]<=cap,unavailable)
        rows.append((table,fid,name,meta[1]))
    check(sum(row[3] for row in rows)<=2*limit,f"Selected {'DOCX' if docx else 'text'} files exceed the combined byte limit.")
    result=[]
    for table,fid,name,size in rows:
        row=db.execute(f"SELECT filename,data FROM {table} WHERE id=?",(fid,)).fetchone()
        check(row and row[0]==name and len(row[1])==size,unavailable)
        raw=row[1]
        info={"name":name,"size":size,"sha256":hashlib.sha256(raw).hexdigest()}
        if d["includeBytes"]:info["data"]=base64.b64encode(raw).decode("ascii")
        result.append(info)
    return {"sources":result}


def project_files(db, d, now):
    """Explicit account-local links to saved files; never automatic model context."""
    action = d["action"]
    project_id = d.get("projectId")
    check(isinstance(project_id, str) and db.execute(
        "SELECT 1 FROM chat_projects WHERE id=?", (project_id,)).fetchone(),
        "Project no longer exists.")
    if action in {"project-file-upload", "project-file-save-response"}:
        if action == "project-file-upload":
            name = validate_filename(d["name"])
            raw = base64.b64decode(d["data"], validate=True)
            mime = validate(name, raw)
            source = "uploaded"
            table, size = "attachment_blobs", "length(data)"
        else:
            thread, reply_id = d.get("threadId"), d.get("replyId")
            check(isinstance(thread,str) and type(reply_id) is int and reply_id > 0,
                  "Choose a saved project reply.")
            row = db.execute("""SELECT m.content FROM messages m JOIN conversations c ON c.id=m.thread_id
                JOIN chat_projects p ON p.name=c.space
                WHERE p.id=? AND c.id=? AND c.mode='chat' AND c.locked=0
                  AND m.id=? AND m.role='assistant' AND m.voice_session IS NULL""",
                (project_id,thread,reply_id)).fetchone()
            check(row and row[0] == d.get("expectedText"), "Reply changed or is not in this project.")
            raw = row[0].encode("utf-8")
            name, mime, source = f"Reply-{reply_id}.md", "text/markdown", "generated"
            validate(name,raw)
            table, size = "generated_files", "size_bytes"
        storage.check_blob(db,len(raw))
        check(storage.retained_file_bytes(db,source)
              + len(raw) <= 512 * 1024**2, "Storage limit of 512 MiB reached.")
        fid=str(uuid4())
        if source == "uploaded":
            db.execute("INSERT INTO attachment_blobs(id,filename,mime_type,data,created_at) VALUES(?,?,?,?,?)",
                       (fid,name,mime,raw,now))
        else:
            db.execute("INSERT INTO generated_files(id,filename,mime_type,size_bytes,data,created_at) VALUES(?,?,?,?,?,?)",
                       (fid,name,mime,len(raw),raw,now))
        file_privacy.standalone(db,source,fid,"uploaded" if source=="uploaded" else "created")
        db.execute("INSERT INTO chat_project_files VALUES(?,?,?,?)",(project_id,source,fid,now))
        return {"id":fid,"name":name,"source":source}
    if action == "project-files":
        files = []
        kinds=file_privacy.file_kinds(db)
        for table, source, size in (
                ("generated_files", "generated", "f.size_bytes"),
                ("attachment_blobs", "uploaded", "length(f.data)")):
            for fid, name, mime, length, added in db.execute(
                    f"""SELECT f.id,f.filename,f.mime_type,{size},p.added_at
                        FROM chat_project_files p JOIN {table} f ON f.id=p.file_id
                        WHERE p.project_id=? AND p.source=?""",
                    (project_id, source)):
                files.append(dict(id=fid, name=name, mime=mime,
                                  size=length,
                                  source=source, fileKind=kinds.get((source,fid),"unknown"), addedAt=added))
        return {"files": sorted(files, key=lambda f:f["addedAt"], reverse=True)}
    fid, source = d.get("id"), d.get("source")
    check(isinstance(fid,str) and source in ("generated","uploaded"), "Unknown file.")
    key = (project_id, source, fid)
    table = "attachment_blobs" if source == "uploaded" else "generated_files"
    if action == "project-file-add":
        check(not file_privacy.hidden(db,source,fid), "File not found. Unlock the original chat.")
        check(db.execute(f"SELECT 1 FROM {table} WHERE id=?", (fid,)).fetchone(), "File not found.")
        db.execute("INSERT OR IGNORE INTO chat_project_files VALUES(?,?,?,?)", (*key,now))
        return {}
    check(db.execute("SELECT 1 FROM chat_project_files WHERE project_id=? AND source=? AND file_id=?",key).fetchone(),
          "File is not linked to this project.")
    if action == "project-file-remove":
        db.execute("DELETE FROM chat_project_files WHERE project_id=? AND source=? AND file_id=?",key)
        return {}
    if action in {"project-file-download", "project-file-preview"}:
        row = db.execute(f"SELECT filename,mime_type,data FROM {table} WHERE id=?", (fid,)).fetchone()
        check(row, "File not found.")
        if action == "project-file-preview":
            name, mime, raw = row
            suffix=Path(name).suffix.lower()
            if suffix in TEXT_EXTENSIONS:
                return {"text":raw[:100000].decode("utf-8-sig","replace")}
            if suffix == ".pdf":
                return {"text":_pdf_text_preview(raw)}
            if suffix in DOC_EXTENSIONS:
                return {"text":extract_attachment(name,raw)["content"]}
            # Media preview uses the scoped download and browser playback;
            # it is never sent to a transcription or inference provider.
            return {"media":True}
        return {"name":row[0], "mime":row[1], "data":base64.b64encode(row[2]).decode()}
    raise ValueError("Unknown project file operation.")


def recent_space_files(db):
    """Explicit successful Library opens only; no modification of file metadata.
    Suppress recency of any file referenced by a currently locked conversation.
    Existing legacy file access/provenance is separate from this recency feature.
    """
    recent={(source,fid):when for source,fid,when in db.execute("SELECT source,id,opened FROM space_recent")}
    if not recent:
        return recent
    for attachments, generated in db.execute("""SELECT m.attachments,m.files FROM messages m
            JOIN conversations c ON c.id=m.thread_id WHERE c.locked=1"""):
        try:
            for f in json.loads(attachments or "[]"):
                if isinstance(f,dict): recent.pop(("uploaded",f.get("blobId")),None)
            for f in json.loads(generated or "[]"):
                if isinstance(f,dict): recent.pop(("generated",f.get("id")),None)
        except (ValueError,TypeError):
            # Do not recommend possibly locked files with corrupt metadata.
            return {}
    return recent


def record_space_open(db, source, fid, now):
    db.execute("""INSERT INTO space_recent(source,id,opened) VALUES(?,?,?)
        ON CONFLICT(source,id) DO UPDATE SET opened=excluded.opened""",(source,fid,now))


def space(chat, d):
    action = d["action"]
    fid, folder = d.get("id", ""), d.get("folder", "")
    now = datetime.now(timezone.utc).isoformat()
    with chat.state.lock, closing(storage.connect(chat.database)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        file_trash.purge_expired(db)
        if action == "trash-list":
            return file_trash.items(db)
        if action == "trash-restore":
            return file_trash.restore(db,d.get("source"),d.get("id"),d.get("confirm"))
        if action == "trash-delete":
            file_trash.permanently_delete(db,d.get("source"),d.get("id"),d.get("confirm"))
            return {}
        if action == "trash-empty":
            file_trash.empty(db,d.get("confirm"))
            return {}
        if action == "delete":
            file_trash.move(db,d.get("source","generated"),fid)
            return {}
        if action in {"project-files", "project-file-add", "project-file-remove", "project-file-download",
                      "project-file-upload", "project-file-preview", "project-file-save-response"}:
            return project_files(db, d, now)
        db.execute("CREATE TABLE IF NOT EXISTS space_meta(id TEXT PRIMARY KEY, folder TEXT, modified TEXT, source_text TEXT)")
        db.execute("CREATE TABLE IF NOT EXISTS space_folders(name TEXT PRIMARY KEY, created TEXT)")
        if action in {"page-navigation","page-create-child"}:
            return space_pages.handle(chat,db,d,now)
        if action in {"draft-open","draft-save","draft-version","draft-restore","draft-notes","draft-note-create","draft-note-delete"}:
            return space_drafts.handle(db,d,now)
        if action == "list":
            meta = {r[0]: r[1:] for r in db.execute("SELECT id, folder, modified, source_text IS NOT NULL FROM space_meta")}
            files = []
            hidden=file_privacy.hidden_files(db)
            kinds=file_privacy.file_kinds(db)
            for table, source, url, size in (
                    ("generated_files", "generated", "files", "size_bytes"),
                    ("attachment_blobs", "uploaded", "blobs", "length(data)")):
                for fid, name, mime, length, created in db.execute(
                        f"SELECT id,filename,mime_type,{size},created_at FROM {table}"):
                    if (source,fid) in hidden: continue
                    files.append(dict(id=fid, name=name, mime=mime, size=length,
                                      createdAt=created, source=source, fileKind=kinds.get((source,fid),"unknown"), url=f"/api/{url}/{fid}"))
            files.sort(key=lambda item: item["createdAt"] or "", reverse=True)
            recent=recent_space_files(db)
            favorites={tuple(row) for row in db.execute("SELECT source,id FROM space_favorites")}
            for f in files:
                f["folder"], f["modified"], has_source = meta.get(f["id"], ("", f["createdAt"], False))
                f["editable"]=space_drafts.eligible(f["source"],f["name"],has_source)
                f["openedAt"]=recent.get((f["source"],f["id"]))
                f["favorite"]=(f["source"],f["id"]) in favorites
            return {"files": files, "folders": [r[0] for r in db.execute("SELECT name FROM space_folders ORDER BY name")]}
        if action == "folder":
            validate_filename(folder)
            check(folder.strip(), "Enter a space name.")
            db.execute("INSERT INTO space_folders VALUES(?,?)", (folder, now))
            return {}
        if folder:
            check(db.execute("SELECT 1 FROM space_folders WHERE name=?", (folder,)).fetchone(), "Unknown space.")
        if action in {"create", "upload"}:
            name = validate_filename(d["name"])
            if action == "create":
                name, mime, data = build_document(name, d["text"])
            else:
                data = base64.b64decode(d["data"], validate=True)
                mime = validate(name, data)
            check(storage.retained_file_bytes(db,"generated")
                  + len(data) <= 512 * 1024**2, "Storage limit of 512 MiB reached.")
            fid = chat._store_generated_files(db, [(name, mime, data)], file_kind="uploaded" if action=="upload" else "created")[0]["id"]
            db.execute("INSERT INTO space_meta VALUES(?,?,?,?)", (fid, folder, now, d.get("text") if action == "create" else None))
            return {"id": fid}
        if action == "text-compare-sources":
            return text_compare_sources(db,d)
        if action == "docx-compare-sources":
            return text_compare_sources(db,d,docx=True)
        # Never add attachment blob IDs/content to serialized chat history.
        # An explicit image-editor action may resolve only the selected message
        # slot to a currently bound, unlocked original in this owner database.
        if action=="image-device-source" and d.get("source")=="message-image":
            unavailable="The selected conversation image is unavailable. Unlock or reopen the original chat."
            thread,index,name=d.get("thread"),d.get("index"),d.get("name")
            check(set(d)=={"action","source","id","thread","index","name","includeBytes"} and
                  type(fid) is int and 0<fid<=9007199254740991 and isinstance(thread,str) and re.fullmatch(r"[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}",thread) is not None and type(index) is int and 0<=index<MAX_ATTACHMENTS and
                  isinstance(name,str) and 0<len(name)<=160 and Path(name).suffix.lower() in {".png",".jpg",".jpeg",".webp"} and
                  type(d.get("includeBytes")) is bool,unavailable)
            row=db.execute("""SELECT m.attachments FROM messages m JOIN conversations c ON c.id=m.thread_id
                WHERE m.id=? AND m.thread_id=? AND m.role='user' AND m.voice_session IS NULL AND c.mode='chat' AND c.locked=0""",
                (fid,thread)).fetchone()
            check(row is not None,unavailable)
            entries=json.loads(row[0])
            check(isinstance(entries,list) and len(entries)<=MAX_ATTACHMENTS and index<len(entries),unavailable)
            entry=entries[index]
            check(isinstance(entry,dict) and entry.get("name")==name and isinstance(entry.get("blobId"),str) and 0<len(entry["blobId"])<=64,unavailable)
            ref=entry["blobId"]
            bound=db.execute("""SELECT 1 FROM chat_file_origins o JOIN attachment_blobs b ON b.id=o.file_id
                WHERE o.source='uploaded' AND o.file_id=? AND o.thread_id=? AND o.kind='uploaded'""",(ref,thread)).fetchone()
            check(bound and not file_privacy.hidden(db,"uploaded",ref),unavailable)
            # Re-enter the exact existing private-image bounds/lock/digest path.
            # The server resolves the reference anew for every metadata check;
            # no storage identifier or extracted contents are returned.
            fid=ref
            d={"action":action,"id":fid,"source":"uploaded","includeBytes":d["includeBytes"]}
        source = d.get("source", "generated")
        check(source in ("uploaded", "generated"), "Unknown file source.")
        table = "attachment_blobs" if source == "uploaded" else "generated_files"
        check(not file_privacy.hidden(db,source,fid), "File not found. Unlock the original chat.")
        if action in {"favorite","favorite-state"}:
            check(db.execute(f"SELECT 1 FROM {table} WHERE id=?", (fid,)).fetchone(),"File no longer exists.")
            if action=="favorite-state":
                return {"favorite":bool(db.execute("SELECT 1 FROM space_favorites WHERE source=? AND id=?",(source,fid)).fetchone())}
            flag=d.get("favorite")
            check(type(flag) is bool,"Choose a favorite or remove it.")
            if flag:
                db.execute("INSERT OR IGNORE INTO space_favorites(source,id) VALUES(?,?)",(source,fid))
            else:
                db.execute("DELETE FROM space_favorites WHERE source=? AND id=?",(source,fid))
            return {"favorite":flag}
        if action == "pdf-device-source":
            # Explicitly obtain a bounded private saved PDF, or revalidate
            # its exact bytes before a reviewed local export/add-to-draft.
            # No parsing, model call, storage mutation, or new copy here.
            check(isinstance(fid,str) and 0<len(fid)<=64 and type(d.get("includeBytes")) is bool,"Choose a saved PDF.")
            cap=_device_pdf_cap()
            meta=db.execute(f"SELECT filename,length(data) FROM {table} WHERE id=?",(fid,)).fetchone()
            check(meta and Path(meta[0]).suffix.lower()==".pdf" and 0<meta[1]<=cap,"Choose an available PDF within this workspace’s file limit.")
            origin=db.execute("""SELECT c.locked FROM chat_file_origins o
                JOIN conversations c ON c.id=o.thread_id WHERE o.source=? AND o.file_id=?""",(source,fid)).fetchone()
            check(not origin or not origin[0],"Unlock the original chat before extracting text.")
            row=db.execute(f"SELECT filename,data FROM {table} WHERE id=?",(fid,)).fetchone()
            check(row and row[0]==meta[0] and len(row[1])==meta[1],"PDF changed. Choose it again.")
            name,raw=row
            result={"name":name,"size":len(raw),"sha256":hashlib.sha256(raw).hexdigest()}
            if d["includeBytes"]:result["data"]=base64.b64encode(raw).decode('ascii')
            return result
        if action == "image-device-source":
            # Read only the chosen owner-local saved image; no parsing, upload,
            # provider, or mutation. Revalidate name/size/digest before export.
            check(set(d)=={"action","id","source","includeBytes"} and isinstance(fid,str) and 0<len(fid)<=64 and type(d.get("includeBytes")) is bool,"Choose a saved image.")
            cap=_device_image_cap()
            meta=db.execute(f"SELECT filename,length(data) FROM {table} WHERE id=?",(fid,)).fetchone()
            check(meta and Path(meta[0]).suffix.lower() in {".png",".jpg",".jpeg",".webp"} and 0<meta[1]<=cap,"Choose an available PNG, JPEG or WebP within this workspace’s file limit.")
            origin=db.execute("""SELECT c.locked FROM chat_file_origins o
                JOIN conversations c ON c.id=o.thread_id WHERE o.source=? AND o.file_id=?""",(source,fid)).fetchone()
            check(not origin or not origin[0],"Unlock the original chat before editing image pixels.")
            row=db.execute(f"SELECT filename,data FROM {table} WHERE id=?",(fid,)).fetchone()
            check(row and row[0]==meta[0] and len(row[1])==meta[1],"Image changed. Choose it again.")
            name,raw=row
            result={"name":name,"size":len(raw),"sha256":hashlib.sha256(raw).hexdigest()}
            if d["includeBytes"]:result["data"]=base64.b64encode(raw).decode('ascii')
            return result
        if action == "docx-device-source":
            # Explicit owner-local known original only. Never parse, upload,
            # generate or send a document. Metadata is revalidated before use.
            unavailable = "The selected saved DOCX is unavailable or its original chat is locked."
            check(set(d)=={"action","id","source","name","includeBytes"} and
                  isinstance(fid,str) and 0<len(fid)<=64 and type(d.get("includeBytes")) is bool and
                  isinstance(d.get("name"),str) and 0<len(d["name"])<=160 and
                  Path(d["name"]).suffix.lower()==".docx",unavailable)
            cap=min(2*1024*1024,storage.REMOTE_BLOB_MAX if storage.remote_enabled() else 2*1024*1024)
            origin=db.execute("""SELECT o.thread_id,o.kind,c.id,c.locked FROM chat_file_origins o
                LEFT JOIN conversations c ON c.id=o.thread_id WHERE o.source=? AND o.file_id=?""",(source,fid)).fetchone()
            check(origin and origin[1] in ("uploaded","created") and
                  (not origin[0] or origin[2] and not origin[3]),unavailable)
            meta=db.execute(f"SELECT filename,length(data) FROM {table} WHERE id=?",(fid,)).fetchone()
            check(meta and meta[0]==d["name"] and 0<meta[1]<=cap,unavailable)
            row=db.execute(f"SELECT filename,data FROM {table} WHERE id=?",(fid,)).fetchone()
            check(row and row[0]==meta[0] and len(row[1])==meta[1],unavailable)
            name,raw=row
            result={"name":name,"size":len(raw),"sha256":hashlib.sha256(raw).hexdigest()}
            if d["includeBytes"]:result["data"]=base64.b64encode(raw).decode("ascii")
            return result

        if action == "pptx-device-source":
            # Explicit owner-local known original only. Never parse, upload,
            # generate or send a presentation. Metadata is revalidated before use.
            unavailable = "The selected saved PPTX is unavailable or its original chat is locked."
            check(set(d)=={"action","id","source","name","includeBytes"} and
                  isinstance(fid,str) and 0<len(fid)<=64 and type(d.get("includeBytes")) is bool and
                  isinstance(d.get("name"),str) and 0<len(d["name"])<=160 and
                  Path(d["name"]).suffix.lower()==".pptx",unavailable)
            cap=min(2*1024*1024,storage.REMOTE_BLOB_MAX if storage.remote_enabled() else 2*1024*1024)
            origin=db.execute("""SELECT o.thread_id,o.kind,c.id,c.locked FROM chat_file_origins o
                LEFT JOIN conversations c ON c.id=o.thread_id WHERE o.source=? AND o.file_id=?""",(source,fid)).fetchone()
            check(origin and origin[1] in ("uploaded","created") and
                  (not origin[0] or origin[2] and not origin[3]),unavailable)
            meta=db.execute(f"SELECT filename,length(data) FROM {table} WHERE id=?",(fid,)).fetchone()
            check(meta and meta[0]==d["name"] and 0<meta[1]<=cap,unavailable)
            row=db.execute(f"SELECT filename,data FROM {table} WHERE id=?",(fid,)).fetchone()
            check(row and row[0]==meta[0] and len(row[1])==meta[1],unavailable)
            name,raw=row
            result={"name":name,"size":len(raw),"sha256":hashlib.sha256(raw).hexdigest()}
            if d["includeBytes"]:result["data"]=base64.b64encode(raw).decode("ascii")
            return result

        if action == "table-device-source":
            # Read an explicitly selected saved owner file; no parser, model,
            # upload, copy or raw identifier from conversation history.
            unavailable="Choose an available saved CSV, TSV or XLSX within this workspace’s file limit."
            check(set(d)=={"action","id","source","includeBytes"} and isinstance(fid,str) and 0<len(fid)<=64 and type(d["includeBytes"]) is bool,unavailable)
            cap=_device_table_cap()
            meta=db.execute(f"SELECT filename,length(data) FROM {table} WHERE id=?",(fid,)).fetchone()
            check(meta and Path(meta[0]).suffix.lower() in {".csv",".tsv",".xlsx"} and 0<meta[1]<=cap,unavailable)
            origin=db.execute("""SELECT o.thread_id,o.kind,c.id,c.locked FROM chat_file_origins o
                LEFT JOIN conversations c ON c.id=o.thread_id WHERE o.source=? AND o.file_id=?""",(source,fid)).fetchone()
            check(not origin or (origin[1]!="pending-upload" and (not origin[0] or origin[2] and not origin[3])),
                  "The original table is unavailable or its chat is locked.")
            row=db.execute(f"SELECT filename,data FROM {table} WHERE id=?",(fid,)).fetchone()
            check(row and row[0]==meta[0] and len(row[1])==meta[1],"Table changed. Choose it again.")
            name,raw=row
            result={"name":name,"size":len(raw),"sha256":hashlib.sha256(raw).hexdigest()}
            if d["includeBytes"]:result["data"]=base64.b64encode(raw).decode("ascii")
            return result
        if action in {"edit-copy-preview","edit-copy-save"}:
            check(isinstance(fid,str) and 0<len(fid)<=64,"Choose a saved file.")
            meta=db.execute(f"SELECT filename,length(data) FROM {table} WHERE id=?",(fid,)).fetchone()
            check(meta and 0<meta[1]<=file_edits.MAX_INPUT,"Choose an available file up to 1 MiB.")
            origin=db.execute("""SELECT o.thread_id,c.locked FROM chat_file_origins o
                LEFT JOIN conversations c ON c.id=o.thread_id WHERE o.source=? AND o.file_id=?""",(source,fid)).fetchone()
            check(not origin or not origin[1],"Unlock the original chat before making an edited copy.")
            name,raw=db.execute(f"SELECT filename,data FROM {table} WHERE id=?",(fid,)).fetchone()
            fields=file_edits.edit_fields(d)
            original_folder=db.execute("SELECT folder FROM space_meta WHERE id=?",(fid,)).fetchone()
            edit_folder=(original_folder[0] if original_folder and original_folder[0] and
                         db.execute("SELECT 1 FROM space_folders WHERE name=?", (original_folder[0],)).fetchone() else "")
            result,review=file_edits.prepare(name,raw,*fields)
            digest=file_edits.token(source,fid,name,raw,*fields,result,edit_folder)
            # Short-lived account-local review receipt. Only a digest and
            # opaque IDs are retained, never the request or document content.
            # A single receipt may commit at most one copy.
            db.execute("""CREATE TABLE IF NOT EXISTS space_edit_reviews(
                token TEXT PRIMARY KEY, digest TEXT NOT NULL, expires TEXT NOT NULL,
                saved_id TEXT)""")
            db.execute("DELETE FROM space_edit_reviews WHERE expires<=?",(now,))
            if action=="edit-copy-preview":
                check(db.execute("SELECT count(*) FROM space_edit_reviews").fetchone()[0]<100,
                      "Too many recent file reviews. Wait for earlier reviews to expire.")
                token=uuid4().hex
                expires=(datetime.now(timezone.utc)+timedelta(minutes=10)).isoformat()
                db.execute("INSERT INTO space_edit_reviews VALUES(?,?,?,NULL)",(token,digest,expires))
                return {**review,"token":token,"folder":edit_folder,"expiresAt":expires}
            token=d.get("token")
            check(isinstance(token,str) and re.fullmatch("[a-f0-9]{32}",token) and d.get("confirm") is True,
                  "Review the current change before saving a copy.")
            receipt=db.execute("SELECT digest,saved_id FROM space_edit_reviews WHERE token=?",(token,)).fetchone()
            check(receipt and receipt[0]==digest,"Review expired or the original or requested change changed. Review again.")
            if receipt[1]:
                copy_id=receipt[1]
                check(not file_privacy.hidden(db,"generated",copy_id),"The saved copy is unavailable.")
                existing=db.execute("SELECT filename,mime_type,size_bytes FROM generated_files WHERE id=?",(copy_id,)).fetchone()
                check(existing,"The saved copy is unavailable. Review again to create another.")
                return {"file":{"id":copy_id,"name":existing[0],"mime":existing[1],"size":existing[2],
                                "source":"generated","url":"/api/files/"+copy_id},"alreadySaved":True}
            # Use authoritative source provenance so a chat-origin edit remains
            # protected by the same lock. The original bytes never change and
            # project links are not automatically granted to a new copy.
            mime=validate(review["name"],result)
            storage.check_blob(db,len(result))
            check(storage.retained_file_bytes(db,"generated")+len(result)<=512*1024**2,
                  "Storage limit reached.")
            item=chat._store_generated_files(db,[(review["name"],mime,result)],
                    origin_thread=origin[0] if origin else None)[0]
            db.execute("INSERT INTO space_meta VALUES(?,?,?,NULL)",(item["id"],edit_folder,now))
            db.execute("UPDATE space_edit_reviews SET saved_id=? WHERE token=?",(item["id"],token))
            return {"file":{**item,"source":"generated","url":"/api/files/"+item["id"]},"alreadySaved":False}
        row = db.execute(f"SELECT filename,data FROM {table} WHERE id=?", (fid,)).fetchone()
        check(row, "File no longer exists.")
        name, raw = row
        if action == "download":
            record_space_open(db,source,fid,now)
            return {"data": base64.b64encode(raw).decode()}
        if action == "preview":
            original = db.execute("SELECT source_text FROM space_meta WHERE id=?", (fid,)).fetchone()
            if original and original[0]:
                preview=original[0]
            elif Path(name).suffix.lower() in TEXT_EXTENSIONS:
                preview=raw[:100000].decode("utf-8-sig", "replace")
            elif Path(name).suffix.lower() == ".pdf":
                preview=_pdf_text_preview(raw)
            else:
                preview=extract_attachment(name, raw)["content"]
            record_space_open(db,source,fid,now)
            return {"text":preview,"editable":space_drafts.eligible(source,name,original is not None and original[0] is not None),
                    "privatePage":source=="generated" and bool(space_pages.page(db,fid))}
        if action == "rename":
            new = validate_filename(d["name"])
            check(Path(new).suffix.lower() == Path(name).suffix.lower(), "Keep the original file extension.")
            db.execute(f"UPDATE {table} SET filename=? WHERE id=?", (new, fid))
            existing = db.execute("SELECT folder FROM space_meta WHERE id=?", (fid,)).fetchone()
            folder = existing[0] if existing else ""
        elif action != "move":
            raise ValueError("Unknown operation.")
        db.execute("INSERT INTO space_meta VALUES(?,?,?,NULL) ON CONFLICT(id) DO UPDATE SET folder=?, modified=?",
                   (fid, folder, now, folder, now))
        return {}


def coding(chat, d):
    repo = d.get("repo", "Default")
    check(re.fullmatch(r"[a-zA-Z0-9][\w-]{0,39}", repo), "Use letters, numbers, hyphens or underscores.")
    if not storage.remote_enabled():
        return _coding(chat,d,repo,Path(chat.database).with_suffix(".projects")/repo)
    # Remote database is authoritative. Each operation materializes private
    # temporary Git state, commits a complete new revision before success,
    # and discards the scratch checkout.
    from tempfile import TemporaryDirectory
    from backend.project_storage import ProjectStore,archive,restore
    store=ProjectStore(chat.database)
    revision,raw=store.load(repo)
    with TemporaryDirectory(prefix="oxygen-project-") as directory:
        path=Path(directory)/repo
        path.mkdir(mode=0o700)
        if raw is not None:restore(raw,path)
        result=_coding(chat,d,repo,path,known_repos=sorted(set(store.list()+[repo])))
        if revision is None or d.get("action")=="save" or (d.get("action")=="command" and d.get("command")=="git commit"):
            store.save(repo,revision,archive(path))
        return result


def _coding(chat,d,repo,path,known_repos=None):
    path.mkdir(parents=True, exist_ok=True)
    check(not path.is_symlink(), "Invalid repository.")
    def git(*args):
        result = subprocess.run(["git", "-c", "core.hooksPath=" + os.devnull, "-c", "user.name=Workspace",
                                 "-c", "user.email=local@workspace.invalid", *args], cwd=path,
                                capture_output=True, timeout=5, env={"PATH": os.environ["PATH"],
                                "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull,
                                "GIT_TERMINAL_PROMPT": "0", "GIT_ALLOW_PROTOCOL": ""})
        check(not result.returncode, "Git operation failed. Check for uncommitted changes.")
        return result.stdout[:100000].decode(errors="replace")
    if not (path / ".git" / "config").exists():
        git("init", "-q")
    action = d["action"]
    name = d.get("name", "main.js")
    check(re.fullmatch(r"[a-zA-Z0-9][\w.-]{0,80}", name) and Path(name).suffix.lower() in TEXT_EXTENSIONS, "Choose a simple source filename.")
    target = path / name
    check(not target.is_symlink(), "Invalid file.")
    files = sorted(f.name for f in path.iterdir() if not f.is_symlink() and f.is_file())
    source = target.read_text("utf-8") if target.exists() else ""
    if action == "save":
        check(len(d["text"].encode()) <= 100000 and (name in files or len(files)<50), "Limit 50 files of 100 KB each.")
        target.write_text(d["text"], encoding="utf-8")
        git("add", "--intent-to-add", "--", name)
        return {"output": git("diff", "--", name), "files": sorted(set(files+[name]))}
    if action == "search":
        matches = []
        for f in files:
            for n, line in enumerate((path/f).read_text("utf-8").splitlines(), 1):
                if d["query"].casefold() in line.casefold():
                    matches.append(f"{f}:{n}: {line[:250]}")
                    if len(matches) >= 200:
                        return {"output": "\n".join(matches)}
        return {"output": "\n".join(matches) or "No matches."}
    if action == "command":
        command = d["command"]
        if command == "git commit":
            git("add", "-u")
            return {"output": git("commit", "-m", "Save workspace changes")}
        if command == "Check Python syntax":
            try:
                compile(source, name, "exec")
                return {"output": "Syntax check passed."}
            except SyntaxError as exc:
                return {"output": str(exc)}
        commands = {"git status": ["status", "--short"], "git diff": ["diff"], "git log": ["log", "-20", "--oneline"]}
        check(command in commands, "Command is not approved.")
        return {"output": git(*commands[command]) or "No changes."}
    with closing(storage.connect(chat.database)) as db, db:
        db.execute("CREATE TABLE IF NOT EXISTS code_tasks(repo TEXT, prompt TEXT, result TEXT)")
        if action == "ask":
            prompt = d["prompt"].strip()
            check(0 < len(prompt) <= 4000, "Enter a task of up to 4,000 characters.")
            answer = chat.adapter.reply([{"role":"user","content":f"File {name}:\n{source[:8000]}\nTask: {prompt}"}],
                                        instructions="Help with the code. For changes return the complete file in one fenced code block.")
            db.execute("INSERT INTO code_tasks VALUES(?,?,?)", (repo,prompt,answer))
            return {"output": answer}
        check(action == "open", "Unknown operation.")
        history = db.execute("SELECT prompt,result FROM code_tasks WHERE repo=? ORDER BY rowid DESC LIMIT 30",(repo,)).fetchall()
        return {"files": files, "text": source, "history": history, "repos": known_repos if known_repos is not None else sorted(f.name for f in path.parent.iterdir() if f.is_dir())}


def handle(handler):
    try:
        data = handler._read_json_body(36*1024*1024)
        is_code = data.get("mode") == "code"
        if is_code and data.get("action") == "ask" and getattr(handler.server, "oxygen_unified", None):
            return handler._json(403, {"error": "Hosted Coding Ask is unavailable. No source code or prompt was sent to an AI provider. Use the editor, local checks, or a reviewed connected chat."})
        # Bounded expensive file work even for small but highly compressed
        # documents. Ordinary lists, navigation and metadata remain responsive.
        heavy = is_code or data.get("action") in {"create","upload","project-file-upload","project-file-save-response",
                                                 "preview","project-file-preview","draft-save","page-create-child", "edit-copy-preview","edit-copy-save","pdf-device-source","image-device-source","table-device-source","text-compare-sources","docx-compare-sources","docx-device-source","pptx-device-source"}
        slot = getattr(handler.server,"expensive_work_slot",None) if heavy else None
        if slot is not None and not slot.acquire(blocking=False):
            return handler._json(429, {"error":"Hosted file processing is busy. Try again shortly."})
        try:
            result = coding(handler.chat, data) if is_code else space(handler.chat, data)
            handler._json(200, result)
        finally:
            if slot is not None:
                slot.release()
    except (ValueError, FileGenerationError) as exc:
        handler._json(400, {"error": str(exc)[:250]})
    except sqlite3.IntegrityError:
        handler._json(409, {"error": "Name already exists."})
    except Exception:
        handler._json(400, {"error": "Operation failed. Check the file, model or workspace configuration."})
