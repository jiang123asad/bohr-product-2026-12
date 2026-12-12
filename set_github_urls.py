#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Write the public GitHub URL into every challenge's GITHUB_URL.txt.

Usage:
  python set_github_urls.py --base https://github.com/OWNER/REPO/tree/main
  python set_github_urls.py --base https://github.com/OWNER/REPO/blob/main --mode blob

The script only writes GITHUB_URL.txt; it does not push anything. Run it after
the repository is public and the paths are final.
"""

from __future__ import annotations

import argparse
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SUBMISSION = ROOT / "submission"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", required=True, help="public repository base URL, no trailing slash")
    parser.add_argument("--mode", choices=("tree", "blob"), default="tree")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    base = args.base.rstrip("/")
    count = 0
    for skill in sorted(SUBMISSION.glob("*/*/SKILL.md")):
        pkg = skill.parent
        rel = pkg.relative_to(ROOT).as_posix()
        url = f"{base}/{rel}"
        target = pkg / "GITHUB_URL.txt"
        if args.dry_run:
            print(f"{target}: {url}")
        else:
            target.write_text(url + "\n", encoding="utf-8")
            print(f"wrote {target}")
        count += 1
    print(f"{count} packages")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
