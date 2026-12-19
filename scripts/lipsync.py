#!/usr/bin/env python3
"""Липсинк для двух мультяшных аватаров (женщина и мужчина).

Звук -> кто говорит (по высоте голоса) -> форма рта на каждый кадр -> видео.

Примеры:
  # два отдельных рисунка и одна общая звуковая дорожка
  python scripts/lipsync.py --audio talk.mp3 \
      --woman masha.png --woman-mouth 512,640,120 \
      --man boris.png --man-mouth 480,610,130 --out out.mp4

  # оба персонажа на одной картинке
  python scripts/lipsync.py --audio talk.mp3 --scene both.png \
      --woman-mouth 400,500,90 --man-mouth 1300,520,100 --out out.mp4

  # у каждого ведущего свой звуковой файл
  python scripts/lipsync.py --woman-audio masha.wav --man-audio boris.wav ...

Рот задаётся как "x,y,ширина[,высота]" — центр и размер рта на исходной картинке
(в пикселях). --preview check.png рисует проверочную картинку с открытыми ртами.
Рядом с видео сохраняется файл *.turns.txt (кто когда говорит); его можно
поправить руками и передать обратно через --turns.
"""
import argparse, os, subprocess, sys, tempfile
import numpy as np
from PIL import Image, ImageDraw, ImageFilter

SR = 16000
HOP = 160          # 10 мс
WIN = 640          # 40 мс
SS = 3             # сглаживание краёв рта: рисуем крупнее и уменьшаем


# ---------- звук ----------
def load_audio(path):
    r = subprocess.run(["ffmpeg", "-v", "error", "-i", path, "-ac", "1", "-ar", str(SR), "-f", "f32le", "-"],
                       capture_output=True)
    if r.returncode != 0:
        sys.exit(f"не удалось прочитать звук {path}: {r.stderr.decode()[-300:]}")
    return np.frombuffer(r.stdout, dtype=np.float32).copy()


def features(a):
    """На каждые 10 мс: громкость (дБ), высота голоса (Гц, 0 — нет тона), доля шипящих, округлость."""
    if len(a) < WIN:
        a = np.pad(a, (0, WIN - len(a)))
    n = 1 + (len(a) - WIN) // HOP
    idx = np.arange(WIN)[None, :] + HOP * np.arange(n)[:, None]
    db = np.empty(n, np.float32); f0 = np.zeros(n, np.float32)
    sib = np.empty(n, np.float32); rnd = np.empty(n, np.float32)
    fr = np.fft.rfftfreq(1024, 1 / SR)
    lo, mid, hi = (fr >= 150) & (fr < 900), (fr >= 900) & (fr < 3000), fr >= 3500
    hann = np.hanning(WIN).astype(np.float32)
    lmin, lmax = SR // 400, SR // 70
    for s in range(0, n, 4096):
        x = a[idx[s:s + 4096]]
        x = x - x.mean(1, keepdims=True)
        e = np.sqrt((x ** 2).mean(1)) + 1e-9
        db[s:s + 4096] = 20 * np.log10(e)
        p = np.abs(np.fft.rfft(x * hann, 1024)) ** 2
        tot = p.sum(1) + 1e-12
        sib[s:s + 4096] = p[:, hi].sum(1) / tot
        rnd[s:s + 4096] = p[:, lo].sum(1) / (p[:, lo].sum(1) + p[:, mid].sum(1) + 1e-12)
        ac = np.fft.irfft(np.abs(np.fft.rfft(x, 2048)) ** 2)[:, :lmax + 1]
        ac = ac / (ac[:, :1] + 1e-12)
        seg = ac[:, lmin:lmax + 1]
        mx = seg.max(1)
        first = (seg >= 0.9 * mx[:, None]).argmax(1)          # самый короткий период среди почти лучших
        # уточняем до ближайшего локального максимума
        for j in range(3):
            nxt = np.minimum(first + 1, seg.shape[1] - 1)
            up = seg[np.arange(len(first)), nxt] > seg[np.arange(len(first)), first]
            first = np.where(up, nxt, first)
        f0[s:s + 4096] = np.where(mx > 0.45, SR / (first + lmin), 0)
    return db, f0, sib, rnd


