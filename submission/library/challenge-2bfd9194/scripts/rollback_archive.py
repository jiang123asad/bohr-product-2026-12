#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Standalone archive checksum verifier and non-destructive rollback CLI."""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
from pathlib import Path


def sha256_path(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Verify or roll back generated immutable archive")
    ap.add_argument("--out", default=".", help="Output directory containing archive/ and restore_plan.json")
    ap.add_argument("--verify", action="store_true", help="Verify every archived object against archive/SHA256SUMS")
    ap.add_argument("--rollback", action="store_true", help="Remove generated archive/ copies without touching originals")
    ap.add_argument("--execute", action="store_true", help="Execute rollback (without --execute, runs dry-run)")
    args = ap.parse_args(argv)

    out_dir = Path(args.out)
    sums_path = out_dir / "archive" / "SHA256SUMS"
    if args.verify or not args.rollback:
        if not sums_path.exists():
            print(json.dumps({"ok": False, "error": f"missing {sums_path}"}))
            return 1
        checked, mismatches = 0, []
        for ln in sums_path.read_text(encoding="utf-8").splitlines():
            if not ln.strip():
                continue
            expected, rel = ln.strip().split(None, 1)
            target = out_dir / rel.strip()
            checked += 1
            if not target.exists():
                mismatches.append({"path": rel, "error": "missing"})
            elif sha256_path(target) != expected:
                mismatches.append({"path": rel, "error": "sha256_mismatch"})
        print(json.dumps({"ok": not mismatches, "verified_objects": checked, "mismatches": mismatches}, indent=2))
        return 0 if not mismatches else 1

    arch = out_dir / "archive"
    objs = [str(p.relative_to(out_dir).as_posix()) for p in sorted(arch.rglob("*")) if p.is_file()] if arch.exists() else []
    if not args.execute:
        print(json.dumps({"ok": True, "mode": "dry_run", "originals_untouched": True, "would_remove": objs}, indent=2))
        return 0
    if arch.exists():
        shutil.rmtree(arch)
    print(json.dumps({"ok": True, "mode": "executed", "originals_untouched": True, "removed_count": len(objs)}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
