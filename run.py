import sys
if len(sys.argv) > 1 and sys.argv[1] in ("identify", "-h", "--help"):
    from fontfetch.cli import main
    sys.exit(main(sys.argv[1:]))
from fontfetch.ui import run
sys.exit(run())
