"""Finds the letters in a picture and ranks fonts by how well their letters match."""
from dataclasses import dataclass, field

import numpy as np
from PIL import Image
from scipy import ndimage as ndi

from . import glyphs


class NoTextFound(Exception):
    pass


@dataclass
class Prepared:
    ink: np.ndarray                      # 0..1, text = 1, after straightening and scaling
    boxes: list = field(default_factory=list)   # (x0, y0, x1, y1) of each letter that will be matched
    vectors: np.ndarray = None           # one row per letter
    lines: int = 0


def otsu(gray):
    hist, _ = np.histogram(gray, bins=256, range=(0, 1))
    p = hist / max(1, hist.sum())
    w = np.cumsum(p)
    m = np.cumsum(p * np.arange(256))
    mt = m[-1]
    with np.errstate(divide="ignore", invalid="ignore"):
        sb = (mt * w - m) ** 2 / (w * (1 - w))
    return float(np.nanargmax(sb)) / 255.0


def _plane_design(xs, ys, quad):
    cols = [np.ones_like(xs), xs, ys]
    if quad:
        cols += [xs * xs, xs * ys, ys * ys]
    return np.stack(cols, axis=1)


def _fit_surface(g, mask, quad, max_pts=6000, seed=0):
    """Smooth surface (tilted plane, or gentle curve) through the pixels in mask: how bright the background (or text) is at each spot."""
    h, w = g.shape
    ys, xs = np.nonzero(mask)
    if len(ys) < 50:
        return None
    if len(ys) > max_pts:
        sel = np.random.default_rng(seed).choice(len(ys), max_pts, replace=False)
        ys, xs = ys[sel], xs[sel]
    X = _plane_design(xs / w - 0.5, ys / h - 0.5, quad)
    y = g[ys, xs]
    keep = np.ones(len(y), bool)
    for _ in range(3):                      # drop outliers (bits of text counted as background)
        coef, *_ = np.linalg.lstsq(X[keep], y[keep], rcond=None)
        r = y - X @ coef
        sd = max(1e-3, float(np.std(r[keep])))
        keep = np.abs(r) < 2.5 * sd
        if keep.sum() < 30:
            return None
    gy, gx = np.mgrid[0:h, 0:w]
    return (_plane_design((gx / w - 0.5).ravel(), (gy / h - 0.5).ravel(), quad) @ coef).reshape(h, w).astype(np.float32)


def to_ink(img, light_text=None, flatten=True):
    """Picture -> 0..1 array where text is 1 and the background is 0. light_text: True/False, or None to guess.
    Also evens out uneven lighting (shadows, a bright corner) when flatten is on."""
    if img.mode in ("RGBA", "LA", "P"):
        img = img.convert("RGBA")
        bg = Image.new("RGBA", img.size, (255, 255, 255, 255))
        img = Image.alpha_composite(bg, img)
    g = np.asarray(img.convert("L"), dtype=np.float32) / 255.0
    t = otsu(g)
    lo, hi = g[g <= t], g[g > t]
    if len(lo) == 0 or len(hi) == 0:
        raise NoTextFound("The picture has no contrast between text and background.")
    if light_text is None:
        light_text = len(hi) < len(lo)           # text is the smaller part of the picture
    fg, bg_ = (np.median(hi), np.median(lo)) if light_text else (np.median(lo), np.median(hi))
    if abs(fg - bg_) < 0.08:
        raise NoTextFound("The text is too faint against the background.")
    flat = None
    if flatten and min(g.shape) >= 12:
        small = g
        s = min(1.0, 500 / max(g.shape))
        if s < 1:
            small = np.asarray(Image.fromarray((g * 255).astype(np.uint8)).resize((max(8, int(g.shape[1] * s)), max(8, int(g.shape[0] * s))), Image.BOX), dtype=np.float32) / 255.0
        bg_mask = (small < t) if light_text else (small >= t)
        fg_mask = ~bg_mask
        B = _fit_surface(small, bg_mask, True)
        F = _fit_surface(small, fg_mask, False)
        if B is not None and F is not None:
            if s < 1:
                B = np.asarray(Image.fromarray(B).resize((g.shape[1], g.shape[0]), Image.BILINEAR), dtype=np.float32)
                F = np.asarray(Image.fromarray(F).resize((g.shape[1], g.shape[0]), Image.BILINEAR), dtype=np.float32)
            gap = F - B
            if abs(np.median(gap)) >= 0.08 and np.all(np.sign(gap) == np.sign(np.median(gap))) and np.min(np.abs(gap)) > 0.35 * abs(np.median(gap)):
                flat = np.clip((g - B) / gap, 0, 1)
    if flat is not None:
        return flat
    return np.clip((g - bg_) / (fg - bg_), 0, 1)


