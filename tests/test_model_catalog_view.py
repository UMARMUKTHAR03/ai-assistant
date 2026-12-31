"""Offline fixtures only: full display catalog must never widen model dispatch."""
import json
import unittest
from unittest.mock import patch

import httpx

from backend import catalog_view as view, deepseek_byok as bounds, providers
from tests.test_deepseek_byok import stream

KEY="synthetic-catalog-only-key"
def upstream(body,status=200):
    return stream(json.dumps(body).encode(),status,"application/json")


class ModelCatalogViewTests(unittest.TestCase):
    def test_paged_listing_includes_video_but_session_rejects_video_as_chat(self):
        paths=[]
        def handler(req):
            self.assertEqual(req.method,"GET")
            self.assertEqual(req.url.host,"api.openai.com")
            self.assertEqual(req.headers["Authorization"],"Bearer "+KEY)
            paths.append(req.url.params.get("after"))
            ids=["gpt-6.2-astra","sora-2"] if len(paths)==1 else ["ft:special:user:model","gpt-image-fixture"]
            return upstream({"object":"list","data":[{"id":i,"object":"model"} for i in ids],
                             "has_more":len(paths)==1,"last_id":ids[-1]})
        store=providers.SessionConnections()
        select={"action":"discover","provider":"openai-typed","key":KEY,"activeRevision":"","consent":True,"unifiedSpeech":True}
        try:
            with patch.object(bounds,"_client",side_effect=lambda:httpx.Client(transport=httpx.MockTransport(handler))):
                p=store.change("s","u",select,local_text=True,current=lambda:True)["pending"]
            self.assertEqual(paths,[None,"sora-2"])
            self.assertEqual(tuple(p["models"]),("gpt-6.2-astra",))
            rows=dict(p["listedCatalog"])
            self.assertEqual(rows["sora-2"],"video")
            self.assertEqual(rows["gpt-image-fixture"],"image")
            self.assertIn("ft:special:user:model",rows)
            self.assertNotIn(KEY,repr(p))
            connect=dict(action="connect",model="sora-2",revision=p["revision"],activeRevision="",search="off",speech="",consent=True,unifiedSpeech=True)
            with self.assertRaises(ValueError):store.change("s","u",connect,local_text=True,current=lambda:True)
            with self.assertRaises(ValueError):store.change("other","u",{**connect,"model":"gpt-6.2-astra"},local_text=True,current=lambda:True)
        finally:store.revoke("s")

    def test_media_only_and_auth_failures_are_not_invented_chat(self):
        def get(body,code=200):
            def handler(req):
                self.assertEqual(req.method,"GET")
                return upstream(body,code)
            return patch.object(bounds,"_client",side_effect=lambda:httpx.Client(transport=httpx.MockTransport(handler)))
        data={"object":"list","data":[{"id":"sora-2","object":"model"}]}
        with view.capture(True) as ids,get(data):
            self.assertEqual(providers.discover("openai-typed",KEY),())
            self.assertEqual(view.public(ids,set()),(("sora-2","video"),))
        self.assertFalse(view.has_rows())
        for code in (401,403,404,429):
            with self.subTest(code=code),view.capture(True),get({"message":KEY},code):
                with self.assertRaisesRegex(view.CatalogStatusError,str(code)) as e:
                    providers.discover("openai-typed",KEY)
                self.assertNotIn(KEY,str(e.exception))

    def test_openrouter_catalog_is_key_scoped_and_paid_rows_display_only(self):
        paths=[]
        def handler(req):
            self.assertEqual(req.method,"GET")
            self.assertEqual(req.headers["Authorization"],"Bearer "+KEY)
            paths.append(req.url.path)
            if req.url.path=="/api/v1/key":
                return upstream({"data":{"is_free_tier":True,"is_management_key":False,
                                           "is_provisioning_key":False,"organization_id":None}})
            self.assertEqual(req.url.path,"/api/v1/models/user")
            self.assertEqual(req.url.params.get("output_modalities"),"all")
            text={"output_modalities":["text"]}
            rows=[{"id":"vendor/fixture:free","architecture":text,"pricing":{"prompt":"0","completion":"0"}},
                  {"id":"vendor/paid","architecture":text,"pricing":{"prompt":"1","completion":"1"}},
                  {"id":"vendor/video:free","architecture":{"output_modalities":["video"]},
                   "pricing":{"prompt":"0","completion":"0"}}]
            return upstream({"data":rows})
        with view.capture(True) as captured,patch.object(bounds,"_client",side_effect=lambda:httpx.Client(transport=httpx.MockTransport(handler))):
            selectable=providers.discover("openrouter-free-key",KEY)
            self.assertEqual(selectable,("vendor/fixture:free",))
            self.assertEqual(dict(view.public(captured,set(selectable))),
                {"vendor/fixture:free":"text","vendor/paid":"text","vendor/video:free":"video"})
        self.assertEqual(paths,["/api/v1/key","/api/v1/models/user"])
        self.assertFalse(view.has_rows())

    def test_context_isolated_and_never_exports_untrusted_labels(self):
        with view.capture(True) as first:
            view.record("groq",[{"id":"whisper-large-v3","description":KEY} ,{"id":KEY},{"id":"<html>"}],KEY)
            with view.capture(True) as second:
                self.assertFalse(view.has_rows())
                view.record("anthropic",[{"id":"private-model","type":"model","display_name":KEY}],KEY)
                self.assertEqual(set(second),{"private-model"})
            self.assertEqual(view.public(first,set()),(("whisper-large-v3","transcription"),))
        self.assertFalse(view.has_rows())
