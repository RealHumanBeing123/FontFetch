"""Builds fontfetch/data/catalog.json from a local copy of the Google Fonts files (see tools/README.md)."""
import json
import re
import sys
from pathlib import Path

root = Path(sys.argv[1])           # folder that contains ofl/, apache/, ufl/ (with METADATA.pb files)
out = {}
for lic_dir in ("ofl", "apache", "ufl"):
    for meta in sorted((root / lic_dir).glob("*/METADATA.pb")):
        t = meta.read_text(encoding="utf-8", errors="replace")
        name = re.search(r'^name: "([^"]+)"', t, re.M)
        if not name:
            continue
        fonts = []
        for blk in re.findall(r"fonts \{(.*?)\n\}", t, re.S):
            fn = re.search(r'filename: "([^"]+)"', blk)
            st = re.search(r'style: "([^"]+)"', blk)
            wt = re.search(r"weight: (\d+)", blk)
            if fn and fn.group(1).lower().endswith(".ttf"):
                fonts.append({"file": fn.group(1), "italic": bool(st and st.group(1) == "italic"), "weight": int(wt.group(1)) if wt else 400})
        if not fonts:
            continue
        cat = re.search(r'^category: "([^"]+)"', t, re.M)
        lic = re.search(r'^license: "([^"]+)"', t, re.M)
        out[name.group(1)] = {"dir": f"{lic_dir}/{meta.parent.name}", "license": lic.group(1) if lic else lic_dir.upper(),
                              "category": cat.group(1).lower() if cat else "", "fonts": fonts}
Path(sys.argv[2]).write_text(json.dumps(out, separators=(",", ":")), encoding="utf-8")
print(len(out), "families,", sum(len(v["fonts"]) for v in out.values()), "files")