DEBLUR = True


def estimate_blur(ink):
    """How blurry the edges are, as a Gaussian width in pixels (0 = crisp). A sharp black/white edge goes from 0 to 1 in
    about a pixel; a blurred one takes longer, so the steepest edges tell us the blur."""
    gy, gx = np.gradient(ndi.gaussian_filter(ink, 0.3))
    g = np.hypot(gx, gy)
    ys, xs = np.nonzero(g > 0.02)
    if len(ys) < 50:
        return 0.0
    gmax = float(np.percentile(g[ys, xs], 95))
    sigma = 0.399 / max(gmax, 1e-3)
    return float(np.clip(sigma, 0.0, 3.0))


def deblur(ink, sigma, iters=12):
    """Richardson-Lucy: sharpens by working out what sharp picture, once blurred by sigma, would look like this one."""
    if sigma < 0.7:
        return ink
    sigma = min(sigma, 2.2)
    est = np.clip(ink, 0.01, 1.0).astype(np.float32)
    obs = np.clip(ink, 0.01, 1.0).astype(np.float32)
    for _ in range(iters):
        blurred = ndi.gaussian_filter(est, sigma)
        ratio = obs / np.maximum(blurred, 1e-3)
        est = est * ndi.gaussian_filter(ratio, sigma)
        est = np.clip(est, 0, 1)
    return est


def rotate(ink, angle):
    if abs(angle) < 1e-3:
        return ink
    im = Image.fromarray((ink * 255).astype(np.uint8)).rotate(angle, resample=Image.BICUBIC, expand=True, fillcolor=0)
    return np.asarray(im, dtype=np.float32) / 255.0


def estimate_skew(ink, limit=8.0):
    """Angle (degrees) that makes lines of text level. Looks for the angle that makes the row profile 'spikiest'."""
    h, w = ink.shape
    s = min(1.0, 700 / max(h, w))
    small = np.asarray(Image.fromarray((ink * 255).astype(np.uint8)).resize((max(8, int(w * s)), max(8, int(h * s)))), dtype=np.float32) / 255.0

    def score(a):
        r = rotate(small, a).sum(axis=1)
        return float(np.var(np.diff(r)))

    best = max(np.arange(-limit, limit + 0.01, 0.5), key=score)
    best = max(np.arange(best - 0.5, best + 0.51, 0.1), key=score)
    return float(best) if score(best) > 1.05 * score(0.0) else 0.0


def _label(ink, thr=0.45):
    mask = ink > thr
    lab, n = ndi.label(mask, structure=np.ones((3, 3)))
    return lab, n, ndi.find_objects(lab)


TARGET_H = 70.0
SHARPEN = 1.0


def _sharpen(ink, amount):
    if amount <= 0:
        return ink
    return np.clip(ink + amount * (ink - ndi.gaussian_filter(ink, 1.5)), 0, 1)


def segment(ink, thr=0.45):
    """Cuts the picture into letters. Returns (possibly rescaled ink, list of dict(box, label...), line index per letter)."""
    lab, n, objs = _label(ink, thr)
    if n == 0:
        raise NoTextFound("No text found in the picture.")
    hs = np.array([(o[0].stop - o[0].start) for o in objs])
    big = hs[hs >= 4]
    if len(big) == 0:
        raise NoTextFound("The letters are too small to read.")
    med = float(np.median(big))
    f = 1.0
    if med < TARGET_H * 0.7:
        f = min(5.0, TARGET_H / med)
    elif med > 160:
        f = 100.0 / med
    if abs(f - 1) > 0.05:
        im = Image.fromarray((ink * 255).astype(np.uint8))
        im = im.resize((max(8, round(im.width * f)), max(8, round(im.height * f))), Image.BICUBIC if f > 1 else Image.LANCZOS)
        ink = _sharpen(np.asarray(im, dtype=np.float32) / 255.0, SHARPEN)
        lab, n, objs = _label(ink, thr)
    comps = []
    for i, o in enumerate(objs, start=1):
        if o is None:
            continue
        y0, y1, x0, x1 = o[0].start, o[0].stop, o[1].start, o[1].stop
        area = int((lab[o] == i).sum())
        comps.append({"box": [x0, y0, x1, y1], "ids": [i], "area": area})
    if not comps:
        raise NoTextFound("No text found in the picture.")
    med_area = float(np.median([c["area"] for c in comps]))
    comps = [c for c in comps if c["area"] >= max(6.0, 0.01 * med_area)]
    return ink, lab, comps


