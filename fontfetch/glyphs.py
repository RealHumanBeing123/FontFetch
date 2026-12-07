"""Turns letter shapes into lists of numbers, so fonts can be compared by how their letters look.

The same code describes (a) letters rendered from a font file and (b) letters cut out of the user's picture.
Each letter becomes: a small 20x20 grey picture of its shape (stretched to fill the box) plus three numbers
about where it sits on the line (how high above the baseline, how far below, how wide).
"""
import numpy as np
from PIL import Image, ImageDraw, ImageFont

R = 20                                    # side of the small letter picture
CHARS = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789"
NCHARS = len(CHARS)
GEO_W = 3.0                               # how much the 3 position numbers count compared with the shape
RENDER_PT = 100                           # font size used to draw bank letters
BASE_Y, ORIGIN_X, CANVAS = 200, 60, 300   # drawing canvas: baseline at y=200
DIM = R * R + 3


def raster(crop):
    """Grey crop (0..1, ink = 1) -> RxR picture with the shape scaled to fit, centred."""
    h, w = crop.shape
    s = R / max(h, w)
    nw, nh = max(1, round(w * s)), max(1, round(h * s))
    im = Image.fromarray((np.clip(crop, 0, 1) * 255).astype(np.uint8)).resize((nw, nh), Image.BOX if s < 1 else Image.BICUBIC)
    out = np.zeros((R, R), dtype=np.float32)
    y0, x0 = (R - nh) // 2, (R - nw) // 2
    out[y0:y0 + nh, x0:x0 + nw] = np.asarray(im, dtype=np.float32) / 255.0
    return out


def make_vector(crop, top_rel, bottom_rel, width_rel):
    return np.concatenate([raster(crop).ravel(), np.array([top_rel, bottom_rel, width_rel], dtype=np.float32) * GEO_W])


def load_font(path, index=0, axes=None):
    f = ImageFont.truetype(str(path), RENDER_PT, index=index)
    if axes:
        try:
            f.set_variation_by_axes(axes)
        except Exception:
            pass
    return f


def render_bank(font):
    """All bank letters for one font. Returns (vectors [NCHARS, DIM] float32, present [NCHARS] bool) or None if the
    font has no usable Latin letters."""
    vecs = np.zeros((NCHARS, DIM), dtype=np.float32)
    present = np.zeros(NCHARS, dtype=bool)
    boxes = {}
    imgs = {}
    for i, ch in enumerate(CHARS):
        im = Image.new("L", (CANVAS, CANVAS), 0)
        try:
            ImageDraw.Draw(im).text((ORIGIN_X, BASE_Y), ch, font=font, fill=255, anchor="ls")
        except Exception:
            continue
        a = np.asarray(im)
        ys, xs = np.nonzero(a > 40)
        if len(ys) < 6:
            continue
        y0, y1, x0, x1 = ys.min(), ys.max() + 1, xs.min(), xs.max() + 1
        if y0 <= 0 or y1 >= CANVAS or x0 <= 0 or x1 >= CANVAS:
            continue  # clipped: not a sane letter
        boxes[ch] = (y0, y1, x0, x1)
        imgs[ch] = a[y0:y1, x0:x1]
    ref = None
    for ch in "hdbHlk":
        if ch in boxes:
            ref = BASE_Y - boxes[ch][0]
            break
    if not ref or ref < 20 or len(boxes) < 40:
        return None
    for i, ch in enumerate(CHARS):
        if ch in boxes:
            y0, y1, x0, x1 = boxes[ch]
            vecs[i] = make_vector(imgs[ch].astype(np.float32) / 255.0, (BASE_Y - y0) / ref, (BASE_Y - y1) / ref, (x1 - x0) / ref)
            present[i] = True
    # A font that draws the same blob for every letter is a symbol font, not a text font.
    if len({imgs[c].tobytes() for c in list(imgs)[:20]}) < 12:
        return None
    return vecs, present
