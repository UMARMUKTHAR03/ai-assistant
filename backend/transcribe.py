"""Local adapters for microphone transcription."""

import importlib.util
import os
import re
import sys
import io
import subprocess
import wave
from array import array
from concurrent.futures import ThreadPoolExecutor
from math import isfinite, sqrt
from threading import BoundedSemaphore, Condition
from time import monotonic


SAMPLE_RATE = 16_000
MAX_SECONDS = 60
MAX_AUDIO_BYTES = 44 + SAMPLE_RATE * 2 * MAX_SECONDS
PREVIEW_SECONDS = 8
PREVIEW_TIMEOUT = 12
MAX_PREVIEW_BYTES = 44 + SAMPLE_RATE * 2 * PREVIEW_SECONDS
MIN_SIGNAL_PEAK = 64 / 32768
# VAD is language independent, and runs before invoking the much heavier model.
VAD_FRAME_MS = 20
VAD_FRAME_BYTES = SAMPLE_RATE * VAD_FRAME_MS // 1000 * 2
MIN_VOICE_FRAMES = 5  # 100ms of speech, not just a click or an isolated transient
VAD_PADDING_FRAMES = 12  # 240ms protects leading/trailing consonants
MIN_SEGMENT_PROBABILITY = 0.60
TEST_TRANSCRIPT = "This is a simulated transcription."


class TranscriptionError(Exception):
    pass


class TranscriptionCancelled(Exception):
    pass


class PreviewUnavailable(Exception):
    pass


class TranscriptionJobs:
    def __init__(self, adapter):
        self.adapter = adapter
        self.condition = Condition()
        self.preview_running = False
        self.finals = 0

    def transcribe(self, audio, disconnected, *, preview, language=""):
        if language not in ("en", "ta", "hi", "es", "fr", "de"):
            language = ""
        if preview:
            return self._preview(audio, disconnected, language)

        with self.condition:
            self.finals += 1
        try:
            with self.condition:
                while self.preview_running:
                    if disconnected():
                        raise TranscriptionCancelled
                    self.condition.wait(0.2)
            return self.adapter.transcribe(audio, disconnected, language=language) if language else self.adapter.transcribe(audio, disconnected)
        finally:
            with self.condition:
                self.finals -= 1

    def _preview(self, audio, disconnected, language):
        with self.condition:
            if self.preview_running or self.finals:
                raise PreviewUnavailable("preview-skipped")
            self.preview_running = True
        deadline = monotonic() + PREVIEW_TIMEOUT

        def cancelled():
            with self.condition:
                return self.finals > 0 or monotonic() >= deadline or disconnected()

        try:
            text = self.adapter.transcribe(audio, cancelled, language=language) if language else self.adapter.transcribe(audio, cancelled)
            if cancelled():
                raise TranscriptionCancelled
            return text
        except TranscriptionCancelled:
            if disconnected():
                raise
            outcome = "preview-slow" if monotonic() >= deadline else "preview-skipped"
            raise PreviewUnavailable(outcome) from None
        finally:
            with self.condition:
                self.preview_running = False
                self.condition.notify_all()


def validate_audio(audio):
    with wave.open(io.BytesIO(audio), "rb") as wav:
        frames = wav.getnframes()
        if (
            (wav.getnchannels(), wav.getsampwidth(), wav.getframerate()) != (1, 2, SAMPLE_RATE)
            or not 0 < frames <= SAMPLE_RATE * MAX_SECONDS
        ):
            raise ValueError("Invalid microphone audio.")
        pcm = wav.readframes(frames)
    if len(pcm) != frames * 2:
        raise ValueError("Incomplete microphone audio.")
    samples = array("h", pcm)
    low, high = min(samples), max(samples)
    return {
        "duration": frames / SAMPLE_RATE,
        "peak": max(-low, high) / 32768,
        "rms": sqrt(sum(sample * sample for sample in samples) / frames) / 32768,
    }