def group_lines(ink, comps, thr=0.45):
    """Splits letters into lines using the gaps between rows of text."""
    mask = ink > thr
    prof = mask.sum(axis=1).astype(float)
    thr = 0.03 * prof.max()
    rows = prof > thr
    runs, start = [], None
    for y, v in enumerate(rows):
        if v and start is None:
            start = y
        if not v and start is not None:
            runs.append([start, y])
            start = None
    if start is not None:
        runs.append([start, len(rows)])
    if not runs:
        raise NoTextFound("No text found in the picture.")
    hs = [c["box"][3] - c["box"][1] for c in comps]
    gap = 0.12 * float(np.median(hs))
    merged = [runs[0]]
    for r in runs[1:]:
        if r[0] - merged[-1][1] < gap:
            merged[-1][1] = r[1]
        else:
            merged.append(r)
    lines = [[] for _ in merged]
    for c in comps:
        cy = (c["box"][1] + c["box"][3]) / 2
        k = min(range(len(merged)), key=lambda j: 0 if merged[j][0] <= cy < merged[j][1] else min(abs(cy - merged[j][0]), abs(cy - merged[j][1])))
        lines[k].append(c)
    return [l for l in lines if l]


def merge_dots(line):
    """Joins the dot of an i or j, accents, and the two dots of ! ? : ; to their letters."""
    heights = [c["box"][3] - c["box"][1] for c in line]
    hl = float(np.percentile(heights, 85))
    big = [c for c in line if (c["box"][3] - c["box"][1]) >= 0.45 * hl]
    small = [c for c in line if (c["box"][3] - c["box"][1]) < 0.45 * hl]
    for s in small:
        sx0, sy0, sx1, sy1 = s["box"]
        best, bd = None, None
        for b in big:
            bx0, by0, bx1, by1 = b["box"]
            ov = min(sx1, bx1) - max(sx0, bx0)
            if ov >= 0.5 * (sx1 - sx0):
                vgap = max(by0 - sy1, sy0 - by1, 0)
                if vgap <= 0.6 * hl and (bd is None or vgap < bd):
                    best, bd = b, vgap
        if best is not None:
            bx = best["box"]
            best["box"] = [min(bx[0], sx0), min(bx[1], sy0), max(bx[2], sx1), max(bx[3], sy1)]
            best["ids"] += s["ids"]
            best["area"] += s["area"]
    return big, hl


SHEARS = (-9.0, 0.0, 9.0)          # degrees; photos taken at an angle lean the letters, so each letter is also tried leaning back
SHEAR_COST = 0.012                  # small extra distance per degree of lean so real italics are not confused with leaning photos


def _sheared(crop, base_row, deg):
    """Lean a letter crop by deg degrees around its baseline row, then trim the empty edges."""
    if abs(deg) < 1e-6:
        return crop
    h, w = crop.shape
    k = np.tan(np.radians(deg))
    pad = int(abs(k) * h) + 2
    big = np.zeros((h, w + 2 * pad), dtype=np.float32)
    big[:, pad:pad + w] = crop
    im = Image.fromarray((big * 255).astype(np.uint8))
    # output x = input x + k*(base_row - y)  ->  input x = output x - k*(base_row - y)
    out = im.transform(im.size, Image.AFFINE, (1, 0, -k * base_row, 0, 1, 0), Image.BILINEAR)
    a = np.asarray(out, dtype=np.float32) / 255.0
    cols = np.nonzero(a.max(axis=0) > 0.15)[0]
    if len(cols) == 0:
        return crop
    return a[:, cols.min():cols.max() + 1]


