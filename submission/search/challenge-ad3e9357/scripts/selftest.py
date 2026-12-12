#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""End-to-end self-test for the patent/technical-literature package.

SYNTHETIC EXAMPLE — NOT A FORMAL CASE ANSWER.  All patent numbers, assignees,
claims and legal statuses are invented.  Checks family grouping, canonical
selection, independent-invention separation, claims, legal-status caveats,
technical relevance, source failures, validation and determinism.
"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
PKG = HERE.parent
EXAMPLE = PKG / "examples" / "mini_case.json"
NONE = PKG / "examples" / "none.md"
RUN = HERE / "run.py"
VALIDATE = HERE / "validate.py"

sys.path.insert(0, str(HERE))
import run  # noqa: E402

FAILS = []


def check(cond, message):
    if not cond:
        FAILS.append(message)


def invoke(args):
    return subprocess.run(
        [sys.executable] + args,
        capture_output=True, text=True, encoding="utf-8", errors="replace",
    )


def main():
    if not EXAMPLE.exists():
        print("SELF-TEST FAIL: missing synthetic example")
        return 1

    with tempfile.TemporaryDirectory(prefix="patent-selftest-") as tmp:
        tmp = Path(tmp)
        out = tmp / "out"
        proc = invoke([str(RUN), "--input", str(EXAMPLE), "--task", str(NONE), "--out", str(out)])
        check(proc.returncode == 0, f"run.py exit {proc.returncode}: {proc.stderr[:400]}")
        result_path = out / "result.json"
        check(result_path.exists(), "result.json not written")
        if not result_path.exists():
            print("SELF-TEST FAIL")
            for f in FAILS:
                print(" -", f)
            return 1
        result = json.loads(run.read_text(result_path))
        case = json.loads(run.read_text(EXAMPLE))
        families = {f["family_id"]: f for f in result.get("families", [])}

        check(result["status"] == "partial", "status should be partial (failed source)")
        check(result["case_id"] == "synthetic-patent-001", "case_id")
        check(result["counts"]["records"] == 8, "8 records expected")
        check(result["counts"]["families"] == 5, "5 families expected")
        check(result["counts"]["members"] == 8, "8 members expected")
        check(result["counts"]["granted_families"] == 3, "3 granted families expected")
        check(result["counts"]["pending_families"] == 1, "1 pending family expected")
        check(result["counts"]["unknown_status_families"] == 1, "1 unknown-status family expected")
        check(result["counts"]["families_without_claims"] == 1, "1 family without claims expected")
        check(result["counts"]["failed_sources"] == 1, "1 failed source expected")
        check(result["not_legal_advice"] is True, "not_legal_advice must be true")
        check("not legal advice" in result["legal_caveat"].lower(), "legal caveat states not legal advice")

        # --- F1: three members, granted canonical, claims ------------------
        f1 = families.get("F1", {})
        check(f1.get("member_count") == 3, "F1 has 3 members")
        check(f1.get("canonical_publication_number") == "US10000001B2", "F1 canonical is the granted US member")
        check(f1.get("priority_date") == "2018-01-01", "F1 priority date")
        check(f1.get("legal_status", {}).get("label") == "granted", "F1 granted")
        check(f1.get("claims_available") is True, "F1 claims available")
        check(f1.get("independent_claim_count") == 1, "F1 one independent claim")
        check(f1.get("dependent_claim_count") == 2, "F1 two dependent claims")
        claims = {c["number"]: c for c in f1.get("claims", [])}
        check(claims.get(1, {}).get("independent") is True, "F1 claim 1 independent")
        check(claims.get(2, {}).get("independent") is False, "F1 claim 2 dependent")
        check(1 in claims.get(2, {}).get("dependencies", []), "F1 claim 2 depends on claim 1")
        check(set(claims.get(3, {}).get("dependencies", [])) == {1, 2}, "F1 claim 3 depends on claims 1 and 2")

        # --- F2 / F3 / F4 / F5 --------------------------------------------
        f2 = families.get("F2", {})
        check(f2.get("member_count") == 2, "F2 has 2 members")
        check(f2.get("canonical_publication_number") == "US10000002B2", "F2 canonical granted member")
        check(f2.get("legal_status", {}).get("label") == "granted", "F2 granted")

        f3 = families.get("F3", {})
        check(f3.get("legal_status", {}).get("label") == "pending", "F3 pending")
        check(f3.get("technical_relevance", {}).get("level") == "none", "F3 not technically relevant to ceramic filler query")

        f4 = families.get("F4", {})
        check(f4.get("member_count") == 1, "F4 one member")
        check(f4.get("priority_date") == "2018-06-01", "F4 priority differs from F1")
        check(f4.get("canonical_publication_number") == "US10000003B2", "F4 canonical")

        f5 = families.get("F5", {})
        check(f5.get("legal_status", {}).get("label") in ("unknown", "granted_inferred"), "F5 status unknown/inferred")
        check(f5.get("claims_available") is False, "F5 claims unavailable")
        check(f5.get("needs_review") is True, "F5 needs review")

        # --- independent invention separation ------------------------------
        rels = result.get("independent_relations") or []
        pair = next((r for r in rels if {r["family_a"], r["family_b"]} == {"F1", "F4"}), None)
        check(pair is not None, "F1/F4 near-duplicate pair reported")
        if pair:
            check(pair["relation"] == "independent", "F1/F4 are independent inventions")
            check(pair["title_similarity"] >= 0.95, "F1/F4 similar title")
            check(not pair["same_priority_numbers"], "F1/F4 do not share priority")
            check(not pair["shared_assignees"], "F1/F4 do not share assignee")

        # --- relevance ------------------------------------------------------
        check(f1.get("technical_relevance", {}).get("level") == "high", "F1 relevance high")
        check(f4.get("technical_relevance", {}).get("level") == "high", "F4 relevance high")
        check(f2.get("technical_relevance", {}).get("level") in ("low", "medium"), "F2 relevance low/medium")
        for family in result["families"]:
            rel = family["technical_relevance"]
            check(rel["level"] in run.RELEVANCE_LEVELS, f"{family['family_id']}: relevance level valid")
            if rel["score"] is not None:
                check(0 <= rel["score"] <= 1, f"{family['family_id']}: relevance score range")
            for ev in rel.get("evidence", []):
                text = (family.get("title") or "") + "\n" + (family.get("abstract") or "") + "\n" + \
                       "\n".join(c.get("text", "") for c in family.get("claims", []))
                check(ev.get("quote", "") in text, f"{family['family_id']}: relevance quote verbatim")

        # --- search log -----------------------------------------------------
        search = result["search_summary"]
        check(search["log_available"] is True, "search log available")
        check(search["query_count"] == 3, "3 queries")
        check(any(s["source"] == "J-PlatPat" and s["status"] == "timeout" for s in search["failed_sources"]),
              "J-PlatPat timeout retained")
        q1 = next(q for q in search["query_alignment"] if q["query_id"] == "Q1")
        check(set(q1["matched_family_ids"]) == {"F1", "F4"}, "Q1 matches F1 and F4")
        check(q1["unmatched_hit_ids"] == [], "Q1 has no unmatched hits")
        check(set(search["families_without_query_hit"]) == {"F3", "F5"}, "F3/F5 have no query hit")

        # --- no invented identifiers ---------------------------------------
        input_pubs = set()
        for raw in run.extract_records(case):
            rec = run.normalize_record(raw, 0)
            if rec["publication_number"]:
                input_pubs.add(rec["publication_number"])
        for family in result["families"]:
            for member in family["members"]:
                check(member["publication_number"] in input_pubs, f"{family['family_id']}: member not in input")
        check(result["counts"]["records"] == len(input_pubs), "record count equals unique input publications")

        # --- contract / legal / artifacts ----------------------------------
        check(result["output_contract"] == case["output_contract"], "contract echoed verbatim")
        check(result["contract_compliance"].get("present") is True, "contract compliance present")
        for family in result["families"]:
            check(bool(family["legal_status"].get("caveat")), f"{family['family_id']}: legal caveat present")
        check((out / "families.csv").exists(), "families.csv written")
        check((out / "claims.csv").exists(), "claims.csv written")
        check((out / "report.md").exists(), "report.md written")

        # --- independent validation ----------------------------------------
        proc = invoke([str(VALIDATE), "--input", str(EXAMPLE), "--result", str(result_path)])
        check(proc.returncode == 0, f"validate.py failed: {proc.stdout[:600]} {proc.stderr[:300]}")
        report = json.loads(proc.stdout) if proc.stdout.strip().startswith("{") else {"ok": False}
        check(report.get("ok") is True, "validator reports ok")
        check(report.get("errors") == [], "validator reports no errors")

        # --- determinism ----------------------------------------------------
        out2 = tmp / "out_again"
        invoke([str(RUN), "--input", str(EXAMPLE), "--task", str(NONE), "--out", str(out2)])
        again = json.loads(run.read_text(out2 / "result.json"))
        check(json.dumps(again["families"], sort_keys=True, ensure_ascii=False) ==
              json.dumps(result["families"], sort_keys=True, ensure_ascii=False), "families deterministic")
        check(again["counts"] == result["counts"], "counts deterministic")

        # --- empty / missing -------------------------------------------------
        empty_case = tmp / "empty.json"
        empty_case.write_text(json.dumps({"case_id": "empty-patent", "patents": []}), encoding="utf-8")
        out3 = tmp / "out_empty"
        invoke([str(RUN), "--input", str(empty_case), "--task", str(NONE), "--out", str(out3)])
        empty = json.loads(run.read_text(out3 / "result.json"))
        check(empty["status"] == "empty", "empty case status")
        check(empty["counts"]["families"] == 0, "empty family count")
        proc = invoke([str(VALIDATE), "--input", str(empty_case), "--result", str(out3 / "result.json")])
        check(proc.returncode == 0, "empty case validates")

        out4 = tmp / "out_missing"
        invoke([str(RUN), "--input", str(tmp / "does_not_exist.json"), "--task", str(NONE), "--out", str(out4)])
        missing = json.loads(run.read_text(out4 / "result.json"))
        check(missing["status"] == "error", "missing case status error")
        check(any("not found" in m for m in missing["missing"]), "missing case records path")

        if FAILS:
            print("SELF-TEST FAIL")
            for f in FAILS:
                print(" -", f)
            return 1
        print("SELF-TEST PASS")
        print("artifacts:", out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
