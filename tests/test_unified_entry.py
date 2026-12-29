import http.client
import json
import sqlite3
import tempfile
import threading
import time
import unittest
import xml.etree.ElementTree as ET
from functools import partial
from pathlib import Path

from app import Chat, Handler, ThreadingHTTPServer
from backend.accounts import Accounts
from backend.firebase_native import NativeFirebaseExchange
from backend.guest_static import GuestStatic
from backend.model import MockAdapter
from backend.transcribe import TestTranscriptionAdapter, TranscriptionJobs
from backend.unified_entry import UnifiedEntry


class UnifiedEntryTest(unittest.TestCase):
    def test_before_login_existing_workspace_and_logout(self):
        origin, hostname = "https://oxygen.test", "oxygen.test"
        with tempfile.TemporaryDirectory() as tmp:
            server = ThreadingHTTPServer(("127.0.0.1", 0), partial(
                Handler, chat=None, transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
            self.addCleanup(server.server_close)
            accounts = server.accounts = Accounts(Path(tmp), lambda path: Chat(path, MockAdapter()))
            accounts.origin = origin
            threading.Thread(target=server.serve_forever, daemon=True).start()
            self.addCleanup(server.shutdown)

            def req(method, route, data=None, *, cookie=None, source=origin, csrf=True, headers=None):
                h = {"Host": hostname, **({"Origin": source} if source is not None else {}), **(headers or {})}
                if csrf:
                    h["X-Oxygen-Auth"] = "1"
                if cookie:
                    h["Cookie"] = cookie
                c = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=4)
                try:
                    if data is not None:
                        h["Content-Type"] = "application/json"
                    c.request(method, route, json.dumps(data) if data is not None else None, h)
                    result = c.getresponse()
                    return result.status, result.headers, result.read()
                finally:
                    c.close()

            profile = {"name": "Existing workspace fixture", "email": "qa@example.org",
                       "password": "temporary-fixture-password"}
            self.assertEqual(req("POST", "/auth/register", profile)[0], 200)
            with sqlite3.connect(accounts.db) as db:
                owner, = db.execute("SELECT id FROM accounts").fetchone()
            workspace = accounts.workspace(owner)
            now = int(time.time())
            claims = {"aud":"oxygen-stage", "iss":"https://securetoken.google.com/oxygen-stage",
                      "sub":"firebase-qa-uid", "email":"qa@example.org", "email_verified":True,
                      "firebase":{"sign_in_provider":"password"}, "auth_time":now, "exp":now+300}
            exchange = NativeFirebaseExchange(db=accounts.db, project="oxygen-stage",
                verifier=lambda token: claims if token == "verified-fixture" else None,
                email=profile["email"], firebase_uid=claims["sub"], owner=owner)
            exchange.initialize(accounts.db)
            exchange.prelink()
            guest = GuestStatic(Path(__file__).resolve().parents[1] / "public-preview-dist")
            server.oxygen_unified = UnifiedEntry(
                guest=guest, exchange=exchange, origin=origin,
                pages={"/auth/firebase/login": ("text/html; charset=utf-8", b"<!doctype html><title>Fixture auth</title>"),
                       "/auth/qr/approve": ("text/html; charset=utf-8", b"<!doctype html><title>Fixture QR</title>")},
            )
            status, headers, body = req("GET", "/robots.txt", csrf=False, source=None)
            self.assertEqual(status, 200)
            self.assertEqual(headers["Content-Type"], "text/plain; charset=utf-8")
            self.assertEqual(body, b"User-agent: *\nAllow: /$\nAllow: /oxygen-app$\nAllow: /oxygen-app/\nAllow: /sitemap.xml$\nDisallow: /\nSitemap: https://oxygen.test/sitemap.xml\n")
            self.assertIsNone(headers.get("Set-Cookie"))
            status, headers, head_body = req("HEAD", "/robots.txt", csrf=False, source=None)
            self.assertEqual((status, int(headers["Content-Length"]), head_body), (200, len(body), b""))
            self.assertEqual(req("GET", "/robots.txt", headers={"Host": "other.test"}, csrf=False)[0], 403)
            self.assertEqual(req("POST", "/robots.txt", {}, csrf=False)[0], 401)
            status, headers, sitemap = req("GET", "/sitemap.xml", csrf=False, source=None)
            self.assertEqual((status, headers["Content-Type"], headers["Cache-Control"]),
                             (200, "application/xml; charset=utf-8", "no-store"))
            self.assertIsNone(headers.get("Set-Cookie"))
            xml = ET.fromstring(sitemap)
            self.assertEqual([el.text for el in xml.findall(".//{http://www.sitemaps.org/schemas/sitemap/0.9}loc")],
                             [origin+"/oxygen-app/"])
            status, headers, content = req("HEAD", "/sitemap.xml", csrf=False, source=None)
            self.assertEqual((status, int(headers["Content-Length"]), content), (200,len(sitemap),b""))
            self.assertEqual(req("GET", "/sitemap.xml", headers={"Host":"other.test"}, csrf=False)[0],403)
            self.assertEqual(req("POST", "/sitemap.xml", {}, csrf=False)[0],401)
            self.assertEqual(req("GET", "/sitemap.xml?private=1", csrf=False)[0],401)
            for path in ("/auth/firebase/login", "/auth/qr/approve"):
                status, headers, _ = req("GET", path, csrf=False)
                self.assertEqual((status, headers["X-Robots-Tag"]), (200, "noindex, nofollow"))
                self.assertEqual(req("GET", path+"?token=fixture", csrf=False)[0], 403)
            status, hdr, _ = req("GET", "/")
            self.assertEqual((status, hdr["Location"]), (303, "/oxygen-app/"))
            status, headers, body = req("GET", "/oxygen-app/")
            self.assertEqual(status, 200)
            self.assertIsNone(headers.get("X-Robots-Tag"))
            self.assertIn(b"ChatTPG is an independent AI assistant project, not an OpenAI service.", body)
            self.assertEqual(body.count(b'<link rel="canonical" href="https://oxygen.test/oxygen-app/">'),1)
            self.assertEqual(headers["Cache-Control"], "no-store")
            self.assertEqual(req("GET","/oxygen-app/index.html",csrf=False)[2].count(b'rel="canonical"'),1)
            asset = "scripts/core.js"
            version = guest.versions[asset]
            self.assertIn(("./"+asset+"?v="+version).encode(),body)
            for method in ("GET","HEAD"):
                status, headers, content = req(method, "/oxygen-app/"+asset+"?v="+version, csrf=False)
                self.assertEqual((status,headers["Cache-Control"]), (200,"public, max-age=31536000, immutable"))
                self.assertEqual(content,guest.assets[asset][1] if method=="GET" else b"")
            for query,expected in (("",200),("?anything=1",200),("?v=wrong",404),("?v="+version+"&unexpected=1",404)):
                status, headers, _ = req("GET","/oxygen-app/"+asset+query,csrf=False)
                self.assertEqual((status,headers["Cache-Control"]),(expected,"no-store"))
            self.assertEqual(req("GET", "/api/session")[0], 401)
            self.assertEqual(req("GET", "/account.js")[0], 401)
            self.assertEqual(req("GET", "/api/history")[0], 401)
            doc={"Accept":"text/html,application/xhtml+xml","Sec-Fetch-Dest":"document","Sec-Fetch-Mode":"navigate"}
            status,hdr,body=req("GET","/nonexistent",headers=doc,csrf=False)
            self.assertEqual(status,404)
            self.assertIn("text/html",hdr["Content-Type"])
            self.assertIn(b"Back to ChatTPG",body)
            self.assertIn("default-src 'none'",hdr["Content-Security-Policy"])
            self.assertEqual(req("HEAD","/nonexistent",headers=doc,csrf=False)[0],404)
            for route in ("/api/history","/api/nonexistent","/api","/auth/nonexistent","/auth","/provider-auth/drive/callback","/account.js","/chat.js","/workspace","/v1/nonexistent","/unknown.css","/unknown?next=malicious","/unknown%2fapi"):
                code,headers,_=req("GET",route,headers=doc)
                self.assertEqual(code,401,(route,code))
                self.assertIn("application/json",headers["Content-Type"])
            self.assertEqual(req("GET","/nonexistent",headers=doc)[0],401)
            self.assertEqual(req("GET","/nonexistent",headers={**doc,"X-Oxygen-Future-Internal":"1"},csrf=False)[0],401)
            self.assertEqual(req("GET","/nonexistent",headers={"Accept":"application/json"})[0],401)
            self.assertEqual(req("GET","/nonexistent",headers={**doc,"X-Oxygen-Workspace-Context":"invalid"})[0],401)
            self.assertEqual(req("GET","/nonexistent",headers={**doc,"Origin":"https://other.test"},csrf=False)[0],403)
            self.assertEqual(req("GET","/nonexistent",headers={**doc,"Host":"other.test"},csrf=False)[0],403)
            self.assertEqual(req("POST","/nonexistent",{},headers=doc)[0],401)
            self.assertEqual(req("POST", "/auth/register", profile)[0], 410)
            endpoint = "/auth/firebase/session"
            data = {"idToken":"verified-fixture"}
            self.assertEqual(req("POST", endpoint, data, source="https://other.test")[0], 403)
            self.assertEqual(req("POST", endpoint, data, csrf=False)[0], 403)
            self.assertEqual(req("POST", endpoint, {"idToken":"invalid-fixture"})[0], 401)
            status, hdr, body = req("POST", endpoint, data)
            self.assertEqual((status, json.loads(body)["next"]), (200, "/"))
            self.assertIn("HttpOnly", hdr["Set-Cookie"])
            self.assertIn("Secure", hdr["Set-Cookie"])
            cookie = hdr["Set-Cookie"].split(";", 1)[0]
            status, headers, _ = req("GET", "/", cookie=cookie)
            self.assertEqual((status, headers["X-Robots-Tag"]), (200, "noindex, nofollow"))
            self.assertIn(b"Existing workspace fixture", req("GET", "/account.js", cookie=cookie)[2])
            self.assertIn(b'"passwordManagement": "sign-in-provider"', req("GET", "/account.js", cookie=cookie)[2])
            self.assertIn(b'"referenceCatalog": true', req("GET", "/account.js", cookie=cookie)[2])
            self.assertIs(accounts.workspace(owner), workspace)
            self.assertEqual(req("POST", "/auth/logout", {}, cookie=cookie)[0], 200)
            self.assertEqual(req("GET", "/", cookie=cookie)[0], 303)
