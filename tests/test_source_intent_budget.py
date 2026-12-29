import unittest
from unittest.mock import patch
from backend import research, source_budget

class SourceIntentBudget(unittest.TestCase):
    def setUp(self):
        with source_budget._LOCK:
            source_budget._GLOBAL.clear();source_budget._ACCOUNTS.clear();source_budget._CACHE.clear()
    def test_no_negated_quoted_hypothetical_or_private_context_lookup(self):
        for message in ("Don't look up the live football score",'"live cricket score"', "Suppose I ask latest news", "Do not check weather in Chennai","Translate 'latest news'"):
            self.assertIsNone(research.topic_for(message))
            with patch("backend.research._public_read",side_effect=AssertionError("No lookup")):
                self.assertEqual(research.find_sources("sports-score",message),[])
        self.assertIsNone(research.current_topic("Latest news in my uploaded file"))
        self.assertEqual(research.current_topic("What's the weather in Chennai today?"),"weather")
        self.assertEqual(research.current_topic("live football score"),"sports-score")
        self.assertIsNone(research.current_topic("search the internet for anything"))
    def test_fixed_only_never_configured_search(self):
        with patch("backend.research.search_configured_web",side_effect=AssertionError("No paid search")),patch("backend.research.current_weather",return_value=[]):
            self.assertEqual(research.find_sources("weather","Weather in Chennai",fixed_only=True),[])
            self.assertEqual(research.find_sources("search","Search online",fixed_only=True),[])
    def test_account_and_global_windows_and_bounded_cache(self):
        with patch.object(source_budget,"PER_ACCOUNT",2),patch.object(source_budget,"GLOBAL_LIMIT",3),patch.object(source_budget,"MAX_CACHE",2),patch.object(source_budget,"monotonic",return_value=0):
            with source_budget.source_account("a"):self.assertEqual([source_budget.allow() for _ in range(3)],[True,True,False])
            with source_budget.source_account("b"):self.assertEqual([source_budget.allow() for _ in range(2)],[True,False])
            for name in "abc":source_budget.cache(name,b"data")
            self.assertIsNone(source_budget.cached("a"));self.assertEqual(source_budget.cached("c"),b"data")
        with patch.object(source_budget,"monotonic",return_value=61):
            with source_budget.source_account("a"):self.assertTrue(source_budget.allow())
            self.assertIsNone(source_budget.cached("c"))
    def test_rolling_daily_limit_no_minute_reset(self):
        with patch.object(source_budget,"PER_ACCOUNT_DAY",2),patch.object(source_budget,"GLOBAL_DAY_LIMIT",3):
            with patch.object(source_budget,"monotonic",return_value=0),source_budget.source_account("a"):
                self.assertTrue(source_budget.allow())
            with patch.object(source_budget,"monotonic",return_value=61),source_budget.source_account("a"):
                self.assertTrue(source_budget.allow());self.assertFalse(source_budget.allow())
            with patch.object(source_budget,"monotonic",return_value=122),source_budget.source_account("b"):
                self.assertTrue(source_budget.allow());self.assertFalse(source_budget.allow())
            with patch.object(source_budget,"monotonic",return_value=86401),source_budget.source_account("a"):
                self.assertTrue(source_budget.allow())
    def test_offline_flag_blocks_even_explicit_requests(self):
        with patch.dict("os.environ",{"CHATTPG_OFFLINE_RESEARCH":"1"}),patch("backend.research._public_read",side_effect=AssertionError("Offline network")):
            self.assertEqual(research.find_sources("weather","Weather in Chennai",fixed_only=True),[])

if __name__=="__main__":unittest.main()
