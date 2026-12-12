#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Independent validator for evidence-bound nanopublications."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import reading_common as rc  # noqa: E402

CHALLENGE_ID = "product-arena-09-0e8befd4"
STATUSES = {"verified", "needs_review", "rejected"}


def source_text(input_dir):
    root = Path(input_dir)
    chunks = []
    for p in sorted(root.rglob("*")):
        if p.suffix.lower() in (".txt", ".md"):
            try:
                chunks.append(rc.norm_ws(rc.read_text(p)))
            except Exception:
                pass
        elif p.suffix.lower() == ".json" and p.name.lower() not in ("case.json", "task.md"):
            try:
                obj = rc.load_json(p, None)
                if isinstance(obj, dict):
                    for x in obj.get("paragraphs") or []:
                        if isinstance(x, dict) and x.get("text"):
                            chunks.append(rc.norm_ws(x["text"]))
            except Exception:
                pass
    return "\n".join(chunks)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", default="/input")
    ap.add_argument("--result", default="/app/output/result.json")
    ap.add_argument("--report", default="")
    args = ap.parse_args(argv)
    errors, warnings = [], []
    rp = Path(args.result)
    if not rp.exists():
        print('{"ok": false, "errors": ["result.json missing"]}')
        return 1
    result = rc.load_json(rp, {})
    inp = Path(args.input)
    case = rc.load_json(inp, {}) or {} if inp.is_file() and inp.suffix.lower() == ".json" else rc.find_case(args.input)[0]
    ce, cw = rc.check_core(result, case, rp.parent, CHALLENGE_ID)
    errors.extend(ce); warnings.extend(cw)
    text = source_text(args.input)

    assertions = result.get("assertions") or []
    ids = set()
    counts = {"verified": 0, "needs_review": 0, "rejected": 0}
    for a in assertions:
        aid = a.get("assertion_id")
        if not aid:
            errors.append("assertion without id")
            continue
        if aid in ids:
            errors.append(f"duplicate assertion id: {aid}")
        ids.add(aid)
        if a.get("status") not in STATUSES:
            errors.append(f"{aid}: invalid status {a.get('status')}")
        else:
            counts[a["status"]] += 1
        if not a.get("assertion"):
            errors.append(f"{aid}: empty assertion text")
        subj, obj = a.get("subject") or {}, a.get("object") or {}
        if not subj.get("label") or not obj.get("label"):
            errors.append(f"{aid}: missing subject/object label")
        pred = a.get("predicate") or {}
        if not pred.get("label"):
            errors.append(f"{aid}: missing predicate")
        if pred.get("relation_id") and pred["relation_id"] != f"rel:{pred.get('label')}":
            errors.append(f"{aid}: relation_id does not match label")
        ev = a.get("evidence") or {}
        quote = ev.get("quote")
        if not quote:
            errors.append(f"{aid}: missing quote")
        else:
            if text and rc.norm_ws(quote) not in text:
                errors.append(f"{aid}: quote not found in supplied source text")
            if len(quote) > 500:
                warnings.append(f"{aid}: quote > 500 chars")
        if not ev.get("paragraph_id") and ev.get("page") is None:
            errors.append(f"{aid}: no page/paragraph locator")
        if not ev.get("source_id"):
            warnings.append(f"{aid}: evidence has no source_id")
        if a.get("status") == "verified" and any(q.get("severity") == "critical" for q in a.get("quality") or []):
            errors.append(f"{aid}: verified but has a critical quality flag")
        if a.get("status") == "rejected" and not any(q.get("severity") == "critical" for q in a.get("quality") or []):
            warnings.append(f"{aid}: rejected without a critical flag")
        if not isinstance(a.get("confidence"), (int, float)) or not 0 <= a["confidence"] <= 1:
            errors.append(f"{aid}: confidence not in [0,1]")

    q = result.get("quality") or {}
    for k, v in counts.items():
        if q.get(k) != v:
            errors.append(f"quality.{k}={q.get(k)} != {v}")
    if result.get("assertion_count") != len(assertions):
        errors.append("assertion_count mismatch")
    if (result.get("counts") or {}).get("assertions") != len(assertions):
        errors.append("counts.assertions mismatch")
    for k in ("verified", "needs_review", "rejected"):
        if (result.get("counts") or {}).get(k) != counts[k]:
            errors.append(f"counts.{k} mismatch")

    src = result.get("source") or {}
    if not src:
        errors.append("source metadata missing")
    if not src.get("source_id"):
        warnings.append("source_id missing")
    if not src.get("doi"):
        warnings.append("DOI missing")

    ld_path = rp.parent / "nanopubs.jsonld"
    if assertions:
        if not ld_path.exists():
            errors.append("nanopubs.jsonld missing")
        else:
            ld = rc.load_json(ld_path, {})
            graph = ld.get("@graph") or []
            if len(graph) != len(assertions):
                errors.append(f"JSON-LD graph {len(graph)} != assertions {len(assertions)}")
            for node in graph:
                if not node.get("@id") or not node.get("assertion") or not node.get("provenance"):
                    errors.append("JSON-LD node missing @id/assertion/provenance")
                    break

    if not assertions:
        if result.get("status") not in ("empty", "partial", "error"):
            errors.append("no assertions but status is not empty/partial/error")
    if result.get("status") == "ok" and counts["verified"] != len(assertions):
        errors.append("status ok but not all assertions verified")
    if any(a.get("status") == "rejected" for a in assertions) and result.get("status") == "ok":
        errors.append("status ok with rejected assertions")

    report = {"ok": not errors, "errors": errors, "warnings": warnings,
              "checked": {"assertions": len(assertions), "status_counts": counts,
                          "paragraphs": result.get("paragraph_count"),
                          "status": result.get("status"),
                          "contract_preserved": (result.get("output_contract") == case.get("output_contract")) if isinstance(case, dict) else None}}
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if args.report:
        rc.dump_json(report, args.report)
    return 0 if not errors else 1


if __name__ == "__main__":
    sys.exit(main())
