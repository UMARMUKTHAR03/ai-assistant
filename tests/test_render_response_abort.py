"""Response body write failures: only abandoned socket writes are quiet."""
import errno
import unittest
from unittest.mock import Mock

from app import Handler
from backend.guest_static import GuestStatic, MIME


class ResponseAbortTest(unittest.TestCase):
    def check(self, writer, status, handler, write):
        for failure in (BrokenPipeError(errno.EPIPE, "peer left"),
                        ConnectionResetError(errno.ECONNRESET, "peer reset")):
            handler.reset_mock()
            handler.close_connection = False
            handler.wfile.write.side_effect = failure
            writer()
            self.assertTrue(handler.close_connection)
            self.assertEqual(handler.send_response.call_count, status)
            handler.end_headers.assert_called_once()
            handler.wfile.write.assert_called_once_with(write)
        handler.reset_mock()
        handler.close_connection = False
        handler.wfile.write.side_effect = OSError(errno.EIO, "unexpected I/O")
        with self.assertRaises(OSError) as result:
            writer()
        self.assertEqual(result.exception.errno, errno.EIO)
        self.assertFalse(handler.close_connection)
        handler.wfile.write.assert_called_once_with(write)
        handler.reset_mock()
        handler.close_connection = False
        handler.wfile.write.side_effect = None
        writer()
        handler.wfile.write.assert_called_once_with(write)
        self.assertFalse(handler.close_connection)

    def test_workspace_body(self):
        h = Mock(command="GET", path="/styles.css", session_cookie=None,
                 workspace_sign_in=None, private_workspace_response=True)
        h.server.oxygen_unified = object()
        h._allows_personal_keys.return_value = False
        body = b"body{}"
        self.check(lambda: Handler._send(h, 200, body, MIME["css"]), 1, h, body)
        self.assertIn(("Cache-Control", "no-store"), [x.args for x in h.send_header.call_args_list])
        self.assertIn(("Cross-Origin-Resource-Policy", "same-origin"), [x.args for x in h.send_header.call_args_list])

    def test_guest_body(self):
        h = Mock(command="GET")
        body = b"const x=1"
        self.check(lambda: GuestStatic._finish(h, MIME["js"], body, immutable=True), 0, h, body)
        self.assertIn(("Cache-Control", "public, max-age=31536000, immutable"),
                      [x.args for x in h.send_header.call_args_list])

    def test_head_has_no_body(self):
        h = Mock(command="HEAD", path="/styles.css", session_cookie=None,
                 workspace_sign_in=None, private_workspace_response=True)
        h.server.oxygen_unified = object()
        h._allows_personal_keys.return_value = False
        Handler._send(h, 200, b"body", MIME["css"])
        GuestStatic._finish(h, MIME["css"], b"body")
        h.wfile.write.assert_not_called()


if __name__ == "__main__":
    unittest.main()
