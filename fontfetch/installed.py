"""Finds the fonts already installed on this computer and describes them the same way as the Google Fonts bank."""
import os
import pickle
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

from . import bank, paths

EXTS = {".ttf", ".otf", ".ttc", ".otc"}


def font_dirs():
    d = []
    if sys.platform.startswith("win"):
        d.append(Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts")
        d.append(Path(os.environ.get("LOCALAPPDATA", str(Path.home() / "AppData" / "Local"))) / "Microsoft" / "Windows" / "Fonts")
    elif sys.platform == "darwin":
        d += [Path("/System/Library/Fonts"), Path("/Library/Fonts"), Path.home() / "Library" / "Fonts"]
    else:
        d += [Path("/usr/share/fonts"), Path("/usr/local/share/fonts"), Path.home() / ".fonts", Path.home() / ".local" / "share" / "fonts"]
    extra = os.environ.get("FONTFETCH_FONT_DIRS")  # for tests: extra folders separated by os.pathsep
    if extra:
        d = [Path(p) for p in extra.split(os.pathsep) if p]
    return [p for p in d if p.is_dir()]


def scan_files():
    out = []
    for d in font_dirs():
        for root, _dirs, files in os.walk(d):
            for f in files:
                if os.path.splitext(f)[1].lower() in EXTS:
                    out.append(os.path.join(root, f))
    return sorted(out)


def _names(path, index):
    from fontTools.ttLib import TTFont
    tt = TTFont(path, fontNumber=index, lazy=True)
    n = tt["name"]

    def get(*ids):
        for i in ids:
            r = n.getName(i, 3, 1, 0x409) or n.getName(i, 1, 0, 0) or n.getName(i, 3, 1)
            if r:
                try:
                    return str(r.toUnicode())
                except Exception:
                    pass
        return None
    return get(16, 1), get(17, 2)


def _jobs_for(path):
    """(path, index) pairs inside a file (a .ttc holds several fonts)."""
    if path.lower().endswith((".ttc", ".otc")):
        try:
            from fontTools.ttLib import TTCollection
            n = len(TTCollection(path, lazy=True).fonts)
            return [(path, i) for i in range(n)]
        except Exception:
            return [(path, 0)]
    return [(path, 0)]


def _one(job):
    path, index = job
    try:
        fam, sub = _names(path, index)
        if not fam:
            return job, None, []
        weight, italic = 400, False
        s = (sub or "").lower()
        italic = "italic" in s or "oblique" in s
        for w, nm in ((100, "thin"), (200, "extralight"), (200, "extra light"), (200, "ultralight"), (300, "light"), (500, "medium"),
                      (600, "semibold"), (600, "semi bold"), (600, "demibold"), (700, "bold"), (800, "extrabold"), (800, "extra bold"),
                      (900, "black"), (900, "heavy")):
            if nm in s:
                weight = w
        return job, fam, bank.process_file((path, index, weight, italic))
    except Exception:
        return job, None, []


def installed_family_names():
    """Lower-case names of every installed font family (used to decide 'already installed')."""
    names = set()
    for p in scan_files():
        for path, idx in _jobs_for(p):
            try:
                fam, _ = _names(path, idx)
                if fam:
                    names.add(fam.lower())
            except Exception:
                continue
    return names


def load_installed_bank(google_bank, progress=None, cancelled=lambda: False):
    """Bank of installed fonts (uses a cache so only new fonts are read after the first time)."""
    cache_file = paths.cache_dir() / "installed_cache.pkl"
    try:
        cache = pickle.loads(cache_file.read_bytes())
    except Exception:
        cache = {}
    files = scan_files()
    jobs = []
    for p in files:
        try:
            st = os.stat(p)
        except OSError:
            continue
        for path, idx in _jobs_for(p):
            jobs.append(((path, idx, st.st_mtime, st.st_size)))
    new_cache, todo = {}, []
    for j in jobs:
        if j in cache:
            new_cache[j] = cache[j]
        else:
            todo.append(j)
    done = 0
    with ThreadPoolExecutor(max_workers=2) as pool:
        for j, (job, fam, res) in zip(todo, pool.map(_one, [(t[0], t[1]) for t in todo])):
            new_cache[j] = (fam, res)
            done += 1
            if progress:
                progress(done, len(todo))
            if cancelled():
                break
    try:
        cache_file.write_bytes(pickle.dumps(new_cache))
    except Exception:
        pass
    meta, vecs, pres = [], [], []
    for (path, idx, _mt, _sz), (fam, res) in new_cache.items():
        for label, weight, italic, v, pr in res:
            meta.append({"family": fam, "style": label, "weight": int(weight), "italic": bool(italic), "path": path, "index": idx, "source": "installed"})
            vecs.append(v)
            pres.append(pr)
    if not meta:
        return bank.Bank([], np.zeros((0, 62, google_bank.feat.shape[2]), np.int8), np.zeros((0, 62), bool), google_bank.mean, google_bank.comp, google_bank.scale)
    return bank.fit_bank(meta, vecs, pres, pca=(google_bank.mean, google_bank.comp), scale=google_bank.scale)
