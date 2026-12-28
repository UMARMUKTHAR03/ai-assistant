"""Synthetic response/cancel privacy tests. No actual provider or audio capture."""
import json
import sqlite3
from threading import Event,Thread
from queue import Queue
import unittest
from unittest.mock import patch
from uuid import uuid4

from backend.shared_free_speech import SpeechTransport,SpeechFailure,Turn,pcm_wav
from tests import test_shared_free_speech as speech_tests

KEY="synthetic-operator-key-only"


def riff(raw):
    return raw[:4]+(len(raw)-8).to_bytes(4,"little")+raw[8:]


def chunk(kind,payload):
    return kind+len(payload).to_bytes(4,"little")+payload+(b"\x00" if len(payload)%2 else b"")


class SpeechResponsePrivacyTests(unittest.TestCase):
    def test_pcm_normalization_removes_ancillary_metadata_and_keeps_frames(self):
        plain=speech_tests.waveform()
        unknown=riff(plain[:36]+chunk(b"JUNK",b"private note")+plain[36:]+chunk(b"LIST",b"other metadata"))
        result=pcm_wav(unknown)
        self.assertEqual(result,plain)
        self.assertNotIn(b"private note",result)
        self.assertNotIn(b"other metadata",result)

    def test_malformed_or_duplicate_chunks_fail_closed(self):
        plain=speech_tests.waveform()
        for raw in (riff(plain+b"JUNK"+(40).to_bytes(4,"little")+b"x"), # bad trailing chunk
                    riff(plain+b"JUNK"+(3).to_bytes(4,"little")+b"abc"),  # missing pad
                    riff(plain+chunk(b"data",b"\x00\x20")),
                    riff(plain[:36]+plain[12:36]+plain[36:]), # duplicate fmt
                    riff(plain+b"x")):
            with self.subTest(length=len(raw)):
                with self.assertRaises((ValueError,EOFError)):
                    pcm_wav(raw)

    def test_operator_key_never_reflected_in_transcript_or_audio(self):
        adapter=SpeechTransport(KEY)
        for raw in (json.dumps({"text":"Echo "+KEY}).encode(), json.dumps({"text":"Hello","unexpected":KEY}).encode()):
            with patch.object(adapter,"post",return_value=raw):
                with self.assertRaises(SpeechFailure) as failure:adapter.stt(bytes(32000),"ta",Turn())
                self.assertEqual(failure.exception.status,503)
                self.assertNotIn(KEY,str(failure.exception))
        plain=speech_tests.waveform()
        with patch.object(adapter,"post",return_value=riff(plain+chunk(b"LIST",KEY.encode()))):
            with self.assertRaises(SpeechFailure) as failure:adapter.tts("Hello","en",Turn())
            self.assertEqual(failure.exception.status,503)
        with patch.object(adapter,"post",return_value=riff(plain+chunk(b"LIST",b"non-secret metadata"))):
            self.assertEqual(adapter.tts("Hello","en",Turn()),plain)


class SpeechPublicationTests(unittest.TestCase):
    setUp=speech_tests.SpeechHTTPTests.setUp
    client=speech_tests.SpeechHTTPTests.client
    signup=speech_tests.SpeechHTTPTests.signup
    setup_pilot=speech_tests.SpeechHTTPTests.setup_pilot
    configure=speech_tests.SpeechHTTPTests.configure
    prepare=speech_tests.SpeechHTTPTests.prepare
    headers=speech_tests.SpeechHTTPTests.headers

    def _run_with_cancel(self,rid,ready,release,expect_stopped):
        res=Queue()
        worker=Thread(target=lambda:res.put(self.a.post(speech_tests.ROUTE+"transcribe",
            content=speech_tests.waveform(),headers=self.headers(rid))))
        worker.start()
        try:
            self.assertTrue(ready.wait(4))
            cancel=self.a.post(speech_tests.ROUTE+"cancel",headers={"X-Shared-Voice-Request":rid})
            self.assertEqual(cancel.status_code,200,cancel.text)
            self.assertIs(cancel.json()["stopped"],expect_stopped)
        finally:
            release.set();worker.join(6)
        return res.get(timeout=1)

    def test_confirmed_cancel_after_session_check_cannot_publish(self):
        self.prepare()
        ready,release=Event(),Event()
        def result_after_check(pcm,language,turn):
            original=turn.check
            def check():
                original() # succeeds before the race
                ready.set()
                self.assertTrue(release.wait(4))
            turn.check=check
            return "private late synthetic result"
        self.transport.stt.side_effect=result_after_check
        r=self._run_with_cancel(uuid4().hex,ready,release,True)
        self.assertEqual(r.status_code,409,r.text)
        self.assertNotIn("private late synthetic result",r.text)

    def test_cancel_after_publication_returns_false(self):
        self.prepare()
        ready,release=Event(),Event()
        original=self.speech.publish
        def paused_after_publication(*args):
            original(*args)
            ready.set()
            self.assertTrue(release.wait(4))
        with patch.object(self.speech,"publish",side_effect=paused_after_publication):
            r=self._run_with_cancel(uuid4().hex,ready,release,False)
        self.assertEqual(r.status_code,200,r.text)
        self.assertEqual(r.json()["outcome"],"transcript")

    def test_revoked_session_cannot_receive_late_tts(self):
        self.prepare()
        raw=speech_tests.waveform()
        def expire(*_):
            with sqlite3.connect(self.accounts.db) as db:db.execute("UPDATE sessions SET expires=0")
            return raw
        self.transport.tts.side_effect=expire
        r=self.a.post(speech_tests.ROUTE+"tts",json={"language":"en","text":"Hello"},
                      headers=self.headers(**{"Content-Type":"application/json"}))
        self.assertEqual(r.status_code,409)
        self.assertNotEqual(r.headers.get("Content-Type"),"audio/wav")
        self.assertNotEqual(r.content,raw)
        with sqlite3.connect(self.accounts.db) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM oxygen_shared_voice_reservations_v1").fetchone()[0],1)
