"""Builds fontfetch/data/google_bank.npz from a local copy of the Google Fonts files.
    python tools/build_bank.py <folder with ofl/ apache/ ufl/> [dim]
"""
import json
import sys
import time
from multiprocessing import Pool
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from fontfetch import bank  # noqa: E402

root = Path(sys.argv[1])
dim = int(sys.argv[2]) if len(sys.argv) > 2 else 96
cat = json.loads((Path(__file__).resolve().parent.parent / "fontfetch" / "data" / "catalog.json").read_text(encoding="utf-8"))
jobs, owners = [], []
for fam, info in cat.items():
    for f in info["fonts"]:
        p = root / info["dir"] / f["file"]
        if p.is_file():
            jobs.append((str(p), 0, f["weight"], f["italic"]))
            owners.append((fam, info["dir"], f["file"]))
t0 = time.time()
meta, vecs, pres = [], [], []
with Pool(2) as pool:
    for i, res in enumerate(pool.imap(bank.process_file, jobs, chunksize=8)):
        fam, d, fn = owners[i]
        for label, weight, italic, v, pr in res:
            meta.append({"family": fam, "style": label, "weight": int(weight), "italic": bool(italic), "dir": d, "file": fn, "source": "google"})
            vecs.append(v)
            pres.append(pr)
        if i % 300 == 0:
            print(i, len(jobs), len(meta), f"{time.time() - t0:.0f}s", flush=True)
b = bank.fit_bank(meta, vecs, pres, dim=dim)
out = Path(__file__).resolve().parent.parent / "fontfetch" / "data" / "google_bank.npz"
b.save(out)
np.save("/tmp/cb/ff/raw_vecs.npy", np.stack(vecs))        # kept for experiments only
np.save("/tmp/cb/ff/raw_present.npy", np.stack(pres))
json.dump(meta, open("/tmp/cb/ff/raw_meta.json", "w"))
print("entries", len(meta), "families", len({m["family"] for m in meta}), "size", out.stat().st_size // 1e6, "MB", f"{time.time() - t0:.0f}s")
