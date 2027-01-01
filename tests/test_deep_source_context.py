"""Offline regression tests for account budgets and diagnostics in parallel source lookups."""
import hashlib
import os
import tempfile
import unittest
from collections import OrderedDict, deque
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, contextmanager
from contextvars import ContextVar
from pathlib import Path
from threading import Barrier
from unittest.mock import patch

from backend import research, source_budget as budget, source_diagnostics as diag


class DeepSourceContextTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.object(budget, "_GLOBAL", deque()))
        self.enterContext(patch.object(budget, "_ACCOUNTS", OrderedDict()))
        self.enterContext(patch.object(budget, "_CACHE", OrderedDict()))
        self.now = self.enterContext(patch.object(budget, "monotonic", return_value=100))
        self.enterContext(patch.dict(os.environ, {"CHATTPG_OFFLINE_RESEARCH": "0"}))
        # All source callbacks below are fixtures; guard against accidental live calls.
        for api in ("httpx.stream", "httpx.get", "httpx.post", "HTTPSConnection"):
            self.enterContext(patch("backend.research." + api, side_effect=AssertionError("unexpected transport")))

    @contextmanager
    def callbacks(self, fn):
        with ExitStack() as stack:
            for tag, name in (("wiki", "search_wikipedia"), ("literature", "search_openalex"),
                              ("source", "search_configured_web")):
                stack.enter_context(patch.object(research, name,
                    new=lambda message, *args, tag=tag: fn(tag, message)))
            yield

    @staticmethod
    def lookup(text="Deep research clouds"):
        return research.find_sources("deep", text)

    def test_two_concurrent_requests_keep_distinct_budget_and_diagnostics(self):
        ambient = ContextVar("unrelated_test_binding", default="absent")
        fence = Barrier(6)
        cases = {"Deep research clouds": ("fictional-account-a", "timeout", "wiki"),
                 "Deep research tides": ("fictional-account-b", "dns", "literature")}

        def source(tag, message):
            account, reason, stage = cases[message]
            # The callbacks overlap, and may not inherit unrelated parent state.
            fence.wait(timeout=10)
            self.assertEqual(ambient.get(), "absent")
            ambient.set(tag)
            self.assertEqual(budget._ACCOUNT.get(), hashlib.sha256(account.encode()).hexdigest())
            if tag == stage:
                diag.note(reason, stage)
            if budget.allow():
                return [{"url": "https://fixture.invalid/" + tag}]
            return []

        def run(message):
            account, reason, stage = cases[message]
            ambient.set("parent-only")
            with budget.source_account(account), diag.capture() as attempt:
                rows = sum(len(self.lookup(message)) for _ in range(5))
                self.assertEqual((attempt.reason, attempt.stage), (reason, stage))
            self.assertEqual(ambient.get(), "parent-only")
            self.assertEqual(budget._ACCOUNT.get(), "")
            self.assertIsNone(diag._current.get())
            return rows

        with self.callbacks(source), ThreadPoolExecutor(max_workers=2) as callers:
            self.assertEqual(list(callers.map(run, cases)), [12, 12])
        self.assertEqual(sorted(map(len, budget._ACCOUNTS.values())), [12, 12])
        self.assertEqual(len(budget._GLOBAL), 24)

    def test_global_minute_and_day_windows_apply_to_workers(self):
        def source(tag, message):
            return [{"url": "https://fixture.invalid/" + tag}] if budget.allow() else []

        with self.callbacks(source):
            for i in range(5):
                with budget.source_account("account-" + str(i)):
                    self.assertEqual(sum(len(self.lookup()) for _ in range(4)), 12)
            self.assertEqual(len(budget._GLOBAL), 60)
            with budget.source_account("sixth"):
                self.assertEqual(self.lookup(), [])
                self.now.return_value += 61
                self.assertEqual(len(self.lookup()), 3)
                # Prior-day usage only; no live source calls.
                budget._GLOBAL.clear()
                budget._GLOBAL.extend([90] * (budget.GLOBAL_DAY_LIMIT - 1))
                self.assertEqual(len(self.lookup()), 1)
                self.assertEqual(len(budget._GLOBAL), 1000)
                self.now.return_value += budget.DAY
                self.assertEqual(len(self.lookup()), 3)

    def test_account_daily_budget_survives_minute_rollover(self):
        def source(tag, message):
            return [{"url": "https://fixture.invalid/" + tag}] if budget.allow() else []

        with self.callbacks(source), budget.source_account("daily-fixture"):
            self.assertTrue(budget.allow())
            key = budget._ACCOUNT.get()
            with budget._LOCK:
                budget._ACCOUNTS[key].extend([100] * 98)
                budget._GLOBAL.extend([100] * 98)
            self.now.return_value = 161
            self.assertEqual(len(self.lookup()), 1)
            self.assertEqual(len(budget._ACCOUNTS[key]), 100)
            self.assertEqual(self.lookup(), [])
            self.now.return_value += budget.DAY
            self.assertEqual(len(self.lookup()), 3)

    def test_first_stage_and_priority_are_stable_after_workers_finish(self):
        gate = Barrier(3)

        def source(tag, message):
            gate.wait(timeout=10)
            diag.note("timeout", tag)
            if tag == "wiki":
                diag.note("dns", "wiki")
                diag.note("dns", "literature")
                diag.note("not-an-enum", "source")
                diag.note("budget", "not-a-stage")
            return []

        with self.callbacks(source), diag.capture() as attempt:
            self.assertEqual(self.lookup(), [])
            self.assertEqual((attempt.reason, attempt.stage), ("dns", "wiki"))
        with diag.capture() as fresh:
            self.assertEqual((fresh.reason, fresh.stage), ("unmatched", "source"))

    def test_worker_exception_restores_parent_and_does_not_discard_other_notes(self):
        def source(tag, message):
            if tag == "wiki":
                raise RuntimeError("fixture failure")
            if tag == "literature":
                diag.note("timeout", tag)
            return []

        with self.callbacks(source), budget.source_account("outer"), diag.capture() as outer:
            outer_key = budget._ACCOUNT.get()
            with self.assertRaisesRegex(RuntimeError, "fixture failure"):
                with budget.source_account("inner"), diag.capture() as inner:
                    self.lookup()
            self.assertEqual((inner.reason, inner.stage), ("timeout", "literature"))
            self.assertEqual((outer.reason, outer.stage), ("unmatched", "source"))
            self.assertEqual(budget._ACCOUNT.get(), outer_key)

    def test_existing_rank_dedup_and_cache_hit_behavior(self):
        url = "https://en.wikipedia.org/w/api.php?fixture=public"
        budget.cache(url, b"public-fixture")
        def source(tag, message):
            self.assertEqual(research._public_read(url), b"public-fixture")
            keys = {"wiki": ["A", "D", "X"], "literature": ["A/#ref", "E"], "source": ["C", "F"]}[tag]
            return [{"url": "https://fixture.invalid/" + key} for key in keys]

        with self.callbacks(source), budget.source_account("fixture"):
            rows = self.lookup()
        self.assertEqual([r["url"].removeprefix("https://fixture.invalid/") for r in rows],
                         ["A", "C", "D", "E", "F"])
        self.assertEqual(len(budget._GLOBAL), 0)
        self.assertFalse(budget._ACCOUNTS)

    def test_normal_chat_with_consent_reports_worker_timeout_without_query_in_log(self):
        from app import Chat
        from tests.test_assistant_flow import Adapter
        message = "Deep research synthetic clouds"
        def source(tag, text):
            self.assertEqual(text, message)
            self.assertTrue(budget.allow())
            if tag == "literature":
                diag.note("timeout", tag)
            return []
        with tempfile.TemporaryDirectory() as directory, self.callbacks(source):
            chat = Chat(Path(directory) / "fixture.db", Adapter())
            chat.state.change({"action": "online-research", "enabled": True})
            with self.assertLogs("app", level="WARNING") as logs:
                answer = chat.turn(message)[-1]
        self.assertIn("timed out", answer["content"])
        self.assertNotIn("sources", answer)
        self.assertIn("literature/timeout", "\n".join(logs.output))
        self.assertNotIn("synthetic clouds", "\n".join(logs.output))
        self.assertEqual(len(chat.adapter.calls), 0)
        self.assertEqual(len(budget._GLOBAL), 3)
        self.assertEqual(len(budget._ACCOUNTS), 1)