def _line_fit(cx, bot, top, base0, href0):
    """Baseline and letter-top line of one line of text as straight lines (they may slope or converge in a photo).
    Returns two functions x -> y, or (None, None)."""
    def fit(xs, ys, fallback):
        if len(xs) >= 4 and np.ptp(xs) > 3 * href0:
            for _ in range(2):
                A = np.stack([np.ones_like(xs), xs - xs.mean()], axis=1)
                coef, *_ = np.linalg.lstsq(A, ys, rcond=None)
                r = ys - A @ coef
                keep = np.abs(r) < max(0.06 * href0, 2.0 * np.std(r))
                if keep.sum() < 4:
                    break
                xs, ys = xs[keep], ys[keep]
            A = np.stack([np.ones_like(xs), xs - xs.mean()], axis=1)
            coef, *_ = np.linalg.lstsq(A, ys, rcond=None)
            m = float(xs.mean())
            slope = float(np.clip(coef[1], -0.35, 0.35))
            return lambda x, c0=float(coef[0]), m=m, sl=slope: c0 + sl * (x - m)
        return lambda x, f=fallback: f
    on_base = np.abs(bot - base0) < 0.12 * href0
    bf = fit(cx[on_base], bot[on_base], base0)
    b_at = np.array([bf(x) for x in cx])
    tall = (b_at - top) > 0.8 * href0
    tf = fit(cx[tall], top[tall], base0 - href0)
    return bf, tf


def _letters(ink0, thr):
    ink, lab, comps = segment(ink0, thr)
    lines = group_lines(ink, comps, thr)
    vecs, boxes = [], []
    for line in lines:
        letters, hl = merge_dots(line)
        if len(letters) < 2:
            continue
        cx = np.array([(c["box"][0] + c["box"][2]) / 2 for c in letters], dtype=float)
        bot = np.array([c["box"][3] for c in letters], dtype=float)
        top = np.array([c["box"][1] for c in letters], dtype=float)
        base0 = float(np.percentile(bot, 40))
        href0 = float(np.percentile(base0 - top, 85))
        if href0 < 8:
            continue
        base_fit, top_fit = _line_fit(cx, bot, top, base0, href0)
        if base_fit is None:
            continue
        for c in letters:
            x0, y0, x1, y1 = c["box"]
            w, h = x1 - x0, y1 - y0
            xm = (x0 + x1) / 2
            baseline = base_fit(xm)
            href = baseline - top_fit(xm)
            if href < 8 or h < 0.3 * href or w / href > 1.9 or w < 3:
                continue
            region = np.isin(lab[y0:y1, x0:x1], c["ids"])
            region = ndi.binary_dilation(region, iterations=2)
            crop = ink[y0:y1, x0:x1] * region
            row = []
            for deg in SHEARS:
                cc = _sheared(crop, baseline - y0, deg)
                row.append(glyphs.make_vector(cc, (baseline - y0) / href, (baseline - y1) / href, cc.shape[1] / href))
            vecs.append(np.stack(row))
            boxes.append((x0, y0, x1, y1))
    return ink, vecs, boxes, len(lines)


THRESHOLDS = (0.45, 0.6, 0.72, 0.33)


def prepare(img, light_text=None, angle=None):
    """Picture -> Prepared (letter vectors ready to compare). angle=None straightens automatically.
    Tries a few 'how dark counts as ink' settings and keeps the one that separates the most letters."""
    ink = to_ink(img, light_text)
    if DEBLUR:
        ink = deblur(ink, estimate_blur(ink))
    if angle is None:
        angle = estimate_skew(ink)
    ink = rotate(ink, angle)
    best = None
    for thr in THRESHOLDS:
        try:
            r = _letters(ink, thr)
        except NoTextFound:
            continue
        if best is None or len(r[1]) > len(best[1]) * 1.15:
            best = r
        if len(best[1]) >= 12 and thr >= 0.45 and best is r:
            pass
    if best is None or len(best[1]) < 3:
        raise NoTextFound("I could find fewer than 3 clear letters. Try a bigger or sharper picture, or select just the text.")
    ink, vecs, boxes, nlines = best
    return Prepared(ink, boxes, np.stack(vecs).astype(np.float32), nlines)   # vectors: [letters, len(SHEARS), numbers]


