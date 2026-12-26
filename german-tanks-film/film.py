#!/usr/bin/env python3
"""German armour film pipeline (1917 to today).

  python3 film.py blocks                      # the 20-block outline
  python3 film.py build b10_sturmtiger        # voice -> timing -> frames -> sound -> 1920x1080 MP4
  python3 film.py build b10_sturmtiger --stills   # one PNG per scene, no video (fast layout check)
  python3 film.py prompts                     # image-to-video prompts for every vehicle
  python3 film.py join                        # concatenate all built blocks into the full film

Options for build: --tts auto|elevenlabs|piper|espeak|silent   --burn-subs   --strict (fail on missing renders)
"""
import argparse, hashlib, json, os, subprocess, sys
from pathlib import Path

from pipeline import audio, prompts, tts

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "out"
FPS = 30
LEAD, TAIL, MIN_DUR = 0.6, 0.9, 4.0   # seconds of picture before / after the voice line


def run(cmd, **kw):
    return subprocess.run([str(c) for c in cmd], check=True, **kw)


def probe(path):
    r = run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", path], capture_output=True, text=True)
    return float(r.stdout.strip())


def load_vehicles():
    """Vehicle database: the real public/vehicles_54.json if present, else the small sample. Keys are read tolerantly."""
    for p in (ROOT / "public/vehicles_54.json", ROOT / "data/vehicles.sample.json"):
        if p.exists():
            raw = json.loads(p.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                raw = raw.get("vehicles") or raw.get("items") or list(raw.values())
            return [prompts.normalise(v) for v in raw if isinstance(v, dict)], p
    return [], None


def resolve_scenes(block, strict):
    """Swap in the fallback (or drop the scene) when a render it needs is not on disk; report what is missing."""
    scenes, missing = [], []
    for sc in block["scenes"]:
        sc = dict(sc)
        need = [sc.get("image")] if sc["type"] == "hero" else []
        for side in ("left", "right"):
            pane = sc.get(side)
            if isinstance(pane, dict) and pane.get("image") and not (ROOT / pane["image"]).exists():
                missing.append(pane["image"])
                sc[side] = {k: v for k, v in pane.items() if k != "image"}
        lost = [p for p in need if p and not (ROOT / p).exists()]
        if lost:
            missing += lost
            if not sc.get("fallback"):
                continue
            sc = {**{k: v for k, v in sc.items() if k in ("id", "beat", "vo", "sfx")}, **sc["fallback"]}
        sc.pop("fallback", None)
        scenes.append(sc)
    if missing:
        print("MISSING RENDERS (fallback scenes used):", ", ".join(sorted(set(missing))))
        if strict:
            sys.exit("--strict: put the renders in place and rebuild")
    return scenes


def build(args):
    block = json.loads((ROOT / "data/blocks" / f"{args.block}.json").read_text(encoding="utf-8"))
    out = OUT / args.block
    for d in ("vo", "clips"):
        (out / d).mkdir(parents=True, exist_ok=True)
    vehicles, vsrc = load_vehicles()
    print(f"vehicles: {len(vehicles)} from {vsrc.relative_to(ROOT) if vsrc else 'nowhere'}")
    scenes = resolve_scenes(block, args.strict)

    # 1. voice: one file per scene, scene length follows the measured voice length
    engine = tts.pick(args.tts)
    print("voice engine:", engine)
    t0, plan, cues = 0.0, [], []
    for sc in scenes:
        vo_len, wav = 0.0, None
        if sc.get("vo"):
            wav = tts.speak(sc["vo"], out / "vo", engine)
            vo_len = probe(wav) if wav else tts.estimate(sc["vo"])
        dur = max(MIN_DUR, sc.get("min", 0), LEAD + vo_len + TAIL)
        dur = round(dur * FPS) / FPS
        spec = {k: v for k, v in sc.items() if k not in ("vo", "sfx", "min")}
        key = hashlib.sha1(json.dumps([spec, dur, t0, block.get("hud")], sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:10]
        for f in ("scenes/stage.js", "scenes/diagrams.js", "scenes/stage.html"):
            key += hashlib.sha1((ROOT / f).read_bytes()).hexdigest()[:4]
        plan.append({"id": sc["id"], "spec": spec, "out": str(out / "clips" / f"{sc['id']}_{key}.mp4"),
                     "ctx": {"dur": dur, "t0": args.offset + t0, "hudTitle": block.get("hud", ""), "hudFoot": "GERMAN ARMOUR 1917–TODAY", "vehicles": vehicles}})
        cues.append({"id": sc["id"], "start": t0, "dur": dur, "vo": sc.get("vo"), "wav": str(wav) if wav else None,
                     "vo_len": vo_len, "sfx": sc.get("sfx", [])})
        t0 += dur
    total = t0
    print(f"{len(plan)} scenes, {total:.1f} s")

    # 2. picture
    plan_path = out / "plan.json"
    plan_path.write_text(json.dumps({"root": str(ROOT), "fps": FPS, "workers": args.workers, "scenes": plan}, ensure_ascii=False))
    run(["node", ROOT / "pipeline/frames.mjs", plan_path] + (["--still"] if args.stills else []))
    if args.stills:
        print("stills in", out / "clips")
        return
    lst = out / "clips.txt"
    lst.write_text("".join(f"file '{p['out']}'\n" for p in plan))
    video = out / "video.mp4"
    run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", lst, "-c", "copy", video])

    # 3. sound + subtitles
    mix = out / "mix.wav"
    audio.mix(cues, total, mix, LEAD, ROOT / "assets/sfx")
    srt = OUT / f"{args.block}.ru.srt"
    audio.write_srt(cues, srt, LEAD)

    # 4. final master: H.264 + AAC, -14 LUFS, faststart, Russian subtitle track
    final = OUT / f"{args.block}.mp4"
    af = audio.loudnorm_filter(mix)
    if args.burn_subs:
        style = "FontName=Inter,FontSize=10,PrimaryColour=&H00FFFFFF,OutlineColour=&HC0060302,BorderStyle=1,Outline=1,Shadow=0,MarginV=21,WrapStyle=2"
        run(["ffmpeg", "-y", "-loglevel", "error", "-i", video, "-i", mix, "-vf", f"subtitles={srt}:force_style='{style}'",
             "-c:v", "libx264", "-preset", "slow", "-crf", "17", "-pix_fmt", "yuv420p", "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
             "-af", af, "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", "-shortest", final])
    else:
        run(["ffmpeg", "-y", "-loglevel", "error", "-i", video, "-i", mix, "-i", srt, "-map", "0:v", "-map", "1:a", "-map", "2",
             "-c:v", "copy", "-af", af, "-c:a", "aac", "-b:a", "192k", "-c:s", "mov_text", "-metadata:s:s:0", "language=rus",
             "-movflags", "+faststart", "-shortest", final])
    (out / "cues.json").write_text(json.dumps({"total": total, "engine": engine, "cues": cues}, ensure_ascii=False, indent=1))
    print(f"DONE {final}  {probe(final):.1f} s  voice={engine}")


def join(_):
    order = [b["id"] for b in json.loads((ROOT / "data/blocks.json").read_text(encoding="utf-8"))["blocks"]]
    have = [OUT / f"{b}.mp4" for b in order if (OUT / f"{b}.mp4").exists()]
    if not have:
        sys.exit("no built blocks in out/")
    lst = OUT / "film.txt"
    lst.write_text("".join(f"file '{p}'\n" for p in have))
    run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", lst, "-c", "copy", "-movflags", "+faststart", OUT / "film.mp4"])
    print(f"joined {len(have)}/{len(order)} blocks -> {OUT / 'film.mp4'}")


def blocks(_):
    d = json.loads((ROOT / "data/blocks.json").read_text(encoding="utf-8"))
    for b in d["blocks"]:
        ready = "script" if (ROOT / "data/blocks" / f"{b['id']}.json").exists() else "      "
        print(f"{b['n']:>2} [{ready}] {b['years']:<10} {b['title']:<34} {', '.join(b['vehicles'])}")


def make_prompts(_):
    vehicles, src = load_vehicles()
    OUT.mkdir(exist_ok=True)
    n = prompts.write(vehicles, OUT / "prompts")
    print(f"{n} vehicles from {src.relative_to(ROOT)} -> {OUT / 'prompts'}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build"); b.add_argument("block"); b.add_argument("--tts", default="auto")
    b.add_argument("--stills", action="store_true"); b.add_argument("--burn-subs", action="store_true"); b.add_argument("--strict", action="store_true")
    b.add_argument("--workers", type=int, default=min(3, os.cpu_count() or 2)); b.add_argument("--offset", type=float, default=0.0, help="film timecode at block start, seconds")
    b.set_defaults(fn=build)
    sub.add_parser("blocks").set_defaults(fn=blocks)
    sub.add_parser("prompts").set_defaults(fn=make_prompts)
    sub.add_parser("join").set_defaults(fn=join)
    a = ap.parse_args()
    a.fn(a)
