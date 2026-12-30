#!/usr/bin/env python3
"""render_panels.py <image_or_dir> <metadata.json> <output_dir>."""
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from run import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main())