def _first_pass(banks, qvecs, keep):
    out = []
    for bi, b in enumerate(banks):
        if len(b) == 0:
            continue
        M, V = qvecs.shape[0], qvecs.shape[1]
        Q = b.project(qvecs.reshape(M * V, -1))    # [M*V, D]
        B = b.dequant()                            # [E, N, D]
        E, N, D = B.shape
        Q2 = (Q ** 2).sum(1)[:, None]
        res = np.empty((M * V, E), dtype=np.float32)
        step = 800
        for s in range(0, E, step):
            blk = B[s:s + step]
            e = len(blk)
            flat = blk.reshape(-1, D)
            d2 = Q2 + (flat ** 2).sum(1)[None, :] - 2 * (Q @ flat.T)
            d2 = d2.reshape(M * V, e, N)
            d2[:, ~b.present[s:s + step]] = np.inf
            res[:, s:s + e] = d2.min(axis=2)
        pen = np.array([SHEAR_COST * abs(d) for d in SHEARS], dtype=np.float32)
        res = np.sqrt(np.maximum(res, 0)).reshape(M, V, E) + pen[None, :, None]
        res = res.min(axis=1) ** 2
        res = np.sort(res, axis=0)
        k = max(3, int(np.ceil(keep * M)))
        score = np.sqrt(np.maximum(res[:k], 0)).mean(axis=0)
        out.extend((bi, ei, float(score[ei])) for ei in range(E))
    out.sort(key=lambda t: t[2])
    return out


def _char_dists(banks, qvecs, cands):
    """Distance from every picture letter to every bank letter, for the candidate fonts only: [M, K, N]."""
    parts = []
    pen = np.array([SHEAR_COST * abs(d) for d in SHEARS], dtype=np.float32)
    qs = {}
    for bi, ei, _ in cands:
        b = banks[bi]
        if bi not in qs:
            qs[bi] = b.project(qvecs.reshape(-1, qvecs.shape[-1]))
        Q = qs[bi]                                 # [M*V, D]
        B = b.dequant_rows([ei])[0]                # [N, D]
        d2 = (Q ** 2).sum(1)[:, None] + (B ** 2).sum(1)[None, :] - 2 * Q @ B.T
        d = np.sqrt(np.maximum(d2, 0))
        d[:, ~b.present[ei]] = np.inf
        M = qvecs.shape[0]
        d = d.reshape(M, qvecs.shape[1], -1) + pen[None, :, None]
        parts.append(d.min(axis=1))
    return np.stack(parts, axis=1)


def rank(banks, qvecs, keep=0.7, rerank=False, top_k=150, vote_fonts=10, alt=2, mix=0.6):
    """Distance from the picture's letters to every font in every bank.
    Returns list of (bank_index, entry_index, distance), best first.

    Pass 1 compares each picture letter with every letter of every font (without knowing which letter it is).
    Pass 2 looks at the best few fonts, lets them vote on which letter each picture letter really is, and then
    re-scores the best 150 fonts comparing each letter with the same letter, which is much more selective."""
    out = _first_pass(banks, qvecs, keep)
    M = len(qvecs)
    if not rerank or M < 4 or len(out) < 20:
        return out
    cands = out[:top_k]
    D = _char_dists(banks, qvecs, cands)            # [M, K, N]
    base = np.array([c[2] for c in cands])
    # vote: which letter is each picture letter? weight good fonts more
    v = min(vote_fonts, len(cands))
    votes = np.zeros((M, D.shape[2]), dtype=np.float32)
    for k in range(v):
        am = np.argmin(D[:, k, :], axis=1)
        votes[np.arange(M), am] += 1.0 / (1.0 + k * 0.3)
    allowed = np.argsort(-votes, axis=1)[:, :alt]   # [M, alt]
    sel = np.take_along_axis(D, allowed[:, None, :].repeat(D.shape[1], 1), axis=2).min(axis=2)   # [M, K]
    sel = np.sort(sel, axis=0)
    kk = max(3, int(np.ceil(keep * M)))
    s2 = sel[:kk].mean(axis=0)
    s2 = np.where(np.isfinite(s2), s2, base.max() * 3)
    final = (1 - mix) * base + mix * s2
    order = np.argsort(final)
    head = [(cands[i][0], cands[i][1], float(final[i])) for i in order]
    tail_off = max(0.0, head[-1][2] - out[top_k][2] + 1e-3) if len(out) > top_k else 0.0
    tail = [(bi, ei, d + tail_off) for bi, ei, d in out[top_k:]]
    return head + tail
