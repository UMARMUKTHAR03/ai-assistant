"""Owned synthetic monotonic clock and concurrency; no external traffic."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier
from unittest import TestCase
from unittest.mock import patch

from backend.accounts import Accounts, MAX_RATE_LIMIT_KEYS


class RateLimitCapacityTests(TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.accounts = Accounts(Path(directory.name), lambda _: None)
        self.now = 0.0
        clock = patch("backend.accounts.time.monotonic", side_effect=lambda: self.now)
        clock.start()
        self.addCleanup(clock.stop)

    def test_global_dormant_prune_and_original_inclusive_boundary(self):
        a = self.accounts
        self.assertEqual(MAX_RATE_LIMIT_KEYS, 4096)
        self.assertTrue(a.allow("old-peer", 2))
        self.now = 10
        self.assertTrue(a.allow("recent-peer", 2))
        self.now = 60
        # Exactly 60s old is still counted, as in the existing strict < rule.
        self.assertTrue(a.allow("old-peer", 2))
        self.assertFalse(a.allow("old-peer", 2))
        self.now = 60.01
        self.assertTrue(a.allow("old-peer", 2))
        self.assertEqual(list(a.buckets["old-peer"]), [60, 60.01])
        self.now = 71
        # Touch neither expired key explicitly. The unrelated call must prune it.
        self.assertTrue(a.allow("new-peer", 1))
        self.assertNotIn("recent-peer", a.buckets)
        self.assertIn("old-peer", a.buckets)
        self.now = 132
        self.assertTrue(a.allow("newest-peer", 1))
        self.assertEqual(list(a.buckets), ["newest-peer"])

    def test_full_cap_denies_new_and_preserves_existing_histories(self):
        a = self.accounts
        with patch("backend.accounts.MAX_RATE_LIMIT_KEYS", 3):
            self.assertTrue(a.allow("login:peer-a", 1))
            self.now = 5
            self.assertTrue(a.allow("login:peer-b", 2))
            self.now = 15
            self.assertTrue(a.allow("workspace:owner", 2))
            self.now = 20
            self.assertFalse(a.allow("login:unknown", 24))
            self.assertFalse(a.allow("login:peer-a", 1))
            self.assertTrue(a.allow("workspace:owner", 2))
            self.assertEqual(len(a.buckets), 3)
            self.assertNotIn("login:unknown", a.buckets)
            self.assertEqual(list(a.buckets["login:peer-a"]), [0])
            self.now = 60
            self.assertFalse(a.allow("login:unknown", 24))
            self.assertFalse(a.allow("login:peer-a", 1))
            self.now = 60.01
            self.assertTrue(a.allow("login:unknown", 24))
            self.assertNotIn("login:peer-a", a.buckets)
            self.assertEqual(list(a.buckets["workspace:owner"]), [15, 20])
            self.assertTrue(a.allow("login:peer-b", 2))
            self.assertFalse(a.allow("login:peer-b", 2))
            self.assertEqual(len(a.buckets), 3)

    def test_denials_do_not_promote_or_prolong_history(self):
        a = self.accounts
        with patch("backend.accounts.MAX_RATE_LIMIT_KEYS", 2):
            self.assertTrue(a.allow("a", 1))
            self.now = 10
            self.assertTrue(a.allow("b", 1))
            self.now = 59
            self.assertFalse(a.allow("a", 1))
            self.assertEqual(list(a.buckets), ["a", "b"])
            self.now = 60.1
            self.assertTrue(a.allow("c", 1))
            self.assertEqual(list(a.buckets), ["b", "c"])
            self.assertFalse(a.allow("empty-limit", 0))
            self.assertNotIn("empty-limit", a.buckets)

    def test_concurrent_distinct_admission_and_existing_key_limit(self):
        a = self.accounts
        n = 12
        def concurrent(keys, limit):
            barrier = Barrier(n)
            def attempt(key):
                barrier.wait(timeout=5)
                return a.allow(key, limit)
            with ThreadPoolExecutor(max_workers=n) as pool:
                return list(pool.map(attempt, keys))
        with patch("backend.accounts.MAX_RATE_LIMIT_KEYS", 4):
            self.assertEqual(sum(concurrent([f"peer:{i}" for i in range(n)], 3)), 4)
            self.assertEqual(len(a.buckets), 4)
            # Choose any existing admitted key; it already has one event.
            existing = next(iter(a.buckets))
            self.assertEqual(sum(concurrent([existing]*n, 3)), 2)
            self.assertEqual(len(a.buckets[existing]), 3)
            self.assertEqual(len(a.buckets), 4)
            # All accepted events share t=0; simultaneous new callers at the
            # first instant after expiry can reclaim capacity, but not exceed it.
            self.now = 60.01
            self.assertEqual(sum(concurrent([f"new:{i}" for i in range(n)], 3)), 4)
            self.assertEqual(len(a.buckets), 4)
            self.assertTrue(all(key.startswith("new:") for key in a.buckets))

    def test_clock_sampling_and_last_accepted_order_under_lock(self):
        from itertools import count
        a = self.accounts
        clock = count(0)
        # Sampling under the same lock makes timestamp and insertion order
        # consistent even when multiple callers race for admission.
        def tick():
            self.assertTrue(a.lock.locked())
            return next(clock) / 10
        with patch("backend.accounts.time.monotonic", side_effect=tick):
            with ThreadPoolExecutor(max_workers=8) as pool:
                self.assertTrue(all(pool.map(lambda k: a.allow(k, 20), ["a","b","c"]*8)))
        newest = [events[-1] for events in a.buckets.values()]
        self.assertEqual(newest, sorted(newest))
        for events in a.buckets.values():
            self.assertEqual(list(events), sorted(events))
        self.now = 63
        self.assertTrue(a.allow("d", 1))
        self.assertEqual(list(a.buckets), ["d"])
