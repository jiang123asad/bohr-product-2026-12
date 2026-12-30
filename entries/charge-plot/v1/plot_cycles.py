#!/usr/bin/env python3
"""Package-root entry point: python plot_cycles.py <data.csv> <request.json> <out_dir>.

The full implementation lives in scripts/; this wrapper makes the file layout
expected by automated evaluators work from the package root as well.
"""
from __future__ import annotations

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / "scripts"))
from run import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main())
