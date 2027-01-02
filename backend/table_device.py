"""Pinned public CSV parser + numeric worker; never receives a table body."""
import hashlib
import os
from pathlib import Path
from backend.tinyasr_assets import _open_asset, _identity, _request_origin, _respond, DENY_POLICY

ROOT=Path(__file__).resolve().parents[1]
WORKER=ROOT/'web/table_device_worker.js'
VENDOR=ROOT/'web/vendor/papaparse-5.7.2'
PINS={
    WORKER:(9373,'69040596480435164812f972e1516821dfd55fd7d422d3b90f41daac384fafd7'),
    VENDOR/'papaparse.min.js':(19025,'d2009fd09efaec312e3174c4b6c91ea9b6bf7896cab171de79794d535cb1910a'),
    VENDOR/'LICENSE':(1079,'99aa68e4b42758b09828a46515f70369e5463458ab7a990189f641af2b8d9b4e'),
}
PREFIX='/table-device/5.7.2-690405964804-d2009fd09efa/'
XLSX_WORKER=ROOT/'web/xlsx_device_worker.js'
SAX_VENDOR=ROOT/'web/vendor/sax-2.0.1'
XLSX_PINS={
    XLSX_WORKER:(30751,'90b35924418f1f1e9120f3b8f2946dc96021431402490fbd841d13928fdb153a'),
    SAX_VENDOR/'index.min.js':(29217,'0e27a928cb68509a1e1e4698662144dee1f8395bd5bcd9541083a0f490b27a88'),
    SAX_VENDOR/'LICENSE.md':(1552,'8a1af140fdfbf5afd3df27f7e662f989c5b963a300020dfafce42033cae9e004'),
}
XLSX_URL=PREFIX+'workbook-2.0.1-90b35924418f-0e27a928cb68.js'
SAX_LICENSE=PREFIX+'sax-2.0.1-LICENSE.md'
URL=PREFIX+'worker.js'
# New private combine worker uses the exact already-vetted Papa/notice;
# existing immutable table/XLSX response bytes and URLs are unchanged.
COMBINE_WORKER=ROOT/'web/table_combine_worker.js'
COMBINE_PINS={COMBINE_WORKER:(8953,'dfe69798bef346988d8c22e558c1d596e8b33487bccb306f3ee98e6995e9c9b3')}
COMBINE_URL=PREFIX+'combine-dfe69798bef3.js'
# Fixed generated-only values-as-text workbook; exact existing parser/reader
# assets remain unchanged, and only this new worker can create the five parts.
CONVERT_WORKER=ROOT/'web/csv_xlsx_worker.js'
CONVERT_PINS={CONVERT_WORKER:(13101,'0dc1e320f3cfb0aa3ac0249470c8bc65b21e956618d42782a60090b7c39b408b')}
CONVERT_URL=PREFIX+'csv-xlsx-2.0.1-dc96c5f3b8d5.js'
CONVERT_BUNDLE_BYTES=94821
CONVERT_BUNDLE_SHA='dc96c5f3b8d56eb78c2d6f5ad578fc72a73811b2c323faa9013d08c22a7a5d3d'

# Separate ordered line-chart worker. No prior immutable response changes.
LINE_WORKER=ROOT/'web/table_line_worker.js'
LINE_PINS={LINE_WORKER:(8164,'8bd3e93ed9839fbb7554d5892a54a0f3415d932654c02a95c60b0452fc4f5c75')}
LINE_URL=PREFIX+'line-01e9a905b6e9.js'
LINE_BUNDLE_BYTES=28278
LINE_BUNDLE_SHA='01e9a905b6e9dd13b9859d5fe6a996cda7bcea67ee9c399ed0c2133a49eac1c1'

# Separate closed private duplicate-row review, same vetted Papa + notice.
DEDUP_WORKER=ROOT/'web/table_dedup_worker.js'
DEDUP_PINS={DEDUP_WORKER:(9070,'7314a0199165217c11562cc5406f3dbc975198f3118a39a7dd9c84a910fc111d')}
DEDUP_URL=PREFIX+'dedup-ebeb71f59600.js'
DEDUP_BUNDLE_BYTES=29184
DEDUP_BUNDLE_SHA='ebeb71f596005901158ee2ede1e776f7632bb1b9c25c8ec4904fdd98d508cc3c'

