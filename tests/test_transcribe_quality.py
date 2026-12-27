"""Local recognition must not turn silence, noise or an uncertain decode into a question."""
import io
import math
import random
import struct
import tempfile
import unittest
import wave
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from backend.transcribe import (
    WhisperAdapter, clean_transcript, confident_transcript, speech_audio,
    validate_audio,
)


def wav(samples):
    output = io.BytesIO()
    with wave.open(output, "wb") as audio:
        audio.setparams((1, 2, 16_000, 0, "NONE", "NONE"))
        audio.writeframes(struct.pack(f"<{len(samples)}h", *samples))
    return output.getvalue()


class VoiceQualityTests(unittest.TestCase):
    def test_non_speech_does_not_submit_to_decoder(self):
        rng = random.Random(42)
        cases = (
            [0] * 32_000,
            [500] * 32_000,
            [0] * 16_000 + [32767] + [0] * 15_999,
            [rng.randint(-300, 300) for _ in range(32_000)],
            [int(400 * math.sin(i * .11)) for i in range(32_000)],
        )
        adapter = WhisperAdapter(Path("/unused"), Path("/unused"))
        with patch.object(adapter, "_backend", return_value="python"), patch("backend.transcribe.subprocess.Popen") as run:
            for samples in cases:
                with self.subTest(peak=max(samples)):
                    self.assertIsNone(speech_audio(wav(samples)))
                    self.assertEqual(adapter.transcribe(wav(samples), lambda: False), "")
            run.assert_not_called()

    def test_padding_preserves_actual_audio(self):
        source = wav([1000, -1000] * 16_000)
        # Isolate trimming behavior; VAD quality is exercised independently above.
        with patch("webrtcvad.Vad") as vad:
            vad.return_value.is_speech.side_effect = [False] * 30 + [True] * 20 + [False] * 50
            result = speech_audio(source)
        self.assertAlmostEqual(validate_audio(result)["duration"], .88)

    def test_uncertainty_never_returns_a_partial_meaning(self):
        good = SimpleNamespace(text="Please tell me", probability=.91)
        low = SimpleNamespace(text="who wants to eat?", probability=.31)
        nan = SimpleNamespace(text="anything", probability=float("nan"))
        # Measured on an actual multilingual base-Q5 synthetic Tamil fixture:
        # the decoder returned an unrelated phrase with confidence ~0.502.
        base_wrong = SimpleNamespace(text="உண்ால் என்றாக செய்யமுக்கிறேன்.", probability=.5021402124)
        self.assertEqual(confident_transcript([base_wrong]), "")
        self.assertEqual(confident_transcript([good, low]), "")
        self.assertEqual(confident_transcript([good, nan]), "")
        self.assertEqual(confident_transcript([good]), good.text)
        tamil = SimpleNamespace(text="உன்னால் என்ன செய்ய முடியும்?", probability=.91)
        self.assertEqual(confident_transcript([tamil]), tamil.text)
        for text in ("", "[BLANK_AUDIO]", "[Music]", "(noise)", ".....", "yes " * 30):
            with self.subTest(text=text):
                self.assertEqual(clean_transcript(text), "")

    def test_preserves_language_and_confidence_check_in_actual_worker(self):
        # Probe the pinned wrapper contract without downloading model weights in unit CI.
        with tempfile.TemporaryDirectory() as directory:
            archive = Path(directory) / "ggml-model.bin"
            archive.touch()
            sample = wav([1000, -1000] * 8000)
            import sys
            from backend import transcribe
            fake_model = SimpleNamespace(transcribe=lambda *_a, **_kw: [
                SimpleNamespace(text="உன்னால் என்ன செய்ய முடியும்?", probability=.85)])
            class Buffer:
                def __init__(self, contents=b""):
                    self.buffer = io.BytesIO(contents)
            output = Buffer()
            with patch.dict(sys.modules, {"pywhispercpp.model": SimpleNamespace(Model=lambda *_a, **kw: fake_model)}), \
                 patch.object(sys, "argv", ["transcribe.py", "python", str(archive), "ta"]), \
                 patch.object(sys, "stdin", Buffer(sample)), patch.object(sys, "stdout", output):
                with patch("pywhispercpp.model.Model", return_value=fake_model) as model:
                    transcribe._worker()
                    self.assertEqual(model.call_args.kwargs["language"], "ta")
                    self.assertFalse(model.call_args.kwargs["translate"])
                    self.assertNotIn("initial_prompt", model.call_args.kwargs)
            self.assertEqual(output.buffer.getvalue().decode(), "உன்னால் என்ன செய்ய முடியும்?")
