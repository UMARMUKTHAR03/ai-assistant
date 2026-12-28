"""Mock preflight only; real transaction/concurrency with isolated SQLite."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import sqlite3
import sys
from tempfile import TemporaryDirectory
from threading import Barrier
import unittest
from unittest.mock import patch
import uuid

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"guest/public-text-backend"))
from backend.shared_free_budget import DurableTextBudget
from backend import storage
from server import bucket  # establishes the reviewed guest transport import path
from groq_adapter import ProviderError


class DurableBudgetTests(unittest.TestCase):
    def setUp(self):
        temp=TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.db=Path(temp.name)/"accounts.sqlite3"
        ready=patch("backend.storage.production_ready",return_value=True)
        ready.start()
        self.addCleanup(ready.stop)
        self.ledger=DurableTextBudget(self.db)

    def rows(self):
        with sqlite3.connect(self.db) as db:
            return db.execute("SELECT at,peer,owner,request FROM oxygen_shared_text_reservations_v1").fetchall()

    def test_no_local_store_without_production_preflight(self):
        with patch("backend.storage.production_ready",return_value=False):
            with self.assertRaises(storage.StorageUnavailable): DurableTextBudget(self.db)
            with self.assertRaises(ProviderError) as error: self.ledger.charge(bucket("127.0.0.1"))
        self.assertEqual(error.exception.status,503)
        self.assertEqual(self.rows(),[])

    def test_guest_owner_overlapping_quota_and_no_private_identifiers(self):
        peer=bucket("192.0.2.1")
        owner=uuid.uuid4().hex
        request=uuid.uuid4().hex
        self.assertEqual(self.ledger.charge(peer),0)
        self.assertEqual(self.ledger.charge(peer,owner=owner,request=request),0)
        other=DurableTextBudget(self.db)
        with self.assertRaises(ProviderError) as error: other.charge(peer,owner=owner,request=request)
        self.assertEqual(error.exception.status,409)
        self.assertEqual(other.charge(peer,owner=owner,request=uuid.uuid4().hex),0)
        self.assertGreater(other.charge(peer,owner=uuid.uuid4().hex,request=uuid.uuid4().hex),0)
        self.assertGreater(other.charge(bucket("192.0.3.1"),owner=owner,request=uuid.uuid4().hex),0)
        self.assertEqual(len(self.rows()),3)
        self.assertNotIn(owner.encode(),self.db.read_bytes())
        self.assertNotIn(request.encode(),self.db.read_bytes())
        self.assertNotIn(peer.encode(),self.db.read_bytes())

    def test_concurrent_global_budget_via_independent_instances(self):
        ledgers=[DurableTextBudget(self.db) for _ in range(12)]
        barrier=Barrier(len(ledgers))
        def reserve(i):
            barrier.wait(timeout=10)
            return ledgers[i].charge(bucket(f"192.0.{i}.1"))
        with ThreadPoolExecutor(max_workers=len(ledgers)) as executor:
            outcomes=list(executor.map(reserve,range(len(ledgers))))
        self.assertEqual(outcomes.count(0),4)
        self.assertTrue(all(x>=0 for x in outcomes))
        self.assertEqual(len(self.rows()),4)

    def test_owner_across_process_like_instances_and_windows(self):
        owner=uuid.uuid4().hex
        for i in range(6):
            other=DurableTextBudget(self.db)
            self.assertEqual(other.charge(bucket(f"192.0.{i}.1"),owner=owner,request=uuid.uuid4().hex),0)
            # Place completed attempts > hourly boundary but within rolling day.
            with sqlite3.connect(self.db) as db:
                db.execute("UPDATE oxygen_shared_text_reservations_v1 SET at=CAST(strftime('%s','now') AS INTEGER)-3601")
        self.assertGreater(self.ledger.charge(bucket("192.0.8.1"),owner=owner,request=uuid.uuid4().hex),0)
        with sqlite3.connect(self.db) as db:
            db.execute("UPDATE oxygen_shared_text_reservations_v1 SET at=CAST(strftime('%s','now') AS INTEGER)-86401")
        self.assertEqual(self.ledger.charge(bucket("192.0.8.1"),owner=owner,request=uuid.uuid4().hex),0)
        self.assertEqual(len(self.rows()),1)

    def test_future_clock_and_missing_table_fail_closed(self):
        self.assertEqual(self.ledger.charge(bucket("192.0.2.1")),0)
        with sqlite3.connect(self.db) as db:
            db.execute("UPDATE oxygen_shared_text_reservations_v1 SET at=at+60")
        with self.assertRaises(ProviderError) as error: self.ledger.charge(bucket("192.0.3.1"))
        self.assertEqual(error.exception.status,503)
        with sqlite3.connect(self.db) as db:
            db.execute("DROP TABLE oxygen_shared_text_reservations_v1")
        with self.assertRaises(ProviderError) as error: self.ledger.charge(bucket("192.0.3.1"))
        self.assertEqual(error.exception.status,503)

    def test_global_daily_limit_and_uncertain_commit(self):
        # Spread attempts across peers and outside the minute/hour windows.
        with sqlite3.connect(self.db) as db:
            db.executemany("INSERT INTO oxygen_shared_text_reservations_v1(at,peer) VALUES(CAST(strftime('%s','now') AS INTEGER)-3601,?)", [(str(i),) for i in range(24)])
        self.assertGreater(self.ledger.charge(bucket("192.0.2.1")),0)
        self.assertEqual(len(self.rows()),24)
        with sqlite3.connect(self.db) as db:
            db.execute("UPDATE oxygen_shared_text_reservations_v1 SET at=CAST(strftime('%s','now') AS INTEGER)-86401")
        class UncertainCommit(storage.Connection):
            def commit(self): raise sqlite3.OperationalError("private fixture detail")
        with patch.object(storage,"connect",side_effect=lambda path: UncertainCommit(sqlite3.connect(path))):
            with self.assertRaises(ProviderError) as error: self.ledger.charge(bucket("192.0.2.1"))
            self.assertEqual(error.exception.status,503)
            self.assertNotIn("private fixture",str(error.exception))
        self.assertEqual(len(self.rows()),24)  # local fixture rolls back, never dispatches
