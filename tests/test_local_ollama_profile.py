"""Real loopback HTTP Ollama/App fixtures. No model, hardware, or external API."""
import ctypes
import http.client
import json
import os
import tempfile
import unittest
import httpx
from functools import partial
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from types import SimpleNamespace
from unittest.mock import patch

from app import Chat, Handler
from backend import local_ollama_profile as profile
from backend.assistant_state import AssistantState
from backend.model import DEFAULT_MODEL, HybridRouterAdapter, ModelError, OllamaAdapter, OllamaUnavailable
from backend.transcribe import TestTranscriptionAdapter, TranscriptionJobs


def tag(name, size):
    return {"name": name, "size": size}


class SyntheticOllamaHandler(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def respond(self, data, status=200):
        raw = data if isinstance(data, bytes) else json.dumps(data).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        self.server.calls.append((self.path, None))
        if self.path == "/api/tags":
            return self.respond(self.server.raw if self.server.raw is not None else {"models": self.server.models})
        self.respond({"error": "unexpected endpoint"}, 404)

    def do_POST(self):
        payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        name = payload.get("model")
        self.server.calls.append((self.path, name))
        if hasattr(self.server,"payloads"): self.server.payloads.append((self.path,payload))
        if self.path == "/api/show":
            return self.respond(self.server.details.get(name, {"capabilities": ["completion"]}))
        if self.path == "/api/chat":
            return self.respond({"message": {"content": "Fixture reply."}, "done_reason": "stop"})
        self.respond({"error": "unexpected endpoint"}, 404)


def run_server(server):
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return thread


class LocalOllamaProfileTests(unittest.TestCase):
    def setUp(self):
        folder = self.enterContext(tempfile.TemporaryDirectory())
        self.database = Path(folder) / "assistant.sqlite3"
        self.state = AssistantState(self.database)
        self.ollama = ThreadingHTTPServer(("127.0.0.1", 0), SyntheticOllamaHandler)
        self.ollama.models = [tag("qwen3:8b", 4*profile.GIB), tag("qwen3:0.6b", profile.GIB//2),
                              tag("qwen3:4b", 2*profile.GIB)]  # default absent
        self.ollama.raw = None
        self.ollama.details = {}
        self.ollama.calls = []
        self.ollama.payloads = []
        run_server(self.ollama)
        self.addCleanup(self.ollama.server_close)
        self.addCleanup(self.ollama.shutdown)
        self.enterContext(patch.dict(os.environ, {"BOT_HOSTED":"0", "BOT_OLLAMA_HOST":"127.0.0.1",
            "BOT_OLLAMA_PORT":str(self.ollama.server_port), "RENDER":"", "OXYGEN_UNIFIED_ENTRY":""}))

    def router(self, default=DEFAULT_MODEL, **kwargs):
        return HybridRouterAdapter(default, self.state.get_config, **kwargs)

    def reply(self, router):
        return router.reply([{"role":"user", "content":"Write a greeting."}])

    def chat_calls(self):
        return [name for path, name in self.ollama.calls if path == "/api/chat"]

    def test_low_high_installed_fit_is_deterministic_and_sticky(self):
        low, high = self.router(), self.router()
        with patch.object(profile, "available_ram_bytes", return_value=4*profile.GIB):
            status = low.status()
        self.assertTrue(status["ready"])
        self.assertEqual(status["model"], "qwen3:0.6b")
        self.assertTrue(status["localOllamaSelection"]["automatic"])
        self.assertIn("GPU memory is not measured", status["message"])
        with patch.object(profile, "available_ram_bytes", return_value=24*profile.GIB):
            status = high.status()
        self.assertEqual(status["model"], "qwen3:8b")
        self.assertEqual(status["localOllamaSelection"]["modelBytes"], 4*profile.GIB)
        self.assertEqual(status["installedOllamaModels"], ["qwen3:0.6b", "qwen3:4b", "qwen3:8b"])
        with patch.object(profile, "available_ram_bytes", side_effect=AssertionError("selection must not thrash")):
            self.assertEqual(high.status()["model"], "qwen3:8b")
            self.assertEqual(self.reply(high), "Fixture reply.")
        self.assertEqual(self.chat_calls(), ["qwen3:8b"])
        self.assertTrue(all(path in {"/api/tags", "/api/show", "/api/chat"} for path, _ in self.ollama.calls))
        self.assertFalse(self.state.get_config()["_ollama_model_explicit"])
        self.assertNotIn("_ollama_model_explicit", self.state.public_config())

    def test_explicit_saved_default_missing_manual_choice_and_explicit_reset(self):
        router = self.router()
        self.state.update_config({"ollama_model": DEFAULT_MODEL})
        with patch.object(profile, "available_ram_bytes", side_effect=AssertionError("explicit choice not automatic")):
            status = router.status()
            self.assertFalse(status["ready"])
            self.assertEqual(status["model"], DEFAULT_MODEL)
            self.assertFalse(status["localOllamaSelection"]["automatic"])
            with self.assertRaises(ModelError):
                self.reply(router)
            self.assertFalse(self.chat_calls())
            self.state.update_config({"ollama_model": "qwen3:4b"})
            self.assertEqual(router.status()["model"], "qwen3:4b")
            self.assertEqual(self.reply(router), "Fixture reply.")
        self.assertEqual(self.chat_calls(), ["qwen3:4b"])
        self.state.update_config({"ollama_model": ""})
        with patch.object(profile, "available_ram_bytes", return_value=24*profile.GIB):
            self.assertEqual(router.status()["model"], "qwen3:8b")
        self.assertFalse(self.state.get_config()["_ollama_model_explicit"])
        with patch.object(profile, "available_ram_bytes", side_effect=AssertionError("CLI choice is explicit")):
            self.assertEqual(self.router("qwen3:4b", auto_local_model=False).status()["model"], "qwen3:4b")

    def test_unknown_ram_unknown_models_and_bad_completion_require_manual(self):
        with patch.object(profile, "available_ram_bytes", return_value=None):
            router = self.router()
            status = router.status()
            self.assertFalse(status["ready"])
            self.assertEqual(status["model"], "")
            self.assertTrue(status["localOllamaSelection"]["manualRequired"])
            self.assertIn("could not be measured", status["message"])
            self.assertIn("qwen3:4b", status["installedOllamaModels"])
            with self.assertRaises(ModelError): self.reply(router)
        self.ollama.models = [tag("custom/chat:v1", profile.GIB)]
        with patch.object(profile, "available_ram_bytes", return_value=24*profile.GIB):
            router = self.router()
            self.assertFalse(router.status()["ready"])
            self.assertEqual(router.status()["installedOllamaModels"], ["custom/chat:v1"])
            self.state.update_config({"ollama_model": "custom/chat:v1"})
            self.assertTrue(router.status()["ready"])
            self.assertEqual(self.reply(router), "Fixture reply.")
        self.state.update_config({"ollama_model": ""})
        self.ollama.models = [tag("qwen3:4b", 2*profile.GIB), tag("qwen3:0.6b", profile.GIB//2)]
        self.ollama.details["qwen3:4b"] = {"capabilities": ["embedding"]}
        with patch.object(profile, "available_ram_bytes", return_value=24*profile.GIB):
            self.assertEqual(self.router().status()["model"], "qwen3:0.6b")
        self.ollama.details["qwen3:0.6b"] = {"capabilities": []}
        with patch.object(profile, "available_ram_bytes", return_value=24*profile.GIB):
            self.assertFalse(self.router().status()["ready"])
        self.assertEqual(self.chat_calls(), ["custom/chat:v1"])

    def test_malformed_oversized_cloud_and_unavailable_catalog(self):
        self.ollama.models = [tag("qwen3:4b-cloud", profile.GIB),
            {"name":"qwen3:8b", "size":4*profile.GIB, "remote_host":"fixture.invalid"},
            {"name":"../unsafe:v1", "size":1}, tag("custom/no-size:v1", True)]
        with patch.object(profile, "available_ram_bytes", return_value=24*profile.GIB):
            status = self.router().status()
            self.assertFalse(status["ready"])
            self.assertEqual(status["installedOllamaModels"], ["custom/no-size:v1"])
        self.ollama.raw = b"x"*(profile.MAX_TAG_BYTES+1)
        self.assertIn("limit", self.router().status()["message"])
        self.ollama.raw = b'{"models":"bad"}'
        self.assertIn("invalid model list", self.router().status()["message"])
        self.ollama.raw = None
        self.ollama.models = [tag(f"fixture{i}:v1", 1) for i in range(profile.MAX_MODELS+1)]
        self.assertIn("too large", self.router().status()["message"])
        with patch.object(OllamaAdapter, "_request", side_effect=OllamaUnavailable("fixture")):
            status = self.router().status()
            self.assertFalse(status["ready"])
            self.assertIn("Start Ollama", status["message"])
        self.assertFalse(self.chat_calls())

    def test_explicit_byok_without_key_and_hosted_boundary(self):
        self.state.update_config({"provider": "openai"})
        with patch("backend.model.httpx.get", side_effect=AssertionError("no real API")), \
             patch("backend.model.httpx.stream", side_effect=AssertionError("no real API")), \
             patch.object(profile, "available_ram_bytes", side_effect=AssertionError("no automatic choice for BYOK")):
            router = self.router()
            status = router.status()
            self.assertEqual(status["provider"], "openai")
            self.assertFalse(status["ready"])
            with self.assertRaises(ModelError): self.reply(router)
        self.assertFalse(self.chat_calls())
        with patch.dict(os.environ, {"BOT_HOSTED":"1", "BOT_PROVIDER":"ollama", "BOT_MODELS":"qwen3:4b"}), \
             patch.object(profile, "available_ram_bytes", side_effect=AssertionError("hosted must not profile hardware")):
            status = self.router("qwen3:4b").status()
            self.assertEqual(status["model"], "qwen3:4b")
            self.assertEqual(status["installedOllamaModels"], ["qwen3:4b"])
            self.assertNotIn("localOllamaSelection", status)

    def test_explicit_local_image_requires_compatible_selection_and_synthetic_byok_routes(self):
        self.ollama.models.append(tag("qwen3-vl:2b", profile.GIB))
        self.ollama.details["qwen3-vl:2b"] = {"capabilities":["completion","vision"]}
        self.state.update_config({"ollama_model":"qwen3:4b"})
        router=self.router();router.database=self.database
        with patch("backend.model.vision_inputs", return_value=["synthetic-image-data"]):
            result=router.reply([{"role":"user","content":"Describe this attachment", "attachments":[{"name":"fixture.png","content":"Fixture OCR"}]}])
        self.assertEqual(result,"Fixture reply.")
        chat_payload=[payload for path,payload in self.ollama.payloads if path=="/api/chat"][-1]
        self.assertEqual(chat_payload["model"],"qwen3:4b")
        self.assertFalse(any("images" in m for m in chat_payload["messages"]))
        self.assertIn("Only OCR text and metadata",chat_payload["messages"][0]["content"])
        self.state.update_config({"provider":"gemini", "gemini_api_key":"synthetic-fixture-key", "gemini_model":"gemini-2.5-flash"})
        with patch("backend.model.httpx.get",return_value=httpx.Response(200,json={"name":"models/gemini-2.5-flash"})) as metadata, \
             patch("backend.model.GeminiAdapter.reply",return_value="Synthetic explicit API reply.") as reply:
            status=router.status();self.assertEqual(status["provider"],"gemini");self.assertTrue(status["ready"])
            self.assertEqual(self.reply(router),"Synthetic explicit API reply.")
            metadata.assert_called_once();reply.assert_called_once()
        self.assertEqual(self.chat_calls(),["qwen3:4b"])

    def test_actual_local_settings_route_and_explicit_selection(self):
        router = self.router()
        chat = Chat(self.database, router)
        handler = partial(Handler, chat=chat, transcriber=TranscriptionJobs(TestTranscriptionAdapter()))
        server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        server.local_personal_keys = True
        run_server(server)
        self.addCleanup(chat.browser.close)
        self.addCleanup(chat.scheduler.stop)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        def request(method, path, payload=None):
            conn = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=20)
            try:
                conn.request(method, path, body=json.dumps(payload).encode() if payload is not None else None,
                             headers={"Content-Type":"application/json"} if payload is not None else {})
                response = conn.getresponse()
                return response.status, json.loads(response.read())
            finally: conn.close()
        with patch.object(profile, "available_ram_bytes", return_value=4*profile.GIB):
            status, data = request("GET", "/api/settings")
            self.assertEqual(status, 200)
            self.assertEqual(data["modelStatus"]["model"], "qwen3:0.6b")
            self.assertNotIn("_ollama_model_explicit", data["config"])
            status, data = request("POST", "/api/settings", {"provider":"ollama", "ollama_model":"qwen3:4b"})
            self.assertEqual(status, 200)
            self.assertEqual(data["modelStatus"]["model"], "qwen3:4b")
            self.assertFalse(data["modelStatus"]["localOllamaSelection"]["automatic"])
            status, data = request("POST", "/api/settings", {"ollama_model":""})
            self.assertEqual(status, 200)
            self.assertEqual(data["modelStatus"]["model"], "qwen3:0.6b")
        self.assertFalse(self.chat_calls())


class AvailableMemoryTests(unittest.TestCase):
    def test_synthetic_windows_success_and_failure(self):
        def memory(pointer):
            pointer._obj.ullAvailPhys = 6*profile.GIB
            return 1
        with patch.object(profile.os, "name", "nt"), patch.object(ctypes, "windll", SimpleNamespace(kernel32=SimpleNamespace(GlobalMemoryStatusEx=memory)), create=True):
            self.assertEqual(profile.available_ram_bytes(), 6*profile.GIB)
        with patch.object(profile.os, "name", "nt"), patch.object(ctypes, "windll", SimpleNamespace(kernel32=SimpleNamespace(GlobalMemoryStatusEx=lambda _:0)), create=True):
            self.assertIsNone(profile.available_ram_bytes())

    def test_synthetic_posix_fallback_and_unknown_signal(self):
        with patch.object(profile.os, "name", "posix"), patch.object(profile.sys, "platform", "darwin"), patch.object(profile.os, "sysconf", side_effect=[1024,4096]):
            self.assertEqual(profile.available_ram_bytes(), 1024*4096)
        with patch.object(profile.os, "name", "posix"), patch.object(profile.sys, "platform", "darwin"), patch.object(profile.os, "sysconf", side_effect=ValueError):
            self.assertIsNone(profile.available_ram_bytes())


if __name__ == "__main__": unittest.main()
