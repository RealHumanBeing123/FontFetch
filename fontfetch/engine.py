"""Ties everything together: picture in, ranked list of fonts out (each marked installed or downloadable)."""
import io
import os
import sys
from dataclasses import dataclass

from PIL import Image, ImageDraw

from . import bank, catalog, fonts, identify, installed, paths

PREVIEW_TEXT = "The quick brown fox jumps over the lazy dog"


@dataclass
class Match:
    family: str
    style: str
    distance: float
    installed: bool            # already on this computer?
    windows_default: bool      # one of the fonts that come with Windows (in the Windows Fonts folder)
    source: str                # "installed" or "google"
    path: str = ""             # installed font file (for installed fonts)
    index: int = 0             # font number inside a .ttc file
    weight: int = 400
    dir: str = ""              # Google Fonts folder (for downloadable fonts)
    file: str = ""
    license: str = ""


class Engine:
    def __init__(self, base_url=None):
        self.google = bank.Bank.load(paths.resource("google_bank.npz"))
        self.catalog = catalog.Catalog()
        self.base = base_url or os.environ.get("FONTFETCH_BASE_URL") or catalog.BASE
        self.installed_bank = None
        self.installed_names = set()

    def load_installed(self, progress=None, cancelled=lambda: False):
        self.installed_names = installed.installed_family_names()
        self.installed_bank = installed.load_installed_bank(self.google, progress, cancelled)

    def _is_windows_default(self, path):
        win = os.environ.get("WINDIR", r"C:\Windows")
        return sys.platform.startswith("win") and os.path.normcase(path).startswith(os.path.normcase(os.path.join(win, "Fonts")))

    def identify(self, img, use_installed=True, use_google=True, light_text=None, angle=None, top=15):
        """Returns (matches, prepared). Raises identify.NoTextFound when the picture has no readable letters."""
        prep = identify.prepare(img, light_text, angle)
        banks = []
        if use_installed and self.installed_bank is not None and len(self.installed_bank):
            banks.append(self.installed_bank)
        if use_google:
            banks.append(self.google)
        ranked = identify.rank(banks, prep.vectors)
        seen, out = set(), []
        for bi, ei, d in ranked:
            b = banks[bi]
            m = b.meta[ei]
            key = m["family"].lower()
            if key in seen:
                continue
            seen.add(key)
            if m["source"] == "installed":
                out.append(Match(m["family"], m["style"], d, True, self._is_windows_default(m["path"]), "installed", path=m["path"],
                                 index=m.get("index", 0), weight=m["weight"]))
            else:
                info = self.catalog.families.get(m["family"], {})
                out.append(Match(m["family"], m["style"], d, key in self.installed_names, False, "google", weight=m["weight"],
                                 dir=m["dir"], file=m["file"], license=info.get("license", "")))
            if len(out) >= top:
                break
        return out, prep

    def local_font_file(self, m, allow_download=True):
        """Path to a font file for previewing a match (downloads a Google font to the cache if needed)."""
        if m.source == "installed":
            return m.path
        p = self.catalog.cached(m.dir, m.file)
        if p.is_file():
            return str(p)
        if allow_download:
            return str(self.catalog.fetch(m.dir, m.file, base=self.base))
        return None

    def preview(self, m, text=PREVIEW_TEXT, size=34, width=620, allow_download=True):
        """A picture of `text` in the matched font (PIL image) or None if the font file is not available."""
        p = self.local_font_file(m, allow_download)
        if not p:
            return None
        f = fonts.open_font(p, size, weight=m.weight, index=m.index)
        l, t, r, b = f.getbbox(text, anchor="ls")
        im = Image.new("RGB", (max(width, r - l + 24), (b - t) + 24), (255, 255, 255))
        ImageDraw.Draw(im).text((12 - l, 12 - t), text, font=f, fill=(20, 20, 20), anchor="ls")
        return im