def runs(mask):
    """Отрезки подряд идущих True: [(начало, конец)), ...]"""
    d = np.diff(np.concatenate([[0], mask.astype(np.int8), [0]]))
    return list(zip(np.flatnonzero(d == 1), np.flatnonzero(d == -1)))


def speech_segments(db, gap=0.25, min_len=0.08):
    thr = np.percentile(db, 95) - 32
    act = db > thr
    segs = []
    for s, e in runs(act):
        if segs and (s - segs[-1][1]) * HOP / SR < gap:
            segs[-1][1] = e
        else:
            segs.append([s, e])
    return [(s, e) for s, e in segs if (e - s) * HOP / SR >= min_len], act


def diarize(db, f0, split_hz=None):
    """Кто говорит: 'w' или 'm' для каждого отрезка речи. Возвращает [(t0, t1, 'w'|'m')]."""
    segs, act = speech_segments(db)
    voiced = (f0 > 0) & act
    if voiced.sum() < 20:
        return [(s * HOP / SR, e * HOP / SR, "w") for s, e in segs], None
    lf = np.log(np.where(voiced, f0, 1))
    # скользящая медиана высоты голоса (~1 с) по озвученным кадрам
    vi = np.flatnonzero(voiced)
    med = np.empty(len(vi), np.float32)
    k = 40
    for j in range(len(vi)):
        med[j] = np.median(lf[vi[max(0, j - k):j + k + 1]])
    if split_hz:
        thr = np.log(split_hz)
    else:
        c = np.percentile(med, [20, 80]).astype(np.float64)
        for _ in range(20):
            lab = np.abs(med - c[0]) > np.abs(med - c[1])
            if lab.all() or (~lab).all():
                break
            c = np.array([med[~lab].mean(), med[lab].mean()])
        # голоса почти не различаются — значит, говорит один человек
        thr = (c[0] + c[1]) / 2 if np.exp(c[1] - c[0]) >= 1.22 else np.log(165)
    high = np.zeros(len(db), bool)
    high[vi] = med > thr
    turns = []
    for s, e in segs:
        v = np.flatnonzero(voiced[s:e]) + s
        if len(v) == 0:
            turns.append([s, e, None]); continue
        lab = high[v]
        share = lab.mean()
        if share > 0.85 or share < 0.15 or (e - s) * HOP / SR < 1.4:
            turns.append([s, e, "w" if share >= 0.5 else "m"]); continue
        # внутри отрезка сменился голос: режем там, где смена держится хотя бы 0.7 с
        pieces = [[v[0], v[0], lab[0]]]
        for fi, l in zip(v[1:], lab[1:]):
            if l == pieces[-1][2]:
                pieces[-1][1] = fi
            else:
                pieces.append([fi, fi, l])
        changed = True
        while changed and len(pieces) > 1:
            changed = False
            for j, pc in enumerate(pieces):
                if (pc[1] - pc[0]) * HOP / SR < 0.7:
                    nb = j - 1 if j > 0 else j + 1
                    pieces[nb][0] = min(pieces[nb][0], pc[0]); pieces[nb][1] = max(pieces[nb][1], pc[1])
                    del pieces[j]
                    merged = [pieces[0]]
                    for q in pieces[1:]:
                        if q[2] == merged[-1][2]:
                            merged[-1][1] = q[1]
                        else:
                            merged.append(q)
                    pieces = merged; changed = True
                    break
        cuts = [s]
        for pa, pb in zip(pieces, pieces[1:]):
            a0, b0 = pa[1], pb[0]
            cuts.append(a0 + int(np.argmin(db[a0:b0 + 1])) if b0 > a0 else b0)   # режем в самом тихом месте
        cuts.append(e)
        for (c0, c1), pc in zip(zip(cuts, cuts[1:]), pieces):
            turns.append([c0, c1, "w" if pc[2] else "m"])
    # отрезки без тона (шёпот, шипящие) отдаём соседу
    for j, t in enumerate(turns):
        if t[2] is None:
            t[2] = turns[j - 1][2] if j > 0 else next((x[2] for x in turns if x[2]), "w")
    out = []
    for s, e, w in turns:
        if out and out[-1][2] == w and (s - out[-1][1]) * HOP / SR < 0.6:
            out[-1][1] = e
        else:
            out.append([s, e, w])
    return [(s * HOP / SR, e * HOP / SR, w) for s, e, w in out], float(np.exp(thr))


