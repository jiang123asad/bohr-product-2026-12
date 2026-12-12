#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Independent validator for the ingestion/versioning/archiving result.

Re-reads the original files and checks coverage, hashes, archive copies,
version chains, duplicate semantics, conflict locators, counts and the
output-contract echo.  Exit 1 on structural errors.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import skillkit as K  # noqa: E402


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", default="/input/case.json")
    parser.add_argument("--result", default="/app/output/result.json")
    parser.add_argument("--report", default="")
    args = parser.parse_args(argv)

    errors, warnings = [], []
    result_path = Path(args.result)
    if not result_path.exists():
        print(json.dumps({"ok": False, "errors": ["result.json missing"], "warnings": []}))
        return 1
    result = json.loads(result_path.read_text(encoding="utf-8"))
    case_path = Path(args.input)
    if not case_path.exists():
        errors.append("case.json missing; coverage cannot be verified")
        case = {}
    else:
        case, err = K.load_case(case_path)
        if err:
            errors.append(err)
            case = {}
    input_dir = case_path.parent
    out_dir = result_path.parent

    if result.get("status") not in ("ok", "partial", "empty", "error"):
        errors.append(f"invalid status: {result.get('status')}")
    if str(result.get("case_id")) != str(K.get_case_id(case)):
        errors.append(f"case_id mismatch: {result.get('case_id')} vs {K.get_case_id(case)}")
    if result.get("challenge_id") != "challenge-2bfd9194":
        errors.append("challenge_id mismatch")

    if case and K.get_contract(case) is not None:
        if result.get("output_contract") != K.get_contract(case):
            errors.append("output_contract was not preserved verbatim")

    files = result.get("files") or []
    if not isinstance(files, list):
        errors.append("files is not a list")
        files = []

    # 1. Coverage of actual input files
    actual = [p for p in K.discover_input_files(input_dir)
              if p.name not in ("case.json", "task.md")
              and not p.name.endswith(".meta.json")]
    actual_rel = sorted(K.relative_posix(p, input_dir) for p in actual)
    result_rel = sorted(str(f.get("path")) for f in files)
    if actual_rel != result_rel:
        errors.append(f"coverage mismatch: missing={sorted(set(actual_rel) - set(result_rel))[:8]} "
                      f"extra={sorted(set(result_rel) - set(actual_rel))[:8]}")

    by_id = {str(f.get("file_id")): f for f in files}
    if len(by_id) != len(files):
        errors.append("duplicate file_id values")

    # 2. Hashes recomputed from source
    for rec in files:
        src = input_dir / str(rec.get("path"))
        if not src.exists():
            errors.append(f"{rec.get('file_id')}: source path missing {rec.get('path')}")
            continue
        actual_sha = K.sha256_file(src)
        if actual_sha != rec.get("sha256"):
            errors.append(f"{rec.get('file_id')}: source hash changed or wrong")
        if not re.fullmatch(r"[0-9a-f]{64}", str(rec.get("sha256") or "")):
            errors.append(f"{rec.get('file_id')}: sha256 is not 64 hex chars")

    # 3. Archive copies
    objects = (result.get("archive") or {}).get("objects") or []
    if result.get("status") not in ("empty", "error"):
        if not objects:
            errors.append("archive objects missing")
        seen_archive = set()
        for obj in objects:
            apath = out_dir / str(obj.get("archive_path"))
            if not apath.exists():
                errors.append(f"archive object missing: {obj.get('archive_path')}")
                continue
            if str(obj.get("archive_path")) in seen_archive:
                errors.append(f"duplicate archive path: {obj.get('archive_path')}")
            seen_archive.add(str(obj.get("archive_path")))
            if K.sha256_file(apath) != obj.get("sha256"):
                errors.append(f"archive hash mismatch: {obj.get('archive_path')}")
            if obj.get("file_id") not in by_id:
                errors.append(f"archive object references unknown file {obj.get('file_id')}")
        sums = out_dir / "archive" / "SHA256SUMS"
        if not sums.exists():
            errors.append("archive/SHA256SUMS missing")
        else:
            listed = [ln.split()[0] for ln in sums.read_text(encoding="utf-8").splitlines() if ln.strip()]
            if sorted(listed) != sorted(str(o.get("sha256")) for o in objects):
                errors.append("SHA256SUMS does not match archive objects")

    # 4. Version chains
    chain_ids = set()
    for chain in result.get("version_chains") or []:
        cid = chain.get("chain_id")
        if cid in chain_ids:
            errors.append(f"duplicate chain id {cid}")
        chain_ids.add(cid)
        members = chain.get("file_ids") or []
        if len(members) < 2:
            errors.append(f"{cid}: chain has fewer than 2 files")
        for fid in members:
            if fid not in by_id:
                errors.append(f"{cid}: unknown file {fid}")
        if chain.get("latest_file_id") not in members:
            errors.append(f"{cid}: latest_file_id not in chain")
        ranks = sorted(by_id[f].get("version_rank") for f in members if f in by_id)
        if ranks != list(range(1, len(members) + 1)):
            errors.append(f"{cid}: version_rank is not 1..N")
        latest = [f for f in members if by_id.get(f, {}).get("is_latest")]
        if len(latest) != 1:
            errors.append(f"{cid}: expected exactly one is_latest, got {latest}")

    # 5. Duplicates
    dup_ids = set()
    for group in result.get("duplicates") or []:
        gid = group.get("duplicate_group")
        if gid in dup_ids:
            errors.append(f"duplicate group id reused: {gid}")
        dup_ids.add(gid)
        members = group.get("member_ids") or []
        if len(members) < 2:
            errors.append(f"{gid}: duplicate group has fewer than 2 members")
        for fid in members:
            if fid not in by_id:
                errors.append(f"{gid}: unknown member {fid}")
        if group.get("canonical_id") not in members:
            errors.append(f"{gid}: canonical_id not a member")
        if group.get("basis") == "sha256" and group.get("sha256"):
            hashes = {by_id[f].get("sha256") for f in members if f in by_id}
            if hashes != {group.get("sha256")}:
                errors.append(f"{gid}: members are not byte-identical")
        if group.get("basis", "").startswith("normalized") and group.get("sha256"):
            hashes = {by_id[f].get("text_sha256") for f in members if f in by_id}
            if hashes != {group.get("sha256")}:
                errors.append(f"{gid}: members do not share the normalized text hash")
        for fid in members:
            other = by_id.get(fid, {}).get("duplicate_of")
            if fid != group.get("canonical_id") and other not in (None, group.get("canonical_id")):
                errors.append(f"{fid}: duplicate_of does not point to canonical {group.get('canonical_id')}")

    # 6. Conflicts: locator must reference a known file or group
    known_prefixes = set(by_id) | chain_ids | dup_ids
    for conflict in result.get("conflicts") or []:
        loc = str(conflict.get("locator") or "")
        if not loc:
            errors.append(f"{conflict.get('conflict_id')}: missing locator")
            continue
        prefix = loc.split("#")[0]
        ok = (prefix in known_prefixes or any(prefix == str(f.get("path")) for f in files)
              or prefix.startswith("version_chain:") or prefix.startswith("duplicate_group:"))
        if not ok:
            warnings.append(f"{conflict.get('conflict_id')}: locator prefix not directly resolvable: {prefix}")
        if conflict.get("severity") not in ("critical", "major", "minor", "info"):
            errors.append(f"{conflict.get('conflict_id')}: invalid severity")
        if conflict.get("status") not in ("open", "resolved", "needs_review"):
            errors.append(f"{conflict.get('conflict_id')}: invalid status")

    # 7. Counts reconcile
    counts = result.get("counts") or {}
    expected_counts = {
        "files": len(files),
        "unique_by_sha256": len({f.get("sha256") for f in files}),
        "duplicate_groups": len(result.get("duplicates") or []),
        "version_chains": len(result.get("version_chains") or []),
        "conflicts": len(result.get("conflicts") or []),
    }
    for key, value in expected_counts.items():
        if counts.get(key) != value:
            errors.append(f"counts.{key}={counts.get(key)} != {value}")
    if result.get("status") == "ok" and any(c.get("status") == "open" for c in result.get("conflicts") or []):
        errors.append("status ok but open conflicts remain")
    if result.get("status") == "ok" and any(f.get("status") != "ok" for f in files):
        errors.append("status ok but unreadable files exist")
    if result.get("status") == "empty" and files:
        errors.append("status empty but files are present")

    report = {"ok": not errors, "errors": errors, "warnings": warnings,
              "checked": {"files": len(files), "archives": len(objects),
                          "chains": len(result.get("version_chains") or []),
                          "duplicates": len(result.get("duplicates") or [])}}
    if errors:
        result["validation"] = {"ok": False, "errors": errors}
        K.write_json(result_path, result)
    if args.report:
        K.write_json(Path(args.report), report)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if not errors else 1


if __name__ == "__main__":
    raise SystemExit(main())
