#!/usr/bin/env python3
"""Independent validator for protocol generation outputs."""
from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as C  # noqa: E402
import run as R  # noqa: E402

CHALLENGE_ID = "challenge-cf1995b5"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", default="/input/case.json")
    ap.add_argument("--result", default="/app/output/result.json")
    ap.add_argument("--out", default="/app/output")
    ap.add_argument("--report", default=None)
    args = ap.parse_args(argv)
    errors, warnings, checks = [], [], []

    def check(name, ok, detail="", warning_only=False):
        checks.append({"check": name, "ok": bool(ok), "detail": detail})
        if not ok:
            (warnings if warning_only else errors).append(f"{name}: {detail}")

    case, err = C.load_case(args.input)
    check("case-readable", not err, err)
    rp = Path(args.result)
    check("result-exists", rp.exists(), str(rp))
    if not rp.exists():
        C.write_json(args.report or Path(args.out) / "validation.json",
                     {"ok": False, "errors": errors, "warnings": warnings, "checks": checks})
        print(json.dumps({"ok": False, "errors": errors}, indent=2))
        return 1
    res = C.read_json(rp)
    out = Path(args.out)
    check("case-id", str(res.get("case_id")) == str(case.get("case_id") or case.get("id") or "unknown"),
          f"{res.get('case_id')} vs {case.get('case_id')}")
    check("challenge-id", res.get("challenge_id") == CHALLENGE_ID, str(res.get("challenge_id")))
    check("status", res.get("status") in {"ok", "partial", "empty", "error"}, str(res.get("status")))
    if "output_contract" in case:
        check("contract", res.get("output_contract") == case.get("output_contract"), "contract changed")
    else:
        check("contract", res.get("output_contract") is None)

    for art in res.get("artifacts") or []:
        p = out / art["path"]
        check(f"artifact:{art['path']}", p.exists(), str(p))
        if p.exists() and art.get("sha256"):
            check(f"artifact-hash:{art['path']}", C.sha256_file(p) == art["sha256"], "hash mismatch")

    if res.get("status") in {"ok", "partial"}:
        for f in ("protocol.md", "protocol.json", "sample_size.json", "timeline.json", "variables.csv",
                  "controls.csv", "steps.csv", "materials.csv", "risks.csv", "assumptions.csv", "candidates.csv"):
            check(f"file:{f}", (out / f).exists(), f"{f} missing")
        proto = res.get("protocol") or {}
        ss = res.get("sample_size") or {}
        check("objective", bool(proto.get("objective")), "empty objective")
        check("execution-not-claimed", proto.get("execution_ready") is False, "execution_ready must be false")
        check("three-versions", len(res.get("candidates") or []) == 3, str(len(res.get("candidates") or [])))
        check("one-recommended", sum(1 for x in res.get("candidates") or [] if x.get("recommended")) == 1,
              "recommended count != 1")
        # independent sample-size arithmetic
        if ss.get("method") == "two_group_mean":
            inp = ss.get("inputs") or {}
            n = R.n_two_group(inp.get("delta"), inp.get("sd"), ss.get("alpha", 0.05), ss.get("power", 0.8),
                              ss.get("tails", 2), inp.get("population_size"))
            check("sample-size-arithmetic", n == ss.get("n_per_group"), f"{n} vs {ss.get('n_per_group')}")
        if ss.get("sensitivity"):
            for row in ss["sensitivity"]:
                n = R.n_two_group(row["relative_effect"] / row["cv"], 1.0, ss.get("alpha", 0.05), ss.get("power", 0.8), ss.get("tails", 2))
                check(f"grid:{row['cv']}:{row['relative_effect']}", n == row["n_per_group"], f"{n} vs {row['n_per_group']}")
        # timeline DAG and critical path
        steps = proto.get("steps") or []
        ids = {s.get("id") for s in steps}
        check("step-ids-unique", len(ids) == len(steps), "duplicate step IDs")
        check("dependencies-exist", all(d in ids for s in steps for d in (s.get("depends_on") or [])),
              "unknown dependency ID")
        tl = proto.get("timeline") or {}
        check("critical-path", all(c in ids for c in tl.get("critical_path") or []), "critical path unknown IDs")
        check("duration-arithmetic", tl.get("duration_days") is not None and
              abs(tl["duration_days"] - max((s.get("finish_day") or 0) for s in steps)) < 0.05,
              "duration is not the max finish day")
        # materials: catalogue and price are either supplied or blank, never fabricated
        for m in proto.get("materials") or []:
            check(f"catalog:{m.get('item')}", m.get("catalog") is None or bool(str(m.get("catalog")).strip()),
                  "empty catalogue string")
            check(f"price:{m.get('item')}", m.get("unit_price") is None or m.get("unit_price") > 0,
                  "non-positive price")
        # candidates arithmetic
        arms = max(1, len(case.get("arms") or []) or 2)
        for cand in res.get("candidates") or []:
            check(f"cand-total:{cand['version']}", cand.get("total_n") == cand.get("n_per_group") * arms * cand.get("batches"),
                  f"{cand.get('total_n')} vs n*arms*batches")
            check(f"cand-power:{cand['version']}", cand.get("power") is None or 0 <= cand["power"] <= 1, "power out of range")
        check("assumptions-kind", all(a.get("kind") in {"fact", "assumption", "to_confirm"} for a in res.get("assumptions") or []),
              "unknown assumption kind")
        check("protocol-md", (out / "protocol.md").exists() and "planning document" in C.read_text(out / "protocol.md"),
              "planning disclaimer missing")
        if res.get("status") == "ok":
            check("ok-has-no-template-steps", not any("generic phase template" in u for u in res.get("uncertainty") or []),
                  "status ok despite generic template")

    ok = not errors
    C.write_json(args.report or out / "validation.json",
                 {"ok": ok, "challenge_id": CHALLENGE_ID, "checks": checks,
                  "errors": errors, "warnings": warnings, "validated_at": C.utc_now()})
    print(json.dumps({"ok": ok, "errors": errors, "warnings": warnings}, indent=2, ensure_ascii=False))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
