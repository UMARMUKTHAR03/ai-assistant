"""Opt-in, same-host entry point. Native account routes stay default-off."""
from contextlib import closing
from html import escape
from http.cookies import CookieError, SimpleCookie
import json
import re
import sqlite3
import time
from urllib.parse import urlsplit

from backend import storage
from backend.guest_static import GuestStatic, PREFIX, guest_path, guest_document
from backend.accounts import digest
from backend.verification_mail import MailRateLimited
from backend.signup_provisioning import NeedsOnboarding,InvalidOnboarding
from backend.firebase_native import FirebaseExchangeDenied, FirebaseExchangeUnavailable


def auth_art_pages(login_folder):
    """Serve only the three bundled provider marks. No tracking/CDN dependency."""
    return {"/auth/firebase/art/"+name: ("image/png", (login_folder/"provider-art"/name).read_bytes())
            for name in ("google-g.png", "apple-black.png", "apple-white.png")}


class UnifiedEntry:
    def __init__(self, *, guest, exchange, origin, guest_api=None, pages=None, verification_mail=None, signup_exchange=None,qr=None,google_helpers=None,auth0_email=None):
        parsed = urlsplit(origin)
        if (parsed.scheme != "https" or not parsed.hostname or parsed.username
                or parsed.password or parsed.path or parsed.query or parsed.fragment):
            raise ValueError("Set the exact HTTPS ChatTPG origin.")
        self.host, self.origin, self.guest, self.exchange = parsed.netloc, origin, guest, exchange
        if isinstance(guest, GuestStatic):
            guest.set_public_origin(origin)
        self.guest_api, self.pages = guest_api, pages
        if guest_api is not None:
            guest_api.preview_only = True
            # The older workspace dictation bridge reserved the anonymous
            # guest pool without current owner/public subset checks. Only the
            # reviewed authenticated speech routes may now use that pool.
            guest_api.workspace_dictation = False
        self.verification_mail = verification_mail
        self.signup_exchange = signup_exchange
        self.qr = qr
        self.google_helpers = google_helpers
        self.auth0_email = auth0_email
        if signup_exchange is not None:
            guest.enable_signup()

    def handle(self, h):
        # Serve this exact public document before account/session gates. The
        # policy is advisory only: authentication remains enforced separately.
        if h.path in ("/robots.txt", "/sitemap.xml") and h.command in ("GET", "HEAD"):
            if h.headers.get_all("Host") != [self.host]:
                h._json(403, {"error": "Open ChatTPG at its own address."})
                return True
            if h.path == "/robots.txt":
                body = ("User-agent: *\nAllow: /$\nAllow: /chattpg$\nAllow: /chattpg/\n"
                        "Allow: /oxygen-app$\nAllow: /oxygen-app/\nAllow: /sitemap.xml$\nDisallow: /\n"
                        "Sitemap: " + self.origin + "/sitemap.xml\n").encode("utf-8")
                h._send(200, body, "text/plain; charset=utf-8")
            else:
                # Only the public canonical document is listed, never account,
                # auth, QR, API routes, user-generated items or external links.
                location = escape(self.origin + PREFIX, quote=True)
                body = ('<?xml version="1.0" encoding="UTF-8"?>\n'
                        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
                        '<url><loc>' + location + '</loc></url></urlset>\n').encode("utf-8")
                h._send(200, body, "application/xml; charset=utf-8")
            return True
        if h.path.partition("?")[0].startswith("/auth/auth0/"):
            if self.auth0_email is None:
                if h.command=="POST":h.close_connection=True
                h._json(404,{"error":"Email-code sign-in unavailable."})
                return True
            return self.auth0_email.handle(h,h.path.partition("?")[0])
        if h.path.partition("?")[0].startswith("/__/auth/"):
            if self.google_helpers is None:
                h._json(404,{"error":"Not found."})
                return True
            return self.google_helpers.handle(h,self.host)
        if self.guest_api and self.guest_api.handle(h):
            return True
        path = h.path.partition("?")[0]
        if self.pages and path in self.pages:
            self._page(h, path)
            return True
        if path.startswith("/auth/qr/"):
            if self.qr is None:h._json(404,{"error":"QR sign-in unavailable."})
            else:self.qr.handle(h,path)
            return True
        if guest_path(path):
            if h.headers.get_all("Host") != [self.host]:
                h._json(403, {"error": "Open ChatTPG at its own address."})
                return True
            # The public URL is often bookmarked while signed out. On return,
            # route a still-current browser cookie back to the canonical sign-in
            # gate. This lookup selects a destination, never serves private data.
            if (guest_document(path)
                    and h.command in ("GET", "HEAD")
                    and self._resume_workspace(h)):
                return True
            return self.guest.handle(h)
        mail = path == "/auth/firebase/verification-email"
        if mail and self.verification_mail is None:
            h._json(404, {"error":"Verification email unavailable."})
            return True
        if not mail and path != "/auth/firebase/session":
            return False
        if (h.command != "POST" or h.path != path
                or h.headers.get_all("Host") != [self.host]
                or h.headers.get_all("Origin") != [self.origin]
                or h.headers.get_all("Sec-Fetch-Site") not in (None, ["same-origin"])
                or h.headers.get_all("X-Oxygen-Auth") != ["1"]):
            h._json(403, {"error": "Open ChatTPG at its own address."})
            return True
        accounts = h.server.accounts
        if not accounts.allow(("firebase-mail:" if mail else "firebase-native:") + h.client_address[0], 6 if mail else 12):
            h._json(429, {"error": "Try again in one minute."})
            return True
        lengths = h.headers.get_all("Content-Length") or []
        if (h.headers.get_all("Transfer-Encoding") or len(lengths) != 1
                or not re.fullmatch(r"[1-9][0-9]{0,4}", lengths[0])
                or int(lengths[0]) > 12288
                or h.headers.get_content_type() != "application/json"):
            h.close_connection = True
            h._json(400, {"error": "Invalid request."})
            return True
        try:
            raw = getattr(h, "_read_bounded_body", h.rfile.read)(int(lengths[0]))
            if len(raw) != int(lengths[0]):
                raise ValueError()
            data = json.loads(raw)
            keys=[{"idToken"},{"idToken","onboarding"}] if self.signup_exchange is not None and not mail else [{"idToken"}]
            if self.auth0_email is not None and self.signup_exchange is not None and not mail:
                keys.append({"idToken","emailLink"})
            if type(data) is not dict or set(data) not in keys or ("emailLink" in data and data["emailLink"] is not True):
                raise ValueError()
            if mail:
                self.verification_mail.issue(data["idToken"])
                h._json(200, {"ok":True})
                return True
            jar = SimpleCookie()
            try:
                jar.load(h.headers.get("Cookie", ""))
            except CookieError:
                jar.clear()
            prior = jar["bot_session"].value if "bot_session" in jar else ""
            if self.signup_exchange is not None:
                options={}
                if self.auth0_email is not None:
                    from backend.auth0_email import EmailLoginDenied
                    try:
                        observed_prior,browser=self.auth0_email._cookies(h)
                        if observed_prior!=prior:raise EmailLoginDenied()
                    except EmailLoginDenied:
                        raise FirebaseExchangeDenied() from None
                    if browser:options["email_browser"]=browser
                if data.get("emailLink") is True:options["email_link"]=True
                h.session_cookie = self.signup_exchange.exchange(id_token=data["idToken"],prior_token=prior,
                    onboarding=data.get("onboarding"),**options)
            else:
                h.session_cookie = self.exchange.exchange(id_token=data["idToken"], prior_token=prior)
        except NeedsOnboarding:
            h._json(409,{"next":"onboarding"})
        except InvalidOnboarding:
            h._json(422,{"error":"Check your name, date of birth and confirmation."})
        except (ValueError, RecursionError):
            h.close_connection = True
            h._json(400, {"error": "Invalid request."})
        except MailRateLimited:
            h._json(429, {"error":"Try verification again later."})
        except FirebaseExchangeDenied:
            h._json(401, {"error": "Could not confirm this account."})
        except FirebaseExchangeUnavailable:
            h._json(503, {"error": "Account access is temporarily unavailable."})
        else:
            if prior:
                accounts.revoke_session_connections(h.server,digest(prior))
            h._json(200, {"ok": True, "next": "/"})
        return True

    @staticmethod
    def _resume_workspace(h):
        cookies = h.headers.get_all("Cookie") or []
        if len(cookies) != 1:
            return False
        jar = SimpleCookie()
        try:
            jar.load(cookies[0])
        except CookieError:
            return False
        candidate = jar.get("bot_session")
        if not candidate or not re.fullmatch(r"(?:(?:v2|a0)\.)?[A-Za-z0-9_-]{43}",candidate.value):
            return False
        if candidate.value.startswith("a0.") and getattr(getattr(h.server,"oxygen_unified",None),"auth0_email",None) is None:
            return False
        try:
            with closing(storage.connect(h.server.accounts.db)) as db:
                valid = db.execute("SELECT 1 FROM sessions WHERE digest=? AND expires>?",
                                   (digest(candidate.value),time.time())).fetchone()
        except sqlite3.Error:
            # A temporary registry outage isn't evidence of logout.
            h._json(503,{"error":"Account access is temporarily unavailable. Try again shortly."})
            return True
        if not valid:
            return False
        h.send_response(303)
        h.send_header("Location","/")
        h.send_header("Cache-Control","no-store")
        h.send_header("Content-Length","0")
        h.end_headers()
        return True

    def _page(self, h, path):
        if (h.command not in ("GET", "HEAD") or h.path != path
                or h.headers.get_all("Host") != [self.host]):
            h._json(403, {"error": "Open ChatTPG at its own address."})
            return
        mime, data = self.pages[path]
        oauth = self.signup_exchange is not None and (getattr(self.signup_exchange,"google_enabled",False) or getattr(self.signup_exchange,"apple_enabled",False))
        phone = self.signup_exchange is not None and getattr(self.signup_exchange,"phone_enabled",False)
        script_policy = (" https://apis.google.com" if oauth or phone else "") + (" https://www.google.com/recaptcha/ https://www.gstatic.com/recaptcha/" if phone else "")
        recaptcha_frames = " https://www.google.com/recaptcha/ https://recaptcha.google.com/recaptcha/" if phone else ""
        image_policy = "img-src "+self.origin+"/auth/firebase/art/"+(" data:" if self.qr is not None else "")+"; "
        phone_connect = " https://www.google.com/recaptcha/" if phone else ""
        frame_policy = ("frame-src https://"+self.signup_exchange.project+".firebaseapp.com"+recaptcha_frames+"; ") if oauth or phone else ""
        if self.google_helpers is not None and frame_policy:
            frame_policy=frame_policy.replace("frame-src ","frame-src "+self.origin+"/__/auth/iframe ",1)
        h.send_response(200)
        for label, value in (
            ("Content-Type", mime), ("Content-Length", str(len(data))),
            ("Cache-Control", "no-store"), ("X-Content-Type-Options", "nosniff"),
            ("Referrer-Policy", "no-referrer"),
            ("Content-Security-Policy", f"default-src 'none'; script-src 'self'{script_policy}; style-src 'self'; "+frame_policy+image_policy+
             f"connect-src 'self' https://identitytoolkit.googleapis.com https://securetoken.googleapis.com{phone_connect}; "
             "frame-ancestors 'none'; form-action 'none'; base-uri 'none'"),
        ):
            h.send_header(label, value)
        if mime.startswith("text/html"):
            h.send_header("X-Robots-Tag", "noindex, nofollow")
        h.end_headers()
        if h.command != "HEAD":
            h.wfile.write(data)
