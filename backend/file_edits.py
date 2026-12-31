"""Bounded literal edits to a private copy of the selected file.

No provider/model, arbitrary XML paths, command execution, document renderer or
Office application. Preserve the byte contents of unrelated package members
rather than round-tripping through a general Office converter.
"""
import csv
import hashlib
import io
from itertools import zip_longest
import json
import re
import zipfile
from pathlib import Path
from xml.parsers import expat
from xml.sax.saxutils import escape
from urllib.parse import unquote
import posixpath
import unicodedata

from defusedxml import ElementTree as SafeXML
from defusedxml.common import DefusedXmlException
from backend.attachments import validate_archive, validate_filename

MAX_INPUT = 1024 * 1024
MAX_EXPANDED = 12 * 1024 * 1024
MAX_PART = 2 * 1024 * 1024
MAX_MEMBERS = 400
MAX_FIND = 500
MAX_REPLACE = 1200
MAX_XML_NODES = 25_000
MAX_CSV_ROWS = 20_000
MAX_CSV_COLUMNS = 2_048
MAX_CSV_CELLS = 100_000
TEXT = {".txt", ".md", ".csv", ".tsv", ".json"}
OFFICE = {".docx", ".xlsx", ".pptx"}
SUPPORTED = TEXT | OFFICE
W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main|"
A = "http://schemas.openxmlformats.org/drawingml/2006/main|"
S = "http://schemas.openxmlformats.org/spreadsheetml/2006/main|"
R = "{http://schemas.openxmlformats.org/package/2006/relationships}"
XML_SPACE = "http://www.w3.org/XML/1998/namespace|space"
BAD = re.compile(r"(?:vbaProject|vbaData|active[Xx]|macroSheet|customUI|embeddings/|oleObject|_xmlsignatures/|externalLinks/|connections\.xml|queryTables/)", re.I)
UNSAFE_XML = re.compile(br"<!\s*(?:DOCTYPE|ENTITY)", re.I)
NUMERIC = re.compile(r"-?(?:0|[1-9][0-9]{0,14})(?:\.[0-9]{1,10})?")
ACTIVE_FORMULA = re.compile(r"\[|\||\b(?:WEBSERVICE|HYPERLINK|RTD|DDE|IMAGE|CUBE[A-Z]*|CALL|REGISTER\.ID|EXEC|SQL\.REQUEST|STOCKHISTORY|FILTERXML|INDIRECT|PY|EVALUATE|REGISTER|RUN|SET\.NAME|SET\.VALUE)\s*\(",re.I)
ACTIVE_REL = re.compile(r"vba|macro|activeX|oleObject|embeddedPackage|externalLink|attachedTemplate|queryTable|connections|digital-signature|/(?:package|aFChunk|altChunk|control|controlProp|embeddedObject|model3d|customUI)$",re.I)


def require(ok, message):
    if not ok:
        raise ValueError(message)


def input_text(value, maximum, *, empty=False):
    require(isinstance(value, str) and (empty or bool(value)) and len(value) <= maximum,
            "Enter a bounded exact text value.")
    require(all(c in "\n\r\t" or (ord(c) >= 32 and not 0xD800 <= ord(c) <= 0xDFFF and ord(c) not in (0xFFFE, 0xFFFF)) for c in value),
            "Unsupported text characters.")
    return value


_QUOTED = r'"(?:[^"\\\x00-\x1f]|\\["\\/bfnrt]|\\u[0-9a-fA-F]{4})*"'
_REQUEST = re.compile(
    r"\s*(?:in\s+(?P<where>"+_QUOTED+r")\s*[, :]\s*)?"
    r"replace\s+(?P<old>"+_QUOTED+r")\s+with\s+(?P<new>"+_QUOTED+r")\s*[.!]?\s*",
    re.IGNORECASE,
)


