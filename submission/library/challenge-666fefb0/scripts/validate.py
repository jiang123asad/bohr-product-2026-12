#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Independent forensic validator wrapper calling toolkit.py audit."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import toolkit

if __name__ == "__main__":
    cleaned = []
    skip = False
    for a in sys.argv[1:]:
        if skip:
            skip = False
            continue
        if a in ("--result", "--report"):
            skip = True
            continue
        cleaned.append(a)
    raise SystemExit(toolkit.main(cleaned + ["audit"]))
