#!/usr/bin/env python3
"""Independent validator for result interpretation outputs."""
from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as C  # noqa: E402

CHALLENGE_ID = "challenge-8354c69a"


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
        for f in ("interpretation.md", "observations.csv", "trend.json", "anomalies.csv",
                  "hypotheses.csv", "followups.csv", "data_quality.json"):
            check(f"file:{f}", (out / f).exists(), f"{f} missing")
        md = C.read_text(out / "interpretation.md") if (out / "interpretation.md").exists() else ""
        for section in ("Trend", "Anomalies", "Ranked hypotheses", "Verification steps", "Follow-up experiments"):
            check(f"section:{section}", section in md, "missing section")
        counts = res.get("counts") or {}
        obs = []
        if (out / "observations.csv").exists():
            with (out / "observations.csv").open(encoding="utf-8") as f:
                obs = list(csv.DictReader(f))
        check("observations-count", len(obs) == counts.get("observations"), f"{len(obs)} vs {counts.get('observations')}")
        ids = {r.get("row_id") for r in obs}
        for a in res.get("anomalies") or []:
            check(f"anomaly-row:{a.get('row_id')}", a.get("row_id") in ids, "anomaly row not in observations")
            check(f"anomaly-threshold:{a.get('row_id')}", abs(a.get("robust_z", 0)) >= a.get("threshold", 3.5),
                  f"z={a.get('robust_z')} threshold={a.get('threshold')}")
        hyps = res.get("hypotheses") or []
        check("hypotheses", len(hyps) >= 1, "no hypotheses")
        check("ranks", [h.get("rank") for h in hyps] == list(range(1, len(hyps) + 1)), str([h.get("rank") for h in hyps]))
        check("hypothesis-status", all(h.get("status") == "hypothesis_only" for h in hyps), "cause asserted as fact")
        check("evidence-both", all(h.get("evidence_for") and h.get("evidence_against") for h in hyps),
              "hypothesis missing for/against evidence")
        hids = {h.get("id") for h in hyps}
        for f in res.get("followups") or []:
            check(f"followup:{f.get('hypothesis_id')}", f.get("hypothesis_id") in hids, "follow-up without hypothesis")
        q = res.get("quality") or {}
        check("units-declared", isinstance(q.get("units"), list), "units not recorded")
        check("ambiguities-declared", isinstance(q.get("ambiguities"), list), "ambiguities not recorded")
        trend_obj = res.get("trend") or {}
        trend_list = trend_obj.get("trends") if isinstance(trend_obj, dict) else trend_obj
        for t in trend_list or []:
            check(f"trend:{t.get('group')}", t.get("slope") is not None and t.get("n", 0) >= 3, "incomplete trend row")
            check(f"trend-p:{t.get('group')}", t.get("p") is not None, "trend without p-value")
        traces = res.get("traces") or {}
        if traces.get("features"):
            check("trace-features-csv", (out / "trace_features.csv").exists(), "trace_features.csv missing")
            check("trace-features", all(t.get("max_load") is not None and t.get("initial_slope") is not None
                                        for t in traces["features"]), "trace feature missing")
        iris = res.get("computational_experiment")
        if iris:
            check("iris-status", iris.get("status") in {"ok", "missing_data", "insufficient_rows", "error"}, str(iris.get("status")))
            if iris.get("status") == "ok":
                check("iris-splits", iris.get("splits") == 5, str(iris.get("splits")))
                check("iris-estimators", len(iris.get("estimators") or []) == 2, str(iris.get("estimators")))
                check("iris-folds", len(iris.get("fold_metrics") or []) == iris["splits"] * len(iris["estimators"]),
                      f"{len(iris.get('fold_metrics') or [])} folds")
                check("iris-not-wet", "computational" in str(iris.get("note", "")).lower(), "no computational disclaimer")
        if res.get("status") == "ok":
            check("ok-has-data", len(obs) > 0 or bool(traces.get("features")) or (iris and iris.get("status") == "ok"),
                  "ok without any analysable data")

    ok = not errors
    C.write_json(args.report or out / "validation.json",
                 {"ok": ok, "challenge_id": CHALLENGE_ID, "checks": checks,
                  "errors": errors, "warnings": warnings, "validated_at": C.utc_now()})
    print(json.dumps({"ok": ok, "errors": errors, "warnings": warnings}, indent=2, ensure_ascii=False))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
