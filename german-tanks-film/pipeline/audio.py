"""Sound: voice placement, procedural ambience and SFX (overridable with real files), ducking, subtitles."""
import json, re, subprocess, wave
from pathlib import Path

import numpy as np

SR = 48000
rng = np.random.default_rng(1917)


def _noise(n):
    return rng.standard_normal(n).astype(np.float32)


def _band(x, lo, hi):
    """Brick-wall band filter in the frequency domain (fine for sound design, numpy only)."""
    f = np.fft.rfft(x)
    fr = np.fft.rfftfreq(len(x), 1 / SR)
    f[(fr < lo) | (fr > hi)] = 0
    return np.fft.irfft(f, len(x)).astype(np.float32)


def _t(sec):
    return np.arange(int(sec * SR), dtype=np.float32) / SR


def _norm(x, peak=0.9):
    return x / (np.abs(x).max() + 1e-9) * peak


def sfx_shot():
    t = _t(2.2)
    crack = _band(_noise(len(t)), 300, 7000) * np.exp(-t * 28)
    boom = np.sin(2 * np.pi * (95 * np.exp(-t * 9) + 38) * t) * np.exp(-t * 5)
    tail = _band(_noise(len(t)), 60, 900) * np.exp(-t * 2.6) * 0.5
    return _norm(crack + boom * 1.3 + tail)


def sfx_ricochet():
    t = _t(1.1)
    f = 900 + 2600 * np.exp(-t * 3.5) + 60 * np.sin(2 * np.pi * 31 * t)
    whine = np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t * 4.2)
    clank = _band(_noise(len(t)), 1500, 9000) * np.exp(-t * 60)
    return _norm(whine * 0.8 + clank)


def sfx_metal():
    t = _t(2.0)
    x = sum(a * np.sin(2 * np.pi * f * t) * np.exp(-t * d) for f, a, d in
            [(211, 1.0, 3.0), (523, .7, 4.0), (1187, .5, 5.5), (1873, .35, 7), (2791, .25, 9), (3517, .15, 12)])
    return _norm(x + _band(_noise(len(t)), 800, 6000) * np.exp(-t * 50) * 2)


def sfx_whoosh():
    t = _t(1.3)
    env = np.sin(np.pi * np.clip(t / 1.3, 0, 1)) ** 2.5
    return _norm(_band(_noise(len(t)), 250, 3800) * env)


def sfx_engine():
    t = _t(6.0)
    f0 = 34 + 5 * np.clip(t / 3, 0, 1)
    ph = np.cumsum(f0) / SR
    x = sum(np.sin(2 * np.pi * ph * k) / k for k in range(1, 9))
    x = x * (0.75 + 0.25 * np.sin(2 * np.pi * ph * 0.5)) + _band(_noise(len(t)), 80, 600) * 0.5
    return _norm(x * np.clip(t / 1.2, 0, 1) * np.clip((6.0 - t) / 2.0, 0, 1))


def sfx_rocket():
    t = _t(3.6)
    env = np.clip(t / 0.08, 0, 1) * np.exp(-np.clip(t - 0.4, 0, None) * 1.5)
    roar = _band(_noise(len(t)), 90, 4500) * env
    rumble = np.sin(2 * np.pi * 47 * t + 3 * np.sin(2 * np.pi * 7 * t)) * env * 0.8
    return _norm(roar + rumble)


SYNTH = {"shot": sfx_shot, "ricochet": sfx_ricochet, "metal": sfx_metal, "whoosh": sfx_whoosh, "engine": sfx_engine, "rocket": sfx_rocket}


def _read(path):
    raw = subprocess.run(["ffmpeg", "-loglevel", "error", "-i", str(path), "-f", "f32le", "-ac", "1", "-ar", str(SR), "-"], check=True, capture_output=True).stdout
    return np.frombuffer(raw, dtype=np.float32)


def _sfx(name, folder, cache={}):
    if name not in cache:
        real = next((p for p in Path(folder).glob(f"{name}.*") if p.suffix.lower() in (".wav", ".mp3", ".flac", ".ogg")), None)
        if real is None and name not in SYNTH:
            raise SystemExit(f"unknown sfx '{name}': add {folder}/{name}.wav or use one of {', '.join(SYNTH)}")
        cache[name] = _read(real) if real else SYNTH[name]()
    return cache[name]


