"""CI browser diagnostic safety and bounded log classification fixtures."""
import io
from contextlib import redirect_stdout
import unittest
from scripts import hosted_browser_diagnostics as diag


class HostedBrowserDiagnosticsTests(unittest.TestCase):
    def classify(self, raw):
        out = io.StringIO()
        with redirect_stdout(out):
            diag.classify_log(io.BytesIO(raw))
        return out.getvalue()

    def test_known_sandbox_failure_does_not_echo_raw_output(self):
        raw = (b"pw:browser <launching> /private/path/chromium https://secret.example/ "
               b"PASSWORD=do-not-log\n"
               b"pw:browser <launched> pid=123\n"
               b"pid=123 [err] Failed to move to new namespace: PID namespaces supported, "
               b"Network namespace supported, but failed: errno = Operation not permitted; private-token\n"
               b"pw:browser <process did exit: exitCode=null, signal=SIGTRAP>\n"
               b"Browser worker stopped (TargetClosedError)\n"
               b"ValueError: Chromium is unavailable. Check installation or retry later.\n")
        text = self.classify(raw)
        self.assertIn("namespace setup failed", text)
        self.assertIn("operation not permitted", text)
        self.assertIn("TargetClosedError", text)
        self.assertIn("terminated by signal", text)
        for secret in ("/private/path", "https://secret", "PASSWORD", "do-not-log", "private-token", "pid=123"):
            self.assertNotIn(secret, text)
        self.assertIn("raw output suppressed", text)

    def test_suid_and_dependency_signatures(self):
        text = self.classify(b"The SUID sandbox helper binary was found, but is not configured correctly. "
                             b"Please make sure private path is owned by root and has mode 4755\n"
                             b"chromium: error while loading shared libraries: libmissing.so: cannot open shared object file\n")
        self.assertIn("SUID sandbox helper configuration failed", text)
        self.assertIn("shared-library load failure", text)
        self.assertNotIn("private path", text)
        self.assertNotIn("libmissing.so", text)

    def test_unknown_and_oversized_output_not_echoed(self):
        text = self.classify(b"CONFIDENTIAL=unknown\n" + b"sensitive" * 260_000)
        self.assertIn("no recognized diagnostic signatures", text)
        self.assertIn("inspection cap reached", text)
        self.assertNotIn("CONFIDENTIAL", text)
        self.assertNotIn("sensitive", text)

    def test_numeric_facts_are_allowlisted(self):
        self.assertEqual(diag.numeric("512"), "512")
        self.assertEqual(diag.numeric("max"), "max")
        self.assertEqual(diag.numeric("token=private"), "unavailable")
        self.assertEqual(diag.selected_fields("Seccomp:\t2\nNoNewPrivs: 1\nSecret: 42\noom_kill 0\n",
                         {"Seccomp", "NoNewPrivs", "oom_kill"}),
                         {"Seccomp": "2", "NoNewPrivs": "1", "oom_kill": "0"})


if __name__ == "__main__":
    unittest.main()