def mouth_track(db, sib, rnd, mask, nframes, fps):
    """Открытость (0..1) и ширина (0..1) рта на каждый кадр видео для одного говорящего."""
    op = np.zeros(nframes, np.float32); wd = np.full(nframes, 0.7, np.float32)
    if mask.sum() < 5:
        return op, wd
    top = np.percentile(db[mask], 95)
    o = np.clip((db - (top - 26)) / 20, 0, 1) ** 0.85
    o = np.where(sib > 0.45, np.minimum(o, 0.22), o)          # с, ш, ф — зубы почти сомкнуты
    o = np.where(mask, o, 0)
    w = 1 - np.clip((rnd - 0.6) / 0.35, 0, 1) * 0.9           # о, у — губы трубочкой
    w = np.where(sib > 0.45, 1.0, w)
    per = SR / HOP / fps
    prev = 0.0
    for i in range(nframes):
        a, b = int(i * per), max(int((i + 1) * per), int(i * per) + 1)
        if a >= len(o):
            break
        v = 0.5 * o[a:b].max() + 0.5 * o[a:b].mean()
        prev = 0.7 * v + 0.3 * prev
        op[i] = prev if prev > 0.05 else 0
        wd[i] = w[a:b].mean()
    wd[1:] = 0.6 * wd[1:] + 0.4 * wd[:-1]
    return op, wd


# ---------- картинка ----------
def hex2rgb(s):
    s = s.lstrip("#")
    return tuple(int(s[i:i + 2], 16) for i in (0, 2, 4))


class Mouth:
    """Рисованный рот поверх картинки персонажа."""

    def __init__(self, img, spec, skin=None, lips=None, max_open=None):
        v = [float(x) for x in spec.split(",")]
        if len(v) < 3:
            sys.exit("рот задаётся как x,y,ширина[,высота]")
        self.x, self.y, self.w = v[0], v[1], v[2]
        self.h = v[3] if len(v) > 3 else self.w * 0.4
        self.max_open = (max_open or 0.5) * self.w
        px = np.asarray(img.convert("RGBA")).astype(np.float32)
        H, W = px.shape[:2]
        yy, xx = np.mgrid[0:H, 0:W]
        dx, dy = np.abs(xx - self.x), np.abs(yy - self.y)
        inner = (dx < self.w * 0.6) & (dy < self.h * 0.6)
        ring = (dx < self.w * 0.85) & (dy < self.h * 0.6 + self.w * 0.3) & ~inner & (px[..., 3] > 200)
        self.skin = hex2rgb(skin) if skin else (
            tuple(int(c) for c in np.median(px[ring][:, :3], 0)) if ring.sum() > 10 else (240, 200, 180))
        if lips:
            self.lips = hex2rgb(lips)
        else:
            box = px[(dx < self.w * 0.5) & (dy < self.h * 0.5)][:, :3]
            if len(box) > 10:
                d = np.abs(box - np.array(self.skin)).sum(1)
                far = box[d >= np.percentile(d, 75)]
                c = np.median(far, 0)
                self.lips = tuple(int(x) for x in c) if np.abs(c - np.array(self.skin)).sum() > 60 else (150, 50, 60)
            else:
                self.lips = (150, 50, 60)
        self.cache = {}

    def scale(self, k):
        self.x *= k; self.y *= k; self.w *= k; self.h *= k; self.max_open *= k

    def patch(self, op, wide):
        """RGBA-заплатка и её левый верхний угол на картинке персонажа."""
        key = (int(round(op * 14)), int(round(wide * 4)))
        if key[0] == 0:
            return None, None
        if key not in self.cache:
            op, wide = key[0] / 14, key[1] / 4
            w, h = self.w, self.h
            PW, PH = int(w * 1.5) + 4, int(h * 0.7 + w * 0.25 + self.max_open * 1.25) + 6
            cx, cy = PW / 2, h * 0.6 + w * 0.1 + 2
            S = SS
            im = Image.new("RGBA", (PW * S, PH * S), self.skin + (0,))
            # 1) закрываем нарисованный рот цветом кожи
            cover = Image.new("L", im.size, 0)
            rx, ry = w * 0.6, h * 0.6 + w * 0.05
            ImageDraw.Draw(cover).ellipse([(cx - rx) * S, (cy - ry) * S, (cx + rx) * S, (cy + ry) * S], fill=255)
            cover = cover.filter(ImageFilter.GaussianBlur(max(1, w * 0.035 * S)))
            im.putalpha(cover)
            # 2) рот: верхняя губа почти на месте, челюсть уходит вниз
            mw = w * (0.5 + 0.38 * wide)
            mh = max(self.max_open * op, w * 0.06)
            my = cy + mh * 0.3
            lw = max(1.5, w * 0.05)
            d = ImageDraw.Draw(im)
            box = lambda rx_, ry_: [(cx - rx_) * S, (my - ry_) * S, (cx + rx_) * S, (my + ry_) * S]
            d.ellipse(box(mw / 2 + lw, mh / 2 + lw), fill=self.lips + (255,))
            inside = Image.new("L", im.size, 0)
            ImageDraw.Draw(inside).ellipse(box(mw / 2, mh / 2), fill=255)
            inner = Image.new("RGBA", im.size, (70, 22, 30, 255))
            di = ImageDraw.Draw(inner)
            if op > 0.5:      # язык
                di.ellipse([(cx - mw * 0.3) * S, (my + mh * 0.12) * S, (cx + mw * 0.3) * S, (my + mh * 0.85) * S],
                           fill=(226, 104, 118, 255))
            if op > 0.12:     # верхние зубы
                di.rectangle([(cx - mw / 2) * S, (my - mh / 2) * S, (cx + mw / 2) * S,
                              (my - mh / 2 + min(mh * 0.3, w * 0.11)) * S], fill=(250, 250, 246, 255))
            im.paste(inner, (0, 0), inside)
            im = im.resize((PW, PH), Image.LANCZOS)
            self.cache[key] = (im, (int(round(self.x - cx)), int(round(self.y - cy))))
        return self.cache[key]


