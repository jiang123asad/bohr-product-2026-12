#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Non-destructive entrypoint wrapper around toolkit.py (never clobbers /app/output/result.json)."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import toolkit

if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] in ("intake", "read", "find", "materialize", "audit"):
        raise SystemExit(toolkit.main())
    # Default safe behavior: run forensic intake only
    args = [a for a in sys.argv[1:] if a not in ("--stage", "prepare", "finalize", "--task")]
    # Strip values following --task or --stage if passed
    cleaned = []
    skip = False
    for a in sys.argv[1:]:
        if skip:
            skip = False
            continue
        if a in ("--task", "--stage"):
            skip = True
            continue
        cleaned.append(a)
    raise SystemExit(toolkit.main(cleaned + ["intake"]))