def speech_audio(audio):
    """Return a speech-bearing PCM WAV, or None for non-speech recordings.

    Preserve continuous audio between the first and last speech-bearing frames,
    including natural pauses. Never use a recognized word as an energy detector.
    """
    import webrtcvad

    signal = validate_audio(audio)
    if signal["peak"] < MIN_SIGNAL_PEAK:
        return None
    with wave.open(io.BytesIO(audio), "rb") as wav:
        pcm = wav.readframes(wav.getnframes())
    vad = webrtcvad.Vad(2)
    frame_count = len(pcm) // VAD_FRAME_BYTES
    speech = [
        i for i in range(frame_count)
        if vad.is_speech(pcm[i * VAD_FRAME_BYTES:(i + 1) * VAD_FRAME_BYTES], SAMPLE_RATE)
    ]
    if len(speech) < MIN_VOICE_FRAMES:
        return None
    # A contiguous onset is required: sparse impulsive noise must not become a turn.
    if not any(speech[j + MIN_VOICE_FRAMES - 1] - speech[j] <= MIN_VOICE_FRAMES + 1
               for j in range(len(speech) - MIN_VOICE_FRAMES + 1)):
        return None
    start = max(0, speech[0] - VAD_PADDING_FRAMES) * VAD_FRAME_BYTES
    stop_frame = speech[-1] + 1 + VAD_PADDING_FRAMES
    stop = len(pcm) if stop_frame >= frame_count else stop_frame * VAD_FRAME_BYTES
    if start == 0 and stop >= len(pcm):
        return audio
    out = io.BytesIO()
    with wave.open(out, "wb") as wav:
        wav.setparams((1, 2, SAMPLE_RATE, 0, "NONE", "not compressed"))
        wav.writeframes(pcm[start:stop])
    return out.getvalue()


def clean_transcript(text):
    """Reject blank/acoustic-only output and decoder repetition, not real phrases."""
    text = " ".join(text.split())
    if (not any(ch.isalnum() for ch in text) or
            re.search(r"(.{1,32})\1{9,}", text) or
            re.fullmatch(r"(?:\s*(?:\[[^\]]{1,60}\]|\([^)]{1,60}\))\s*)+", text)):
        return ""
    return text


def confident_transcript(segments):
    # A partial confident fragment could change the meaning of a spoken request.
    # Reject the uncertain take rather than silently fill in or omit words.
    accepted = []
    for segment in segments:
        text = clean_transcript(segment.text)
        if not text:
            continue
        confidence = segment.probability
        if not isfinite(confidence) or confidence < MIN_SEGMENT_PROBABILITY:
            return ""
        accepted.append(text)
    return clean_transcript(" ".join(accepted))