class Layer:
    def __init__(self, path):
        self.img = Image.open(path).convert("RGBA")
        self.mouths = {}       # 'w'/'m' -> Mouth
        self.pos = (0, 0)

    def fit(self, bw, bh, x0, y0, align_bottom=True):
        k = min(bw / self.img.width, bh / self.img.height)
        size = (max(1, int(self.img.width * k)), max(1, int(self.img.height * k)))
        self.img = self.img.resize(size, Image.LANCZOS)
        for m in self.mouths.values():
            m.scale(k)
        if np.asarray(self.img)[..., 3].min() == 255:      # картинка без прозрачности — карточка со скруглением
            mask = Image.new("L", size, 0)
            ImageDraw.Draw(mask).rounded_rectangle([0, 0, size[0] - 1, size[1] - 1], radius=int(min(size) * 0.05), fill=255)
            self.img.putalpha(mask)
        self.pos = (int(x0 + (bw - size[0]) / 2), int(y0 + (bh - size[1]) if align_bottom else y0 + (bh - size[1]) / 2))

    def render(self, state):
        """state: {'w': (open, wide)}. Возвращает картинку (без копии, если рты закрыты)."""
        out = None
        for who, m in self.mouths.items():
            p, at = m.patch(*state[who])
            if p is not None:
                if out is None:
                    out = self.img.copy()
                tmp = Image.new("RGBA", out.size, (0, 0, 0, 0))
                tmp.paste(p, at)
                a = np.minimum(np.asarray(tmp)[..., 3], np.asarray(self.img)[..., 3])   # не вылезать за контур
                tmp.putalpha(Image.fromarray(a))
                out.alpha_composite(tmp)
        return out or self.img


def background(spec, W, H):
    if spec and os.path.exists(spec):
        im = Image.open(spec).convert("RGB")
        k = max(W / im.width, H / im.height)
        im = im.resize((int(im.width * k) + 1, int(im.height * k) + 1), Image.LANCZOS)
        l, t = (im.width - W) // 2, (im.height - H) // 2
        return im.crop((l, t, l + W, t + H))
    if spec:
        return Image.new("RGB", (W, H), hex2rgb(spec))
    top, bot = np.array([34, 52, 110]), np.array([12, 18, 44])
    g = (top[None, :] + (bot - top)[None, :] * np.linspace(0, 1, H)[:, None]).astype(np.uint8)
    return Image.fromarray(np.repeat(g[:, None, :], W, 1), "RGB")


