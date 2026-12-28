"""Use synthetic identifiers only; verify useful diagnostic logs without account data."""
from contextlib import redirect_stderr
from io import StringIO
import sqlite3
import unittest
from unittest.mock import Mock, patch

import app


class RequestLogPrivacyTests(unittest.TestCase):
    def test_routes_are_fixed_and_unknown_input_is_redacted(self):
        h=app.Handler.__new__(app.Handler)
        h.client_address=("private-peer-marker",123)
        h.command="GET"
        log=StringIO()
        examples=[
            ("/api/history?thread=private-query-marker","/api/history"),
            ("/api/calls/private-session-marker","/api/calls/{session}"),
            ("/api/blobs/private-blob-marker?inline=1","/api/blobs/{id}"),
            ("/api/files/private-file-id-marker","/api/files/{id}"),
            ("/provider-auth/private-oauth-marker?code=private-code-marker","Provider authorization"),
            ("/auth/qr/private-qr-marker","QR sign-in"),
            ("/__/auth/private-firebase-marker","Firebase auth helper"),
            ("/api/provider?key=private-key-marker","Provider authorization"),
            ("/api/tod-lookup-result?id=private-lookup-marker","/api/tod-lookup-result"),
            ("/chat.js?cache=private-cache-marker","/chat.js"),
            ("/unknown/private-url-marker","Unmatched route"),
        ]
        with redirect_stderr(log):
            for path, label in examples:
                h.path=path
                h.requestline="GET "+path+" HTTP/1.1"
                h.log_request(200)
                self.assertIn("GET "+label+" HTTP 200", log.getvalue())
            h.command="private-method-marker"
            h.log_request(400)
            h.log_error("code %d, message %s",400,"private-bad-request-marker")
            h.log_error("Request timed out: %r",TimeoutError("private-timeout-marker"))
        self.assertNotIn("private-",log.getvalue())
        self.assertIn("UNKNOWN Unmatched route HTTP 400",log.getvalue())
        self.assertIn("HTTP protocol error 400",log.getvalue())
        self.assertIn("HTTP request timed out",log.getvalue())

    def test_database_error_preserves_class_not_exception_message(self):
        h=app.Handler.__new__(app.Handler)
        h.client_address=("private-peer-marker",123)
        h._json=Mock()
        log=StringIO()
        with redirect_stderr(log):
            h._database_error(sqlite3.OperationalError("private-sql-marker"))
        self.assertIn("SQLite error: OperationalError",log.getvalue())
        self.assertNotIn("private-",log.getvalue())
        self.assertEqual(h._json.call_args.args[0],500)

    def test_failed_upload_and_chat_diagnostics_no_filename_or_request_id(self):
        from tests.test_accounts import HostedTests
        fixture=HostedTests()
        self.addCleanup(fixture.doCleanups)
        log=StringIO()
        request_id="a1234567-abcd-4567-abcd-0123456789ab"
        with redirect_stderr(log):
            fixture.setUp()
            fixture.signup(fixture.a,"LogFixture")
            with patch.object(app,"extract_attachment",side_effect=RuntimeError("private-parser-marker")):
                result=fixture.a.post("/api/attachments",headers={"X-File-Name":"private-filename-marker.txt"},content=b"local synthetic fixture")
            self.assertEqual(result.status_code,400)
            result=fixture.a.post("/api/chat",json={"message":"Hello","requestId":request_id})
            self.assertEqual(result.status_code,200)
        self.assertIn("POST /api/attachments HTTP 400",log.getvalue())
        self.assertIn("Attachment extraction error: RuntimeError",log.getvalue())
        self.assertIn("POST /api/chat HTTP 200",log.getvalue())
        self.assertIn("Text send reply started",log.getvalue())
        self.assertNotIn("private-",log.getvalue())
        self.assertNotIn(request_id[:8],log.getvalue())
