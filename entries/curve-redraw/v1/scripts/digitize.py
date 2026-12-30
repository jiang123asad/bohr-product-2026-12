#!/usr/bin/env python3
"""digitize.py <image> <meta.json> <output_dir> (scripts/ variant)."""
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from run import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main())
