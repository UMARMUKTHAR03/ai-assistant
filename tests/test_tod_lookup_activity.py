"""Offline account-/turn-scoped TOD public-lookup ledger fixtures; no real feed or device."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from unittest import TestCase
from unittest.mock import patch
from uuid import uuid4

from app import Chat
from backend import storage, tod_lookup_activity as ledger
from backend.assistant_state import AssistantUnavailable
from backend.model import VoiceTurnCancelled
from tests.test_voice_calls import Adapter

ARTICLE = {"title":"Fixture bulletin", "url":"https://example.test/bulletin", "publisher":"Fixture",
           "detail":"Synthetic source only."}
QUERY = "Latest cricket news private-fixture-marker"


class TodLookupTests(TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(TemporaryDirectory()))
        self.app = Chat(self.home/"a.db", Adapter())
        self.state = self.app.state
        self.state.change({"action":"online-research","enabled":True})

    def submit(self, query=QUERY, voice=None, **kw):
        return self.app.turn(query, voice=voice or (str(uuid4()), str(uuid4())), **kw)

    def test_success_correlates_one_saved_answer_and_source(self):
        voice = str(uuid4()), str(uuid4())
        def source(*_):
            self.assertEqual(self.state.tod_lookups()[0]["status"], "Searching")
            return [ARTICLE]
        with patch("app.find_sources",side_effect=source) as provider:
            result=self.submit(voice=voice)
            with self.assertRaises(VoiceTurnCancelled): self.submit(voice=voice)
            self.assertEqual(provider.call_count,1)
        row, = self.state.tod_lookups()
        self.assertEqual((row["status"],row["sourceCount"]),("Sources found",1))
        self.assertEqual(self.state.tod_lookup_result(row["id"]), {"answer":result["reply"], "sources":result["sources"]})
        self.assertEqual(self.app.scheduler.list_tasks(),[])
        with closing(storage.connect(self.app.database)) as db:
            self.assertNotIn("private-fixture-marker", str(db.execute("SELECT * FROM tod_lookup_activity").fetchall()))
            self.assertEqual(db.execute("SELECT count(*) FROM generated_files").fetchone()[0],0)
        restored=Chat(self.app.database,Adapter())
        self.assertEqual(restored.state.tod_lookups(),[row])

    def test_empty_and_provider_failure_have_different_statuses(self):
        with patch("app.find_sources", return_value=[]):
            self.submit()
        with patch("app.find_sources",side_effect=OSError("private-fixture-marker")):
            with self.assertRaises(OSError): self.submit()
        rows=self.state.tod_lookups()
        self.assertEqual([r["status"] for r in rows],["Failed","No sources returned"])
        self.assertIsNone(self.state.tod_lookup_result(rows[0]["id"])["answer"])
        self.assertNotIn("private-fixture-marker",str(rows))

    def test_no_fake_rows_other_threads_accounts_disabled_and_requested_only(self):
        with patch("app.find_sources",return_value=[ARTICLE]):
            self.submit(voice=(None,None))
            self.submit(thread_id="__temp__")
            self.submit(query="Just a hello.")
            self.state.change({"action":"online-research","enabled":False})
            self.submit()
        self.assertEqual(self.state.tod_lookups(),[])
        self.state.change({"action":"online-research","enabled":True})
        with patch("app.find_sources",return_value=[ARTICLE]):
            self.submit()
        row,=self.state.tod_lookups()
        self.assertEqual(self.state.tod_lookups("another-thread"),[])
        self.assertIsNone(self.state.tod_lookup_result(row["id"],"another-thread"))
        other = Chat(self.home/"b.db", Adapter())
        self.assertEqual(other.state.tod_lookups(),[])
        self.assertIsNone(other.state.tod_lookup_result(row["id"]))

    def test_ended_disconnected_and_deleted_late_work_cannot_resurrect(self):
        for stop in ("end","disconnect","delete"):
            with self.subTest(stop=stop):
                entered,release,disconnected=Event(),Event(),Event()
                voice=str(uuid4()),str(uuid4())
                def delayed(*_):
                    entered.set()
                    self.assertTrue(release.wait(5))
                    return [ARTICLE]
                with ThreadPoolExecutor(max_workers=1) as pool, patch("app.find_sources",side_effect=delayed) as provider:
                    running=pool.submit(self.submit,voice=voice,disconnected=disconnected.is_set)
                    try:
                        self.assertTrue(entered.wait(3))
                        with self.assertRaises(VoiceTurnCancelled): self.submit(voice=voice)
                        self.assertEqual(provider.call_count,1)
                        if stop=="end":
                            self.state.record_call_end({"session":voice[0],"generation":0,"duration":1,"voice":0,"typed":0})
                            self.assertEqual(self.state.tod_lookups()[0]["status"],"Cancelled")
                        elif stop=="disconnect": disconnected.set()
                        else: self.state.change({"action":"delete","confirmation":"DELETE"})
                    finally: release.set()
                    with self.assertRaises((AssistantUnavailable,VoiceTurnCancelled)): running.result(3)
                if stop=="delete": self.assertEqual(self.state.tod_lookups(),[])
                else:
                    row = self.state.tod_lookups()[0]
                    self.assertEqual((row["status"],row["sourceCount"]),("Cancelled",0))
                    self.assertIsNone(self.state.tod_lookup_result(row["id"])["answer"])

    def test_reused_turn_id_cannot_link_an_unrelated_answer(self):
        voice = str(uuid4()), str(uuid4())
        entered, release = Event(), Event()
        def delayed(*_):
            entered.set()
            self.assertTrue(release.wait(5))
            return [ARTICLE]
        with ThreadPoolExecutor(max_workers=1) as pool, patch("app.find_sources", side_effect=delayed):
            running=pool.submit(self.submit,voice=voice)
            try:
                self.assertTrue(entered.wait(3))
                self.submit(query="Unrelated voice turn",voice=voice)
                row,=self.state.tod_lookups()
                self.assertIsNone(self.state.tod_lookup_result(row["id"])["answer"])
            finally: release.set()
            result=running.result(3)
        self.assertEqual(self.state.tod_lookup_result(row["id"])["answer"],result["reply"])

    def test_stale_and_evicted_are_not_revived(self):
        with closing(storage.connect(self.app.database)) as db, db:
            row = ledger.start(db,str(uuid4()),str(uuid4()))
            with patch.object(ledger,"now",return_value=ledger.now()+timedelta(hours=1)):
                self.assertEqual(ledger.recent(db)[0]["status"],"Outcome unconfirmed")
                ledger.finish(db,row,"Sources found",1)
            self.assertEqual(ledger.recent(db)[0]["status"],"Outcome unconfirmed")
            for _ in range(ledger.LIMIT):
                ledger.start(db,str(uuid4()),str(uuid4()))
            ledger.finish(db,row,"Sources found",1)
            rows=ledger.recent(db)
            self.assertEqual(len(rows),ledger.LIMIT)
            self.assertNotIn(row,[r["id"] for r in rows])
