import json
import unittest
import tempfile
from pathlib import Path
from datetime import datetime, timedelta, timezone
from unittest.mock import Mock, patch

from backend import research, live_sources

NOW=datetime(2026,12,29,10,tzinfo=timezone.utc)
def match(**kw):
    return dict(home="India", away="Australia", status="live", time=(NOW-timedelta(hours=2)).isoformat(),
                home_score_text="110/3",away_score_text="200/5", **kw)

class CurrentSources(unittest.TestCase):
    def setUp(self): live_sources._CACHE.clear()
    def test_score_source_and_no_query_leak(self):
        read=Mock(return_value=json.dumps({"matches":[match()]}))
        rows=live_sources.sports_sources("live cricket score India",read,now=NOW)
        self.assertIn("India 110/3",rows[0]["detail"])
        self.assertEqual(rows[0]["title"],"Powered by SportScore")
        self.assertEqual(rows[0]["url"],"https://sportscore.com/")
        read.assert_called_once_with("https://sportscore.com/api/widget/matches/?sport=cricket&limit=20")
        self.assertFalse(live_sources.sports_sources("live cricket score England",read,now=NOW))
        self.assertEqual(read.call_count,1)
    def test_refuse_missing_stale_or_invalid(self):
        for row in [dict(match(),status="finished"),dict(match(),time=(NOW-timedelta(days=7)).isoformat()),
                    dict(match(),home_score_text="<invalid>"),dict(match(),time=(NOW+timedelta(days=1)).isoformat())]:
            live_sources._CACHE.clear()
            self.assertFalse(live_sources.sports_sources("live cricket scores",Mock(return_value=json.dumps({"matches":[row]})),now=NOW))
        live_sources._CACHE.clear()
        with patch("backend.research._public_read",return_value=b""),patch("backend.research.fetch_feed",side_effect=AssertionError("No headlines as scores")),patch("backend.research.search_configured_web",side_effect=AssertionError("No fallback")):
            self.assertEqual(research.find_sources("sports-score","live cricket score"),[])
    def test_daily_weather_explicit_dates(self):
        place={"results":[dict(latitude=24.4,longitude=54.4,name="Abu Dhabi",country="UAE")]}
        weather={"utc_offset_seconds":14400,"daily_units":{"temperature_2m_min":"°C","temperature_2m_max":"°C","precipitation_sum":"mm"},
                 "daily":{"time":["2026-12-29","2026-12-30"],"temperature_2m_min":[10,12],"temperature_2m_max":[25,24],"precipitation_sum":[0,1]}}
        fetch=Mock(return_value=json.dumps(weather))
        rows=live_sources.daily_weather("Weather tomorrow in Abu Dhabi",fetch,now=NOW)
        row=rows[0]
        self.assertEqual(rows[1]["url"],"https://www.geonames.org/292968")
        self.assertEqual(fetch.call_count,1)
        self.assertIn("30 Dec 2026: 12–24°C",row["detail"])
        self.assertIn("forecast_days=2",fetch.call_args.args[0])
        weather["daily"]["temperature_2m_min"]=[10,None]
        self.assertFalse(live_sources.daily_weather("Weather tomorrow in Abu Dhabi",Mock(return_value=json.dumps(weather)),now=NOW))
    def test_chat_uses_exact_score_and_source_no_model(self):
        from app import Chat
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as tmp:
            adapter=Mock()
            chat=Chat(Path(tmp)/"qa.sqlite3",adapter)
            chat.state.change({"action":"online-research","enabled":True})
            row={"publisher":"SportScore","title":"Powered by SportScore","url":"https://sportscore.com/",
                 "dateType":"retrieved","retrieved":NOW.isoformat(),"detail":"India 110/3 – 200/5 Australia"}
            with patch("app.find_sources",return_value=[row]):
                result=chat.turn("live cricket score")
            self.assertEqual(result[-1]["content"],row["detail"])
            self.assertEqual(result[-1]["sources"][0]["title"],"Powered by SportScore")
            adapter.reply.assert_not_called()
    def test_explicit_news_not_stale(self):
        from email.utils import format_datetime
        from tests.test_assistant_flow import feed
        with patch("backend.research.fetch_feed",return_value=feed(date=format_datetime(datetime.now(timezone.utc)-timedelta(days=5)))):
            self.assertFalse(research.find_sources("news","latest news"))
    def test_no_arbitrary_url_or_redirects(self):
        with patch("backend.research.read_public_source") as stream:
            for url in ["https://localhost/v1/forecast","https://api.open-meteo.com:444/v1/forecast","https://api.open-meteo.com/private","https://user@api.open-meteo.com/v1/forecast"]:
                self.assertEqual(research._public_read(url),b"")
            stream.assert_not_called()
            stream.return_value=(302,b"")
            self.assertEqual(research._public_read("https://sportscore.com/api/widget/matches/?sport=cricket"),b"")
            self.assertEqual(stream.call_count,1)
            stream.assert_called_once_with("https://sportscore.com/api/widget/matches/?sport=cricket")
            # Real no-proxy/no-redirect transport is exercised in test_public_source_transport.

if __name__=="__main__": unittest.main()
