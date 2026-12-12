#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Stable entry point for the literature screening Skill.

The implementation lives in ``screen.py``.  This wrapper keeps the package
layout consistent with the other challenge submissions and lets a host call
``python scripts/run.py --input ... --out ...`` without knowing the engine name.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from screen import main  # noqa: E402

CHALLENGE_ID = "challenge-2dd1f64c"

if __name__ == "__main__":
    sys.exit(main())
