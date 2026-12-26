# German Armour 1917–Today — film pipeline

Documentary film built block by block (20 blocks, see `data/blocks.json`), each block a finished 1920×1080 H.264 MP4.
Narration and subtitles are Russian; everything drawn on screen is English.

## Commands

```bash
python3 film.py blocks                              # outline, and which blocks already have a script
python3 film.py build b10_sturmtiger --burn-subs    # voice → timing → frames → sound → out/b10_sturmtiger.mp4
python3 film.py build b10_sturmtiger --stills       # one PNG per scene, a fast layout check
python3 film.py prompts                             # Veo / Kling / Runway prompts → out/prompts/
python3 film.py join                                # all built blocks → out/film.mp4
```

Needs: Python 3 + numpy, Node + Playwright (Chromium), ffmpeg. Optional: Blender 4.x, espeak-ng, Piper.

## How a block is made

1. `data/blocks/<id>.json` — the scenes of one block: scene type, on-screen English text, Russian narration (`vo`), sound cues (`sfx`).
2. Voice (`pipeline/tts.py`): ElevenLabs (`ELEVENLABS_API_KEY`, `ELEVENLABS_VOICE_ID`) → Piper (`PIPER_MODEL`) → espeak-ng → silent timing.
   Each scene lasts as long as its measured voice line (ffprobe) plus a short lead and tail.
3. Picture (`scenes/`, `pipeline/frames.mjs`): scenes are HTML/SVG drawn as a pure function of time; headless Chromium
   renders them frame by frame at 30 fps. Unchanged scenes are reused from `out/<block>/clips`.
4. Sound (`pipeline/audio.py`): voice, room tone and effects, ducked under the voice, normalised to −14 LUFS.
   Built-in effects (`shot ricochet metal whoosh engine rocket`) are synthesised; a file `assets/sfx/<name>.wav` replaces the synthetic one.
5. Master: H.264 + AAC 48 kHz, `+faststart`, Russian subtitles as a track and as `out/<block>.ru.srt` (`--burn-subs` draws them into the picture).

## Scene types

| type | what it shows |
|---|---|
| `title` | spaced thin title with floor reflection, hairline, optional `left`/`right` years |
| `split` | vertical split-screen with a 1 px divider; each side a render or a large figure |
| `hero` | a render with slow camera drift and leader-line callouts; label plates darken with the brightness behind them and are pushed apart so they never overlap |
| `specs` | data table with counting numbers |
| `diagram` | `gas_vent`, `ricochet` (sloped armour), `mass_growth` (from the vehicle database) |

## Renders and data

- Put renders in `public/images/` (`hero_exterior.jpg`, `hero_cutaway.jpg`, …). A scene whose render is missing uses its `fallback`
  scene and the build lists the missing files; `--strict` stops instead.
- `public/vehicles_54.json` is used when present, otherwise `data/vehicles.sample.json`.
- `blender/studio_cutaway.py` renders a real `.glb` in the black mirror studio with a moving red-edged section and an orbiting camera:

```bash
blender -b -P blender/studio_cutaway.py -- --glb tiger.glb --out out/renders/tiger --frames 240
```