# Separate closed typed literal transforms; exact existing Papa/notice and all previous pins unchanged.
TRANSFORM_WORKER=ROOT/'web/table_transform_worker.js'
TRANSFORM_PINS={TRANSFORM_WORKER:(12910,'532a2204f108b2a73213e4274f63f85ccc495542759f197173d7632b9b30309a')}
TRANSFORM_URL=PREFIX+'transform-c7ed050f3511.js'
TRANSFORM_BUNDLE_BYTES=33024
TRANSFORM_BUNDLE_SHA='c7ed050f3511abff961fc06de4e5f6562e4d848b0cc4f49c70dd0304e334af61'

# Separate calculation-only version preserves the exact deployed first-five
# transform asset for older clients; same reviewed parser and full notice.
CALCULATED_WORKER=ROOT/'web/table_calculated_worker.js'
CALCULATED_PINS={CALCULATED_WORKER:(11628,'0cf2270aa80e3856231914dc4626c2f45012330255e11b3bb2aee5f2b1f1f4b2')}
CALCULATED_URL=PREFIX+'transform-calculated-b9378fad1855.js'
CALCULATED_BUNDLE_BYTES=31742
CALCULATED_BUNDLE_SHA='b9378fad18556edc3f7d97c722f04690fcc75736199a66f2e3cc93d821dd8d61'
# Closed private exact unique-key left/inner table join; earlier assets unchanged.
JOIN_WORKER=ROOT/'web/table_join_worker.js'
JOIN_PINS={JOIN_WORKER:(10483,'a8da08478877938f3d683fb38cf17097ae655d5f80734bf22a2cda6acf4a3b18')}
JOIN_URL=PREFIX+'join-48873280d85a.js'
JOIN_BUNDLE_BYTES=30597
JOIN_BUNDLE_SHA='48873280d85aa15ce9a840b234b83f2b225e759b03d4b506e2a75668294bfd23'
# Closed direct selected-sheet CSV copy; old workbook analysis/creation unchanged.
XLSX_CSV_WORKER=ROOT/'web/xlsx_csv_worker.js'
XLSX_CSV_PINS={XLSX_CSV_WORKER:(5949,'d84fdbfb232e1833e4a1a0008aa7ea70561c036013bdae6dd2e6170072f6b12c')}
XLSX_CSV_URL=PREFIX+'xlsx-csv-2.0.1-567d46133fae.js'
XLSX_CSV_BUNDLE_BYTES=87669
XLSX_CSV_BUNDLE_SHA='567d46133fae1f2defd2460f8e20c017a2da48f8fe33c271452bc07177b3a627'

# One exact private visible inline-string cell edit-copy; all prior pins unchanged.
XLSX_CELL_WORKER=ROOT/'web/xlsx_cell_edit_worker.js'
XLSX_CELL_PINS={XLSX_CELL_WORKER:(15091,'e62a7196bdd3365c51bd4cbb2531f6cdffc0a8e3225aa5a0181f11bab102a412')}
XLSX_CELL_URL=PREFIX+'xlsx-cell-edit-2.0.1-173dd929c8bb.js'
XLSX_CELL_BUNDLE_BYTES=96811
XLSX_CELL_BUNDLE_SHA='173dd929c8bb3069e8e0ff802ac14a7ce6a89af31f9f49256abf7a79b0ce14c5'

# Separate complete exact grouped table summary. Every older tool pin is unchanged.
GROUP_WORKER=ROOT/'web/table_group_worker.js'
GROUP_PINS={GROUP_WORKER:(11311,'fd64495b134b0aee679e524278c7fdfbc60ca29cfff28489fa48b4945012037f')}
GROUP_URL=PREFIX+'group-bf7ce197c862.js'
GROUP_BUNDLE_BYTES=31425
GROUP_BUNDLE_SHA='bf7ce197c8627064bc1816685d6c4c3694d1719ea7f6192bf6e1191eec59f435'



def snapshot(path,pins=None):
    size,digest=(PINS if pins is None else pins)[path]
    opened,identity=_open_asset(path,size)
    with opened as f:
        body=f.read(size+1)
        if len(body)!=size or hashlib.sha256(body).hexdigest()!=digest or _identity(os.fstat(f.fileno()))!=identity:
            raise ValueError('Table tool integrity mismatch.')
    return body


