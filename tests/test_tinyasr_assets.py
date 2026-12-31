"""Default-off delivery boundary; all unit fixtures are synthetic bytes."""
from functools import partial
import hashlib
import http.client
from http.server import ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from app import Handler
from backend import tinyasr_assets as assets

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / "web" / "tinyasr"
CATALOG = assets.PREFIX + "catalog.json"
WORKER = assets.PREFIX + "worker.js"
MODEL = assets.ASSET_PREFIX + "a.tzf.gz"


class TinyASRRouteTests(TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name).resolve()
        self.payload = b"test model data"
        (self.base / "a.tzf.gz").write_bytes(self.payload)
        m = {"assets": {"a.tzf.gz": {"bytes": len(self.payload), "sha256": hashlib.sha256(self.payload).hexdigest()}}}
        self.manifest = patch.object(assets, "load_manifest", return_value=(m, b'{"test":true}', b"'use strict';"))
        self.manifest.start()
        self.addCleanup(self.manifest.stop)
        self.svc = assets.TinyASRAssets(self.base, STATIC)
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), partial(Handler, chat=None, transcriber=None))
        self.server.tinyasr_assets = self.svc
        self.thread = Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.origin = f"http://127.0.0.1:{self.server.server_port}"

    def request(self, path, method="GET", headers=None, expected_status=200):
        c = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=4)
        try:
            c.request(method, path, headers=headers or {})
            r = c.getresponse()
            data = r.read()
            self.assertEqual(r.status, expected_status)
            return r.headers, data
        finally:
            c.close()

    def test_worker_only_wasm_and_exact_origin(self):
        hdr, raw = self.request(WORKER, headers={"Cookie":"sensitive=fixture"})
        csp = hdr["Content-Security-Policy"]
        self.assertIn("script-src 'wasm-unsafe-eval'", csp)
        self.assertNotIn("'unsafe-eval'", csp)
        self.assertIn("connect-src " + self.origin + assets.ASSET_PREFIX, csp)
        self.assertIn("worker-src 'none'", csp)
        self.assertEqual(hdr["Cache-Control"], "no-store")
        self.assertIsNone(hdr["Set-Cookie"])
        self.assertIsNone(hdr["Access-Control-Allow-Origin"])
        self.assertEqual(hdr["Cross-Origin-Resource-Policy"], "same-origin")
        self.assertEqual(raw, self.svc.worker)
        normal, _ = self.request("/api/health")
        self.assertNotIn("wasm-unsafe-eval", normal["Content-Security-Policy"])

    def test_immutable_asset_bytes_and_head(self):
        hdr, data = self.request(MODEL)
        self.assertEqual(data, self.payload)
        self.assertEqual(hdr["Cache-Control"], "public, max-age=31536000, immutable")
        self.assertEqual(hdr["Content-Type"], "application/octet-stream")
        hdr, body = self.request(MODEL, "HEAD")
        self.assertEqual(body, b"")
        self.assertEqual(int(hdr["Content-Length"]), len(self.payload))
        hdr, _ = self.request(MODEL, headers={"Range":"bytes=0-1"}, expected_status=416)
        self.assertEqual(hdr["Content-Range"], f"bytes */{len(self.payload)}")
        self.assertEqual(hdr["Cache-Control"], "no-store")
        self.assertEqual(self.request(CATALOG)[1], self.svc.catalog_bytes)
        self.assertIn(b"Apache", self.request("/tinyasr/LICENSE.tinyasr")[1])
        self.assertIn(b"Silero Team", self.request("/tinyasr/LICENSE.silero")[1])

    def test_unknown_encoded_and_query_paths(self):
        for path in (
            "/tinyasr/", "/tinyasr", WORKER+"?x=1", CATALOG+"?v=1", MODEL+"?x=1",
            assets.ASSET_PREFIX+"../catalog.json", assets.ASSET_PREFIX+"%2e%2e/catalog.json",
            assets.ASSET_PREFIX+"%2Fa.tzf.gz", assets.ASSET_PREFIX+"a.tzf.gz/",
            assets.ASSET_PREFIX+"a.tzf.gz%00", assets.PREFIX+"assets/wrong/a.tzf.gz",
            assets.ASSET_PREFIX+"private.sqlite3", "/tinyasr/assets/",
        ):
            with self.subTest(path=path):
                h, _ = self.request(path, expected_status=404)
                self.assertEqual(h["Cache-Control"], "no-store")

    def test_cross_origin_and_method_boundaries(self):
        for h in ({"Host":"evil.invalid"}, {"Origin":"http://evil.invalid"}, {"Sec-Fetch-Site":"cross-site"}):
            self.request(WORKER, headers=h, expected_status=403)
        for p in (CATALOG, MODEL, WORKER, assets.PREFIX+"unknown"):
            h, _ = self.request(p, "POST", headers={"Content-Length":"99999999"}, expected_status=405)
            self.assertEqual(h["Allow"], "GET, HEAD")
        for extra in ({"Content-Length":"9"}, {"Transfer-Encoding":"chunked"}, {"Content-Encoding":"gzip"}):
            self.request(MODEL, headers=extra, expected_status=400)

    def test_hosted_config_and_local_account_configuration(self):
        self.server.oxygen_unified = SimpleNamespace(origin="https://chattpg.example")
        self.request(CATALOG, expected_status=403)
        h, _ = self.request(WORKER, headers={"Host":"chattpg.example", "Origin":"https://chattpg.example"})
        self.assertIn("connect-src https://chattpg.example" + assets.ASSET_PREFIX, h["Content-Security-Policy"])
        self.request(WORKER, headers={"Host":"chattpg.example", "Origin":"https://chattpg.example.evil"}, expected_status=403)
        self.server.oxygen_unified.origin = "https://chattpg.example;evil"
        self.request(WORKER, headers={"Host":"chattpg.example;evil"}, expected_status=403)
        self.server.oxygen_unified = None
        self.server.accounts = SimpleNamespace(origin="http://127.0.0.1:3000")
        docker_headers={"Host":"127.0.0.1:3000","Origin":"http://127.0.0.1:3000","Sec-Fetch-Site":"same-origin"}
        h, _ = self.request(WORKER, headers=docker_headers)
        self.assertIn("connect-src http://127.0.0.1:3000" + assets.ASSET_PREFIX, h["Content-Security-Policy"])
        self.request(CATALOG, headers=docker_headers)
        for changed in ({"Host":"127.0.0.1:3001"},{"Origin":"http://localhost:3000"},{"Origin":"null"},{"Sec-Fetch-Site":"same-site"}):
            self.request(WORKER, headers={**docker_headers,**changed}, expected_status=403)
        for host in ("localhost:3000","127.0.0.2:3000","127.1:3000","192.168.1.1:3000","chattpg.example"):
            self.server.accounts.origin="http://"+host
            self.request(WORKER, headers={"Host":host,"Origin":"http://"+host}, expected_status=403)
        # A public unified deployment cannot opt into HTTP, even with the loopback name.
        self.server.oxygen_unified=SimpleNamespace(origin="http://127.0.0.1:3000")
        self.request(WORKER, headers=docker_headers, expected_status=403)

    def test_disabled_and_incomplete_assets(self):
        self.assertIsNone(assets.from_env({}, STATIC))
        (self.base / "a.tzf.gz").write_bytes(b"wrong")
        self.assertIsNone(assets.from_env({"BOT_TINYASR_ASSET_DIR":str(self.base)}, STATIC))
        self.server.tinyasr_assets = None
        for path in (MODEL, CATALOG, WORKER):
            self.request(path, expected_status=404)

    def test_mutation_disables_catalog_and_cached_metadata(self):
        p = self.base / "a.tzf.gz"
        p.write_bytes(b"Z" * len(self.payload))
        # Changed bytes, even with equal size, invalidate availability.
        self.request(CATALOG, expected_status=404)
        self.request(MODEL, expected_status=404)
        self.assertFalse(self.svc.valid)

    def test_snapshot_rechecks_sha_even_if_metadata_looked_valid(self):
        p = self.base / "a.tzf.gz"
        p.write_bytes(b"Z" * len(self.payload))
        self.svc.identities[p.name] = assets._identity(p.stat())
        self.request(MODEL, expected_status=404)
        self.assertFalse(self.svc.valid)

    def test_busy_rejects_without_unbounded_queue(self):
        self.assertTrue(self.svc.download_slots.acquire(blocking=False))
        self.assertTrue(self.svc.download_slots.acquire(blocking=False))
        try:
            h, _ = self.request(MODEL, expected_status=429)
            self.assertEqual(h["Retry-After"], "2")
        finally:
            self.svc.download_slots.release()
            self.svc.download_slots.release()
        self.request(MODEL)

    def test_symlink_not_served(self):
        p = self.base / "a.tzf.gz"
        other = self.base / "other"
        other.write_bytes(self.payload)
        p.unlink()
        try:
            p.symlink_to(other)
        except OSError:
            self.skipTest("Symlink creation unavailable")
        self.request(MODEL, expected_status=404)
        self.assertIsNone(assets.from_env({"BOT_TINYASR_ASSET_DIR":str(self.base)},STATIC))


