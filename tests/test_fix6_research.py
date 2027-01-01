"""Fix6: explicit current-source routing, static known city, no model fallback."""
from datetime import datetime,timedelta,timezone
import json
import os
import sqlite3
import socket
import unittest
from unittest.mock import patch
from backend import research,source_diagnostics,source_budget
from tests import test_shared_main_chat as shared_fixture
from tests import test_assistant_flow
import httpx

CITY="What is the weather in Abu Dhabi now?"
UNITS={"time":"unixtime","temperature_2m":"°C","apparent_temperature":"°C","wind_speed_10m":"km/h","relative_humidity_2m":"%"}
def forecast(stamp=None):
    return {"current_units":UNITS.copy(),"current":{"time":int(stamp or datetime.now(timezone.utc).timestamp()),
        "temperature_2m":24.5,"apparent_temperature":23,"wind_speed_10m":9,"relative_humidity_2m":52}}

class WeatherSourceTests(unittest.TestCase):
    def setUp(self):
        with source_budget._LOCK:
            source_budget._GLOBAL.clear();source_budget._ACCOUNTS.clear();source_budget._CACHE.clear()
    def test_exact_city_no_geocoding_and_data_attribution(self):
        with patch("backend.research._public_read",return_value=json.dumps(forecast()).encode()) as read:
            rows=research.find_sources("weather",CITY,fixed_only=True)
            read.assert_called_once()
        url=read.call_args.args[0]
        self.assertIn("latitude=24.45118&longitude=54.39696",url)
        self.assertTrue(url.startswith("https://api.open-meteo.com/v1/forecast?"))
        self.assertEqual(rows[0]["publisher"],"Open-Meteo")
        self.assertIn("24.5°C",rows[0]["detail"])
        self.assertIn("estimate",rows[0]["detail"])
        self.assertEqual(rows[1]["url"],"https://www.geonames.org/292968")
    def test_tamil_known_city_requires_explicit_alias(self):
        with patch("backend.research._public_read",return_value=json.dumps(forecast()).encode()) as read:
            rows=research.find_sources("weather","அபுதாபி வானிலை இப்போது என்ன?",fixed_only=True)
            self.assertEqual(rows[0]["publisher"],"Open-Meteo")
            self.assertIn("latitude=24.45118",read.call_args.args[0])
            self.assertEqual(read.call_count,1)
    def test_invalid_or_stale_never_invent_or_fallback(self):
        for bad, reason in ((forecast((datetime.now(timezone.utc)-timedelta(hours=3)).timestamp()),"stale"),
                ({**forecast(),"current_units":{**UNITS,"temperature_2m":"°F"}},"invalid_response"),
                ({**forecast(),"current":{**forecast()["current"],"temperature_2m":True}},"invalid_response")):
            with self.subTest(reason=reason),source_diagnostics.capture() as d,patch("backend.research._public_read",return_value=json.dumps(bad)),patch("backend.research.search_configured_web",side_effect=AssertionError("No alternate paid search")):
                self.assertEqual(research.find_sources("weather",CITY),[])
                self.assertEqual(d.reason,reason)
    def test_cache_hit_not_reserved_and_dns_classification(self):
        url="https://api.open-meteo.com/v1/forecast?latitude=24.45118&longitude=54.39696"
        source_budget.cache(url,b"fixture")
        with patch.object(source_budget,"allow") as budget,patch("backend.research.httpx.stream") as read:
            self.assertEqual(research._public_read(url),b"fixture")
            budget.assert_not_called();read.assert_not_called()
        with source_budget._LOCK:source_budget._CACHE.clear()
        error=httpx.ConnectError("private body")
        error.__cause__=socket.gaierror(socket.EAI_AGAIN,"private dns")
        with source_diagnostics.capture() as d,patch("backend.research.httpx.stream",side_effect=error):
            self.assertEqual(research._public_read(url),b"")
            self.assertEqual((d.stage,d.reason),("forecast","dns"))
            self.assertNotIn("private",source_diagnostics.failure_text(d.reason))
    def test_dns_http_rate_and_offline_failure(self):
        for exc,reason in ((httpx.ConnectError("private diagnostic"),"network"),(httpx.ReadTimeout("private diagnostic"),"timeout")):
            with source_diagnostics.capture() as d,patch("backend.research.httpx.stream",side_effect=exc) as read:
                self.assertEqual(research.find_sources("weather",CITY),[])
                self.assertEqual(d.reason,reason)
                read.assert_called_once()
                self.assertNotIn("private diagnostic",source_diagnostics.failure_text(d.reason))
        with source_diagnostics.capture() as d,patch("backend.research.httpx.stream") as read:
            read.return_value.__enter__.return_value.status_code=429
            self.assertEqual(research.find_sources("weather",CITY),[]);self.assertEqual(d.reason,"rate_limited")
            read.assert_called_once()
        with source_diagnostics.capture() as d,patch.dict(os.environ,{"CHATTPG_OFFLINE_RESEARCH":"1"}),patch("backend.research._public_read") as read:
            self.assertEqual(research.find_sources("weather",CITY),[]);self.assertEqual(d.reason,"offline")
            read.assert_not_called()

