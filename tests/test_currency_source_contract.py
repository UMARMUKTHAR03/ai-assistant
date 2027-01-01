"""Offline integration contract fixtures. No public HTTP requests."""
from datetime import datetime, timezone
from decimal import Decimal
from io import BytesIO
import json
import ssl
import unittest
from unittest.mock import patch
from scripts import currency_source_contract as source


UTC = datetime(2027, 1, 1, 12, 34, 56, tzinfo=timezone.utc)
VALID = b'{"date":"2026-12-31","base":"AED","quote":"INR","rate":23.4567}'


class SourceContractTests(unittest.TestCase):
    def test_exact_decimal_shape_reference_timestamp_and_hash(self):
        result = source.parse_snapshot(VALID, UTC)
        self.assertEqual(result.rate, Decimal("23.4567"))
        self.assertEqual(result.reference_date.isoformat(), "2026-12-31")
        receipt = result.receipt()
        self.assertEqual(receipt["retrieved_utc"], UTC.isoformat())
        self.assertEqual(receipt["rate"], "23.4567")
        self.assertEqual(receipt["response_bytes"], len(VALID))
        self.assertEqual(receipt["response_sha256"], source.hashlib.sha256(VALID).hexdigest())
        self.assertEqual(receipt["synthetic_arithmetic_check"], "passed")
        self.assertEqual(receipt["source"], source.SOURCE)
        self.assertIn("host reachability not established", receipt["scope"])
        self.assertEqual(source.parse_snapshot(VALID.replace(b"23.4567", b"23"), UTC).rate, Decimal(23))

    def test_holidays_reference_age_and_schema_fail_closed(self):
        self.assertEqual(source.parse_snapshot(VALID.replace(b"2026-12-31", b"2026-12-27"), UTC).rate, Decimal("23.4567"))
        cases = [
            (VALID.replace(b"2026-12-31", b"2026-12-26"), "future_or_stale_reference"),
            (VALID.replace(b"2026-12-31", b"2027-01-02"), "future_or_stale_reference"),
            (VALID.replace(b"2026-12-31", b"2026-12-32"), "invalid_reference_date"),
            (VALID.replace(b"2026-12-31", b"26-12-31"), "invalid_reference_date"),
            (VALID.replace(b'"AED"', b'"USD"'), "wrong_pair"),
            (VALID.replace(b'"INR"', b'"AED"'), "wrong_pair"),
            (VALID.replace(b'"rate":23.4567', b'"price":23.4567'), "invalid_schema"),
            (VALID[:-1]+b',"other":23}', "invalid_schema"),
            (VALID[:-1]+b',"quote":"INR"}', "duplicate_json_key"),
            (b"[]", "invalid_schema"),
            (b"\xff", "invalid_json"),
            (VALID+b"extra", "invalid_json"),
            (b"", "invalid_body_size"),
            (b" "*(source.MAX_BODY+1), "invalid_body_size"),
        ]
        for body, code in cases:
            with self.subTest(code=code, body=body[:100]), self.assertRaisesRegex(source.ContractError, "^"+code+"$"):
                source.parse_snapshot(body, UTC)
        for invalid in (b"0", b"-1", b"1e-99999", b"1e99999", b"1000000", b"NaN", b"Infinity",
                        b'"23.4567"', b"true", b"null", b"23.1234567890123456789012345", b"0.0000001"):
            with self.subTest(value=invalid), self.assertRaisesRegex(source.ContractError, "^invalid_rate$"):
                source.parse_snapshot(VALID.replace(b"23.4567", invalid), UTC)

    def test_fixed_single_request_transport_and_denials(self):
        class Response:
            def __init__(self, body, status=200, hdrs=None):
                self.body = BytesIO(body)
                self.status = status
                self.hdrs = hdrs if hdrs is not None else [("Content-Type", "application/json; charset=utf-8"), ("Content-Length", str(len(body)))]
                self.total_read = 0
                self.closed = 0
            def close(self): self.closed += 1; self.body.close()
            def getheaders(self): return self.hdrs
            def read1(self, n):
                value = self.body.read(n)
                self.total_read += len(value)
                return value
        class Connection:
            def __init__(self, response):
                self.response=response
                self.writes=[]
                self.closed=0
            def request(self, method, path, **kw): self.writes.append((method,path,kw))
            def getresponse(self): return self.response
            def close(self): self.closed+=1
        def run_case(response, code=None):
            connection=Connection(response)
            calls=[]
            def factory(host,port,**kwargs):
                calls.append((host,port,kwargs))
                return connection
            if code:
                with self.assertRaisesRegex(source.ContractError,"^"+code+"$"):
                    source.fetch_contract(connection_factory=factory,clock=lambda:UTC)
            else:
                self.assertEqual(source.fetch_contract(connection_factory=factory,clock=lambda:UTC).rate,Decimal("23.4567"))
            self.assertEqual(len(calls),1)
            host,port,kwargs=calls[0]
            self.assertEqual((host,port,kwargs["timeout"]),(source.HOST,443,source.SOCKET_TIMEOUT))
            self.assertTrue(kwargs["context"].check_hostname)
            self.assertEqual(kwargs["context"].verify_mode,ssl.CERT_REQUIRED)
            self.assertEqual(connection.writes,[("GET","/v2/rate/AED/INR",{"headers":source.HEADERS})])
            self.assertEqual(connection.closed,1)
            self.assertEqual(response.closed,1)
            self.assertLessEqual(response.total_read,source.MAX_BODY+1)
            return response
        run_case(Response(VALID))
        run_case(Response(VALID,hdrs=[("Content-Type","application/json"),("Transfer-Encoding","chunked")]))
        for status,code in [(302,"redirect_refused"),(401,"http_denied"),(403,"http_denied"),(429,"rate_limited"),(500,"upstream_status")]:
            self.assertEqual(run_case(Response(b"not read",status,[("Location","https://elsewhere.invalid")]),code).total_read,0)
        for hdrs,code in [
            ([("Content-Type","text/html")],"unexpected_content_type"),
            ([("Content-Type","application/json"),("Content-Encoding","gzip")],"unsupported_content_encoding"),
            ([("Content-Type","application/json"),("Content-Length",str(source.MAX_BODY+1))],"invalid_body_size"),
            ([("Content-Type","application/json"),("Content-Length","-1")],"invalid_response_framing"),
            ([("Content-Type","application/json"),("Content-Length","3"),("Content-Length","3")],"invalid_response_framing"),
            ([("Content-Type","application/json"),("Transfer-Encoding","chunked"),("Content-Length","3")],"invalid_response_framing"),
            ([("Content-Type","application/json"),("Content-Length","100")],"invalid_response_framing"),
        ]:
            run_case(Response(VALID,hdrs=hdrs),code)
        run_case(Response(b" "*(source.MAX_BODY+10),hdrs=[("Content-Type","application/json")]),"invalid_body_size")

    def test_transport_exception_no_retry_and_cli_requires_exact_approved_ci_scope(self):
        for exc,reason in [(TimeoutError(),"timeout"),(ssl.SSLError(),"tls_error"),(source.socket.gaierror(),"dns_error"),(OSError(),"transport_error")]:
            with patch.object(source.ssl,"create_default_context",return_value=object()), patch.object(source.time,"monotonic",return_value=0):
                factory=unittest.mock.Mock(side_effect=exc)
                with self.assertRaisesRegex(source.ContractError,"^"+reason+"$"):
                    source.fetch_contract(connection_factory=factory)
                factory.assert_called_once()
        env={"GITHUB_ACTIONS":"true","GITHUB_EVENT_NAME":"push","GITHUB_REPOSITORY":source.REPOSITORY.upper(),
             "GITHUB_REF":source.BRANCH,"GITHUB_RUN_ATTEMPT":"1","SOURCE_CONTRACT_NEW_REF":"true","GITHUB_SHA":"a"*40}
        if hasattr(source.signal,"setitimer"):
            self.assertTrue(source.permitted_live_context(env))
        with patch.object(source,"fetch_contract",side_effect=AssertionError("must not fetch")) as fetch, patch("builtins.print"):
            for key,value in [("GITHUB_ACTIONS","false"),("GITHUB_EVENT_NAME","pull_request"),("GITHUB_REPOSITORY","someone/other"),("GITHUB_REF","refs/heads/main"),("GITHUB_RUN_ATTEMPT","2"),("SOURCE_CONTRACT_NEW_REF","false"),("GITHUB_SHA","bad")]:
                altered={**env,key:value}
                self.assertFalse(source.permitted_live_context(altered))
                self.assertEqual(source.main(["--live-contract"],env=altered),2)
            self.assertEqual(source.main([],env=env),2)
            self.assertEqual(source.main(["--live-contract"],env={}),2)
            fetch.assert_not_called()

    def test_reviewed_cli_one_fake_success_or_failure_and_sanitized_receipt(self):
        # Actual CLI control flow, but the transport is mocked explicitly: no
        # public request even in the synthetic allowed CI environment.
        env={"GITHUB_ACTIONS":"true","GITHUB_EVENT_NAME":"push","GITHUB_REPOSITORY":source.REPOSITORY,
             "GITHUB_REF":source.BRANCH,"GITHUB_RUN_ATTEMPT":"1","SOURCE_CONTRACT_NEW_REF":"true","GITHUB_SHA":"b"*40}
        if not hasattr(source.signal,"setitimer"):
            self.skipTest("Linux-only CI live entrypoint; pure fixtures above still run.")
        with patch.object(source,"fetch_contract",return_value=source.parse_snapshot(VALID,UTC)) as fake, patch("builtins.print") as output, patch.object(source.signal,"setitimer") as timer:
            self.assertEqual(source.main(["--live-contract"],env=env),0)
            fake.assert_called_once_with()
            result=json.loads(output.call_args.args[0])
            self.assertEqual((result["status"],result["commit"],result["reference_date"]),("contract_pass","b"*40,"2026-12-31"))
            self.assertEqual(timer.call_args_list,[unittest.mock.call(source.signal.ITIMER_REAL,source.TOTAL_TIMEOUT),unittest.mock.call(source.signal.ITIMER_REAL,0)])
        with patch.object(source,"fetch_contract",side_effect=source.ContractError("http_denied")) as fake, patch("builtins.print") as output, patch.object(source.signal,"setitimer"):
            self.assertEqual(source.main(["--live-contract"],env=env),1)
            fake.assert_called_once_with()
            result=json.loads(output.call_args.args[0])
            self.assertEqual(set(result),{"status","reason","source","commit","scope"})
            self.assertEqual((result["status"],result["reason"]),("contract_failed","http_denied"))


if __name__ == "__main__":
    unittest.main()