class WhisperAdapter:
    def __init__(self, executable, model):
        self.executable = executable
        self.model = model

    # Inference is CPU and memory intensive. Bound the number of concurrent
    # processes across accounts and cancel promptly even while queued.
    _slots = BoundedSemaphore(max(1, min(4, int(os.getenv("WHISPER_CONCURRENCY", "1")))))

    def _backend(self):
        if os.environ.get("TRANSCRIPTION_PROVIDER") == "openai":
            return "openai" if os.environ.get("TRANSCRIPTION_API_KEY") else None
        if self.model.is_file() and importlib.util.find_spec("webrtcvad"):
            if self.executable.is_file():
                return "cli"
            if importlib.util.find_spec("pywhispercpp"):
                return "python"
        return None

    def status(self):
        backend = self._backend()
        if not backend:
            return {
                "ready": False,
                "message": "Configure multilingual Whisper, webrtcvad-wheels and a model file, or configure cloud transcription.",
            }
        cloud = backend == "openai"
        return {
            "ready": True,
            "cloud": cloud,
            "message": "Audio goes to OpenAI for transcription." if cloud else "Dictate with Whisper on this server.",
        }

    def transcribe(self, audio, cancelled, *, language=""):
        deadline = monotonic() + 12
        while not self._slots.acquire(timeout=0.2):
            if cancelled():
                raise TranscriptionCancelled
            if monotonic() >= deadline:
                raise TranscriptionError("Transcription is busy. Please try a short recording again.")
        try:
            return self._run(audio, cancelled, language)
        finally:
            self._slots.release()

    def _run(self, audio, cancelled, language):
        if cancelled():
            raise TranscriptionCancelled
        backend = self._backend()
        if not backend:
            raise TranscriptionError(self.status()["message"])
        if backend != "openai":
            try:
                audio = speech_audio(audio)
            except ImportError as exc:
                raise TranscriptionError("Local voice activity detection is unavailable. Install the microphone dependencies.") from exc
            if audio is None:
                return ""
        if backend == "cli":
            command = [
                str(self.executable), "-m", str(self.model), "-f", "-",
                "-of", "mic-transcript", "-l", language or "auto", "-nt", "-np", "-ng",
                "-bs", "2", "-bo", "2", "-t", "4",
            ]
        else:
            # A disposable worker isolates native model state and permits
            # cancellation even during a blocking network read or model load.
            command = [sys.executable, __file__, backend, str(self.model), language]
        try:
            with subprocess.Popen(
                command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            ) as process, ThreadPoolExecutor(max_workers=1) as worker:
                result = worker.submit(process.communicate, audio)
                duration = validate_audio(audio)["duration"]
                # Bound one short call turn without imposing the same time limit
                # on a much longer intentional dictation or audio attachment.
                deadline = monotonic() + (120 if backend == "openai" else min(120, max(30, duration * 2.5 + 8)))
                try:
                    while not cancelled():
                        remaining = deadline - monotonic()
                        if remaining <= 0:
                            raise TranscriptionError("Transcription timed out. Try a shorter recording.")
                        try:
                            output, diagnostics = result.result(timeout=min(0.2, remaining))
                            break
                        except TimeoutError:
                            continue
                    else:
                        raise TranscriptionCancelled
                finally:
                    if process.poll() is None:
                        process.kill()
                if process.returncode != 0:
                    raise TranscriptionError(
                        "Cloud transcription failed. Check the API key and connection." if backend == "openai" else
                        f"Whisper failed (exit {process.returncode}). Check the executable, dependencies, and model."
                    )
        except OSError as exc:
            raise TranscriptionError("Could not run whisper.cpp. Check the installation.") from exc
        if b"error:" in diagnostics.lower():
            raise TranscriptionError("Local Whisper reported an audio decoding error.")
        try:
            text = " ".join(output.decode("utf-8").split())
        except UnicodeError as exc:
            raise TranscriptionError("Local Whisper returned unreadable text.") from exc
        return clean_transcript(text)


class TestTranscriptionAdapter:
    def status(self):
        return {
            "ready": True,
            "test": True,
            "message": "Click Dictate to record a simulated transcript.",
        }

    def transcribe(self, audio, cancelled, *, language=""):
        if cancelled():
            raise TranscriptionCancelled
        return TEST_TRANSCRIPT

def _worker():
    language = sys.argv[3]
    audio = sys.stdin.buffer.read(MAX_AUDIO_BYTES + 1)
    validate_audio(audio)
    if sys.argv[1] == "openai":
        import httpx
        response = httpx.post(
            "https://api.openai.com/v1/audio/transcriptions",
            headers={"Authorization": "Bearer " + os.environ["TRANSCRIPTION_API_KEY"]},
            data={"model": os.getenv("TRANSCRIPTION_MODEL", "whisper-1"), **({"language": language} if language else {})},
            files={"file": ("voice.wav", audio, "audio/wav")},
            timeout=60,
        )
        response.raise_for_status()
        text = response.json()["text"]
    else:
        import numpy as np
        from pywhispercpp.model import Model

        with wave.open(io.BytesIO(audio), "rb") as wav:
            samples = np.frombuffer(wav.readframes(wav.getnframes()), dtype="<i2").astype(np.float32) / 32768
        # Decode in the requested spoken language, not English translation.
        # Never prime with unrelated generic topics: short/noisy recordings can
        # cause a tiny decoder to repeat an initial prompt or similar phrases.
        context = min(1500, max(320, int(len(samples) / SAMPLE_RATE * 50) + 128))
        model = Model(sys.argv[2], language=language or "auto", translate=False,
                      no_context=True, n_threads=1, audio_ctx=context,
                      suppress_blank=True, suppress_nst=True, no_speech_thold=0.6,
                      print_progress=False, print_realtime=False,
                      no_timestamps=True, temperature_inc=0.0)
        text = confident_transcript(model.transcribe(samples, extract_probability=True))
    sys.stdout.buffer.write(text.encode("utf-8"))


if __name__ == "__main__":
    _worker()
