"""python -m fontfetch identify picture.png [--no-installed] [--top 10]"""
import argparse
import sys

from PIL import Image

from .engine import Engine


def main(argv):
    ap = argparse.ArgumentParser(prog="fontfetch")
    ap.add_argument("cmd", choices=["identify"])
    ap.add_argument("picture")
    ap.add_argument("--top", type=int, default=10)
    ap.add_argument("--no-installed", action="store_true")
    a = ap.parse_args(argv)
    eng = Engine()
    if not a.no_installed:
        eng.load_installed()
    matches, prep = eng.identify(Image.open(a.picture), use_installed=not a.no_installed, top=a.top)
    print(f"Read {len(prep.boxes)} letters on {prep.lines} line(s).")
    for i, m in enumerate(matches, 1):
        where = "installed" if m.installed else "free download"
        print(f"{i:2}. {m.family} ({m.style})  [{where}]  distance {m.distance:.2f}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
