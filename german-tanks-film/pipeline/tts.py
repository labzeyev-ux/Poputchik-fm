"""Russian narration. Engines in order of preference: ElevenLabs API -> local Piper -> local espeak-ng -> silent timing.

Environment:
  ELEVENLABS_API_KEY   key (or ELEVENLABS_VIA_PROXY=1 when a network proxy injects it)
  ELEVENLABS_VOICE_ID  voice id (default: a premade multilingual voice), ELEVENLABS_MODEL (default eleven_multilingual_v2)
  PIPER_MODEL          path to a Piper .onnx voice, e.g. ru_RU-dmitri-medium.onnx
"""
import hashlib, json, os, shutil, subprocess, urllib.error, urllib.request
from pathlib import Path

CHARS_PER_SEC = 14.0


def estimate(text):
    return len(text) / CHARS_PER_SEC


def available():
    out = []
    if os.environ.get("ELEVENLABS_API_KEY") or os.environ.get("ELEVENLABS_VIA_PROXY"):
        out.append("elevenlabs")
    if shutil.which("piper") and os.environ.get("PIPER_MODEL") and Path(os.environ["PIPER_MODEL"]).exists():
        out.append("piper")
    if shutil.which("espeak-ng"):
        out.append("espeak")
    return out + ["silent"]


def pick(want):
    have = available()
    if want == "auto":
        return have[0]
    if want not in have:
        raise SystemExit(f"voice engine '{want}' is not available here (available: {', '.join(have)})")
    return want


def _elevenlabs(text, dst):
    voice = os.environ.get("ELEVENLABS_VOICE_ID", "onwK4e9ZLuTAKqWW03F9")
    body = {"text": text, "model_id": os.environ.get("ELEVENLABS_MODEL", "eleven_multilingual_v2"), "language_code": "ru",
            "voice_settings": {"stability": 0.55, "similarity_boost": 0.75, "style": 0.1}}
    req = urllib.request.Request(f"https://api.elevenlabs.io/v1/text-to-speech/{voice}?output_format=mp3_44100_192",
                                 data=json.dumps(body).encode(), method="POST",
                                 headers={"xi-api-key": os.environ.get("ELEVENLABS_API_KEY", "injected-by-proxy"), "content-type": "application/json"})
    mp3 = dst.with_suffix(".mp3")
    with urllib.request.urlopen(req, timeout=120) as r:
        mp3.write_bytes(r.read())
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(mp3), "-ar", "48000", "-ac", "1", str(dst)], check=True)
    mp3.unlink()


def _piper(text, dst):
    raw = dst.with_suffix(".raw.wav")
    subprocess.run(["piper", "--model", os.environ["PIPER_MODEL"], "--output_file", str(raw)], input=text.encode(), check=True, capture_output=True)
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(raw), "-ar", "48000", "-ac", "1", str(dst)], check=True)
    raw.unlink()


def _espeak(text, dst):
    raw = dst.with_suffix(".raw.wav")
    subprocess.run(["espeak-ng", "-v", "ru", "-s", "140", "-p", "32", "-g", "3", "-w", str(raw), text], check=True)
    # soften the synthetic edge a little and bring it to the project rate
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(raw), "-af", "lowpass=f=5200,highpass=f=90,aresample=48000", "-ac", "1", str(dst)], check=True)
    raw.unlink()


ENGINES = {"elevenlabs": _elevenlabs, "piper": _piper, "espeak": _espeak}


def speak(text, folder, engine):
    """Return a cached 48 kHz mono WAV of `text`, or None for the silent engine. Falls down the chain if an engine fails."""
    chain = [e for e in ["elevenlabs", "piper", "espeak"] if e in available()]
    chain = chain[chain.index(engine):] if engine in chain else []
    for eng in chain:
        dst = Path(folder) / f"{eng}_{hashlib.sha1(text.encode()).hexdigest()[:12]}.wav"
        if dst.exists():
            return dst
        try:
            ENGINES[eng](text, dst)
            return dst
        except (subprocess.CalledProcessError, urllib.error.URLError, OSError) as e:
            detail = e.read().decode(errors="replace")[:200] if isinstance(e, urllib.error.HTTPError) else e
            print(f"  voice engine {eng} failed ({detail}); trying the next one")
    return None