def edit_fields(payload):
    """Accept one explicit literal instruction or exact fields, not arbitrary AI actions."""
    if "request" not in payload:
        return (payload.get("find"), payload.get("replace"), payload.get("location",""))
    require(not any(key in payload for key in ("find","replace","location")),
            "Use either a quoted edit request or exact fields, not both.")
    request=input_text(payload.get("request"),2200)
    match=_REQUEST.fullmatch(request)
    require(match is not None,
            'Use Replace "old text" with "new text", or In "Sheet!A2", replace "10" with "20". General rewrites are not performed.')
    try:
        return (json.loads(match["old"]),json.loads(match["new"]),
                json.loads(match["where"]) if match["where"] else "")
    except (ValueError,TypeError):
        raise ValueError("Enter valid quoted literal text.") from None


def unique_occurrence(text,old):
    first=text.find(old)
    return first>=0 and text.find(old,first+1)<0


def supported(name):
    return Path(name).suffix.lower() in SUPPORTED


def copy_name(name):
    path = Path(validate_filename(name))
    return validate_filename(path.stem[:125] + " (edited copy)" + path.suffix)


def safe_xml(raw):
    require(len(raw) <= MAX_PART and not UNSAFE_XML.search(raw), "Unsafe or oversized Office XML.")
    try:
        raw.decode("utf-8-sig")  # no alternate encodings or embedded null bytes
        require(b"\x00" not in raw, "Unsupported Office XML encoding.")
        encoding=re.match(br"""^(?:\xef\xbb\xbf)?<\?xml[^>]{0,500}encoding\s*=\s*(['"])([^'"]+)\1""",raw,re.I)
        require(encoding is None or encoding.group(2).lower() in (b"utf-8",b"utf8"),
                "Unsupported Office XML encoding.")
        parser=expat.ParserCreate(namespace_separator="|")
        depth=count=0
        def start(*args):
            nonlocal depth,count
            depth+=1;count+=1
            require(depth<=64 and count<=MAX_XML_NODES,"Office XML complexity exceeds the edit budget.")
        def end(*args):
            nonlocal depth
            depth-=1
        def forbid(*args):
            raise ValueError("Unsafe Office XML declaration.")
        def declaration(version,encoding,standalone):
            require(encoding is None or encoding.lower() in ("utf-8","utf8"),"Unsupported Office XML encoding.")
        parser.StartElementHandler=start;parser.EndElementHandler=end;parser.XmlDeclHandler=declaration
        parser.StartDoctypeDeclHandler=forbid;parser.ExternalEntityRefHandler=forbid
        parser.Parse(raw,True)
        return SafeXML.fromstring(raw, forbid_dtd=True, forbid_entities=True, forbid_external=True)
    except (UnicodeError, SafeXML.ParseError, expat.ExpatError, DefusedXmlException, ValueError):
        raise ValueError("Unsupported or invalid Office XML.") from None