def handle(h):
    path=h.path.partition('?')[0]
    if not (path=='/table-device' or path.startswith('/table-device/')):return False
    if h.command not in ('GET','HEAD'):
        h.close_connection=True;_respond(h,405,b'Method not allowed.',extra=(('Allow','GET, HEAD'),));return True
    if (h.headers.get_all('Content-Length') not in (None,['0']) or h.headers.get_all('Transfer-Encoding') is not None or
        h.headers.get_all('Content-Encoding') is not None):
        h.close_connection=True;_respond(h,400,b'Table tools do not receive tables.');return True
    origin=_request_origin(h)
    if not origin and not getattr(h.server,'oxygen_unified',None) and not getattr(getattr(h.server,'accounts',None),'origin',None) and h.server.server_address[0]=='127.0.0.1':
        host=h.headers.get_all('Host')
        port=h.server.server_port
        allowed=[f'127.0.0.1:{port}',f'localhost:{port}'] if port!=80 else ['127.0.0.1','localhost']
        if host and len(host)==1 and host[0] in allowed:
            candidate='http://'+host[0]
            if h.headers.get_all('Origin') in (None,[candidate]) and h.headers.get_all('Sec-Fetch-Site') in (None,['same-origin'],['none']):origin=candidate
    if not origin:_respond(h,403,b'Open ChatTPG at its own address.');return True
    if h.path not in (URL,PREFIX+'LICENSE',XLSX_URL,SAX_LICENSE,COMBINE_URL,CONVERT_URL,LINE_URL,DEDUP_URL,TRANSFORM_URL,CALCULATED_URL,JOIN_URL,XLSX_CSV_URL,XLSX_CELL_URL,GROUP_URL):
        _respond(h,404,b'On-device table tool unavailable.');return True
    try:
        license=snapshot(VENDOR/'LICENSE')
        if h.path==CONVERT_URL:
            sax_license=snapshot(SAX_VENDOR/'LICENSE.md',XLSX_PINS)
            body=(b'/*\n'+sax_license+b'\n*/\nconst DeviceSaxParser=(()=>{const exports={};\n'
                  +snapshot(SAX_VENDOR/'index.min.js',XLSX_PINS)+b'\n;return exports.parser;})();\n'
                  +snapshot(XLSX_WORKER,XLSX_PINS)+b'\n;\n/*\n'+license+b'\n*/\n'
                  +snapshot(VENDOR/'papaparse.min.js')+b'\n;\n'+snapshot(CONVERT_WORKER,CONVERT_PINS))
            if len(body)!=CONVERT_BUNDLE_BYTES or hashlib.sha256(body).hexdigest()!=CONVERT_BUNDLE_SHA:
                raise ValueError('Workbook conversion bundle integrity mismatch.')
            mime='text/javascript; charset=utf-8'
        elif h.path==XLSX_CSV_URL:
            sax_license=snapshot(SAX_VENDOR/'LICENSE.md',XLSX_PINS)
            body=(b'/*\n'+sax_license+b'\n*/\nconst DeviceSaxParser=(()=>{const exports={};\n'
                  +snapshot(SAX_VENDOR/'index.min.js',XLSX_PINS)+b'\n;return exports.parser;})();\n'
                  +snapshot(XLSX_WORKER,XLSX_PINS)+b'\n;\n/*\n'+license+b'\n*/\n'
                  +snapshot(VENDOR/'papaparse.min.js')+b'\n;\n'+snapshot(XLSX_CSV_WORKER,XLSX_CSV_PINS))
            if len(body)!=XLSX_CSV_BUNDLE_BYTES or hashlib.sha256(body).hexdigest()!=XLSX_CSV_BUNDLE_SHA:
                raise ValueError('Selected-sheet CSV bundle integrity mismatch.')
            mime='text/javascript; charset=utf-8'
        elif h.path==XLSX_CELL_URL:
            sax_license=snapshot(SAX_VENDOR/'LICENSE.md',XLSX_PINS)
            body=(b'/*\n'+sax_license+b'\n*/\nconst DeviceSaxParser=(()=>{const exports={};\n'
                  +snapshot(SAX_VENDOR/'index.min.js',XLSX_PINS)+b'\n;return exports.parser;})();\n'
                  +snapshot(XLSX_WORKER,XLSX_PINS)+b'\n;\n/*\n'+license+b'\n*/\n'
                  +snapshot(VENDOR/'papaparse.min.js')+b'\n;\n'+snapshot(XLSX_CELL_WORKER,XLSX_CELL_PINS))
            if len(body)!=XLSX_CELL_BUNDLE_BYTES or hashlib.sha256(body).hexdigest()!=XLSX_CELL_BUNDLE_SHA:
                raise ValueError('Inline-string XLSX edit bundle integrity mismatch.')
            mime='text/javascript; charset=utf-8'
        elif h.path==LINE_URL:
            body=b'/*\n'+license+b'\n*/\n'+snapshot(VENDOR/'papaparse.min.js')+b'\n;\n'+snapshot(LINE_WORKER,LINE_PINS)
            if len(body)!=LINE_BUNDLE_BYTES or hashlib.sha256(body).hexdigest()!=LINE_BUNDLE_SHA:
                raise ValueError('Line chart bundle integrity mismatch.')
            mime='text/javascript; charset=utf-8'
        elif h.path==DEDUP_URL:
            body=b'/*\n'+license+b'\n*/\n'+snapshot(VENDOR/'papaparse.min.js')+b'\n;\n'+snapshot(DEDUP_WORKER,DEDUP_PINS)
            if len(body)!=DEDUP_BUNDLE_BYTES or hashlib.sha256(body).hexdigest()!=DEDUP_BUNDLE_SHA:
                raise ValueError('Duplicate-row review bundle integrity mismatch.')
            mime='text/javascript; charset=utf-8'
        elif h.path==TRANSFORM_URL:
            body=b'/*\n'+license+b'\n*/\n'+snapshot(VENDOR/'papaparse.min.js')+b'\n;\n'+snapshot(TRANSFORM_WORKER,TRANSFORM_PINS)
            if len(body)!=TRANSFORM_BUNDLE_BYTES or hashlib.sha256(body).hexdigest()!=TRANSFORM_BUNDLE_SHA:
                raise ValueError('Table transformation bundle integrity mismatch.')
            mime='text/javascript; charset=utf-8'
        elif h.path==CALCULATED_URL:
            body=b'/*\n'+license+b'\n*/\n'+snapshot(VENDOR/'papaparse.min.js')+b'\n;\n'+snapshot(CALCULATED_WORKER,CALCULATED_PINS)
            if len(body)!=CALCULATED_BUNDLE_BYTES or hashlib.sha256(body).hexdigest()!=CALCULATED_BUNDLE_SHA:
                raise ValueError('Calculated-column bundle integrity mismatch.')
            mime='text/javascript; charset=utf-8'
        elif h.path==GROUP_URL:
            body=b'/*\n'+license+b'\n*/\n'+snapshot(VENDOR/'papaparse.min.js')+b'\n;\n'+snapshot(GROUP_WORKER,GROUP_PINS)
            if len(body)!=GROUP_BUNDLE_BYTES or hashlib.sha256(body).hexdigest()!=GROUP_BUNDLE_SHA:
                raise ValueError('Grouped table summary bundle integrity mismatch.')
            mime='text/javascript; charset=utf-8'
        elif h.path==JOIN_URL:
            body=b'/*\n'+license+b'\n*/\n'+snapshot(VENDOR/'papaparse.min.js')+b'\n;\n'+snapshot(JOIN_WORKER,JOIN_PINS)
            if len(body)!=JOIN_BUNDLE_BYTES or hashlib.sha256(body).hexdigest()!=JOIN_BUNDLE_SHA:
                raise ValueError('Table join bundle integrity mismatch.')
            mime='text/javascript; charset=utf-8'
        elif h.path==COMBINE_URL:
            body=b'/*\n'+license+b'\n*/\n'+snapshot(VENDOR/'papaparse.min.js')+b'\n;\n'+snapshot(COMBINE_WORKER,COMBINE_PINS)
            mime='text/javascript; charset=utf-8'
        elif h.path in (URL,XLSX_URL):
            # One classic worker response, verified code + full notice. No
            # imports/CDN, network, subordinate workers or dynamic execution.
            body=b'/*\n'+license+b'\n*/\n'+snapshot(VENDOR/'papaparse.min.js')+b'\n;\n'+snapshot(WORKER)
            if h.path==XLSX_URL:
                sax_license=snapshot(SAX_VENDOR/'LICENSE.md',XLSX_PINS)
                # Static classic-worker closure for the official dependency-free
                # CJS bundle. No require/import/eval, extra requests or scripts.
                workbook=(b'/*\n'+sax_license+b'\n*/\nconst DeviceSaxParser=(()=>{const exports={};\n'
                          +snapshot(SAX_VENDOR/'index.min.js',XLSX_PINS)+b'\n;return exports.parser;})();\n'
                          +snapshot(XLSX_WORKER,XLSX_PINS)+b'\n;\n')
                body=workbook+body
            mime='text/javascript; charset=utf-8'
        elif h.path==SAX_LICENSE:body=snapshot(SAX_VENDOR/'LICENSE.md',XLSX_PINS);mime='text/plain; charset=utf-8'
        else:body=license;mime='text/plain; charset=utf-8'
        _respond(h,200,body,content_type=mime,
                 policy=DENY_POLICY+"; script-src 'none'; worker-src 'none'; connect-src 'none'",
                 immutable=True)
    except (OSError,ValueError):_respond(h,503,b'On-device table worker failed integrity check.')
    return True