class SharedResearch(unittest.TestCase):
    setUp=shared_fixture.SharedMainChatTests.setUp
    client=shared_fixture.SharedMainChatTests.client
    signup=shared_fixture.SharedMainChatTests.signup
    setup_pilot=shared_fixture.SharedMainChatTests.setup_pilot
    configure=shared_fixture.SharedMainChatTests.configure
    setup_general=shared_fixture.SharedMainChatTests.setup_general
    message=shared_fixture.SharedMainChatTests.message

    def test_shared_current_source_before_model_consent_and_quota(self):
        self.setup_general()
        with sqlite3.connect(self.accounts.db) as db:
            owner,=db.execute("SELECT id FROM accounts WHERE email='other@example.org'").fetchone()
        workspace=self.accounts.workspace(owner)
        workspace.state.change({"action":"online-research","enabled":False})
        upstream=self.api.state.provider
        with patch.object(upstream,"complete") as model,patch("backend.research._public_read") as source:
            row=self.b.post("/api/chat",json=self.message(CITY));self.assertEqual(row.status_code,200,row.text)
            self.assertIn("Enable Online research",row.text)
            source.assert_not_called();model.assert_not_called()
        workspace.state.change({"action":"online-research","enabled":True})
        with patch.object(upstream,"complete") as model,patch("backend.research._public_read",return_value=json.dumps(forecast()).encode()) as source:
            row=self.b.post("/api/chat",json=self.message(CITY));self.assertEqual(row.status_code,200,row.text)
            data=row.json()["messages"][-1]
            self.assertIn("24.5°C",data["content"])
            self.assertEqual(data["sources"][0]["publisher"],"Open-Meteo")
            self.assertEqual(data["sources"][1]["url"],"https://www.geonames.org/292968")
            self.assertEqual(source.call_count,1);model.assert_not_called()
        # Weather source outage never dispatches Qwen or personal key; source
        # error reports accurate reason, no fabricated value or fake link.
        with patch.object(upstream,"complete") as model,patch("backend.research.httpx.stream",side_effect=httpx.ConnectError("PRIVATE query material")):
            with self.assertLogs("app",level="WARNING") as log:
                row=self.b.post("/api/chat",json=self.message(CITY))
            self.assertEqual(row.status_code,200,row.text)
            data=row.json()["messages"][-1]
            self.assertIn("public source could not be reached",data["content"])
            self.assertNotIn("24.5",data["content"]);self.assertFalse(data.get("sources"))
            self.assertNotIn("PRIVATE"," ".join(log.output));model.assert_not_called()
        with patch.dict(os.environ,{"CHATTPG_OFFLINE_RESEARCH":"1"}),patch.object(upstream,"complete") as model,patch("backend.research._public_read") as source:
            row=self.b.post("/api/chat",json=self.message(CITY));self.assertEqual(row.status_code,200,row.text)
            self.assertIn("retrieval is offline",row.text);model.assert_not_called();source.assert_not_called()
        with sqlite3.connect(self.accounts.db) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM oxygen_public_text_demo_reservations_v1").fetchone()[0],0)

    def test_shared_weather_with_credential_never_reaches_source_or_model(self):
        self.setup_general()
        with sqlite3.connect(self.accounts.db) as db:
            owner,=db.execute("SELECT id FROM accounts WHERE email='other@example.org'").fetchone()
        self.accounts.workspace(owner).state.change({"action":"online-research","enabled":True})
        with patch.object(self.api.state.provider,"complete") as model,patch("backend.research._public_read") as source:
            for secret in ("-----BEGIN RSA PRIVATE KEY-----","AIza1234567890abcdefghijklmn","ghp_1234567890abcdefghijklmn"):
                r=self.b.post("/api/chat",json=self.message(CITY+" "+secret))
                self.assertEqual(r.status_code,502,r.text);self.assertNotIn(secret,r.text)
            model.assert_not_called();source.assert_not_called()
        with sqlite3.connect(self.accounts.db) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM oxygen_public_text_demo_reservations_v1").fetchone()[0],0)

    def test_shared_current_news_score_and_no_model_fallback(self):
        self.setup_general()
        with sqlite3.connect(self.accounts.db) as db:
            owner,=db.execute("SELECT id FROM accounts WHERE email='other@example.org'").fetchone()
        self.accounts.workspace(owner).state.change({"action":"online-research","enabled":True})
        with patch.object(self.api.state.provider,"complete") as model,patch("backend.research.fetch_feed",return_value=test_assistant_flow.feed()):
            row=self.b.post("/api/chat",json=self.message("latest cricket news"));self.assertEqual(row.status_code,200,row.text)
            self.assertIn("India wins the cricket final",row.text);model.assert_not_called()
        from backend import live_sources
        live_sources._CACHE.clear()
        match={"home":"India","away":"Australia","status":"live","time":datetime.now(timezone.utc).isoformat(),"home_score_text":"110/3","away_score_text":"200/5"}
        with patch.object(self.api.state.provider,"complete") as model,patch("backend.research._public_read",return_value=json.dumps({"matches":[match]})):
            row=self.b.post("/api/chat",json=self.message("live cricket score India"));self.assertEqual(row.status_code,200,row.text)
            self.assertIn("India 110/3",row.text);self.assertIn("Powered by SportScore",row.text);model.assert_not_called()
        live_sources._CACHE.clear()

