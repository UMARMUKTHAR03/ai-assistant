"""Convert a single explicitly selected tabular file; no model, network or execution."""
import csv
from decimal import Decimal, InvalidOperation
import io
import json
import math
import re
import zipfile
from pathlib import PurePosixPath
from defusedxml import ElementTree as XML
import openpyxl
from openpyxl.utils.cell import coordinate_to_tuple

MAX_BYTES=2*1024*1024
MAX_ARCHIVE_BYTES=8*1024*1024
MAX_MEMBERS=128
MAX_ROWS=2000
MAX_COLS=40
MAX_CELLS=40000
MAX_STRING=2000
FORMATS={"csv":"text/csv; charset=utf-8", "tsv":"text/tab-separated-values; charset=utf-8",
         "json":"application/json", "xlsx":"application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
         "summary":"application/json"}

class TableError(ValueError): pass

def _fail(reason):
    raise TableError(reason)

def _validated_scalar(value):
    if value is None or type(value) is bool: return value
    if type(value) is str:
        if len(value)>MAX_STRING or any(ord(c)<32 and c not in "\t\n\r" for c in value):
            _fail("A cell exceeds the supported text size or contains unsupported characters.")
        return value
    if type(value) is int:
        if abs(value)>10**15: _fail("A number exceeds the supported precision.")
        return value
    if type(value) is float:
        if not math.isfinite(value) or abs(value)>10**15: _fail("A number is outside the supported finite range.")
        return value
    _fail("Only simple text, numbers, booleans and blank values are supported.")

def _validate(headers, rows):
    if not headers or len(headers)>MAX_COLS or not all(type(h) is str and h.strip() and len(h)<=MAX_STRING for h in headers):
        _fail("A unique nonempty text header is required for every column.")
    if len(set(headers))!=len(headers): _fail("Duplicate column names are unsupported.")
    if len(rows)>MAX_ROWS or (len(rows)+1)*len(headers)>MAX_CELLS: _fail("Table exceeds row, column or cell limits.")
    headers=[_validated_scalar(h) for h in headers]
    result=[]
    for row in rows:
        if len(row)!=len(headers): _fail("Rows must have the same number of columns as the header.")
        result.append([_validated_scalar(v) for v in row])
    return headers,result

def _read_csv(raw, source):
    try:
        text=raw.decode("utf-8-sig")
        reader=csv.reader(io.StringIO(text,newline=""),delimiter="," if source=="csv" else "\t",strict=True)
        header=next(reader, [])
        rows=[]
        for row in reader:
            if len(rows)>=MAX_ROWS or (len(rows)+2)*len(header)>MAX_CELLS: _fail("Table exceeds row or cell limits.")
            rows.append(row)
        return _validate(header,rows)
    except (UnicodeError,csv.Error): _fail("Use a valid UTF-8 CSV or TSV with consistent rows.")

def _unique_pairs(pairs):
    result={}
    for k,v in pairs:
        if k in result: _fail("Duplicate JSON object keys are unsupported.")
        result[k]=v
    return result

def _read_json(raw):
    try:
        value=json.loads(raw.decode("utf-8-sig"),object_pairs_hook=_unique_pairs,
                         parse_constant=lambda _: _fail("Non-finite JSON values are unsupported."))
    except (UnicodeError,ValueError,RecursionError) as exc:
        if isinstance(exc,TableError): raise
        _fail("Use a JSON array of simple record objects.")
    if not isinstance(value,list) or not value or len(value)>MAX_ROWS or not isinstance(value[0],dict):
        _fail("Use a nonempty JSON array of simple records within the row limit.")
    headers=list(value[0])
    if len(headers)>MAX_COLS or (len(value)+1)*len(headers)>MAX_CELLS: _fail("Table exceeds column or cell limits.")
    expected=set(headers)
    if any(not isinstance(record,dict) or set(record)!=expected for record in value): _fail("All JSON records must have the same columns.")
    return _validate(headers,[[rec[h] for h in headers] for rec in value])

