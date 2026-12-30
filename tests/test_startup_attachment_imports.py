"""Starting the account server must not initialize media/office parsers."""
from pathlib import Path
import subprocess
import sys
import unittest


class StartupImportTests(unittest.TestCase):
    def test_home_and_plain_text_do_not_load_optional_format_parsers(self):
        # Use a fresh interpreter: other tests legitimately import every parser.
        check = """
import sys
before = set(sys.modules)
import app
from backend.attachments import extract_attachment
assert extract_attachment('note.txt', b'hello')['content'] == 'hello'
parsers = {'cv2', 'numpy', 'docx', 'pptx', 'pypdf', 'openpyxl'}
assert not (parsers & (set(sys.modules) - before)), sorted(parsers & (set(sys.modules) - before))
"""
        subprocess.run([sys.executable, '-c', check], cwd=Path(__file__).resolve().parents[1],
                       check=True, timeout=30)