class PinnedManifestTests(TestCase):
    def test_compose_default_off(self):
        compose=(ROOT/"compose.yaml").read_text()
        self.assertIn('ports: ["127.0.0.1:3000:3000"]',compose)
        self.assertIn('BOT_ORIGIN: ${BOT_ORIGIN:-http://127.0.0.1:3000}',compose)
        self.assertIn('BOT_TINYASR_PREFETCH: "${BOT_TINYASR_PREFETCH:-0}"',compose)
        self.assertIn('BOT_TINYASR_ASSET_DIR: "${BOT_TINYASR_ASSET_DIR:-}"',compose)
        example=(ROOT/".env.example").read_text()
        self.assertIn("BOT_TINYASR_PREFETCH=0\n",example)
        self.assertIn("BOT_TINYASR_ASSET_DIR=\n",example)
        for filename in ("Dockerfile","Dockerfile.render"):
            text=(ROOT/filename).read_text()
            self.assertIn("ARG BOT_TINYASR_PREFETCH=0",text)
            self.assertIn('if [ "$BOT_TINYASR_PREFETCH" = "1" ]',text)
            self.assertNotIn("ENV BOT_TINYASR_ASSET_DIR=",text)

    def test_exact_checked_in_worker_and_catalog(self):
        manifest, _, _ = assets.load_manifest(STATIC)
        self.assertEqual(manifest["upstream"], assets.REVISION)
        self.assertEqual(len(manifest["assets"]), 40)
        self.assertIn("ta", manifest["languageToPack"])
        self.assertIn("en", manifest["languageToPack"])
        self.assertGreater(len(manifest["languageToPack"]), 75)
