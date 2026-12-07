"""The list of free fonts that can be downloaded (Google Fonts) and the downloading itself."""
import json
import os
import urllib.parse
import urllib.request
from pathlib import Path

from . import paths

BASE = "https://raw.githubusercontent.com/google/fonts/main/"
LICENSES = {"OFL": "SIL Open Font License (free for personal and commercial use)",
            "APACHE2": "Apache License 2.0 (free for personal and commercial use)",
            "UFL": "Ubuntu Font Licence (free to use)"}
LICENSE_FILES = ("OFL.txt", "LICENSE.txt", "UFL.txt")


class Catalog:
    def __init__(self, path=None):
        self.families = json.loads(Path(path or paths.resource("catalog.json")).read_text(encoding="utf-8"))

    def url(self, d, file):
        return BASE + urllib.parse.quote(f"{d}/{file}")

    def cached(self, d, file):
        return paths.cache_dir() / "google" / d / file

    def fetch(self, d, file, dest=None, base=BASE):
        """Download one font file (to the cache unless dest is given). Returns the local path."""
        dest = Path(dest) if dest else self.cached(d, file)
        if dest.is_file() and dest.stat().st_size > 1000:
            return dest
        dest.parent.mkdir(parents=True, exist_ok=True)
        tmp = dest.with_name(dest.name + ".part")
        with urllib.request.urlopen(base + urllib.parse.quote(f"{d}/{file}"), timeout=60) as r:
            data = r.read()
        if len(data) < 1000 or data[:4] not in (b"\x00\x01\x00\x00", b"OTTO", b"true", b"ttcf"):
            raise IOError(f"{file}: the download was not a font file.")
        tmp.write_bytes(data)
        os.replace(tmp, dest)
        return dest

    def download_family(self, family, folder, progress=None, base=BASE):
        """Download every file of a family (and its licence text) into folder/<family>/. Returns the list of font paths."""
        info = self.families[family]
        out_dir = Path(folder) / family.replace("/", "-")
        saved = []
        for i, f in enumerate(info["fonts"]):
            saved.append(self.fetch(info["dir"], f["file"], out_dir / f["file"], base))
            if progress:
                progress(i + 1, len(info["fonts"]))
        for name in LICENSE_FILES:  # best effort: keep the licence text with the font
            try:
                with urllib.request.urlopen(base + urllib.parse.quote(f"{info['dir']}/{name}"), timeout=30) as r:
                    (out_dir / name).write_bytes(r.read())
                break
            except Exception:
                continue
        return saved

    def licence_text(self, family):
        return LICENSES.get(self.families[family]["license"], self.families[family]["license"])
