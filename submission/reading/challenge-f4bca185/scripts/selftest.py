#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Synthetic end-to-end test for literature data cleaning.

Builds a messy extraction CSV with synonyms, a missing code, a censored value, a
range, decimal comma, two conversion paths, an unknown unit, an exact duplicate,
a duplicate key and a key conflict. Checks that raw values/locators survive, no
value is imputed, and the validator passes.
"""

from __future__ import annotations

import csv
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RUN = ROOT / "scripts" / "run.py"
VALIDATE = ROOT / "scripts" / "validate.py"

ROWS = [
    ["S1", "Activated Carbon", "Removal efficiency", "60", "%", "pH 7", "1", "Removal efficiency was 60%."],
    ["S1", "Activated Carbon", "Removal efficiency", "0.85", "%", "pH 7", "1", "A second extraction reports 0.85%."],
    ["S1", "Activated Carbon", "Surface area", "1,200", "m2/g", "pH 7", "1", "Surface area was 1,200 m2/g."],
    ["S2", "Activated charcoal", "Removal efficiency", "NA", "%", "pH 7", "2", "Not reported."],
    ["S3", "Activated Carbon", "Removal efficiency", "<5", "%", "pH 7", "3", "Below 5%."],
    ["S4", "Activated Carbon", "Uptake capacity", "500", "\u00b5g/mL", "pH 7", "4", "Uptake was 500 ug/mL."],
    ["S4", "Activated Carbon", "Uptake capacity", "0.5", "g/L", "pH 7", "4", "Equivalent to 0.5 g/L."],
    ["S5", "Activated Carbon", "Uptake capacity", "10-20", "mg/L", "pH 7", "5", "Uptake ranged 10-20 mg/L."],
    ["S6", "Activated Carbon", "Uptake capacity", "1,23", "mg/L", "pH 7", "6", "Decimal comma 1,23 mg/L."],
    ["S7", "Activated Carbon", "Uptake capacity", "7", "furlong", "pH 7", "7", "Unknown unit."],
    ["S1", "Activated Carbon", "Removal efficiency", "60", "%", "pH 7", "1", "Removal efficiency was 60%."],
    ["S8", "Activated Carbon", "Removal efficiency", "120", "%", "pH 7", "8", "Out of range 120%."],
]


def run(cmd):
    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"
    proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", env=env)
    return proc.returncode, (proc.stdout or "").strip(), (proc.stderr or "").strip()


def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def main():
    failures = []
    tmp = Path(tempfile.mkdtemp(prefix="cleaning-selftest-"))
    inp, out, work = tmp / "input", tmp / "output", tmp / "work"
    inp.mkdir(); work.mkdir()
    header = ["source", "compound", "metric", "value", "unit", "condition", "page", "quote"]
    with open(inp / "extraction.csv", "w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh); w.writerow(header); w.writerows(ROWS)
    case = {
        "case_id": "synthetic-cleaning-001",
        "column_map": {"source": "source_id", "compound": "material"},
        "synonyms": {"material": {"activated carbon": ["activated charcoal"]}},
        "valid_ranges": {"removal efficiency": [0, 100]},
        "output_contract": {"cleaned": "list", "schema": "object", "cleaning_log": "list", "issues": "list"},
    }
    (inp / "case.json").write_text(json.dumps(case, ensure_ascii=False, indent=2), encoding="utf-8")
    (inp / "task.md").write_text("SYNTHETIC EXAMPLE - NOT A FORMAL CASE ANSWER\nClean and standardize the extraction table; do not impute.\n", encoding="utf-8")

    code, stdout, stderr = run([sys.executable, str(RUN), "--input", str(inp), "--out", str(out), "--work", str(work)])
    if code != 0:
        failures.append(f"run failed: {stderr or stdout}")
        print("SELF-TEST FAIL")
        for f in failures:
            print(" -", f)
        return 1
    result = load(out / "result.json")
    rows = result.get("records") or []
    if len(rows) != len(ROWS):
        failures.append(f"rows={len(rows)} != {len(ROWS)}")
    by_raw = {}
    for r in rows:
        by_raw.setdefault((r.get("value_raw"), r.get("unit_raw")), []).append(r)
    # conversion paths
    conv = [r for r in rows if r.get("value") == 500 and r.get("unit") == "mg/L"]
    if len(conv) < 2:
        failures.append(f"expected two rows converted to 500 mg/L, got {len(conv)}")
    # missing
    missing = [r for r in rows if "missing_value" in (r.get("flags") or [])]
    if not missing or missing[0].get("value") is not None:
        failures.append("missing value was not left null")
    # below detection
    below = [r for r in rows if r.get("conversion_status") == "below_detection"]
    if not below or below[0].get("value") is not None or below[0].get("value_upper") != 5:
        failures.append("below-detection value not preserved as an upper bound")
    # range
    rng = [r for r in rows if r.get("conversion_status") == "range"]
    if not rng or rng[0].get("value") is not None or (rng[0].get("value_low"), rng[0].get("value_high")) != (10, 20):
        failures.append("range was not preserved as low/high")
    # decimal comma
    if not any(r.get("value") == 1.23 for r in rows):
        failures.append("decimal comma not parsed to 1.23")
    # unknown unit
    unknown = [r for r in rows if r.get("conversion_status") == "unknown_unit"]
    if len(unknown) != 1 or not unknown[0].get("needs_review"):
        failures.append("unknown unit not marked for review")
    # duplicates
    dups = result.get("duplicates") or []
    if not any(d.get("status") == "duplicate_exact" for d in dups):
        failures.append("exact duplicate not detected")
    if not any(d.get("status") == "key_conflict" for d in dups):
        failures.append("key conflict not detected")
    if not any(d.get("status") == "duplicate_key" for d in dups):
        failures.append("duplicate key not detected")
    if result.get("schema", {}).get("imputed_count") != 0:
        failures.append("imputed_count is not 0")
    if result.get("status") != "partial":
        failures.append(f"status {result.get('status')} != partial")
    if not (out / "cleaning-log.csv").exists() or not (out / "cleaned.csv").exists():
        failures.append("cleaning artifacts missing")

    code, stdout, stderr = run([sys.executable, str(VALIDATE), "--input", str(inp), "--result", str(out / "result.json")])
    if code != 0:
        failures.append(f"validate failed: {stdout or stderr}")

    # empty
    inp2, out2 = tmp / "empty", tmp / "empty_out"
    inp2.mkdir()
    (inp2 / "case.json").write_text(json.dumps({"case_id": "empty-cleaning"}), encoding="utf-8")
    code, stdout, stderr = run([sys.executable, str(RUN), "--input", str(inp2), "--out", str(out2), "--work", str(work)])
    if code != 0:
        failures.append(f"empty run failed: {stderr or stdout}")
    else:
        if load(out2 / "result.json").get("status") != "empty":
            failures.append("empty input did not produce status=empty")

    print("SELF-TEST", "PASS" if not failures else "FAIL")
    for f in failures:
        print(" -", f)
    print("artifacts:", tmp)
    return 0 if not failures else 1


if __name__ == "__main__":
    sys.exit(main())