def _package(raw, suffix):
    validate_archive(raw, suffix)
    archive = zipfile.ZipFile(io.BytesIO(raw))
    try:
        members = archive.infolist()
        require(len(members) <= MAX_MEMBERS and sum(i.file_size for i in members) <= MAX_EXPANDED,
                "Office edit exceeds the expanded document budget.")
        names={item.filename for item in members}
        data = {}
        for item in members:
            require(not BAD.search(item.filename) and item.file_size <= MAX_PART and
                    item.compress_type in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED) and not item.is_dir(),
                    "Unsupported active, embedded, signed or oversized Office content.")
            # Read all members once; CRC and lengths checked by zipfile.
            body = archive.read(item)
            require(len(body) == item.file_size, "Invalid Office member size.")
            # A nested ZIP/OLE package is unsupported regardless of filename,
            # declared content type or whether its relationship looks ordinary.
            require(not body.startswith((b"PK\x03\x04",b"PK\x05\x06",b"PK\x07\x08",b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1")),
                    "Embedded Office/archive objects are unsupported.")
            data[item.filename] = body
            if item.filename.lower().endswith(".rels"):
                rels = safe_xml(body)
                require(rels.tag == R + "Relationships", "Invalid Office relationships.")
                for rel in rels:
                    require(not ACTIVE_REL.search(rel.get("Type","")),"Unsupported active Office relationship.")
                    if rel.get("TargetMode", "Internal").lower() == "internal":
                        target=unquote(rel.get("Target",""))
                        require(not any(c in target for c in "\\:\x00") and not target.startswith("//"),
                                "Office document contains unsupported external resources.")
                        parent=posixpath.dirname(posixpath.dirname(item.filename))
                        path=posixpath.normpath(target.lstrip("/") if target.startswith("/") else posixpath.join(parent,target))
                        require(not path.startswith("../") and path not in (".","..") and path in names,
                                "Unsupported Office relationship target.")
                    else:
                        # Preserve ordinary web/email hyperlinks without fetching
                        # or rendering them. External templates/data/resources fail.
                        target = rel.get("Target", "")
                        require(rel.get("Type", "").endswith("/hyperlink") and
                                target.lower().startswith(("https://", "http://", "mailto:")),
                                "Office document contains unsupported external resources.")
            elif item.filename.lower().endswith((".xml", ".vml")):
                root = safe_xml(body)
                if item.filename == "[Content_Types].xml":
                    require(all(not re.search(r"macroenabled|vba|activex|oleobject|digital-signature", node.get("ContentType", ""), re.I)
                                for node in root), "Unsupported active or signed Office document.")
                elif suffix==".xlsx":
                    for node in root.iter():
                        if node.tag.rsplit("}",1)[-1] in {"f","formula","formula1","formula2","definedName"}:
                            require(not ACTIVE_FORMULA.search("".join(node.itertext())),
                                    "Workbook contains unsupported external or active formula references.")
                elif suffix==".docx" and item.filename.startswith("word/"):
                    for node in root.iter():
                        if node.tag in {"{"+W[:-1]+"}fldChar","{"+W[:-1]+"}fldSimple","{"+W[:-1]+"}instrText"}:
                            raise ValueError("Complex or embedded Word fields are unsupported for reviewed edits.")
        expected={".docx":"word/document.xml",".xlsx":"xl/workbook.xml",".pptx":"ppt/presentation.xml"}[suffix]
        rels=safe_xml(data.get("_rels/.rels",b""))
        targets=[r.get("Target","").lstrip("/") for r in rels if r.get("Type","").endswith("/officeDocument")]
        require(targets==[expected] and expected in data,"Unsupported Office main document layout.")
        return data
    finally:
        archive.close()


def _tag_end(raw, start):
    quote = None
    for i in range(start, min(len(raw), start + 4096)):
        ch = raw[i]
        if quote is not None:
            if ch == quote:
                quote = None
        elif ch in (34, 39):
            quote = ch
        elif ch == 62:
            return i + 1
    raise ValueError("Unsupported Office tag.")


def nodes(raw, names):
    """Locate plain XML text spans using a namespace-aware parser and byte offsets.

    Spans only have character data; comments, nested nodes, CDATA and custom
    entity declarations cannot become edit targets. We never serialize the tree
    (including namespace declarations or unknown extension elements).
    """
    safe_xml(raw)
    parser = expat.ParserCreate(namespace_separator="|")
    stack, result = [], []
    def start(tag, attrs):
        require(len(stack) < 64, "Office XML tree is too deeply nested.")
        pos = parser.CurrentByteIndex
        stack.append({"tag": tag, "attrs": attrs, "start": pos, "text": [],
                      "nested": False})
        if len(stack) > 1:
            stack[-2]["nested"] = True
    def chars(value):
        if stack and stack[-1]["tag"] in names:
            stack[-1]["text"].append(value)
    def end(tag):
        frame = stack.pop()
        if tag not in names or frame["nested"]:
            return
        begin = _tag_end(raw, frame["start"])
        finish = parser.CurrentByteIndex
        if begin > finish or b"<" in raw[begin:finish]:
            return
        require(len(result) < 12000, "Too many editable Office text fields.")
        result.append({"tag":tag, "begin":begin, "end":finish, "text":"".join(frame["text"]),
                       "attrs":frame["attrs"], "ancestors": tuple((p["tag"], p["attrs"]) for p in stack)})
    def refuse(*args):
        raise ValueError("Office XML declarations are unsupported.")
    parser.StartDoctypeDeclHandler = refuse
    parser.ExternalEntityRefHandler = refuse
    parser.StartElementHandler, parser.EndElementHandler, parser.CharacterDataHandler = start, end, chars
    parser.Parse(raw, True)
    return result


def _sheet_parts(data):
    """Map standard worksheet paths to actual names, not provider input paths."""
    book = safe_xml(data.get("xl/workbook.xml", b""))
    rels = safe_xml(data.get("xl/_rels/workbook.xml.rels", b""))
    paths = {}
    for link in rels:
        if not link.get("Type","").endswith("/worksheet"):
            continue
        target = link.get("Target","")
        path = target.lstrip("/") if target.startswith("/") else posixpath.normpath(posixpath.join("xl",target))
        require(re.fullmatch(r"xl/worksheets/sheet[0-9]+\.xml", path) and path in data,
                "Unsupported worksheet layout.")
        paths[link.get("Id")] = path
    out = {}
    for sheet in book.iter("{" + S[:-1] + "}sheet"):
        key = sheet.get("{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id")
        if key in paths:
            require(paths[key] not in out, "Ambiguous worksheet.")
            out[paths[key]] = sheet.get("name","")
    return out


def _xlsx_matches(data, old, new, location):
    parts = _sheet_parts(data)
    shared = data.get("xl/sharedStrings.xml")
    shared_nodes = []
    if shared is not None:
        # For simple shared strings build a per-index text node map. Rich text
        # split over multiple runs is intentionally unsupported.
        root = safe_xml(shared)
        all_nodes = nodes(shared, {S+"t"})
        cursor = 0
        for si in root.findall("{" + S[:-1] + "}si"):
            count = len(list(si.iter("{" + S[:-1] + "}t")))
            vals = all_nodes[cursor:cursor+count]
            require(len(vals)==count, "Unsupported spreadsheet shared string.")
            shared_nodes.append(vals[0] if count==1 else None)
            cursor += count
        require(cursor==len(all_nodes), "Unsupported spreadsheet shared string layout.")
    refs = {}
    for path, title in parts.items():
        for n in nodes(data[path], {S+"v"}):
            cell = next((attrs for tag,attrs in reversed(n["ancestors"]) if tag==S+"c"),None)
            if cell and cell.get("t")=="s" and n["text"].isdigit():
                i=int(n["text"])
                refs[i]=refs.get(i,0)+1
    matches=[]
    for path,title in parts.items():
        sheet = safe_xml(data[path])
        ns = "{"+S[:-1]+"}"
        invalid={c.get("r") for c in sheet.iter(ns+"c") if c.find(ns+"f") is not None}
        for n in nodes(data[path], {S+"t",S+"v"}):
            cell = next((attrs for tag, attrs in reversed(n["ancestors"]) if tag==S+"c"),None)
            if cell is None:
                continue
            cell_ref=cell.get("r","")
            loc=title+"!"+cell_ref
            if location and location!=loc:
                continue
            if cell_ref in invalid:
                continue
            kind=cell.get("t","n")
            if kind=="inlineStr" and n["tag"]==S+"t" and n["text"]==old:
                matches.append((path,n,loc,"text"))
            elif kind=="n" and n["tag"]==S+"v" and n["text"]==old:
                require(NUMERIC.fullmatch(new) is not None,"Enter a plain numeric replacement; formulas are not supported.")
                matches.append((path,n,loc,"number"))
            elif kind=="s" and n["tag"]==S+"v" and n["text"].isdigit():
                i=int(n["text"])
                if i<len(shared_nodes) and shared_nodes[i] and shared_nodes[i]["text"]==old:
                    require(refs.get(i)==1,"This shared string is used by several cells. Choose an unshared text cell instead.")
                    matches.append(("xl/sharedStrings.xml",shared_nodes[i],loc,"text"))
    return matches


def _slide_parts(data):
    rels=safe_xml(data.get("ppt/_rels/presentation.xml.rels",b""))
    deck=safe_xml(data.get("ppt/presentation.xml",b""))
    paths={}
    for link in rels:
        if not link.get("Type","").endswith("/slide"):continue
        target=link.get("Target","")
        path=target.lstrip("/") if target.startswith("/") else posixpath.normpath(posixpath.join("ppt",target))
        require(re.fullmatch(r"ppt/slides/slide[0-9]+\.xml",path) and path in data,"Unsupported slide layout.")
        paths[link.get("Id")]=path
    names={}
    for index,slide in enumerate(deck.iter("{http://schemas.openxmlformats.org/presentationml/2006/main}sldId"),1):
        key=slide.get("{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id")
        require(key in paths and paths[key] not in names,"Unsupported or ambiguous slide relationship.")
        names[paths[key]]="Slide "+str(index)
    require(bool(names),"No editable presentation slide found.")
    return names


def office_copy(raw, suffix, old, new, location):
    require(not any(c in old+new for c in "\n\r\t"),"Office edits must fit in one plain text field.")
    data=_package(raw,suffix)
    if suffix==".xlsx":
        matches=_xlsx_matches(data,old,new,location)
    else:
        require(not location,"A cell address applies only to spreadsheets.")
        paths={"word/document.xml":"Word document body"} if suffix==".docx" else _slide_parts(data)
        tag=W+"t" if suffix==".docx" else A+"t"
        matches=[]
        for path, description in paths.items():
            for n in nodes(data[path],{tag}):
                if old not in n["text"]:
                    continue
                # Refuse changes to fields, tracked revisions, content controls
                # and nested drawing text. Hyperlink targets are never edited.
                blocked={W+x for x in ("fldSimple","ins","del","sdt","instrText","txbxContent")} | {A+"fld"}
                if any(t in blocked for t,_ in n["ancestors"]):
                    continue
                require(unique_occurrence(n["text"],old),"More than one matching phrase in a field. Use longer exact text.")
                matches.append((path,n,description,"text"))
    require(len(matches)==1,"No unique supported match found. Use exact text in a single field or specify a sheet!cell.")
    path,n,loc,kind=matches[0]
    updated=n["text"].replace(old,new,1)
    require(len(n["text"])<=8192 and len(updated)<=8192,"Edited text field is too long.")
    if kind=="text" and n["attrs"].get(XML_SPACE)!="preserve":
        require(updated==updated.strip() or updated[:1]==n["text"][:1] and updated[-1:]==n["text"][-1:],
                "This change needs whitespace-format changes; use an Office editor instead.")
    replacement=escape(updated).encode("utf-8")
    data[path]=data[path][:n["begin"]]+replacement+data[path][n["end"]:]
    safe_xml(data[path])
    output=io.BytesIO()
    with zipfile.ZipFile(output,"w",compression=zipfile.ZIP_DEFLATED,compresslevel=5) as archive:
        for name, body in data.items():
            archive.writestr(zipfile.ZipInfo(name),body,compress_type=zipfile.ZIP_DEFLATED,compresslevel=5)
    result=output.getvalue()
    require(len(result)<=MAX_INPUT,"Copy exceeds the 1 MiB edit budget.")
    validate_archive(result,suffix)
    return result,loc,n["text"],updated


def text_copy(raw,suffix,old,new,location):
    require(not location,"A cell address applies only to spreadsheets.")
    try:
        value=raw.decode("utf-8-sig")
    except UnicodeError:
        raise ValueError("Use UTF-8 text.") from None
    require(unique_occurrence(value,old),"No unique exact text found. Use a longer passage.")
    changed=value.replace(old,new,1)
    if suffix==".json":
        # Keep the edit literal, but insist that the output is parseable JSON.
        try:
            def pairs(items):
                result={}
                for key,val in items:
                    if key in result:raise ValueError("Duplicate JSON key.")
                    result[key]=val
                return result
            def reject(_):
                raise ValueError("Invalid JSON number.")
            json.loads(changed,object_pairs_hook=pairs,parse_constant=reject)
        except (ValueError,RecursionError):
            raise ValueError("The replacement does not produce valid JSON.") from None
    if suffix in {".csv",".tsv"}:
        delimiter="," if suffix==".csv" else "\t"
        try:
            # Never materialize both tables. Even a small LF-only file could
            # create hundreds of thousands of empty Python list objects.
            sentinel=object();cells=0
            before=csv.reader(io.StringIO(value),delimiter=delimiter,strict=True)
            after=csv.reader(io.StringIO(changed),delimiter=delimiter,strict=True)
            for row_number,(original_row,row) in enumerate(zip_longest(before,after,fillvalue=sentinel),1):
                require(original_row is not sentinel and row is not sentinel and len(original_row)==len(row),
                        "This edit would change table structure; use a spreadsheet editor.")
                cells+=len(row)
                require(row_number<=MAX_CSV_ROWS and len(row)<=MAX_CSV_COLUMNS and cells<=MAX_CSV_CELLS,
                        "Table exceeds the reviewed edit row or cell budget.")
                for cell in row:
                    require(all(c in "\t\r\n" or (ord(c)>=32 and not 127<=ord(c)<=159) for c in cell),
                            "This table contains unsupported control characters.")
                    # Spreadsheet importers may normalize invisible prefixes.
                    # Skip whitespace/format characters once without repeatedly
                    # slicing the entire cell. Preserve legitimate Unicode
                    # formatting inside text; only test formula-like prefixes.
                    index=0
                    while index<len(cell) and (cell[index].isspace() or unicodedata.category(cell[index])=="Cf"):
                        index+=1
                    if index<len(cell) and cell[index] in "=+@-":
                        require(NUMERIC.fullmatch(cell[index:]) is not None,
                                "This table contains unsupported formula-like cells.")
        except csv.Error:
            raise ValueError("The replacement does not produce valid table data.") from None
    result=(b"\xef\xbb\xbf" if raw.startswith(b"\xef\xbb\xbf") else b"")+changed.encode("utf-8")
    require(len(result)<=MAX_INPUT,"Copy exceeds the 1 MiB edit budget.")
    return result,"Text file",old,new


def prepare(name,raw,find,replace,location=""):
    suffix=Path(name).suffix.lower()
    require(suffix in SUPPORTED,"This format cannot be edited in place. Download the original or create a new document.")
    require(0<len(raw)<=MAX_INPUT,"Edit files up to 1 MiB.")
    old=input_text(find,MAX_FIND)
    new=input_text(replace,MAX_REPLACE,empty=True)
    loc=input_text(location,120,empty=True)
    require(old!=new,"Enter a different replacement.")
    result,where,before,after=(office_copy(raw,suffix,old,new,loc) if suffix in OFFICE
                               else text_copy(raw,suffix,old,new,loc))
    return result,{"location":where,"before":before,"after":after,"name":copy_name(name)}


def token(source,fid,name,raw,find,replace,location,output,folder=""):
    """Bind the review to this exact input and deterministic operation."""
    values=[source,fid,name,hashlib.sha256(raw).hexdigest(),find,replace,location,folder,
            hashlib.sha256(output).hexdigest()]
    return hashlib.sha256(json.dumps(values,ensure_ascii=False,separators=(",",":")).encode()).hexdigest()
