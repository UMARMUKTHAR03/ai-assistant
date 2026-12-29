import io, json, unittest, zipfile
import openpyxl
from backend.table_conversion import convert_table, TableError, MAX_BYTES

class TableConversion(unittest.TestCase):
    def test_real_xlsx_and_literal_formula(self):
        name,mime,raw=convert_table(b'name,value\nA,=1+1\nB,123\n',"csv","xlsx")
        self.assertEqual(name,"converted-table.xlsx")
        wb=openpyxl.load_workbook(io.BytesIO(raw),data_only=False)
        try:
            self.assertEqual(wb.active["B2"].value,"=1+1")
            self.assertEqual(wb.active["B2"].data_type,"s")
        finally: wb.close()
        out=convert_table(raw,"xlsx","csv")[2]
        self.assertIn(b"'=1+1",out)
    def test_json_xlsx_round_trip_and_summary(self):
        fixture=[{"name":"தமிழ்","number":2},{"name":"A","number":4}]
        raw=convert_table(json.dumps(fixture).encode(),"json","xlsx")[2]
        self.assertEqual(json.loads(convert_table(raw,"xlsx","json")[2]),fixture)
        summary=json.loads(convert_table(raw,"xlsx","summary")[2])
        self.assertEqual(summary["rows"],2)
        self.assertEqual(summary["column_summary"][1]["mean"],"3")
    def test_tsv_and_injection(self):
        raw=convert_table(b"name\tvalue\nA\t  @SUM(1)\n","tsv","csv")[2]
        self.assertIn(b"'  @SUM(1)",raw)
    def test_bad_formats_and_shape(self):
        invalid=[(b"a,a\n1,2","csv","xlsx"),(b"a,b\n1","csv","xlsx"),(b'[{"a":1,"a":2}]',"json","xlsx"),(b'[{"a":{"x":1}}]',"json","xlsx"),(b"a"*(MAX_BYTES+1),"csv","xlsx"),(b'[]',"json","xlsx")]
        for raw,src,dest in invalid:
            with self.subTest(src=src):
                with self.assertRaises(TableError):convert_table(raw,src,dest)
    def test_formula_and_external_link_rejected(self):
        for kind in ("formula","link","sparse","multiple"):
            wb=openpyxl.Workbook(); sheet=wb.active
            sheet.append(["name","value"])
            if kind=="formula":sheet.append(["A","=1+1"])
            elif kind=="link":sheet["A2"]="A";sheet["A2"].hyperlink="https://example.com"
            elif kind=="sparse":sheet["A3000"]="A"
            else:wb.create_sheet("Other")
            out=io.BytesIO();wb.save(out);wb.close()
            with self.subTest(kind=kind):
                with self.assertRaises(TableError):convert_table(out.getvalue(),"xlsx","json")
    def test_archive_bomb_rejected_without_extracting(self):
        out=io.BytesIO()
        with zipfile.ZipFile(out,"w",compression=zipfile.ZIP_DEFLATED) as archive:archive.writestr("xl/workbook.xml",b"a"*(9*1024*1024))
        with self.assertRaises(TableError):convert_table(out.getvalue(),"xlsx","csv")

if __name__=="__main__":unittest.main()
