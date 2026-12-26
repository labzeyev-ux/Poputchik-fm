"""Image-to-video prompts (Veo / Kling / Runway) per vehicle and beat, in one consistent studio look."""
import json
from pathlib import Path

STYLE = ("photorealistic Unreal Engine 5 museum render, pitch-black obsidian studio (#020306), glossy mirror floor with a clean reflection, "
         "three-point lighting with a cold rim light, real steel with worn paint and weld seams, 16:9, 35mm lens, shallow haze, no text")
NEGATIVE = ("black and white, archival photo, film grain, sepia, text, captions, logo, watermark, people, toy, low-poly, plastic, "
            "cartoon, primitive shapes, deformed tracks, extra gun barrels, warped wheels")
ALIASES = {
    "name": ["name", "title", "vehicle", "model"],
    "year": ["year", "year_start", "year_from", "introduced", "years"],
    "mass_t": ["mass_t", "mass", "weight", "weight_t", "combat_weight"],
    "designer": ["designer", "engineer", "constructor", "designers", "manufacturer"],
    "gun": ["gun", "armament", "main_gun", "weapon"],
    "blunder": ["blunder", "funny", "curiosity", "fail", "kuryoz", "anecdote"],
    "solution": ["solution", "innovation", "feature", "engineering"],
    "flaw": ["flaw", "new_flaw", "weakness", "problem_after"],
}


def _num(v):
    """First number in a value such as '65 t', '1943–1945' or 57.0."""
    import re
    if isinstance(v, (int, float)):
        return float(v)
    m = re.search(r"\d+(?:[.,]\d+)?", str(v or ""))
    return float(m.group().replace(",", ".")) if m else None


def normalise(v):
    low = {str(k).lower(): val for k, val in v.items()}
    for specs in ("specs", "ttx", "tth"):
        if isinstance(low.get(specs), dict):
            low = {**{str(k).lower(): val for k, val in low[specs].items()}, **low}
    out = dict(v)
    for key, names in ALIASES.items():
        out[key] = next((low[n] for n in names if low.get(n) not in (None, "")), None)
    out["year"], out["mass_t"] = _num(out["year"]), _num(out["mass_t"])
    out["name"] = str(out["name"] or "UNKNOWN")
    return out


def shots(v):
    n = v["name"]
    gun = f", main armament {v['gun']}" if v.get("gun") else ""
    return [
        ("THREAT / EXTERIOR", f"{n} German armoured vehicle{gun}, complete and intact, three-quarter front view. Slow 20-degree orbit to the right, camera at hull height, reflection sliding on the floor. {STYLE}"),
        ("ENGINEER / BLUEPRINT TO STEEL", f"{n}: thin white blueprint lines on black resolve into the real steel vehicle, locked-off side view, the lines burn away front to back. {STYLE}"),
        ("SOLUTION / CUTAWAY", f"{n} museum cutaway: the near side of hull and turret sliced open on a vertical plane, cut armour edges painted signal red, engine, transmission, ammunition racks and crew seats visible. A clipping plane sweeps from nose to tail revealing the interior, slow push-in. {STYLE}"),
        ("MECHANISM / CLOSE-UP", f"{n} extreme close-up of the key mechanism (gun breech, running gear or engine), macro lens, slow rack focus, red section edges, oil sheen on machined steel. {STYLE}"),
        ("NEW FLAW / PULL-BACK", f"{n} from high three-quarter rear, camera slowly cranes up and back until the vehicle is small in the black studio, single rim light fading. {STYLE}"),
    ]


def write(vehicles, folder):
    folder = Path(folder); folder.mkdir(parents=True, exist_ok=True)
    data, md = [], ["# Image-to-video prompts\n", f"Negative prompt for every shot: `{NEGATIVE}`\n",
                    "Settings: 16:9, 1080p, 6–8 s, start frame = matching still render of the same vehicle.\n"]
    for v in vehicles:
        s = shots(v)
        data.append({"vehicle": v["name"], "year": v.get("year"), "negative": NEGATIVE, "shots": [{"beat": b, "prompt": p} for b, p in s]})
        md.append(f"\n## {v['name']}" + (f" ({int(v['year'])})" if v.get("year") else "") + "\n")
        md += [f"**{b}**\n\n```\n{p}\n```\n" for b, p in s]
    (folder / "prompts.json").write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    (folder / "prompts.md").write_text("\n".join(md), encoding="utf-8")
    return len(data)