# ---------- сборка ----------
def read_turns(path):
    names = {"ж": "w", "w": "w", "f": "w", "м": "m", "m": "m"}
    out = []
    for line in open(path, encoding="utf-8"):
        p = line.split()
        if len(p) >= 3 and not line.startswith("#"):
            out.append((float(p[0]), float(p[1]), names[p[2][0].lower()]))
    return out


def main():
    ap = argparse.ArgumentParser(description="Липсинк для двух мультяшных аватаров")
    ap.add_argument("--audio", help="общая звуковая дорожка с обоими голосами")
    ap.add_argument("--woman-audio"); ap.add_argument("--man-audio")
    ap.add_argument("--woman", help="картинка женщины"); ap.add_argument("--man", help="картинка мужчины")
    ap.add_argument("--scene", help="одна картинка, где нарисованы оба")
    ap.add_argument("--woman-mouth", required=True, help="x,y,ширина[,высота] рта на исходной картинке")
    ap.add_argument("--man-mouth", required=True)
    ap.add_argument("--woman-skin"); ap.add_argument("--man-skin")
    ap.add_argument("--woman-lips"); ap.add_argument("--man-lips")
    ap.add_argument("--open", type=float, default=0.5, help="насколько широко открывается рот (доля ширины рта)")
    ap.add_argument("--woman-name", default="Маша"); ap.add_argument("--man-name", default="Борис")
    ap.add_argument("--turns", help="готовый файл «кто когда говорит» вместо автоопределения")
    ap.add_argument("--split-hz", type=float, help="граница высоты голоса между мужчиной и женщиной, Гц")
    ap.add_argument("--bg", help="фон: картинка или цвет #rrggbb")
    ap.add_argument("--size", default="1920x1080"); ap.add_argument("--fps", type=int, default=25)
    ap.add_argument("--no-bob", action="store_true", help="не покачивать говорящего")
    ap.add_argument("--preview", help="только проверочная картинка с открытыми ртами")
    ap.add_argument("--out", default="lipsync.mp4")
    a = ap.parse_args()
    W, H = (int(x) for x in a.size.lower().split("x"))
    fps = a.fps

    # картинки
    if a.scene:
        sc = Layer(a.scene)
        sc.mouths["w"] = Mouth(sc.img, a.woman_mouth, a.woman_skin, a.woman_lips, a.open)
        sc.mouths["m"] = Mouth(sc.img, a.man_mouth, a.man_skin, a.man_lips, a.open)
        sc.fit(W, H, 0, 0, align_bottom=False)
        layers = [sc]
    else:
        if not (a.woman and a.man):
            sys.exit("нужны --woman и --man (или --scene)")
        lw, lm = Layer(a.woman), Layer(a.man)
        lw.mouths["w"] = Mouth(lw.img, a.woman_mouth, a.woman_skin, a.woman_lips, a.open)
        lm.mouths["m"] = Mouth(lm.img, a.man_mouth, a.man_skin, a.man_lips, a.open)
        if W >= H:
            lw.fit(W * 0.44, H * 0.86, W * 0.04, H * 0.14); lm.fit(W * 0.44, H * 0.86, W * 0.52, H * 0.14)
        else:
            lw.fit(W * 0.86, H * 0.45, W * 0.07, H * 0.04); lm.fit(W * 0.86, H * 0.45, W * 0.07, H * 0.51)
        layers = [lw, lm]
    bg = background(a.bg, W, H)

    def compose(state, bob=None):
        f = bg.copy()
        for L in layers:
            im = L.render(state)
            dy = 0
            if bob and len(L.mouths) == 1:
                dy = -int(round(bob[next(iter(L.mouths))]))
            f.paste(im, (L.pos[0], L.pos[1] + dy), im)
        return f

    if a.preview:
        tiles = [compose({"w": (o, wd), "m": (o, wd)}) for o, wd in ((0, 1), (0.35, 1), (0.7, 0.2), (1, 0.8))]
        sheet = Image.new("RGB", (W, H))
        for i, t in enumerate(tiles):
            sheet.paste(t.resize((W // 2, H // 2), Image.LANCZOS), ((i % 2) * (W // 2), (i // 2) * (H // 2)))
        sheet.save(a.preview)
        print("проверочная картинка:", a.preview)
        return

    # звук
    tmp_audio = None
    if a.woman_audio and a.man_audio:
        aw, am = load_audio(a.woman_audio), load_audio(a.man_audio)
        n = max(len(aw), len(am))
        aw, am = np.pad(aw, (0, n - len(aw))), np.pad(am, (0, n - len(am)))
        total = n / SR
        nframes = int(np.ceil(total * fps))
        tracks, turns = {}, []
        for who, x in (("w", aw), ("m", am)):
            db, _, sib, rnd = features(x)
            segs, act = speech_segments(db)
            tracks[who] = mouth_track(db, sib, rnd, act, nframes, fps)
            turns += [(s * HOP / SR, e * HOP / SR, who) for s, e in segs]
        turns.sort()
        tmp_audio = tempfile.NamedTemporaryFile(suffix=".wav", delete=False).name
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", a.woman_audio, "-i", a.man_audio, "-filter_complex",
                        "amix=inputs=2:duration=longest:normalize=0", tmp_audio], check=True)
        audio_path = tmp_audio
    elif a.audio:
        x = load_audio(a.audio)
        total = len(x) / SR
        nframes = int(np.ceil(total * fps))
        db, f0, sib, rnd = features(x)
        if a.turns:
            turns = read_turns(a.turns)
        else:
            turns, thr = diarize(db, f0, a.split_hz)
            if thr:
                print(f"граница голосов: {thr:.0f} Гц (выше — {a.woman_name}, ниже — {a.man_name})")
        tracks = {}
        for who in "wm":
            mask = np.zeros(len(db), bool)
            for t0, t1, w in turns:
                if w == who:
                    mask[int(t0 * SR / HOP):int(t1 * SR / HOP) + 1] = True
            tracks[who] = mouth_track(db, sib, rnd, mask, nframes, fps)
        audio_path = a.audio
    else:
        sys.exit("нужен звук: --audio или пара --woman-audio/--man-audio")

    names = {"w": a.woman_name, "m": a.man_name}
    tpath = os.path.splitext(a.out)[0] + ".turns.txt"
    with open(tpath, "w", encoding="utf-8") as f:
        f.write("# начало конец кто (Ж/М)\n")
        for t0, t1, w in turns:
            f.write(f"{t0:.2f} {t1:.2f} {'Ж' if w == 'w' else 'М'} {names[w]}\n")
    for w in "wm":
        print(f"{names[w]}: говорит {sum(t1 - t0 for t0, t1, x in turns if x == w):.1f} с")

    enc = subprocess.Popen(
        ["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(fps),
         "-i", "-", "-i", audio_path, "-map", "0:v", "-map", "1:a", "-c:v", "libx264", "-preset", "veryfast",
         "-crf", "18", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-shortest", a.out],
        stdin=subprocess.PIPE)
    still = compose({"w": (0, 1), "m": (0, 1)}).tobytes()
    bob = {"w": 0.0, "m": 0.0}
    for i in range(nframes):
        st = {w: (float(tracks[w][0][i]), float(tracks[w][1][i])) for w in "wm"}
        for w in "wm":
            target = 0 if a.no_bob else st[w][0] * H * 0.006
            bob[w] = 0.8 * bob[w] + 0.2 * target
        if st["w"][0] == 0 and st["m"][0] == 0 and max(bob.values()) < 0.5:
            enc.stdin.write(still)
        else:
            enc.stdin.write(compose(st, bob).tobytes())
        if i % (fps * 30) == 0:
            print(f"  {i / fps:.0f} / {total:.0f} с", flush=True)
    enc.stdin.close()
    if enc.wait() != 0:
        sys.exit("ffmpeg не собрал видео")
    if tmp_audio:
        os.unlink(tmp_audio)
    print("готово:", a.out, "| реплики:", tpath)


if __name__ == "__main__":
    main()
