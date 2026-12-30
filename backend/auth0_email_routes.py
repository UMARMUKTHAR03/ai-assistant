"""Isolated first-party entry/consent pages for Auth0 Universal Login.

The only credential interaction occurs on the managed tenant. All failures
return a fixed own-origin destination; credentials/callback query are not
reflected in page content or logs.
"""
from html import escape
from http.cookies import SimpleCookie,CookieError
import hmac
import re
from urllib.parse import parse_qs,urlsplit

from backend.auth0_email import (EmailLoginDenied,EmailLoginUnavailable,TOKEN,FLOW_TTL,
                                nonce_token,LinkResult,LoginConfirmation,valid_workspace_token)

PREFIX="/auth/auth0/"
COOKIE="__Host-chattpg-email-flow"


def _cookie(value="",ttl=0):
    return COOKIE+"="+value+"; Max-Age="+str(ttl)+"; Secure; HttpOnly; SameSite=Lax; Path=/"


class Auth0EmailRoutes:
    def __init__(self,pilot,origin):
        self.pilot,self.origin=pilot,origin
        self.host=urlsplit(origin).netloc
        self.issuer=pilot.issuer

    def _headers(self,h,body,*,status=200,dest=None,cookies=()):
        h.send_response(status)
        h.send_header("Content-Type","text/html; charset=utf-8")
        h.send_header("Content-Length",str(len(body)))
        h.send_header("Cache-Control","no-store")
        # HTML forms need their same-origin Origin on POST. Restrict
        # referrer to the same origin on the consent page; callbacks and
        # external redirects keep no-referrer.
        h.send_header("Referrer-Policy","same-origin" if body and cookies else "no-referrer")
        h.send_header("X-Content-Type-Options","nosniff")
        h.send_header("X-Robots-Tag","noindex, nofollow")
        h.send_header("X-Frame-Options","DENY")
        h.send_header("Content-Security-Policy","default-src 'none'; style-src 'self'; script-src "+self.origin+"/chattpg/scripts/appearance-bootstrap.js; "+
                      "frame-ancestors 'none'; base-uri 'none'; form-action 'self' "+self.issuer+";")
        if dest:h.send_header("Location",dest)
        for item in cookies:h.send_header("Set-Cookie",item)
        h.end_headers()
        if h.command!="HEAD" and body:h.wfile.write(body)

    def _redirect(self,h,dest,*,cookies=()):
        self._headers(h,b"",status=303,dest=dest,cookies=cookies)

    def _page(self,h,title,content,*,csrf=None,status=200,clear=False):
        body=('<!doctype html><html lang="en"><head><meta charset="utf-8">'+
              '<meta name="viewport" content="width=device-width,initial-scale=1">'+
              '<title>'+escape(title)+'</title><script src="/chattpg/scripts/appearance-bootstrap.js"></script><link href="/login.css" rel="stylesheet"></head>'+
              '<body class="oxygen-auth signin-page managed-email-page"><header class="auth-brand"><a href="/chattpg/">ChatTPG</a></header>'+
              '<main class="auth-column"><h1>'+escape(title)+'</h1>'+
              '<p>ChatTPG is an independent service, not an OpenAI service.</p>'+content+
              '</main><footer class="auth-footer"><a href="/chattpg/#?panel=privacy">Privacy</a> '+
              '<a href="/chattpg/#?panel=data-use">Data use</a></footer></body></html>').encode()
        cookies=(_cookie(),) if clear and h.command=="GET" else (_cookie(csrf,FLOW_TTL),) if csrf and h.command=="GET" else ()
        self._headers(h,body,status=status,cookies=cookies)

    def _cookies(self,h):
        headers=h.headers.get_all("Cookie") or []
        if len(headers)>1:raise EmailLoginDenied()
        raw=headers[0] if headers else ""
        if len(raw)>8192 or any(len(re.findall(r"(?:^|;\s*)"+re.escape(name)+r"=",raw))>1 for name in ("bot_session",COOKIE)):
            raise EmailLoginDenied()
        jar=SimpleCookie()
        try:jar.load(raw)
        except CookieError:raise EmailLoginDenied() from None
        prior=jar["bot_session"].value if "bot_session" in jar else ""
        flow=jar[COOKIE].value if COOKIE in jar else ""
        if not valid_workspace_token(prior):raise EmailLoginDenied()
        if flow and not TOKEN.fullmatch(flow):raise EmailLoginDenied()
        return prior,flow

    def _form(self,csrf,action,label):
        return ('<form method="post" action="'+PREFIX+'start"><input type="hidden" name="csrf" value="'+
                escape(csrf,quote=True)+'"><input type="hidden" name="action" value="'+action+'">'+
                '<button type="submit">'+escape(label)+'</button></form>')

    def _body(self,h):
        lengths=h.headers.get_all("Content-Length") or []
        if (h.headers.get_all("Transfer-Encoding") or len(lengths)!=1 or not re.fullmatch(r"[1-9][0-9]{0,3}",lengths[0])
                or int(lengths[0])>1024 or h.headers.get_content_type()!="application/x-www-form-urlencoded"):
            h.close_connection=True;raise EmailLoginDenied()
        raw=getattr(h,"_read_bounded_body",h.rfile.read)(int(lengths[0]))
        if len(raw)!=int(lengths[0]):raise EmailLoginDenied()
        try:data=parse_qs(raw.decode("ascii"),strict_parsing=True,keep_blank_values=True,max_num_fields=2)
        except (ValueError,UnicodeError):raise EmailLoginDenied() from None
        if set(data)!={"csrf","action"} or any(len(v)!=1 for v in data.values()):
            raise EmailLoginDenied()
        return data["csrf"][0],data["action"][0]

    def _post(self,h,prior,flow):
        if (h.command!="POST" or h.path!=PREFIX+"start" or h.headers.get_all("Origin")!=[self.origin]
                or h.headers.get_all("Sec-Fetch-Site") not in (None,["same-origin"])):
            h.close_connection=True;raise EmailLoginDenied()
        if not h.server.accounts.allow("auth0-start:"+h.client_address[0],6):
            h.close_connection=True;raise EmailLoginUnavailable()
        csrf,action=self._body(h)
        if not flow or not TOKEN.fullmatch(csrf) or not hmac.compare_digest(csrf,flow):
            raise EmailLoginDenied()
        if action=="unlink":
            revoked=self.pilot.unlink(prior)
            for d in revoked:h.server.accounts.revoke_session_connections(h.server,d)
            self.pilot.report_outcome(flow,prior,"unlinked")
            self._redirect(h,PREFIX+"unlinked")
            return
        if action=="complete":
            cookie=self.pilot.complete_login(flow,prior)
            self._redirect(h,"/",cookies=(_cookie(),cookie))
            return
        browser=nonce_token()
        dest=self.pilot.start(action,prior,browser)
        self._redirect(h,dest,cookies=(_cookie(browser,FLOW_TTL),))

    def _callback(self,h,prior,flow):
        if (h.command!="GET" or h.headers.get_all("Origin") not in (None,[self.origin])
                or h.headers.get_all("Sec-Fetch-Mode") not in (None,["navigate"])
                or h.headers.get_all("Sec-Fetch-Dest") not in (None,["document"])):
            h.close_connection=True;raise EmailLoginDenied()
        if not h.server.accounts.allow("auth0-callback:"+h.client_address[0],12):raise EmailLoginUnavailable()
        query=urlsplit(h.path).query
        if len(query)>4096:raise EmailLoginDenied()
        try:data=parse_qs(query,strict_parsing=True,keep_blank_values=True,max_num_fields=6)
        except ValueError:raise EmailLoginDenied() from None
        if len(data.get("state",[]))!=1:raise EmailLoginDenied()
        # Once the browser/state pair has been recognized, consume even an
        # error/cancel or malformed code, before contacting the provider.
        attempt=self.pilot.take(data["state"][0],flow,prior)
        if (any(len(v)!=1 for v in data.values()) or not set(data)<={"state","code","iss"}
                or "code" not in data or "iss" in data and data["iss"][0]!=self.issuer):
            raise EmailLoginDenied()
        result=self.pilot.finish(attempt,data["code"][0])
        if isinstance(result,LinkResult):
            for d in result.revoked:h.server.accounts.revoke_session_connections(h.server,d)
            self.pilot.report_outcome(flow,prior,"linked")
            self._redirect(h,PREFIX+"linked")
        elif isinstance(result,LoginConfirmation):
            self._redirect(h,PREFIX+"continue")
        else:raise EmailLoginDenied()

    def handle(self,h,path):
        if h.headers.get_all("Host")!=[self.host]:
            h.close_connection=True;h._json(403,{"error":"Open ChatTPG at its own address."});return True
        try:
            if path==PREFIX+"start":
                self._post(h,*self._cookies(h));return True
            if path==PREFIX+"callback":
                self._callback(h,*self._cookies(h));return True
            if h.command not in ("GET","HEAD") or path!=h.path:
                h.close_connection=True;raise EmailLoginDenied()
            if path==PREFIX+"email":
                csrf=nonce_token()
                self._page(h,"Sign in with an email code",
                    '<p>Continue to Auth0, our separate hosted sign-in provider. Enter your email and code only there. '+
                    'This pilot works with approved existing ChatTPG test accounts after you explicitly link them. '+
                    'No code is entered into ChatTPG.</p>'+self._form(csrf,"login","Continue to Auth0")+
                    '<p><a href="/auth/firebase/login#auth0-link">Link email sign-in to your existing account</a></p>'+
                    '<p><a href="/auth/firebase/login">Use your original sign-in method</a></p>',csrf=csrf)
            elif path==PREFIX+"link":
                prior,_=self._cookies(h)
                if not self.pilot.link_ready(prior):raise EmailLoginDenied()
                csrf=nonce_token()
                self._page(h,"Link your email sign-in",
                    '<p>You just reauthenticated with your existing ChatTPG account. To add a second sign-in method, '+
                    'verify the same email using Auth0 on its own page. This will not change your account or password.</p>'+
                    self._form(csrf,"link","Verify with Auth0 and link")+
                    '<h2>Remove email sign-in</h2><p>Removing the link signs out email-code sessions only.</p>'+
                    self._form(csrf,"unlink","Remove email-code link")+
                    '<p><a href="/">Cancel and return to your workspace</a></p>',csrf=csrf)
            elif path==PREFIX+"continue":
                prior,flow=self._cookies(h)
                if not self.pilot.confirm_ready(flow,prior):raise EmailLoginDenied()
                self._page(h,"Continue to your workspace",
                    '<p>Your hosted email verification was accepted. Confirm that you want to open the linked ChatTPG account.</p>'+
                    self._form(flow,"complete","Continue to ChatTPG")+
                    '<p><a href="/auth/firebase/login">Use your original sign-in method instead</a></p>',csrf=flow)
            elif path==PREFIX+"linked":
                prior,flow=self._cookies(h)
                if h.command!="GET" or not self.pilot.consume_outcome(flow,prior,"linked"):raise EmailLoginDenied()
                self._page(h,"Email sign-in linked",
                    '<p>You can use the hosted email code after signing out. Your existing sign-in remains available. '+
                    'This pilot does not grant Firebase-only provider connections or QR access.</p>'+
                    '<p><a href="/">Return to your workspace</a></p>',clear=True)
            elif path==PREFIX+"unlinked":
                prior,flow=self._cookies(h)
                if h.command!="GET" or not self.pilot.consume_outcome(flow,prior,"unlinked"):raise EmailLoginDenied()
                self._page(h,"Email sign-in removed",
                    '<p>Email-code sessions were ended. Your original sign-in is unchanged.</p>'+
                    '<p><a href="/">Return to your workspace</a></p>',clear=True)
            elif path==PREFIX+"failed":
                self._page(h,"Could not complete email sign-in",
                    '<p>Try again, or sign in using your original ChatTPG method. Make sure your email sign-in is linked.</p>'+
                    '<p><a href="/auth/auth0/email">Start again</a></p><p><a href="/auth/firebase/login">Original sign-in</a></p>')
            elif path==PREFIX+"unavailable":
                self._page(h,"Email sign-in temporarily unavailable",
                    '<p>Check again later or use your existing sign-in method.</p>'+
                    '<p><a href="/auth/firebase/login">Original sign-in</a></p>',status=503)
            else:h._json(404,{"error":"Not found."})
        except EmailLoginDenied:self._redirect(h,PREFIX+"failed",cookies=(_cookie(),))
        except EmailLoginUnavailable:self._redirect(h,PREFIX+"unavailable",cookies=(_cookie(),))
        return True