def _check_xlsx(raw):
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            members=archive.infolist()
            if len(members)>MAX_MEMBERS or sum(m.file_size for m in members)>MAX_ARCHIVE_BYTES: _fail("Workbook archive exceeds safety limits.")
            names=set()
            for m in members:
                n=m.filename
                path=PurePosixPath(n)
                if n in names or path.is_absolute() or ".." in path.parts or "\\" in n or m.flag_bits&1 or m.file_size>MAX_ARCHIVE_BYTES:
                    _fail("Unsafe workbook archive.")
                names.add(n)
                if any(s in n.lower() for s in ("externallinks","vbaproject","activex","embeddings","connections.xml","querytables")):
                    _fail("Workbooks with macros, embedded objects or external connections are unsupported.")
                if n.endswith((".xml",".rels")):
                    root=XML.fromstring(archive.read(m),forbid_dtd=True,forbid_entities=True,forbid_external=True)
                    for el in root.iter():
                        tag=el.tag.rsplit("}",1)[-1]
                        if tag=="Relationship" and el.get("TargetMode","").casefold()=="external": _fail("External workbook relationships are unsupported.")
                        if n.startswith("xl/worksheets/") and n.endswith(".xml"):
                            if tag=="f": _fail("Formula cells are unsupported; save values in a separate copy first.")
                            if tag=="row" and int(el.get("r", "0"))>MAX_ROWS+1: _fail("Workbook row exceeds table dimensions.")
                            if tag=="c":
                                row,col=coordinate_to_tuple(el.attrib["r"])
                                if row>MAX_ROWS+1 or col>MAX_COLS: _fail("Workbook cell exceeds table dimensions.")
                            if tag=="mergeCell": _fail("Merged table cells are unsupported.")
            if not {"[Content_Types].xml","xl/workbook.xml","_rels/.rels"}<=names: _fail("Invalid .xlsx workbook.")
    except TableError: raise
    except Exception as exc: raise TableError("Invalid or unsafe .xlsx workbook.") from exc

def _read_xlsx(raw):
    _check_xlsx(raw)
    try:
        wb=openpyxl.load_workbook(io.BytesIO(raw),read_only=True,data_only=False,keep_links=False)
        try:
            if len(wb.worksheets)!=1: _fail("Choose a separate single-sheet workbook.")
            sheet=wb.worksheets[0]
            if sheet.max_row is None or sheet.max_column is None: _fail("Workbook table dimensions are unavailable.")
            if not (1<=sheet.max_row<=MAX_ROWS+1 and 1<=sheet.max_column<=MAX_COLS and sheet.max_row*sheet.max_column<=MAX_CELLS):
                _fail("Workbook table exceeds row, column or cell limits.")
            rows=[]
            for row in sheet.iter_rows():
                if any(c.data_type in ("f","e") for c in row): _fail("Formula or error cells are unsupported.")
                rows.append([c.value for c in row])
            return _validate(rows[0],rows[1:])
        finally: wb.close()
    except TableError: raise
    except Exception as exc: raise TableError("Invalid or unsupported .xlsx workbook.") from exc

def _csv_safe(value):
    if value is None: return ""
    if type(value) is bool: return "true" if value else "false"
    if type(value) is str and (value.lstrip().startswith(("=","+","-","@")) or value.startswith(("\t","\r","\n"))):
        return "'"+value
    return value

def _summary(headers, rows):
    columns=[]
    for i,name in enumerate(headers):
        values=[row[i] for row in rows]
        present=[v for v in values if v is not None and v!=""]
        numbers=[v for v in present if type(v) in (int,float)]
        item={"column":name,"nonempty":len(present),"blank":len(values)-len(present)}
        if numbers and len(numbers)==len(present):
            dec=[Decimal(str(v)) for v in numbers]
            item.update(min=str(min(dec)),max=str(max(dec)),mean=str(sum(dec)/len(dec)))
        columns.append(item)
    return {"rows":len(rows),"columns":len(headers),"column_summary":columns,
            "note":"Numeric statistics include columns containing only actual numeric values; text-like identifiers are not inferred as numbers."}

def convert_table(raw, source, target):
    if source not in {"csv","tsv","json","xlsx"} or target not in FORMATS or source==target:
        _fail("Choose different supported input and output formats.")
    if not isinstance(raw,bytes) or not 0<len(raw)<=MAX_BYTES: _fail("Choose a nonempty file up to 2 MiB.")
    headers, rows=(_read_csv(raw,source) if source in ("csv","tsv") else _read_json(raw) if source=="json" else _read_xlsx(raw))
    if target=="xlsx":
        wb=openpyxl.Workbook(); sheet=wb.active; sheet.title="Table"
        try:
            for row in [headers,*rows]:
                sheet.append(row)
                for c,value in zip(sheet[sheet.max_row],row):
                    if isinstance(value,str): c.data_type="s" # explicit literal, never formula
            output=io.BytesIO();wb.save(output);data=output.getvalue()
        finally: wb.close()
    elif target in ("csv","tsv"):
        out=io.StringIO(newline="")
        writer=csv.writer(out,delimiter="," if target=="csv" else "\t",quoting=csv.QUOTE_ALL,lineterminator="\r\n")
        for row in [headers,*rows]: writer.writerow([_csv_safe(v) for v in row])
        data=out.getvalue().encode("utf-8")
    else:
        payload=_summary(headers,rows) if target=="summary" else [dict(zip(headers,row)) for row in rows]
        data=json.dumps(payload,ensure_ascii=False,allow_nan=False,indent=2).encode("utf-8")
    if len(data)>MAX_BYTES: _fail("Converted output exceeds 2 MiB.")
    ext="json" if target=="summary" else target
    return ("table-summary.json" if target=="summary" else "converted-table."+ext, FORMATS[target], data)
