#!/usr/bin/env python3
"""Independent validator for feasibility review outputs."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as C  # noqa: E402

CHALLENGE_ID = "challenge-2e2c5820"
CATEGORIES = {"hypothesis_variables", "controls", "equipment_materials", "time_cost",
              "parameter_range", "risk_anomaly", "ethics_safety"}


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
        for f in ("review.md", "review.json", "feasibility_matrix.csv", "resource_status.csv",
                  "budget.csv", "blockers.csv", "scorecard.csv"):
            check(f"file:{f}", (out / f).exists(), f"{f} missing")
        plans = (res.get("review") or {}).get("plans") or []
        check("plans>=1", len(plans) >= 1, str(len(plans)))
        check("one-recommended", sum(1 for x in res.get("scorecard") or [] if x.get("recommended")) == 1,
              "recommended count != 1")
        for p in plans:
            check(f"plan:{p.get('plan')}:categories", set((p.get("categories") or {}).keys()) == CATEGORIES,
                  str(set((p.get("categories") or {}).keys()) ^ CATEGORIES))
            check(f"plan:{p.get('plan')}:score", 0 <= p.get("score", -1) <= 100, str(p.get("score")))
            check(f"plan:{p.get('plan')}:decision",
                  p.get("decision") in {"feasible", "conditionally_feasible", "not_feasible", "insufficient_information"},
                  str(p.get("decision")))
            for key, cat in (p.get("categories") or {}).items():
                check(f"plan:{p.get('plan')}:{key}:status", cat.get("status") in {"pass", "conditional", "unknown", "fail"},
                      str(cat.get("status")))
            # arithmetic
            if p.get("duration_days") is not None and p.get("start_day") is not None:
                check(f"plan:{p.get('plan')}:finish", abs((p.get("start_day") + p["duration_days"]) - p.get("finish_day", 0)) < 0.05,
                      f"{p.get('start_day')}+{p.get('duration_days')} vs {p.get('finish_day')}")
            known = sum((x.get("line_total") or 0) for x in p.get("cost_rows") or [])
            check(f"plan:{p.get('plan')}:cost", abs(known - (p.get("known_cost") or 0)) < 0.05, f"{known} vs {p.get('known_cost')}")
            # no unlisted resource may be treated as available/pass
            for x in p.get("resources") or []:
                if x.get("status") == "unknown":
                    check(f"plan:{p.get('plan')}:unknown:{x.get('requirement')}",
                          (p.get("categories", {}).get("equipment_materials", {}).get("status") != "pass"),
                          "unknown resource counted as pass")
        check("review-disclaimer", "not a vendor quote" in C.read_text(out / "review.md").lower() or
              "not a vendor quote" in C.read_text(out / "review.md"), "prospective-contract disclaimer missing")
        check("no-approval-claim", "authorise execution" not in C.read_text(out / "review.md").lower() or
              "does not authorise" in C.read_text(out / "review.md").lower(),
              "review claims execution authorisation")
        if res.get("status") == "ok":
            check("ok-three-plans", len(plans) == 3, str(len(plans)))
            check("ok-contract", bool((res.get("review") or {}).get("contract")), "empty contract on ok status")

    ok = not errors
    C.write_json(args.report or out / "validation.json",
                 {"ok": ok, "challenge_id": CHALLENGE_ID, "checks": checks,
                  "errors": errors, "warnings": warnings, "validated_at": C.utc_now()})
    print(json.dumps({"ok": ok, "errors": errors, "warnings": warnings}, indent=2, ensure_ascii=False))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