def _put(track, x, at, gain=1.0):
    i = int(at * SR)
    if i >= len(track):
        return
    x = x[: len(track) - i]
    track[i:i + len(x)] += x * gain


def _ambient(n):
    """Dark studio room tone: detuned low partials with slow movement plus a breath of filtered noise."""
    t = np.arange(n, dtype=np.float32) / SR
    x = np.zeros(n, dtype=np.float32)
    for f, a, lfo in [(55.0, .5, .05), (55.4, .4, .07), (82.5, .3, .04), (110.3, .18, .09), (164.8, .08, .03)]:
        x += a * np.sin(2 * np.pi * f * t) * (0.65 + 0.35 * np.sin(2 * np.pi * lfo * t + f))
    air = np.concatenate([_band(_noise(min(SR * 20, n - i)), 200, 1400) for i in range(0, n, SR * 20)])
    return _norm(x, 0.6) + air * 0.012


def mix(cues, total, dst, lead, sfx_dir):
    n = int(total * SR)
    vo, fx = np.zeros(n, np.float32), np.zeros(n, np.float32)
    for c in cues:
        if c["wav"]:
            _put(vo, _norm(_read(c["wav"]), 0.8), c["start"] + lead)
        for s in c["sfx"]:
            _put(fx, _sfx(s["name"], sfx_dir), c["start"] + s.get("at", 0), s.get("gain", 0.6) * 0.5)
    # duck music/effects under the voice: smoothed voice envelope drives the gain
    win = int(0.25 * SR)
    env = np.sqrt(np.convolve(vo ** 2, np.ones(win, np.float32) / win, mode="same"))
    duck = 1.0 - 0.65 * np.clip(env / 0.05, 0, 1)
    amb = _ambient(n) * 0.16
    out = vo + (fx + amb) * duck
    edge = int(0.4 * SR)
    out[:edge] *= np.linspace(0, 1, edge); out[-edge:] *= np.linspace(1, 0, edge)
    out = np.clip(out, -1, 1)
    pcm = (np.stack([out, out], axis=1) * 32767).astype("<i2")
    with wave.open(str(dst), "wb") as w:
        w.setnchannels(2); w.setsampwidth(2); w.setframerate(SR); w.writeframes(pcm.tobytes())


def _chunks(text, limit=84):
    """Split narration into subtitle lines at sentence/clause boundaries, at most `limit` characters each."""
    parts, out = re.split(r"(?<=[.!?…])\s+|(?<=[,;:—])\s+", text.strip()), []
    for p in parts:
        if out and len(out[-1]) + 1 + len(p) <= limit and not re.search(r"[.!?…]$", out[-1]):
            out[-1] += " " + p
        else:
            out.append(p)
    return out


def _ts(x):
    ms = int(round(x * 1000))
    return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"


def write_srt(cues, dst, lead):
    lines, i = [], 1
    for c in cues:
        if not c["vo"]:
            continue
        parts = _chunks(c["vo"])
        span = c["vo_len"] or c["dur"] - lead
        t, total = c["start"] + lead, sum(len(p) for p in parts)
        for p in parts:
            d = span * len(p) / total
            lines.append(f"{i}\n{_ts(t)} --> {_ts(t + d - 0.04)}\n{p}\n")
            t += d; i += 1
    Path(dst).write_text("\n".join(lines), encoding="utf-8")


def loudnorm_filter(path, target=-14.0):
    """Two-pass EBU R128: measure first, then a linear gain to exactly `target` LUFS (YouTube reference level)."""
    base = f"loudnorm=I={target}:TP=-1.5:LRA=11"
    err = subprocess.run(["ffmpeg", "-hide_banner", "-i", str(path), "-af", base + ":print_format=json", "-f", "null", "-"], capture_output=True, text=True).stderr
    m = json.loads(err[err.rindex("{"):err.rindex("}") + 1])
    return (f"{base}:measured_I={m['input_i']}:measured_TP={m['input_tp']}:measured_LRA={m['input_lra']}:measured_thresh={m['input_thresh']}"
            f":offset={m['target_offset']}:linear=true,aresample=48000")
