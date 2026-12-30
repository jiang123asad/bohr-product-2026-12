#!/usr/bin/env python3
"""Root entry point required by the platform: fix_figure.py <pkg_dir> <out_dir>."""
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPTS = HERE / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from fix_figure import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main())