class LocalCurrentSourceTests(unittest.TestCase):
    def test_explicit_current_query_ignores_stale_browser_evidence(self):
        import tempfile
        from pathlib import Path
        from app import Chat
        with tempfile.TemporaryDirectory() as directory:
            chat=Chat(Path(directory)/"private.sqlite3",test_assistant_flow.Adapter())
            chat.state.change({"action":"online-research","enabled":True})
            with source_budget._LOCK:
                source_budget._GLOBAL.clear();source_budget._ACCOUNTS.clear();source_budget._CACHE.clear()
            with patch.object(chat.browser,"evidence",side_effect=AssertionError("No stale browser evidence on current-source query")) as old,patch("backend.research._public_read",return_value=json.dumps(forecast()).encode()) as fresh:
                result=chat.turn(CITY,thread_id="__draft__")
                self.assertIn("24.5°C",result[-1]["content"])
                self.assertEqual(result[-1]["sources"][0]["publisher"],"Open-Meteo")
                fresh.assert_called_once();old.assert_not_called();self.assertEqual(chat.adapter.calls,[])
            with source_budget._LOCK:source_budget._CACHE.clear()
            with patch.object(chat.browser,"evidence",side_effect=AssertionError("No stale browser fallback")) as old,patch("backend.research._public_read",return_value=json.dumps(forecast((datetime.now(timezone.utc)-timedelta(hours=3)).timestamp())).encode()):
                result=chat.turn(CITY,thread_id="__draft__")
                self.assertIn("outside the required freshness window",result[-1]["content"].lower())
                self.assertNotIn("24.5",result[-1]["content"]);self.assertFalse(result[-1].get("sources"));old.assert_not_called();self.assertEqual(chat.adapter.calls,[])
            with patch.object(chat.browser,"evidence",return_value=None) as old:
                chat.turn("Explain how rain forms.",thread_id="__draft__")
                old.assert_called_once();self.assertEqual(len(chat.adapter.calls),1)

if __name__=="__main__":unittest.main()
