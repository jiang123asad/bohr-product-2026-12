#!/usr/bin/env python3
"""Independent validator for the multistep analysis package."""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as C  # noqa: E402

CHALLENGE_ID = "agent-6aefb2fd"


def resolve(obj, locator):
    val = obj
    for part in str(locator).split("."):
        if part == "":
            continue
        if isinstance(val, list):
            val = val[int(part)]
        else:
            val = val[part]
    return val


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

    pipe = res.get("pipeline") or {}
    nodes = pipe.get("nodes") or []
    check("pipeline-nodes", len(nodes) >= 4, str(len(nodes)))
    ids = {n.get("id") for n in nodes}
    allowed = {"completed", "skipped", "blocked", "failed", "partial"}
    for n in nodes:
        check(f"node-status:{n.get('id')}", n.get("status") in allowed, str(n.get("status")))
    for e in pipe.get("edges") or []:
        check(f"edge:{e.get('from')}->{e.get('to')}", e.get("from") in ids and e.get("to") in ids,
              "edge references unknown node")
    check("seed", isinstance(pipe.get("seed"), int), str(pipe.get("seed")))

    ledger = res.get("claim_ledger") or {}
    claims = ledger.get("claims") or []
    counts = res.get("counts") or {}
    check("claims-present", bool(claims), "no claims")
    check("claim-count", len(claims) == counts.get("claims_total"), f"{len(claims)} vs {counts.get('claims_total')}")
    supported = [c for c in claims if c.get("status") == "supported"]
    check("supported-count", len(supported) == counts.get("claims_supported"),
          f"{len(supported)} vs {counts.get('claims_supported')}")
    for c in supported:
        src = out / c.get("source", "")
        check(f"claim-source:{c['claim_id']}", src.exists(), str(src))
        if src.exists() and src.suffix == ".json":
            try:
                obj = C.read_json(src)
                val = resolve(obj, c.get("locator"))
                if isinstance(c.get("value"), (int, float)) and isinstance(val, (int, float)):
                    okv = abs(float(val) - float(c["value"])) <= max(1e-9, abs(float(c["value"])) * 1e-9)
                else:
                    okv = str(val) == str(c.get("value"))
                check(f"claim-value:{c['claim_id']}", okv, f"artifact={val!r} claim={c.get('value')!r}")
            except Exception as exc:
                check(f"claim-value:{c['claim_id']}", False, str(exc))
        check(f"claim-text:{c['claim_id']}", bool(c.get("text")) and c["claim_id"] in c.get("report_line", ""),
              "report line missing claim id")

    report_path = out / "report.md"
    check("report", report_path.exists(), str(report_path))
    if report_path.exists():
        report = report_path.read_text(encoding="utf-8")
        for c in supported:
            check(f"report-has:{c['claim_id']}", c.get("report_line") in report,
                  "claim line absent from report")
        # every numeric report line must be a claim line or a structural line
        for line in report.splitlines():
            if re.search(r"\d", line) and not line.startswith("#") and not line.startswith("Case `"):
                if "[C" not in line and "withheld" not in line and not line.startswith("- (limit)"):
                    check("numbers-cited", False, f"uncited numeric line: {line[:100]}")
        check("unsupported-not-silent", not ledger.get("unsupported") or "withheld" in report,
              "unsupported claims not disclosed")

    manifest_path = out / "run_manifest.json"
    check("manifest", manifest_path.exists(), str(manifest_path))
    if manifest_path.exists():
        manifest = C.read_json(manifest_path)
        check("manifest-seed", manifest.get("seed") == pipe.get("seed"), str(manifest.get("seed")))
        check("manifest-inputs-hashed", all(i.get("sha256") for i in manifest.get("inputs") or []),
              "missing input hashes")

    if counts:
        check("row-reconciliation",
              int(counts.get("input_rows", -1)) == int(counts.get("rows_after_dedup", -2)) + int(counts.get("duplicates_removed", -3)),
              f"{counts.get('input_rows')} != {counts.get('rows_after_dedup')} + {counts.get('duplicates_removed')}")

    visual = next((n for n in nodes if n.get("id") == "visualise"), None)
    if visual and visual.get("status") == "completed":
        check("figure-svg", (out / "figure.svg").exists(), "figure.svg missing")
        check("figure-png", (out / "figure.png").exists(), "figure.png missing")
        if (out / "figure.svg").exists():
            svg = (out / "figure.svg").read_text(encoding="utf-8", errors="replace")
            check("figure-editable", "<text" in svg, "SVG has no text elements")

    ok = not errors
    C.write_json(args.report or out / "validation.json",
                 {"ok": ok, "challenge_id": CHALLENGE_ID, "checks": checks,
                  "errors": errors, "warnings": warnings, "validated_at": C.utc_now()})
    print(json.dumps({"ok": ok, "errors": errors, "warnings": warnings}, indent=2, ensure_ascii=False))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
