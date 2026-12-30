#!/usr/bin/env python3
"""Platform runtime entry: digitize.py <image> <meta.json> <output_dir>.

Also accepts ``digitize.py <image> <output_dir>`` (meta.json is then taken from
the image directory) and ``--input case.json --out <dir>`` for the legacy
case.json workflow.  All logic lives in scripts/run.py.
"""
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
for cand in (HERE / "scripts", HERE):
    if cand.is_dir() and str(cand) not in sys.path:
        sys.path.insert(0, str(cand))

from run import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main())
