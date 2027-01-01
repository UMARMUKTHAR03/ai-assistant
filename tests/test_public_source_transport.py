"""Offline transport tests: synthetic DNS and a generated loopback-only TLS fixture."""

from collections import OrderedDict, deque
from contextlib import ExitStack, contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
import os
import json
import socket
import ssl
import tempfile
from threading import BoundedSemaphore, Event, Thread
from time import monotonic, sleep
import unittest
from unittest.mock import patch

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

from backend import public_source_transport as t, research, source_budget as budget, source_diagnostics as diag

HOST = "api.open-meteo.com"
URL = f"https://{HOST}/v1/forecast?fixture=public"
PUBLIC_V4 = "93.184.216.34"
PUBLIC_V6 = "2606:4700::1111"


def record(ip=PUBLIC_V4, family=socket.AF_INET):
    return (family, socket.SOCK_STREAM, socket.IPPROTO_TCP, "",
            (ip, 443) if family == socket.AF_INET else (ip, 443, 0, 0))


def response(body=b"fixture", status=200, extra=b""):
    return (f"HTTP/1.1 {status} Fixture\r\n".encode() +
            f"Content-Length: {len(body)}\r\n".encode() +
            b"Connection: close\r\n" + extra + b"\r\n" + body)


class FakeSocket:
    def __init__(self, replies, calls):
        self.replies, self.calls = deque(replies), calls

    def settimeout(self, value):
        self.calls.append(("timeout", value))

    def connect(self, address):
        self.calls.append(("connect", address))

    def sendall(self, data):
        self.calls.append(("write", bytes(data)))

    def recv(self, size):
        if not self.replies:
            return b""
        data = self.replies.popleft()
        self.replies.appendleft(data[size:]) if len(data) > size else None
        return data[:size]

    def close(self):
        self.calls.append(("close",))


class FakeTLS:
    check_hostname = True
    verify_mode = ssl.CERT_REQUIRED

    def __init__(self, calls, reject=False):
        self.calls, self.reject = calls, reject

    def set_alpn_protocols(self, protocols):
        self.calls.append(("alpn", tuple(protocols)))

    def wrap_socket(self, sock, server_hostname, *, suppress_ragged_eofs):
        if suppress_ragged_eofs is not False:
            raise AssertionError("abrupt TLS EOF must not be suppressed")
        self.calls.append(("sni", server_hostname))
        if self.reject:
            raise ssl.SSLCertVerificationError("private fixture")
        return sock


@contextmanager
def fake_wire(payload, *, records=None, tls_reject=False):
    calls = []
    # All wire reads go to a synthetic socket, no actual network.
    with ExitStack() as stack:
        resolver = stack.enter_context(patch.object(t.socket, "getaddrinfo",
                       return_value=[record()] if records is None else records))
        factory = stack.enter_context(patch.object(t.socket, "socket",
                       side_effect=lambda *args: FakeSocket([payload], calls)))
        stack.enter_context(patch.object(t.ssl, "create_default_context", return_value=FakeTLS(calls,tls_reject)))
        yield calls, resolver, factory


