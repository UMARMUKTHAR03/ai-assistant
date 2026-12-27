"""Hybrid server-side text-to-speech for calls and audio playback on PC & mobile."""

import asyncio
import io
import struct
import wave
from functools import lru_cache
import importlib.util
import os
import subprocess
import sys
import re
import tempfile

from pathlib import Path

import httpx

from backend.files_gen import (
    FileGenerationBlocked,
    FileGenerationError,
    _PS_TTS_WAV,
    _run_ps,
    detect_speech_language,
    installed_tts_languages,
)


_EDGE_VOICES = {
    "en": "en-US-JennyNeural",
    "ta": "ta-IN-PallaviNeural",
    "hi": "hi-IN-SwaraNeural",
    "es": "es-ES-ElviraNeural",
    "fr": "fr-FR-DeniseNeural",
    "de": "de-DE-KatjaNeural",
    "ja": "ja-JP-NanamiNeural",
}


def has_edge_tts():
    return importlib.util.find_spec("edge_tts") is not None


def tts_capabilities(config=None):
    config = config or {}
    local_langs = _local_languages()
    openai_ready = bool(config.get("openai_api_key"))
    edge_ready = has_edge_tts()
    return {
        "localLanguages": sorted(local_langs),
        "edgeTtsInstalled": edge_ready,
        "openaiTtsReady": openai_ready,
        "mode": config.get("tts_mode", "auto"),
    }


def _clean_tts_text(text):
    text = re.sub(r"https?://\S+", "", text or "")
    text = re.sub(r"```[\s\S]*?```", " code snippet omitted. ", text)
    text = " ".join(re.sub(r"[`*_#>|]", " ", text).split())
    return text[:2500]


def _synthesize_edge_tts(clean_text, lang_code):
    import edge_tts

    voice = _EDGE_VOICES.get(lang_code, _EDGE_VOICES["en"])

    async def _run():
        communicate = edge_tts.Communicate(clean_text, voice)
        chunks = []
        async for msg in communicate.stream():
            if msg["type"] == "audio":
                chunks.append(msg["data"])
        return b"".join(chunks)

    data = asyncio.run(_run())
    if len(data) <= 128:
        raise FileGenerationError("Neural voice stream returned empty audio.")
    return "audio/mpeg", data, f"edge:{voice}"


def _synthesize_openai_tts(clean_text, config):
    api_key = config.get("openai_api_key") or ""
    base = (config.get("openai_base_url") or "https://api.openai.com/v1").rstrip("/")
    voice = config.get("tts_voice")
    if not voice or voice == "auto":
        voice = "nova"
    resp = httpx.post(
        f"{base}/audio/speech",
        headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
        json={"model": "tts-1", "input": clean_text, "voice": voice, "response_format": "mp3"},
        timeout=25.0,
    )
    if resp.status_code != 200 or len(resp.content) <= 128:
        raise FileGenerationBlocked(f"OpenAI TTS failed with HTTP {resp.status_code}.")
    return "audio/mpeg", resp.content, f"openai:{voice}"


ESPEAK_LANGUAGES = frozenset("en ta hi es fr de ja te kn ml bn gu pa ar ko zh ru".split())
MAX_LOCAL_WAV = 24 * 1024 * 1024 + 44


def _is_windows():
    return os.name == "nt"


def _espeak_command(*args):
    # Windows optional path uses the installed venv package; isolated mode
    # ignores PYTHONPATH/user site, and only the application-owned worker runs.
    return [sys.executable, *(["-I"] if _is_windows() else []),
            str(Path(__file__).with_name("espeak_worker.py").resolve()), *args]


def _worker_environment():
    # Don't pass app API keys, tokens or user-controlled loader variables to
    # the Windows worker. The already-installed venv can import its own DLL.
    if not _is_windows():
        return None
    allowed = {"SYSTEMROOT","WINDIR","TEMP","TMP"}
    return {key:value for key,value in os.environ.items() if key.upper() in allowed}


