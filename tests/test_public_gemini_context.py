"""Additional public personal Gemini context review gate, synthetic only."""
import json
import os
import unittest
from unittest.mock import patch
from backend import providers,gemini_context as context
from tests import test_public_personal_byok as fixture
from tests import test_unified_provider_keys as keys

class PublicContext(unittest.TestCase):
    setUp=fixture.PublicHTTP.setUp
    client=fixture.PublicHTTP.client
    signup=fixture.PublicHTTP.signup
    setup_pilot=fixture.PublicHTTP.setup_pilot
    configure=fixture.PublicHTTP.configure
    pending=fixture.PublicHTTP.pending
    select=fixture.PublicHTTP.select

    def test_public_requires_independent_review_and_isolates_two_accounts(self):
        self.configure()
        with patch.object(self.accounts,"allow",return_value=True),patch.object(providers,"discover",return_value=("gemini-3.5-flash-lite",)):
            a=self.select(self.a,self.pending(self.a,"gemini-typed",fixture.KEY_A),fixture.KEY_A)["personal"]
            b=self.select(self.b,self.pending(self.b,"gemini-typed",fixture.KEY_B),fixture.KEY_B)["personal"]
        def send(client,conn,message,thread="__draft__",attachments=()):
            return client.post("/api/chat",headers={"X-Oxygen-Provider":conn["revision"]},json={"message":message,"threadId":thread,
               "attachments":list(attachments),"geminiTextCurrentTurn":True,"geminiContextConsent":True})
        with patch.dict(os.environ,{"CHATTPG_PUBLIC_GEMINI_CONTEXT_REVIEWED":"0"}),patch("backend.verified_og_text.reply") as reply:
            self.assertIn('"publicGeminiContext": false',self.a.get("/account.js").text)
            self.assertEqual(send(self.a,a,"first private").status_code,400)
            reply.assert_not_called()
        calls=[]
        def reply(conn,prompt,cancelled):
            calls.append((conn.key,prompt))
            self.assertNotIn(fixture.KEY_A,prompt);self.assertNotIn(fixture.KEY_B,prompt)
            if conn.key==fixture.KEY_A:self.assertNotIn("Other account PRIVATE",prompt)
            if conn.key==fixture.KEY_B:self.assertNotIn("First account PRIVATE",prompt)
            return "Synthetic context reply"
        with patch.dict(os.environ,{"CHATTPG_PUBLIC_GEMINI_CONTEXT_REVIEWED":"1"}),patch("backend.verified_og_text.reply",side_effect=reply):
            for client in (self.a,self.b):
                self.assertIn('"publicGeminiContext": true',client.get("/account.js").text)
                self.assertIn('"hostedOwnerRouterKey": false',client.get("/account.js").text)
            ra=send(self.a,a,"First account PRIVATE")
            self.assertEqual(ra.status_code,200,ra.text)
            rb=send(self.b,b,"Other account PRIVATE")
            self.assertEqual(rb.status_code,200,rb.text)
            ta,tb=ra.json()["threadId"],rb.json()["threadId"]
            self.assertNotEqual(ta,tb)
            file=self.a.post("/api/attachments",headers={"X-Chat-Upload":"1","X-File-Name":"fixture.txt"},content=b"First account FILE")
            self.assertEqual(file.status_code,200,file.text)
            before=len(calls)
            self.assertIn(send(self.b,b,"Read first file",thread=tb,attachments=[file.json()]).status_code,(409,502))
            self.assertIn(send(self.b,b,"Read first thread",thread=ta).status_code,(409,502))
            self.assertEqual(len(calls),before)
            self.assertEqual(send(self.a,a,"Read this file",thread=ta,attachments=[file.json()]).status_code,200)
            self.assertIn("First account PRIVATE",calls[-1][1])
            self.assertIn("First account FILE",calls[-1][1])
            self.assertEqual(send(self.b,b,"Follow up",thread=tb).status_code,200)
            self.assertIn("Other account PRIVATE",calls[-1][1])
            self.assertNotIn("First account FILE",calls[-1][1])
            # Even an existing public key cannot broaden context if its
            # independently reviewed operator gate is switched off.
            self.server.hosted_verified_text_api.public_personal=False
            self.assertEqual(send(self.a,a,"After public gate disabled",thread=ta).status_code,400)

if __name__=="__main__":unittest.main()