def certificates(directory, hostname):
    """Generated CA/leaf for the synthetic host only, never existing credentials."""
    now = datetime.now(timezone.utc)
    ca_key = ec.generate_private_key(ec.SECP256R1())
    ca_name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Local transport test CA")])
    ca = (x509.CertificateBuilder().subject_name(ca_name).issuer_name(ca_name)
          .public_key(ca_key.public_key()).serial_number(x509.random_serial_number())
          .not_valid_before(now-timedelta(days=1)).not_valid_after(now+timedelta(days=1))
          .add_extension(x509.BasicConstraints(ca=True,path_length=0),critical=True)
          .add_extension(x509.SubjectKeyIdentifier.from_public_key(ca_key.public_key()),critical=False)
          .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(ca_key.public_key()),critical=False)
          .add_extension(x509.KeyUsage(digital_signature=True,content_commitment=False,key_encipherment=False,
              data_encipherment=False,key_agreement=False,key_cert_sign=True,crl_sign=True,
              encipher_only=False,decipher_only=False),critical=True)
          .sign(ca_key,hashes.SHA256()))
    leaf_key=ec.generate_private_key(ec.SECP256R1())
    leaf_name=x509.Name([x509.NameAttribute(NameOID.COMMON_NAME,hostname)])
    leaf=(x509.CertificateBuilder().subject_name(leaf_name).issuer_name(ca_name)
          .public_key(leaf_key.public_key()).serial_number(x509.random_serial_number())
          .not_valid_before(now-timedelta(days=1)).not_valid_after(now+timedelta(days=1))
          .add_extension(x509.BasicConstraints(ca=False,path_length=None),critical=True)
          .add_extension(x509.SubjectKeyIdentifier.from_public_key(leaf_key.public_key()),critical=False)
          .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(ca_key.public_key()),critical=False)
          .add_extension(x509.SubjectAlternativeName([x509.DNSName(hostname)]),critical=False)
          .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]),critical=False)
          .sign(ca_key,hashes.SHA256()))
    ca_file, cert_file, key_file=(Path(directory)/name for name in ("ca.pem","leaf.pem","leaf-key.pem"))
    ca_file.write_bytes(ca.public_bytes(serialization.Encoding.PEM))
    cert_file.write_bytes(leaf.public_bytes(serialization.Encoding.PEM))
    key_file.write_bytes(leaf_key.private_bytes(serialization.Encoding.PEM,serialization.PrivateFormat.PKCS8,
                                                serialization.NoEncryption()))
    return ca_file, cert_file, key_file


@contextmanager
def local_tls(*, cert_host=HOST, drip=None, trust=True, payload=None, close_notify=False):
    """Only the test socket class maps the reviewed public sockaddr to loopback."""
    with tempfile.TemporaryDirectory() as directory:
        ca, cert, key=certificates(directory,cert_host)
        context=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(cert,key)
        names, requests, addresses, errors=[],[],[],[]
        context.set_servername_callback(lambda sock,name,ctx:names.append(name))
        listener=socket.socket(socket.AF_INET,socket.SOCK_STREAM)
        listener.bind(("127.0.0.1",0));listener.listen(1);listener.settimeout(4)
        port=listener.getsockname()[1]
        done=Event()

        def serve():
            try:
                client,_=listener.accept()
                with client:
                    client.settimeout(3)
                    with context.wrap_socket(client,server_side=True) as tls:
                        data=bytearray()
                        while b"\r\n\r\n" not in data and len(data)<8192:
                            chunk=tls.recv(4096)
                            if not chunk:break
                            data.extend(chunk)
                        requests.append(bytes(data))
                        if drip is None:
                            tls.sendall(response() if payload is None else payload)
                            if close_notify:
                                # Send an authenticated TLS close_notify. The
                                # client's one-shot socket may close without
                                # returning its own notification; either way
                                # receipt of our close_notify ends its body.
                                with tls.unwrap():
                                    pass
                        else:
                            # A steady byte trickle never reaches the end of the
                            # header/body before the absolute deadline.
                            first, trickle=drip
                            tls.sendall(first)
                            for byte in trickle:
                                if done.wait(0.15):break
                                tls.sendall(bytes([byte]))
            except (OSError, TimeoutError) as exc:
                errors.append(type(exc).__name__)
            finally:
                done.set()

        worker=Thread(target=serve,daemon=True);worker.start()
        RealSocket=socket.socket

        class LoopbackOnly(RealSocket):
            def connect(self,address):
                # Even an erroneous attempt to dial another IP is denied by
                # this test. The production code has no such mapping.
                addresses.append(address)
                if address != (PUBLIC_V4,443):
                    raise AssertionError("unexpected nonfixture connection")
                return super().connect(("127.0.0.1",port))

        try:
            with ExitStack() as stack:
                dns=stack.enter_context(patch.object(t.socket,"getaddrinfo",return_value=[record()]))
                stack.enter_context(patch.object(t.socket,"socket",LoopbackOnly))
                if trust:
                    stack.enter_context(patch.object(t.certifi,"where",return_value=str(ca)))
                yield names,requests,addresses,errors,dns
        finally:
            done.set()
            listener.close()
            worker.join(4)
            if worker.is_alive():
                raise AssertionError("TLS fixture did not terminate")


class PublicSourceTransportTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.object(budget,"_GLOBAL",deque()))
        self.enterContext(patch.object(budget,"_ACCOUNTS",OrderedDict()))
        self.enterContext(patch.object(budget,"_CACHE",OrderedDict()))
        self.enterContext(patch.dict(os.environ,{"CHATTPG_OFFLINE_RESEARCH":"0","BOT_HOSTED":"0"}))

    def assert_reason(self, reason, *args, **kwargs):
        with self.assertRaises(t.PublicReadError) as caught:
            t.read_public_source(*args,**kwargs)
        self.assertEqual(caught.exception.reason,reason)
        self.assertEqual(str(caught.exception),reason)

    def test_existing_allowed_paths_and_noncanonical_or_traversal_denial(self):
        approved=[
            "https://feeds.bbci.co.uk/news/world/rss.xml",
            "https://feeds.bbci.co.uk/sport/cricket/rss.xml",
            "https://api.openalex.org/works?search=fixture&per_page=3",
            "https://api.frankfurter.dev/v2/rate/USD/INR?providers=ECB",
            URL,
            "https://geocoding-api.open-meteo.com/v1/search?name=Abu%20Dhabi",
            "https://sportscore.com/api/widget/matches/?sport=cricket&limit=20",
            "https://en.wikipedia.org/w/api.php?action=query&srsearch=fixture",
            "https://ta.wikipedia.org/api/rest_v1/page/summary/%E0%AE%A4%E0%AE%AE%E0%AE%BF%E0%AE%B4%E0%AF%8D",
            "https://en.wikipedia.org/api/rest_v1/page/summary/Foo%2FBar",
            "https://en.wikipedia.org/api/rest_v1/page/summary/Literal%25FF",
        ]
        with patch.object(t.socket,"getaddrinfo",side_effect=AssertionError("no DNS")) as dns,patch.object(budget,"allow") as charge:
            for url in approved:
                self.assertIsNotNone(t.approved_source_host(url),url)
            for url in ("http://"+HOST+"/v1/forecast","https://localhost/v1/forecast",
                        URL.replace(HOST,"127.0.0.1"),URL.replace(HOST,HOST+":443"),
                        URL.replace(HOST,"user@"+HOST),URL.replace(HOST,HOST+"."),
                        URL.replace(HOST,HOST+":"),URL.replace(HOST,"evil.invalid"),
                        f"https://{HOST}/v1/forecast/extra",URL+"#",
                        URL+"\n",URL+"\\",URL+"%",
                        "https://sportscore.com/api/widget/matches/extra",
                        "https://en.wikipedia.org/api/rest_v1/page/summary/%2e%2e/other",
                        "https://en.wikipedia.org/api/rest_v1/page/summary/%252e%252e/other",
                        "https://en.wikipedia.org/api/rest_v1/page/summary/%5cother",
                        "https://api.frankfurter.dev/v2/rate/../other"):
                self.assertIsNone(t.approved_source_host(url),url)
                self.assertEqual(research._public_read(url),b"")
                self.assert_reason("unsupported",url)
            self.assert_reason("unsupported",URL,local_feed=True)
            dns.assert_not_called();charge.assert_not_called()
        for url in approved:
            with self.subTest(url=url),fake_wire(response()) as (calls,dns,_):
                host=t.approved_source_host(url)
                target=url.removeprefix("https://"+host).encode()
                self.assertEqual(t.read_public_source(url),(200,b"fixture"))
                dns.assert_called_once_with(host,443,socket.AF_UNSPEC,socket.SOCK_STREAM,socket.IPPROTO_TCP)
                wire=b"".join(x[1] for x in calls if x[0]=="write")
                self.assertIn(b"GET "+target+b" HTTP/1.1\r\n",wire)
                self.assertIn(b"Host: "+host.encode()+b"\r\n",wire)
                self.assertIn(("sni",host),calls)

    def test_all_dns_records_must_be_public_unicast_before_dial(self):
        denied=["0.0.0.0","10.0.0.1","127.0.0.1","169.254.169.254","172.16.1.1",
                "192.168.1.1","100.64.0.1","192.0.2.1","192.88.99.1","224.0.0.1",
                "240.0.0.1","255.255.255.255"]
        denied6=["::","::1","::ffff:93.184.216.34","::ffff:127.0.0.1","64:ff9b::7f00:1",
                 "fc00::1","fe80::1","fec0::1","ff02::1","2001:db8::1","2002:7f00:1::",
                 "2001::1","3fff::1"]
        bad_sets=[[record(),record(x)] for x in denied]+[[record(),record(x,socket.AF_INET6)] for x in denied6]
        bad_sets += [[], [record()] * 33, [record("not-an-ip")], [record(PUBLIC_V6)],
                     [(socket.AF_INET6,socket.SOCK_STREAM,6,"",(PUBLIC_V6,443,0,1))],
                     [(socket.AF_INET,socket.SOCK_STREAM,6,"",(PUBLIC_V4,80))]]
        for records in bad_sets:
            with self.subTest(records=records),fake_wire(response(),records=records) as (_,dns,factory):
                self.assert_reason("dns",URL)
                dns.assert_called_once_with(HOST,443,socket.AF_UNSPEC,socket.SOCK_STREAM,socket.IPPROTO_TCP)
                factory.assert_not_called()

    def test_original_host_target_tls_and_no_proxy_redirect_rebind(self):
        # Response's Location is never followed, even with ambient proxy set.
        with patch.dict(os.environ,{"HTTPS_PROXY":"http://proxy.invalid:8888","ALL_PROXY":"http://proxy.invalid:8888",
                                    "HTTP_PROXY":"http://proxy.invalid:8888","SSL_CERT_FILE":"/no-such-fixture"}),fake_wire(
                response(b"redirect",302,b"Location: http://127.0.0.1/private\r\n")
                ) as (calls,dns,factory):
            dns.side_effect=[[record()], [record("127.0.0.1")]]
            self.assertEqual(t.read_public_source(URL),(302,b""))
            self.assertEqual([x for x in calls if x[0] in ("connect","sni")],
                             [("connect",(PUBLIC_V4,443)),("sni",HOST)])
            dns.assert_called_once();factory.assert_called_once_with(socket.AF_INET,socket.SOCK_STREAM,socket.IPPROTO_TCP)
            wire=b"".join(x[1] for x in calls if x[0]=="write")
            self.assertIn(b"GET /v1/forecast?fixture=public HTTP/1.1\r\n",wire)
            self.assertIn(b"Host: "+HOST.encode()+b"\r\n",wire)
            self.assertIn(b"Accept-Encoding: identity\r\n",wire)
            self.assertIn(b"User-Agent: "+t.USER_AGENT.encode()+b"\r\n",wire)
            self.assertNotIn(b"Proxy-",wire);self.assertNotIn(b"Cookie:",wire);self.assertNotIn(b"Authorization:",wire)
        with fake_wire(response(),records=[record(PUBLIC_V6,socket.AF_INET6),record()]) as (calls,dns,factory):
            self.assertEqual(t.read_public_source(URL),(200,b"fixture"))
            self.assertEqual([x for x in calls if x[0]=="connect"],[("connect",(PUBLIC_V6,443,0,0))])
            dns.assert_called_once();factory.assert_called_once_with(socket.AF_INET6,socket.SOCK_STREAM,socket.IPPROTO_TCP)

    def test_address_fallback_uses_only_validated_records_and_one_dns(self):
        calls=[]
        class FirstFails(FakeSocket):
            def connect(self,address):
                super().connect(address)
                raise OSError("synthetic unreachable IPv6")
        instances=[FirstFails([],calls),FakeSocket([response()],calls)]
        with patch.object(t.socket,"getaddrinfo",return_value=[record(PUBLIC_V6,socket.AF_INET6),record()]) as dns,patch.object(t.socket,"socket",side_effect=instances) as factory,patch.object(t.ssl,"create_default_context",return_value=FakeTLS(calls)):
            self.assertEqual(t.read_public_source(URL),(200,b"fixture"))
            dns.assert_called_once()
            self.assertEqual(factory.call_count,2)
            self.assertEqual([x for x in calls if x[0]=="connect"],
                             [("connect",(PUBLIC_V6,443,0,0)),("connect",(PUBLIC_V4,443))])
            self.assertEqual([x for x in calls if x[0]=="sni"],[("sni",HOST)])
            self.assertEqual(calls.count(("close",)),2)

    def test_dns_failure_and_tls_denial_never_retry_or_echo_exception(self):
        with fake_wire(response()) as (_,dns,factory):
            dns.side_effect=socket.gaierror(socket.EAI_AGAIN,"PRIVATE fixture query")
            self.assert_reason("dns",URL)
            factory.assert_not_called()
        with fake_wire(response(),records=[record(),record(PUBLIC_V6,socket.AF_INET6)],tls_reject=True) as (calls,dns,factory):
            self.assert_reason("network",URL)
            dns.assert_called_once();factory.assert_called_once()
            self.assertEqual([x for x in calls if x[0]=="sni"],[("sni",HOST)])
            self.assertIn(("close",),calls)
            self.assertFalse([x for x in calls if x[0]=="write"])

    def test_identity_framing_size_and_incomplete_response(self):
        good=[
            (response(),b"fixture"),
            (b"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\nConnection: close\r\n\r\n3\r\nabc\r\n0\r\n\r\n",b"abc"),
            (b"HTTP/1.1 200 OK\r\nConnection: close\r\n\r\nabc",b"abc"),
            (response(b"x"*t.FEED_LIMIT),b"x"*t.FEED_LIMIT),
        ]
        for payload,body in good:
            with fake_wire(payload):
                self.assertEqual(t.read_public_source(URL),(200,body))
        invalid=[
            response(b"x",extra=b"Content-Encoding: gzip\r\n"),
            response(b"x",extra=b"Content-Encoding: identity\r\nContent-Encoding: identity\r\n"),
            b"HTTP/1.1 200 OK\r\nContent-Length: 524289\r\n\r\n",
            b"HTTP/1.1 200 OK\r\nContent-Length: 9\r\n\r\nshort",
            b"HTTP/1.1 200 OK\r\nContent-Length: abc\r\n\r\n",
            b"HTTP/1.1 200 OK\r\nContent-Length: 1\r\nContent-Length: 2\r\n\r\na",
            b"HTTP/1.1 200 OK\r\nContent-Length: 1\r\nTransfer-Encoding: chunked\r\n\r\n1\r\na\r\n0\r\n\r\n",
            b"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\nnothex\r\n",
            b"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\n5\r\nabc",
            b"HTTP/1.1 200 OK\r\nConnection: close\r\n\r\n"+b"x"*(t.FEED_LIMIT+1),
            b"HTTP/1.1 200 OK\r\nX-Large: "+b"x"*(200*1024)+b"\r\n\r\n",
        ]
        for i,payload in enumerate(invalid):
            with self.subTest(case=i),fake_wire(payload):
                self.assert_reason("invalid_response",URL)

    def test_wire_framing_overhead_cap(self):
        # The received-byte cap also applies before HTTP parsing can discard
        # framing overhead, even if the logical body would be just one byte.
        payload=(b"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\n"+
                 b"1;extension="+b"x"*5000+b"\r\na\r\n0\r\n\r\n")
        with patch.object(t,"_MAX_WIRE",2048),fake_wire(payload):
            self.assert_reason("invalid_response",URL)

    def test_ordinary_chat_consent_then_actual_transport_without_model(self):
        from app import Chat
        from tests.test_assistant_flow import Adapter
        from tests.test_fix6_research import CITY,forecast
        with tempfile.TemporaryDirectory() as directory,fake_wire(response(json.dumps(forecast()).encode())) as (calls,dns,_):
            chat=Chat(Path(directory)/"test.sqlite3",Adapter())
            chat.state.change({"action":"online-research","enabled":False})
            result=chat.turn(CITY,thread_id="__draft__")[-1]
            self.assertIn("Enable Online research",result["content"])
            dns.assert_not_called()
            self.assertFalse(budget._GLOBAL)
            chat.state.change({"action":"online-research","enabled":True})
            result=chat.turn(CITY,thread_id="__draft__")[-1]
            self.assertIn("24.5°C",result["content"])
            self.assertEqual(result["sources"][0]["publisher"],"Open-Meteo")
            self.assertEqual(result["sources"][1]["url"],"https://www.geonames.org/292968")
            self.assertEqual(chat.adapter.calls,[])
            self.assertEqual(len(budget._GLOBAL),1)
            self.assertIn(b"latitude=24.45118&longitude=54.39696",
                          b"".join(x[1] for x in calls if x[0]=="write"))
            dns.assert_called_once()
            budget._CACHE.clear()
            dns.side_effect=socket.gaierror(socket.EAI_AGAIN,"PRIVATE synthetic source query")
            with self.assertLogs("app",level="WARNING") as logs:
                result=chat.turn(CITY,thread_id="__draft__")[-1]
            self.assertIn("network address could not be resolved",result["content"])
            self.assertFalse(result.get("sources"))
            self.assertNotIn("PRIVATE"," ".join(logs.output))
            self.assertEqual(chat.adapter.calls,[])
            self.assertEqual(len(budget._GLOBAL),2)

    def test_cache_budget_statuses_and_bbc_single_uncached_attempt(self):
        with budget.source_account("synthetic-fixture"),fake_wire(response()) as (calls,dns,factory):
            self.assertEqual(research._public_read(URL),b"fixture")
            self.assertEqual(research._public_read(URL),b"fixture")
            self.assertEqual(len(budget._GLOBAL),1)
            self.assertEqual(len(next(iter(budget._ACCOUNTS.values()))),1)
            dns.assert_called_once();factory.assert_called_once()
        for status, reason in ((302,"upstream_unavailable"),(429,"rate_limited"),(401,"http_denied"),(403,"http_denied"),(503,"upstream_unavailable")):
            with diag.capture() as attempt,fake_wire(response(status=status)) as (_,dns,_):
                fresh=URL+"&status="+str(status)
                self.assertEqual(research._public_read(fresh),b"")
                self.assertEqual((attempt.reason,attempt.stage),(reason,"forecast"))
                self.assertIsNone(budget.cached(fresh));dns.assert_called_once()
        feed_url="https://"+t.FEED_HOST+t.FEEDS["news"]
        with fake_wire(response()) as (calls,dns,_):
            before=len(budget._GLOBAL)
            self.assertEqual(research.fetch_feed("news"),b"fixture")
            self.assertEqual(research.fetch_feed("news"),b"fixture")
            self.assertEqual(len(budget._GLOBAL),before+2)
            self.assertEqual(dns.call_count,2)
            self.assertIsNone(budget.cached(feed_url))
            self.assertIn(b"Accept: application/rss+xml, application/xml\r\n",
                          b"".join(x[1] for x in calls if x[0]=="write"))
        with diag.capture() as attempt,fake_wire(response()) as (_,dns,factory):
            dns.side_effect=socket.gaierror(socket.EAI_NONAME,"PRIVATE fixture")
            before=len(budget._GLOBAL)
            self.assertEqual(research.fetch_feed("news"),b"")
            self.assertEqual(len(budget._GLOBAL),before+1)
            self.assertEqual((attempt.reason,attempt.stage),("dns","news_feed"))
            dns.assert_called_once();factory.assert_not_called()
        with patch.dict(os.environ,{"BOT_HOSTED":"1"}),fake_wire(response()) as (_,dns,_):
            self.assertEqual(research.fetch_feed("news"),b"fixture")
            self.assertEqual(research.fetch_feed("news"),b"fixture")
            self.assertEqual(budget.cached(feed_url),b"fixture")
            dns.assert_called_once()

    def test_dns_timeout_caps_workers_and_late_result_never_connects(self):
        release=Event()
        slots=BoundedSemaphore(4)
        def blocked(*args,**kwargs):
            release.wait(3)
            return [record()]
        try:
            with patch.object(t,"_DNS_SLOTS",slots),patch.object(t,"_DNS_TIMEOUT",0.035),patch.object(t.socket,"getaddrinfo",side_effect=blocked) as dns,patch.object(t.socket,"socket",side_effect=AssertionError("no dial")) as factory:
                for _ in range(4):
                    self.assert_reason("timeout",URL)
                self.assertEqual(dns.call_count,4)
                self.assert_reason("timeout",URL)
                self.assertEqual(dns.call_count,4)
                release.set()
                deadline=monotonic()+2
                # Wait for all resolver slots to be returned without starting
                # any additional resolution; the caller has already timed out.
                taken=0
                while taken<4 and monotonic()<deadline:
                    if slots.acquire(blocking=False):taken+=1
                    else:sleep(0.005)
                self.assertEqual(taken,4)
                for _ in range(taken):slots.release()
                factory.assert_not_called()
        finally:
            release.set()

    def test_real_tls_hostname_ca_sni_and_exact_loopback_mapped_pin(self):
        with local_tls() as (names,requests,addresses,_,dns):
            self.assertEqual(t.read_public_source(URL),(200,b"fixture"))
            self.assertEqual(names,[HOST])
            self.assertEqual(addresses,[(PUBLIC_V4,443)])
            self.assertIn(b"GET /v1/forecast?fixture=public HTTP/1.1\r\n",requests[0])
            self.assertIn(b"Host: "+HOST.encode()+b"\r\n",requests[0])
            dns.assert_called_once()
        for kw in ({"cert_host":"unrelated.example"},{"trust":False}):
            with self.subTest(kw=kw),local_tls(**kw) as (names,requests,addresses,_,dns):
                self.assert_reason("network",URL)
                self.assertEqual(names,[HOST]);self.assertFalse(requests)
                self.assertEqual(addresses,[(PUBLIC_V4,443)]);dns.assert_called_once()

    def test_close_delimited_tls_requires_authenticated_eof_and_never_caches_partial(self):
        prefix=b"HTTP/1.1 200 OK\r\nConnection: close\r\n\r\n"
        with budget.source_account("synthetic-truncation-fixture"):
            with local_tls(payload=prefix+b"synthetic-partial") as (names,requests,addresses,_,dns),diag.capture() as attempt:
                self.assertEqual(research._public_read(URL),b"")
                self.assertEqual((attempt.reason,attempt.stage),("network","forecast"))
                self.assertIsNone(budget.cached(URL))
                self.assertEqual(len(budget._GLOBAL),1)
                self.assertEqual(len(next(iter(budget._ACCOUNTS.values()))),1)
                self.assertEqual(addresses,[(PUBLIC_V4,443)])
                self.assertEqual(names,[HOST]);self.assertTrue(requests)
                dns.assert_called_once()
            with local_tls(payload=prefix+b"synthetic-complete",close_notify=True) as (names,requests,addresses,_,dns):
                self.assertEqual(research._public_read(URL),b"synthetic-complete")
                self.assertEqual(budget.cached(URL),b"synthetic-complete")
                self.assertEqual(research._public_read(URL),b"synthetic-complete")
                self.assertEqual(len(budget._GLOBAL),2)
                self.assertEqual(len(next(iter(budget._ACCOUNTS.values()))),2)
                self.assertEqual(addresses,[(PUBLIC_V4,443)])
                self.assertEqual(names,[HOST]);self.assertTrue(requests)
                dns.assert_called_once()

    def test_complete_content_length_and_chunked_tls_do_not_require_eof(self):
        complete=[(response(b"framed"),b"framed"),
                  (b"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\nConnection: close\r\n\r\n3\r\nabc\r\n0\r\n\r\n",b"abc")]
        for payload,body in complete:
            with self.subTest(body=body),local_tls(payload=payload) as (_,_,addresses,_,dns):
                self.assertEqual(t.read_public_source(URL),(200,body))
                self.assertEqual(addresses,[(PUBLIC_V4,443)])
                dns.assert_called_once()

    def test_slow_header_and_body_use_absolute_deadline_not_idle_timeout(self):
        for drip in ((b"HTTP/1.1 200 OK\r\nX-Slow: ",b"abcdefghi"),
                     (b"HTTP/1.1 200 OK\r\nContent-Length: 10\r\n\r\n",b"abcdefghij")):
            with self.subTest(drip=drip),local_tls(drip=drip) as (_,_,addresses,_,dns),patch.object(t,"_TIMEOUT",0.8):
                start=monotonic()
                self.assert_reason("timeout",URL)
                self.assertLess(monotonic()-start,1.8)
                self.assertEqual(addresses,[(PUBLIC_V4,443)]);dns.assert_called_once()


if __name__=="__main__":
    unittest.main()
