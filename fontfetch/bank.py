"""The 'letter bank': for every font, the numbers describing how each of its letters looks."""
import json
from pathlib import Path

import numpy as np

from . import glyphs

WEIGHT_NAMES = {100: "Thin", 200: "ExtraLight", 300: "Light", 400: "Regular", 500: "Medium", 600: "SemiBold",
                700: "Bold", 800: "ExtraBold", 900: "Black"}


def style_label(weight, italic):
    base = WEIGHT_NAMES.get(int(round(weight / 100.0) * 100), "Regular")
    if italic:
        return "Italic" if base == "Regular" else base + " Italic"
    return base


def instances_for(path, index=0, hint_weight=400, hint_italic=False):
    """What to draw from a font file: [(label, weight, italic, axes_or_None)].
    Variable fonts give a regular and a bold version, other fonts give themselves."""
    from fontTools.ttLib import TTFont
    try:
        tt = TTFont(str(path), fontNumber=index, lazy=True)
        cmap = tt.getBestCmap() or {}
        if 65 not in cmap or 97 not in cmap:
            return []
        out = []
        if "fvar" in tt:
            axes = list(tt["fvar"].axes)
            tags = [a.axisTag for a in axes]
            if "wght" in tags:
                w = axes[tags.index("wght")]
                for target in (400, 700):
                    if w.minValue <= target <= w.maxValue and not (target == 700 and w.maxValue < 700):
                        vals = [a.defaultValue for a in axes]
                        vals[tags.index("wght")] = target
                        out.append((style_label(target, hint_italic), target, hint_italic, vals))
                if out:
                    return out
            return [(style_label(hint_weight, hint_italic), hint_weight, hint_italic, [a.defaultValue for a in axes])]
        os2 = tt["OS/2"] if "OS/2" in tt else None
        weight = getattr(os2, "usWeightClass", hint_weight) if os2 else hint_weight
        italic = bool(os2 and (os2.fsSelection & 1)) or hint_italic
        return [(style_label(weight, italic), int(weight), italic, None)]
    except Exception:
        return []


def process_file(job):
    """Worker: one font file -> list of (label, weight, italic, vecs, present)."""
    path, index, hint_weight, hint_italic = job
    res = []
    for label, weight, italic, axes in instances_for(path, index, hint_weight, hint_italic):
        try:
            font = glyphs.load_font(path, index, axes)
            r = glyphs.render_bank(font)
        except Exception:
            r = None
        if r:
            res.append((label, weight, italic, r[0].astype(np.float16), r[1]))
    return res


class Bank:
    """Entries (one per font style) with their compressed letter numbers."""

    def __init__(self, meta, feat, present, mean, comp, scale):
        self.meta = meta          # list of dicts: family, style, weight, italic, path (or dir+file), source
        self.feat = feat          # int8 [E, NCHARS, D]
        self.present = present    # bool [E, NCHARS]
        self.mean, self.comp, self.scale = mean, comp, scale

    def __len__(self):
        return len(self.meta)

    def project(self, vecs):
        """Raw letter vectors [..., DIM] -> compressed float32 [..., D] (same space as the stored bank)."""
        return ((np.asarray(vecs, dtype=np.float32) - self.mean) @ self.comp.T)

    def dequant(self):
        return self.feat.astype(np.float32) / self.scale

    def dequant_rows(self, idx):
        return self.feat[list(idx)].astype(np.float32) / self.scale

    def save(self, path):
        np.savez_compressed(path, feat=self.feat, present=np.packbits(self.present, axis=1), mean=self.mean, comp=self.comp,
                            scale=np.float32(self.scale), meta=np.array(json.dumps(self.meta)))

    @staticmethod
    def load(path):
        z = np.load(path, allow_pickle=False)
        return Bank(json.loads(str(z["meta"])), z["feat"], np.unpackbits(z["present"], axis=1)[:, :glyphs.NCHARS].astype(bool),
                    z["mean"], z["comp"], float(z["scale"]))


def fit_bank(meta, vecs_list, present_list, dim=96, pca=None, scale=None):
    """vecs_list: list of float16 [NCHARS, DIM] arrays. Fits compression (unless given) and builds a Bank."""
    raw = np.stack(vecs_list).astype(np.float32)           # [E, N, DIM]
    present = np.stack(present_list)
    if pca is None:
        sample = raw[present]
        if len(sample) > 150000:
            sample = sample[np.random.default_rng(0).choice(len(sample), 150000, replace=False)]
        mean = sample.mean(axis=0)
        u, s, vt = np.linalg.svd(sample - mean, full_matrices=False)
        comp = vt[:dim].astype(np.float32)
    else:
        mean, comp = pca
    y = (raw - mean) @ comp.T
    y[~present] = 0
    if scale is None:
        scale = 127.0 / np.percentile(np.abs(y[present]), 99.9)
    q = np.clip(np.round(y * scale), -127, 127).astype(np.int8)
    return Bank(meta, q, present, mean.astype(np.float32), comp.astype(np.float32), float(scale))
