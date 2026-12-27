"""Isolated offline eSpeak NG worker; native audio is returned, never played."""
import io
import sys
import wave

LANGUAGES=frozenset("en ta hi es fr de ja te kn ml bn gu pa ar ko zh ru".split())
MAX_INPUT=12000
MAX_PCM=24*1024*1024


def _espeak_worker(code, *, check_only=False):
    """Use only installed package voice data, fixed language and plain UTF-8."""
    if code not in LANGUAGES:
        raise ValueError("Unsupported local voice")
    import ctypes
    import espeakng_loader

    lib = espeakng_loader.load_library()
    if lib is None:
        raise RuntimeError("Local engine unavailable")
    rate = lib.espeak_Initialize(2, 0, espeakng_loader.get_data_path().encode(), 0x8000)
    voice = {"zh": "cmn", "en": "en-us"}.get(code, code)
    if rate <= 0 or lib.espeak_SetVoiceByName(voice.encode()) != 0:
        raise RuntimeError("Voice initialization failed")
    if check_only:
        return
    pcm = bytearray()
    overflow=False

    @ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p)
    def append_audio(data, count, events):
        nonlocal overflow
        if data and count > 0:
            if len(pcm)+count*2>MAX_PCM:
                overflow=True
                return 1
            pcm.extend(ctypes.string_at(data, count * 2))
        return 0

    lib.espeak_SetSynthCallback(append_audio)
    text = sys.stdin.buffer.read(MAX_INPUT+1)
    if not 0<len(text)<=MAX_INPUT or b"\x00" in text:
        raise ValueError("Invalid speech text")
    text.decode("utf-8")
    # UTF-8 plain text only. SSML and embedded phoneme parsing are disabled.
    if lib.espeak_Synth(text, ctypes.c_size_t(len(text) + 1), 0, 1, 0, 1, None, None) or overflow or not pcm:
        raise RuntimeError("Speech synthesis failed")
    out = io.BytesIO()
    with wave.open(out, "wb") as wav:
        wav.setparams((1, 2, rate, 0, "NONE", ""))
        wav.writeframes(pcm)
    sys.stdout.buffer.write(out.getvalue())


if __name__ == "__main__":
    if len(sys.argv)==3 and sys.argv[1]=="--check-language":
        _espeak_worker(sys.argv[2],check_only=True)
    elif len(sys.argv)==2:
        _espeak_worker(sys.argv[1])
    else:
        raise SystemExit("Invalid local speech operation")
