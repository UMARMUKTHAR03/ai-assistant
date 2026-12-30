"""One actual runtime state per workspace; no provider or remote DB request."""
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
import sqlite3
import unittest
from unittest.mock import patch

from app import AssistantState, runtime_chat
from backend import storage
from backend.accounts import Accounts
from backend.model import DEFAULT_MODEL, HybridRouterAdapter, MockAdapter


class RuntimeStateStartupTests(unittest.TestCase):
    def test_new_and_reopened_workspace_share_single_initialized_state(self):
        with TemporaryDirectory() as tmp:
            database = Path(tmp) / "workspace.sqlite3"
            for run in (1, 2):
                with patch("app.AssistantState", side_effect=AssistantState) as initialize:
                    chat = runtime_chat(database, public_hosted=True)
                    self.addCleanup(chat.browser.close)
                    initialize.assert_called_once_with(database)
                self.assertIsInstance(chat.adapter, HybridRouterAdapter)
                self.assertIs(chat.adapter.config_getter.__self__, chat.state)
                self.assertEqual(chat.adapter.database, database)
                self.assertEqual(chat.adapter.default_ollama, DEFAULT_MODEL)
                self.assertTrue(chat.adapter.auto_local_model)
                self.assertIs(chat.scheduler.state, chat.state)
                self.assertTrue(chat.scheduler.public_hosted)
                if run == 1:
                    chat.state.update_config({"reasoning": "high"})
                    with closing(sqlite3.connect(database)) as db, db:
                        db.execute("UPDATE assistant_profile SET name='Fixture' WHERE id=1")
                self.assertEqual(chat.adapter.config_getter()["reasoning"], "high")
                self.assertEqual(chat.state.profile()["name"], "Fixture")

    def test_mock_and_explicit_local_model_keep_original_selection_contract(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp)
            for mock, model in ((True,None),(False,"qwen3:4b")):
                chat=runtime_chat(path/f"{mock}.sqlite3",model,mock=mock,local_visitor=True)
                self.addCleanup(chat.browser.close)
                self.assertTrue(chat.local_visitor)
                self.assertIs(chat.scheduler.state, chat.state)
                if mock:
                    self.assertIsInstance(chat.adapter,MockAdapter)
                else:
                    self.assertEqual(chat.adapter.default_ollama, model)
                    self.assertFalse(chat.adapter.auto_local_model)
                    self.assertIs(chat.adapter.config_getter.__self__,chat.state)

    def test_durable_resume_constructs_once_and_preserves_owner_preflight(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp)
            registry=storage.Endpoint("fixture://registry","fixture-only")
            slots={s:storage.Endpoint(f"fixture://{s}","fixture-only") for s in ("slot-a","slot-b")}
            files={e.url:root/f"{name}.db" for name,e in (("registry",registry),*slots.items())}
            def driver(*,database,auth_token):
                self.assertEqual(auth_token,"fixture-only")
                return sqlite3.connect(files[database])
            owner_a,owner_b="a"*32,"b"*32
            for run in (1,2):
                runtime=root/f"runtime-{run}"
                router=storage.Router(runtime,registry,slots,driver)
                with patch.object(storage,"_router",router):
                    accounts=Accounts(runtime,runtime_chat)
                    if run==1:
                        with closing(storage.connect(accounts.db)) as db,db:
                            for owner in (owner_a,owner_b):
                                db.execute("INSERT INTO accounts VALUES(?,?,?,?,?,?)",
                                           (owner,owner[0]+"@example.test","Fixture",b"",b"fixture",1))
                                storage.reserve_workspace(db,owner)
                    with patch("app.AssistantState",side_effect=AssistantState) as initialize:
                        accounts.resume()
                        self.assertEqual(initialize.call_count,2)
                        self.assertEqual({x.args[0] for x in initialize.call_args_list},
                                         {runtime/f"{owner}.sqlite3" for owner in (owner_a,owner_b)})
                    for owner in (owner_a,owner_b):
                        chat=accounts.workspace(owner)
                        self.addCleanup(chat.browser.close)
                        self.assertIs(chat.adapter.config_getter.__self__,chat.state)
                        if run==1:
                            chat.state.update_config({"reasoning":"high" if owner==owner_a else "fast"})
                        self.assertEqual(chat.adapter.config_getter()["reasoning"],"high" if owner==owner_a else "fast")
                    storage.verify_startup()
                    self.assertTrue(router.ready)
                    self.assertFalse(storage.production_ready()) # test fixture not production
