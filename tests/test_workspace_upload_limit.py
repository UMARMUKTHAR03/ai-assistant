"""The signed-in browser cap is the existing durable/local backend cap."""
import unittest
from unittest.mock import patch
from backend.accounts import workspace_upload_limit_bytes
from backend.attachments import MAX_UPLOAD_BYTES
from backend import storage

class UploadLimit(unittest.TestCase):
    def test_exact_cap(self):
        with patch.object(storage,'remote_enabled',return_value=False):
            self.assertEqual(workspace_upload_limit_bytes(),MAX_UPLOAD_BYTES)
        with patch.object(storage,'remote_enabled',return_value=True):
            self.assertEqual(workspace_upload_limit_bytes(),storage.REMOTE_BLOB_MAX)

if __name__=='__main__':unittest.main()
