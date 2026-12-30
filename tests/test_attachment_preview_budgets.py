"""Ordinary, small media and spreadsheet fixtures; test budgets are lowered in-process."""
import io
import os
import unittest
from contextlib import ExitStack
from unittest.mock import Mock, patch

import cv2
import numpy as np
import openpyxl
from PIL import Image
from backend import attachments as att


def workbook():
    book = openpyxl.Workbook()
    sheet = book.active
    sheet.title = "Budget"
    sheet.append(["Item", None, "Amount"])
    sheet.append(["Lunch", None, 0])
    sheet.append(["Train", None, 8])
    second = book.create_sheet("Notes")
    second.append(["Tuesday"])
    out = io.BytesIO()
    book.save(out)
    book.close()
    return out.getvalue()


class PreviewBudgetTests(unittest.TestCase):
    def test_ordinary_workbook_preserves_rows_gaps_sheets_and_zero(self):
        raw = workbook()
        with patch.object(openpyxl, "load_workbook", wraps=openpyxl.load_workbook) as loader:
            text = att.extract_attachment("budget.xlsx", raw)["content"]
        self.assertEqual(text, "[Sheet: Budget]\nItem |  | Amount\nLunch |  | 0\nTrain |  | 8\n\n[Sheet: Notes]\nTuesday")
        self.assertEqual(loader.call_args.kwargs, {"read_only": True, "data_only": True, "keep_links": False})

    def test_tiny_configured_range_is_disclosed_and_trailing_empty_fields_removed(self):
        with patch.multiple(att, XLSX_PREVIEW_SHEETS=1, XLSX_PREVIEW_ROWS=2, XLSX_PREVIEW_COLUMNS=2):
            text = att.extract_attachment("budget.xlsx", workbook())["content"]
        self.assertEqual(text, "[Sheet: Budget]\nItem\nLunch\n"
                               "[Spreadsheet preview shows at most 1 sheets, 2 rows and 2 columns per sheet.]")

    def test_streaming_workbook_without_dimensions_discloses_preview_range(self):
        book = openpyxl.Workbook(write_only=True)
        sheet = book.create_sheet("Sales")
        sheet.append(["Monday", 1, 2])
        sheet.append(["Tuesday", 3, 4])
        buf = io.BytesIO()
        book.save(buf)
        book.close()
        with patch.multiple(att, XLSX_PREVIEW_ROWS=1, XLSX_PREVIEW_COLUMNS=2):
            text = att.extract_attachment("sales.xlsx", buf.getvalue())["content"]
        self.assertIn("Monday | 1", text)
        self.assertIn("[Spreadsheet preview shows at most", text)
        self.assertNotIn("Tuesday", text)
        self.assertNotIn(" | 2", text)

    def test_small_character_budget_stops_consuming_tokens_and_closes_workbook(self):
        book = Mock()
        visited = []
        def tokens(_):
            for token in ["Hello", " world", "Goodbye"]:
                visited.append(token)
                yield token
        with patch.object(att, "MAX_TEXT_PER_FILE", 7), \
             patch.object(openpyxl, "load_workbook", return_value=book), \
             patch.object(att, "_xlsx_preview_tokens", tokens):
            self.assertEqual(att._extract_xlsx("small.xlsx", b"fixture"), "Hello w\n[Truncated]")
        self.assertEqual(visited, ["Hello", " world"])
        book.close.assert_called_once()

    def test_hosted_ocr_budget_keeps_metadata_without_converting_and_local_still_reads(self):
        buf = io.BytesIO()
        Image.new("RGB", (10, 6), "green").save(buf, format="PNG")
        with patch.object(att, "HOSTED_OCR_PIXELS", 48), patch.object(att, "_ocr_png_bytes", return_value="GREEN") as ocr:
            with patch.dict(os.environ, {"BOT_HOSTED":"1"}), patch.object(Image.Image, "convert") as convert:
                result = att.extract_attachment("green.png", buf.getvalue())
                self.assertIn("10x6 px", result["content"])
                self.assertIn("Text extraction skipped", result["content"])
                convert.assert_not_called()
                ocr.assert_not_called()
            with patch.dict(os.environ, {"BOT_HOSTED":"0"}):
                self.assertIn("GREEN", att.extract_attachment("green.png", buf.getvalue())["content"])
                ocr.assert_called_once()

    def test_declared_and_decoded_frame_checks_use_small_budget_before_encoding(self):
        for declared_width, decoded_width, reads in [(10, 10, 0), (4, 10, 1)]:
            with self.subTest(declared_width=declared_width), ExitStack() as ctx:
                cap = Mock()
                cap.get.side_effect = lambda k: {cv2.CAP_PROP_FRAME_COUNT: 1,
                    cv2.CAP_PROP_FRAME_WIDTH: declared_width, cv2.CAP_PROP_FRAME_HEIGHT: 6,
                    cv2.CAP_PROP_FPS: 1}.get(k, 0)
                cap.read.return_value = (True, np.zeros((6, decoded_width, 3), dtype=np.uint8))
                ctx.enter_context(patch.dict(os.environ, {"BOT_HOSTED":"1"}))
                ctx.enter_context(patch.object(att, "HOSTED_OCR_PIXELS", 48))
                ctx.enter_context(patch.object(cv2, "VideoCapture", return_value=cap))
                encode = ctx.enter_context(patch.object(cv2, "imencode"))
                with self.assertRaisesRegex(att.AttachmentError, "Use a smaller video"):
                    att.extract_attachment("clip.mp4", b"fixture")
                self.assertEqual(cap.read.call_count, reads)
                encode.assert_not_called()
                cap.release.assert_called_once()
