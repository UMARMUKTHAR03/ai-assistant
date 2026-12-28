"""Real local signed-in-free Model & API UI using only synthetic Ollama metadata.

Run with OXYGEN_TEST_CHROMIUM; no microphone, model download or external API.
"""
import os
from functools import partial
from http.server import ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from playwright.sync_api import expect, sync_playwright

from app import Chat, Handler
from backend import local_ollama_profile as profile
from backend.assistant_state import AssistantState
from backend.model import DEFAULT_MODEL, HybridRouterAdapter
from backend.transcribe import TestTranscriptionAdapter, TranscriptionJobs
from tests.test_local_ollama_profile import SyntheticOllamaHandler, run_server, tag


def run():
    with TemporaryDirectory() as tmp, sync_playwright() as pw:
        ollama = ThreadingHTTPServer(("127.0.0.1", 0), SyntheticOllamaHandler)
        ollama.models = [tag("qwen3:4b", 2*profile.GIB), tag("qwen3:0.6b", profile.GIB//2)]
        ollama.details, ollama.raw, ollama.calls = {}, None, []
        run_server(ollama)
        try:
            with patch.dict(os.environ, {"BOT_HOSTED":"0", "BOT_OLLAMA_HOST":"127.0.0.1",
                                          "BOT_OLLAMA_PORT":str(ollama.server_port), "RENDER":"", "OXYGEN_UNIFIED_ENTRY":""}), \
                 patch.object(profile, "available_ram_bytes", return_value=4*profile.GIB), \
                 patch("backend.model.httpx.get", side_effect=AssertionError("no real provider")), \
                 patch("backend.model.httpx.stream", side_effect=AssertionError("no real provider")):
                database=Path(tmp)/"assistant.sqlite3"
                state=AssistantState(database)
                router=HybridRouterAdapter(DEFAULT_MODEL, state.get_config)
                chat=Chat(database,router)
                server=ThreadingHTTPServer(("127.0.0.1",0),partial(Handler,chat=chat,transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
                server.local_personal_keys=True
                run_server(server)
                origin=f"http://127.0.0.1:{server.server_port}"
                browser=pw.chromium.launch(executable_path=os.getenv("OXYGEN_TEST_CHROMIUM"),args=["--disable-background-networking"])
                context=browser.new_context(viewport={"width":1363,"height":936},reduced_motion="reduce",locale="en-US",service_workers="block")
                blocked=[]
                def guard(route):
                    if route.request.url.startswith(origin+"/"): return route.continue_()
                    blocked.append(route.request.url);return route.abort()
                context.route("**/*",guard)
                try:
                    page=context.new_page();page.goto(origin,wait_until="domcontentloaded")
                    loc=page.locator;expect(loc("#message")).to_be_enabled()
                    def open_settings():
                        loc("#composer-model-pill").click()
                        page.get_by_role("button",name="Model & API settings",exact=True).click()
                        expect(loc("#settings-dialog")).to_be_visible()
                        expect(loc("#cfg-ollama-auto-row")).to_be_visible()
                    def save():
                        loc("#settings-form").get_by_role("button",name="Save settings",exact=True).click()
                        expect(loc("#settings-save-status")).to_contain_text("Saved.")
                    def close():
                        loc("#settings-close-btn").click();expect(loc("#settings-dialog")).to_be_hidden()
                    out=os.getenv("OXYGEN_LOCAL_PROFILE_SHOTS")
                    def snap(name):
                        if out: page.screenshot(path=str(Path(out)/name),animations="disabled")
                    open_settings()
                    auto, model, note = loc("#cfg-ollama-auto"),loc("#cfg-ollama-model"),loc("#cfg-ollama-selection-note")
                    expect(auto).to_be_checked();expect(model).to_be_disabled();expect(model).to_have_value("qwen3:0.6b")
                    expect(note).to_contain_text("Automatically selected installed qwen3:0.6b")
                    expect(note).to_contain_text("GPU memory is not measured")
                    assert loc("#ollama-models-list option").evaluate_all("rows=>rows.map(row=>row.value)")==["qwen3:0.6b","qwen3:4b"]
                    snap("local-auto-profile.png")
                    auto.uncheck();expect(model).to_be_enabled();model.fill("qwen3:4b");save()
                    expect(auto).not_to_be_checked();expect(model).to_have_value("qwen3:4b")
                    assert state.get_config()["ollama_model"]=="qwen3:4b"
                    assert state.get_config()["_ollama_model_explicit"]
                    snap("local-manual-profile.png")
                    close();open_settings();expect(auto).not_to_be_checked();expect(model).to_have_value("qwen3:4b")
                    auto.check();save();expect(auto).to_be_checked();expect(model).to_have_value("qwen3:0.6b")
                    assert not state.get_config()["_ollama_model_explicit"]
                    # Explicitly choosing API without credentials does not use the
                    # installed local model as a silent fallback or send anything.
                    loc("#cfg-provider").select_option("gemini");save()
                    expect(loc("#settings-save-status")).to_contain_text("Enter a Gemini API key")
                    expect(note).to_contain_text("explicitly chosen API provider")
                    close();expect(loc("#message")).to_be_disabled()
                    open_settings();loc("#cfg-provider").select_option("ollama");save();close();expect(loc("#message")).to_be_enabled()
                    assert not blocked,blocked
                    assert all(path in {"/api/tags","/api/show"} for path,_ in ollama.calls),ollama.calls
                    print("PASS actual local browser: RAM-fit recommendation, genuine installed list, manual save/reopen, explicit Auto reset, explicitly selected missing-key BYOK fails closed; no chat/download/external requests",flush=True)
                finally:
                    context.close();browser.close();server.shutdown();server.server_close();chat.scheduler.stop();chat.browser.close()
        finally:
            ollama.shutdown();ollama.server_close()


if __name__=="__main__": run()
