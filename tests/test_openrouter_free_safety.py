"""Strict free-only request preflight; all provider traffic synthetic."""
import json
import unittest
from unittest.mock import patch

import httpx
from backend import deepseek_byok as bounds, openrouter_free_byok as router, providers

KEY="synthetic-free-route-secret"
FREE={"is_free_tier":True,"is_management_key":False,"is_provisioning_key":False,"organization_id":None}
ZERO={"total_credits":0,"total_usage":0}

class RouterFreeSafety(unittest.TestCase):
    def setUp(self):
        self.conn=providers.Connection("openrouter-free-key",KEY,("openrouter/free",),model="openrouter/free",search="off")
        self.calls=[]

    def mock(self,meta,credits=ZERO,usage=None,status=200,reply_patch=None):
        self.calls.clear()
        if usage is None:usage={"cost":0,"is_byok":False}
        def send(req):
            self.calls.append(req.url.path)
            self.assertEqual(req.headers["authorization"],"Bearer "+KEY)
            self.assertNotIn(KEY,str(req.url))
            code=200
            if req.url.path.endswith("/key"):
                body={"data":meta};self.assertEqual(req.method,"GET")
            elif req.url.path.endswith("/credits"):
                body={"data":credits};self.assertEqual(req.method,"GET");code=status
            else:
                self.assertEqual(req.url.path,"/api/v1/chat/completions");self.assertEqual(req.method,"POST")
                payload=json.loads(req.content)
                self.assertEqual(payload["model"],"openrouter/free")
                self.assertEqual(payload["plugins"],[{"id":"web","enabled":False}])
                self.assertEqual(payload["provider"],{"allow_fallbacks":False,"max_price":{"prompt":0,"completion":0,"request":0}})
                self.assertNotIn("tools",payload);self.assertNotIn("models",payload)
                body={"choices":[{"finish_reason":"stop","message":{"content":"Fixture"}}],"usage":usage,**(reply_patch or {})}
            return httpx.Response(code,stream=httpx.ByteStream(json.dumps(body).encode()),headers={"content-type":"application/json"})
        return patch.object(bounds,"_client",side_effect=lambda:httpx.Client(transport=httpx.MockTransport(send),trust_env=False,follow_redirects=False))

    def test_ordinary_free_personal_key_and_zero_credits(self):
        with self.mock(FREE):self.assertEqual(router.reply(self.conn,"Hello"),"Fixture")
        self.assertEqual(self.calls,["/api/v1/key","/api/v1/credits","/api/v1/chat/completions"])

    def test_paid_org_key_and_ambiguous_metadata_never_send(self):
        for meta in ({},{**FREE,"is_free_tier":False},{**FREE,"is_management_key":True},{**FREE,"is_provisioning_key":True},{**FREE,"organization_id":"org-fixture"},{**FREE,"is_free_tier":"true"}):
            with self.subTest(meta=meta),self.mock(meta):
                with self.assertRaisesRegex(router.FreeSafetyError,"No generation was sent"):router.reply(self.conn,"Hello")
                self.assertEqual(self.calls,["/api/v1/key"])

    def test_discovery_rejects_overprivileged_or_ambiguous_keys_before_catalog(self):
        for meta in ({},{**FREE,"is_management_key":True},{**FREE,"is_provisioning_key":True},{**FREE,"organization_id":"org-fixture"},{**FREE,"is_free_tier":False}):
            with self.subTest(meta=meta),self.mock(meta):
                with self.assertRaisesRegex(router.FreeSafetyError,"personal Free-tier inference key"):router.discover(KEY)
                self.assertEqual(self.calls,["/api/v1/key"])

    def test_positive_or_ambiguous_credits_never_send(self):
        for data,code in (({},200),({**ZERO,"total_credits":0.01},200),({**ZERO,"active_grant_total":5},200),({**ZERO,"grants":[{"amount":1}]},200),(ZERO,403)):
            with self.subTest(data=data,code=code),self.mock(FREE,data,status=code):
                with self.assertRaisesRegex(router.FreeSafetyError,"No generation was sent"):router.reply(self.conn,"Hello")
                self.assertEqual(self.calls,["/api/v1/key","/api/v1/credits"])

    def test_zero_key_cap_never_substitutes_for_verified_zero_credits(self):
        meta={**FREE,"limit":0,"limit_remaining":0,"include_byok_in_limit":True}
        for credits,status in ((ZERO,403),({**ZERO,"total_credits":1},200)):
            with self.subTest(credits=credits,status=status),self.mock(meta,credits,status=status):
                with self.assertRaises(router.FreeSafetyError):router.reply(self.conn,"Hello")
            self.assertEqual(self.calls,["/api/v1/key","/api/v1/credits"])
        with self.mock(meta):self.assertEqual(router.reply(self.conn,"Hello"),"Fixture")
        self.assertEqual(self.calls,["/api/v1/key","/api/v1/credits","/api/v1/chat/completions"])

    def test_http_200_error_tool_call_and_paid_model_never_publish(self):
        for reply in ({"error":{"message":"provider error"}},{"choices":[{"error":{"message":"provider error"},"finish_reason":"stop","message":{"content":"Fixture"}}]},{"model":"vendor/paid"},{"choices":[{"finish_reason":"stop","message":{"content":"Fixture","tool_calls":[{"id":"fixture"}]}}]}):
            with self.subTest(reply=reply),self.mock(FREE,reply_patch=reply):
                with self.assertRaises(router.ModelError):router.reply(self.conn,"Hello")
                self.assertEqual(self.calls,["/api/v1/key","/api/v1/credits","/api/v1/chat/completions"])

    def test_reported_nonzero_cost_or_byok_result_stops_no_retries(self):
        for usage in ({},{"cost":0.1},{"cost":0,"is_byok":True},{"cost":False}):
            with self.subTest(usage=usage),self.mock(FREE,usage=usage):
                with self.assertRaisesRegex(router.FreeSafetyError,"did not confirm zero-cost"):router.reply(self.conn,"Hello")
                self.assertEqual(self.calls,["/api/v1/key","/api/v1/credits","/api/v1/chat/completions"])

if __name__=="__main__":unittest.main()