@lru_cache(maxsize=2)
def _windows_espeak_voice(code):
    if code not in ("en","ta") or not importlib.util.find_spec("espeakng_loader"):
        return False
    try:
        result = subprocess.run(_espeak_command("--check-language",code), shell=False,
                                stdin=subprocess.DEVNULL,capture_output=True,timeout=5,
                                env=_worker_environment(),creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
        return result.returncode == 0
    except (OSError,subprocess.SubprocessError):
        return False


def _local_voice_routes():
    if _is_windows():
        routes = {code:("winrt",name) for code,name in installed_tts_languages().items()}
        if os.getenv("OXYGEN_WINDOWS_ESPEAK_LOCAL") == "1":
            for code in ("en","ta"):
                if code not in routes and _windows_espeak_voice(code):
                    routes[code] = ("espeak",f"espeak-ng-{code}")
        return routes
    if importlib.util.find_spec("espeakng_loader"):
        return {code:("espeak",f"espeak-ng-{code}") for code in ESPEAK_LANGUAGES}
    return {}


def _local_languages():
    return {code:label for code,(_,label) in _local_voice_routes().items()}


def _checked_wav(raw):
    try:
        if type(raw) is not bytes or not 44 < len(raw) <= MAX_LOCAL_WAV:
            raise ValueError
        with wave.open(io.BytesIO(raw),"rb") as audio:
            if not (audio.getnchannels() in (1,2) and audio.getsampwidth()==2
                    and 8000 <= audio.getframerate() <= 96000 and audio.getnframes()>0):
                raise ValueError
            data=audio.readframes(audio.getnframes())
            if len(data)!=audio.getnframes()*audio.getnchannels()*audio.getsampwidth():
                raise ValueError
        return raw
    except (ValueError,EOFError,wave.Error,struct.error):
        raise FileGenerationBlocked("Local speech synthesis returned an invalid or truncated WAV.") from None


def _synthesize_local_wav(clean_text, lang_code, lang_label):
    routes = _local_voice_routes()
    if lang_code not in routes:
        installed = ", ".join(sorted(routes)) or "none"
        raise FileGenerationBlocked(f"No local {lang_label} voice is available (installed: {installed}).")
    engine,label=routes[lang_code]
    if engine == "espeak":
        try:
            raw = clean_text.encode("utf-8")
            if not 0<len(raw)<=12000 or b"\x00" in raw or lang_code not in ESPEAK_LANGUAGES:
                raise ValueError
            result = subprocess.run(_espeak_command(lang_code),shell=False,input=raw,
                                    capture_output=True,timeout=20,check=True,env=_worker_environment(),
                                    creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
        except (OSError,ValueError,subprocess.SubprocessError):
            raise FileGenerationBlocked(f"Local {lang_label} speech synthesis failed.") from None
        return "audio/wav", _checked_wav(result.stdout), f"local:{label}"
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        txt_path = tmp / "tts.txt"
        wav_path = tmp / "tts.wav"
        txt_path.write_text(clean_text, encoding="utf-8")
        res = _run_ps(_PS_TTS_WAV, str(txt_path), str(wav_path), lang_code, timeout=25)
        if res.returncode != 0 or not wav_path.is_file() or wav_path.stat().st_size>MAX_LOCAL_WAV:
            raise FileGenerationBlocked("Local Windows speech synthesis failed or was blocked by system policy.")
        return "audio/wav", _checked_wav(wav_path.read_bytes()), f"local:{label}"


def synthesize_speech(text, *, config=None):
    """Synthesize speech audio bytes cleanly (supports offline Windows WAV + optional neural/cloud MP3)."""
    config = config or {}
    clean = _clean_tts_text(text)
    if not clean:
        raise FileGenerationError("No speakable text provided.")
    lang_code, lang_label = detect_speech_language(clean)
    mode = config.get("tts_mode", "auto")

    if mode == "openai":
        if not config.get("openai_api_key"):
            raise FileGenerationBlocked("OpenAI TTS selected, but no OpenAI API key is configured.")
        return _synthesize_openai_tts(clean, config)

    if mode == "edge":
        return _synthesize_edge_tts(clean, lang_code)

    # Auto means local selection only. A configured chat key must not
    # silently convert missing Tamil/English local voices into paid calls.
    return _synthesize_local_wav(clean, lang_code, lang_label)
