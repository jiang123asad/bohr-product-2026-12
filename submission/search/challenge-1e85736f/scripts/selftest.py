#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""End-to-end self-test for the latest-literature tracking Skill.

All records are synthetic. Checks change classification, timezone-safe window
boundaries, version chains, retraction vs absence, newly-indexed-old handling,
alert suppression (missing date, outside window, cooldown, budget, delivered),
determinism, state replay and the validator. Regressions also cover distinct
publication/entry/update semantics, relation-title ambiguity, identifier
conflicts, raw source evidence, missing versus empty current snapshots, and
invalid windows.
"""

from __future__ import annotations

import copy
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RUN = ROOT / "scripts" / "run.py"
VALIDATE = ROOT / "scripts" / "validate.py"
CASE = ROOT / "examples" / "mini_case.json"


def run(cmd):
    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8",
                          errors="replace", env=env)
    return proc.returncode, (proc.stdout or "").strip(), (proc.stderr or "").strip()


def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def main():
    failures = []
    tmp = Path(tempfile.mkdtemp(prefix="tracking-selftest-"))
    out1, out2 = tmp / "run1", tmp / "run2"

    def exercise(name, case, check_validator=True):
        case_path = tmp / f"{name}.json"
        out_dir = tmp / name
        case_path.write_text(json.dumps(case, ensure_ascii=False), encoding="utf-8")
        code, stdout, stderr = run([sys.executable, str(RUN), "--input", str(case_path),
                                    "--task", str(tmp / "none.md"), "--out", str(out_dir)])
        if code != 0:
            failures.append(f"{name} run failed: {stderr or stdout}")
            return None
        result = load(out_dir / "result.json")
        if check_validator:
            code, stdout, stderr = run([sys.executable, str(VALIDATE), "--input", str(case_path),
                                        "--result", str(out_dir / "result.json")])
            if code != 0:
                failures.append(f"{name} validator failed: {stderr or stdout}")
        return result

    code, stdout, stderr = run([sys.executable, str(RUN), "--input", str(CASE),
                                "--task", str(tmp / "none.md"), "--out", str(out1)])
    if code != 0:
        print("SELF-TEST FAIL")
        print(" - run.py failed:", stderr or stdout)
        return 1
    result = load(out1 / "result.json")
    if result.get("status") != "partial":
        failures.append(f"status {result.get('status')} != partial (one undated change)")
    counts = result.get("counts", {})
    expected_counts = {"previous_records": 5, "current_records": 11, "new": 6,
                       "updated": 2, "retracted": 1, "unchanged": 1, "absent": 1}
    for key, value in expected_counts.items():
        if counts.get(key) != value:
            failures.append(f"counts.{key}={counts.get(key)} != {value}")

    changes = {c["work_key"]: c for c in result.get("changes", [])}
    c1 = changes.get("doi:10.1000/track.2025.001")
    if not c1 or c1["change_type"] != "updated" or c1["change_subtype"] != "new_version":
        failures.append("c1 was not classified as updated/new_version")
    pre = changes.get("arxiv:2401.00001")
    if not pre or pre["change_type"] != "updated" or pre["change_subtype"] != "preprint_to_published":
        failures.append("preprint -> published was not classified correctly")
    ret = changes.get("doi:10.1000/track.2025.003")
    if not ret or ret["change_type"] != "retracted":
        failures.append("retraction was not detected")
    absent = changes.get("doi:10.1000/track.2025.005")
    if not absent or absent["change_type"] != "absent":
        failures.append("previous-only work was not classified as absent")
    if absent and absent["change_type"] == "retracted":
        failures.append("absence was incorrectly reported as retraction")

    c8 = changes.get("doi:10.1000/track.2026.014")
    if not c8 or c8["in_window"] is not True:
        failures.append("2026-02-28T16:30Z was not converted into the 2026-03 window (Asia/Shanghai)")
    if c8 and c8["event_date"] != "2026-03-01T00:30:00+08:00":
        failures.append(f"c8 event date {c8.get('event_date')} is not the expected +08:00 instant")
    c7 = changes.get("doi:10.1000/track.2026.013")
    if not c7 or c7["in_window"] is not False:
        failures.append("record exactly at the exclusive window end was not excluded")
    old = changes.get("doi:10.1000/track.2025.020")
    if not old or old["change_subtype"] != "newly_indexed_old":
        failures.append("late-indexed old paper was not marked newly_indexed_old")

    chains = {c["work_key"]: c for c in result.get("version_chains", [])}
    if "arxiv:2401.00001" not in chains:
        failures.append("preprint -> published version chain missing")
    else:
        types = [t["type"] for t in chains["arxiv:2401.00001"]["transitions"]]
        if "preprint_to_published" not in types:
            failures.append("version chain lacks preprint_to_published transition")

    alerts = result.get("alerts", {})
    if len(alerts.get("to_send", [])) != 5:
        failures.append(f"alerts to send {len(alerts.get('to_send', []))} != 5")
    if not alerts.get("to_send") or alerts["to_send"][0]["severity"] != "critical":
        failures.append("retraction alert is not first / not critical")
    reasons = {s["reason"] for s in alerts.get("suppressed", [])}
    for reason in ("outside_window", "missing_event_date", "newly_indexed_old_literature"):
        if reason not in reasons:
            failures.append(f"suppression reason {reason} missing")

    if result.get("window", {}).get("boundary_rule") != "[start, end)":
        failures.append("window boundary rule is not half-open")
    if result.get("window", {}).get("timezone") != "Asia/Shanghai":
        failures.append("window timezone was not preserved")
    contract = load(CASE).get("output_contract")
    if result.get("output_contract") != contract:
        failures.append("output_contract was not preserved verbatim")
    if result.get("notes") != result.get("summary"):
        failures.append("contract alias 'notes' was not filled")

    # Structured provenance must cover every cluster member and retain the raw
    # source date, not just a display-time event string.
    change_evidence = {e.get("work_key"): e for e in result.get("evidence", [])
                       if e.get("kind") == "change"}
    if set(change_evidence) != set(changes):
        failures.append("change evidence does not cover every work exactly once")
    for work_key, change in changes.items():
        item = change_evidence.get(work_key, {})
        expected_members = set(change["previous_record_ids"] + change["current_record_ids"])
        actual_members = {r.get("record_id") for r in item.get("records", [])}
        if actual_members != expected_members:
            failures.append(f"evidence members mismatch for {work_key}")
    c8_evidence = change_evidence.get("doi:10.1000/track.2026.014", {})
    c8_record = next((r for r in c8_evidence.get("records", []) if r.get("record_id") == "c:c8"), {})
    if c8_record.get("dates", {}).get("entry", {}).get("raw") != "2026-02-28T16:30:00Z":
        failures.append("raw entry-date provenance was not preserved")
    if c8_record.get("dates", {}).get("entry", {}).get("parsed") != "2026-03-01T00:30:00+08:00":
        failures.append("parsed entry-date provenance is not timezone-safe")

    code, stdout, stderr = run([sys.executable, str(VALIDATE), "--input", str(CASE),
                                "--result", str(out1 / "result.json")])
    if code != 0:
        failures.append(f"validate.py failed: {stderr or stdout}")
    else:
        report = json.loads(stdout)
        if report.get("errors"):
            failures.append(f"validator errors: {report['errors']}")

    # Determinism
    code, stdout, stderr = run([sys.executable, str(RUN), "--input", str(CASE),
                                "--task", str(tmp / "none.md"), "--out", str(out2)])
    if code != 0:
        failures.append(f"second run failed: {stderr or stdout}")
    else:
        result2 = load(out2 / "result.json")
        sig1 = [(c["work_key"], c["change_type"], c.get("alert_id")) for c in result["changes"]]
        sig2 = [(c["work_key"], c["change_type"], c.get("alert_id")) for c in result2["changes"]]
        if sig1 != sig2:
            failures.append("change/alert ids are not deterministic across runs")

    # Delivery state: a replay with the previous result must suppress every alert.
    out3 = tmp / "replay"
    code, stdout, stderr = run([sys.executable, str(RUN), "--input", str(CASE),
                                "--task", str(tmp / "none.md"), "--out", str(out3),
                                "--state", str(out1 / "result.json")])
    if code != 0:
        failures.append(f"state replay failed: {stderr or stdout}")
    else:
        replay = load(out3 / "result.json")
        if replay["alerts"]["to_send"]:
            failures.append("state replay re-sent already delivered alerts")
        if not any(s["reason"] == "already_delivered" for s in replay["alerts"]["suppressed"]):
            failures.append("state replay did not record already_delivered")

    # Budget suppression
    budget_case = copy.deepcopy(load(CASE))
    budget_case["subscription"]["max_alerts_per_window"] = 2
    budget_case["case_id"] = "synthetic-tracking-budget"
    budget_path = tmp / "budget.json"
    budget_path.write_text(json.dumps(budget_case, ensure_ascii=False), encoding="utf-8")
    out4 = tmp / "budget"
    code, stdout, stderr = run([sys.executable, str(RUN), "--input", str(budget_path),
                                "--task", str(tmp / "none.md"), "--out", str(out4)])
    if code != 0:
        failures.append(f"budget run failed: {stderr or stdout}")
    else:
        budget = load(out4 / "result.json")
        if len(budget["alerts"]["to_send"]) != 2:
            failures.append("max_alerts_per_window was not enforced")
        if not any(s["reason"] == "budget_exceeded" for s in budget["alerts"]["suppressed"]):
            failures.append("budget_exceeded suppression was not recorded")

    # Cooldown suppression
    cool_case = copy.deepcopy(load(CASE))
    cool_case["case_id"] = "synthetic-tracking-cooldown"
    cool_case["delivery_state"] = {
        "recent_alerts": [{
            "alert_id": "synthetic-prior-alert",
            "work_key": "doi:10.1000/track.2026.014",
            "at": "2026-02-28T12:00:00+08:00",
        }]
    }
    cool_path = tmp / "cooldown.json"
    cool_path.write_text(json.dumps(cool_case, ensure_ascii=False), encoding="utf-8")
    out5 = tmp / "cooldown"
    code, stdout, stderr = run([sys.executable, str(RUN), "--input", str(cool_path),
                                "--task", str(tmp / "none.md"), "--out", str(out5)])
    if code != 0:
        failures.append(f"cooldown run failed: {stderr or stdout}")
    else:
        cool = load(out5 / "result.json")
        if not any(s["work_key"] == "doi:10.1000/track.2026.014" and s["reason"] == "cooldown"
                   for s in cool["alerts"]["suppressed"]):
            failures.append("cooldown suppression was not applied")

    # Empty and missing cases
    empty_path = tmp / "empty.json"
    empty_path.write_text(json.dumps({
        "case_id": "synthetic-tracking-empty",
        "window": {"start": "2026-03-01T00:00:00Z", "end": "2026-04-01T00:00:00Z"},
        "previous_snapshot": [], "current_snapshot": [],
    }), encoding="utf-8")
    out6 = tmp / "empty"
    code, stdout, stderr = run([sys.executable, str(RUN), "--input", str(empty_path),
                                "--task", str(tmp / "none.md"), "--out", str(out6)])
    if code != 0:
        failures.append(f"empty run failed: {stderr or stdout}")
    else:
        if load(out6 / "result.json")["status"] != "empty":
            failures.append("empty snapshots did not produce status empty")

    out7 = tmp / "missing"
    code, stdout, stderr = run([sys.executable, str(RUN), "--input", str(tmp / "absent.json"),
                                "--task", str(tmp / "none.md"), "--out", str(out7)])
    if code != 0:
        failures.append(f"missing-case run failed: {stderr or stdout}")
    else:
        if load(out7 / "result.json")["status"] != "error":
            failures.append("missing case did not produce status error")

    window = {"start": "2026-03-01T00:00:00Z", "end": "2026-04-01T00:00:00Z", "timezone": "UTC"}

    # Date semantics: future publications are not old literature, and an
    # updated_at value cannot substitute for the actual indexing/entry date.
    date_case = {
        "case_id": "synthetic-date-semantics",
        "window": window,
        "previous_snapshot": [],
        "current_snapshot": [
            {"id": "future", "title": "Future publication", "authors": ["A U Thor"],
             "doi": "10.1000/future", "publication_date": "2026-05-01", "added_at": "2026-03-10",
             "source": {"display_name": "Crossref"}, "url": "https://example.invalid/future"},
            {"id": "late", "title": "Late indexed old work", "authors": ["A U Thor"],
             "doi": "10.1000/late-old", "publication_date": "2025-01-01",
             "added_at": "2026-03-10", "updated_at": "2026-02-01"},
        ],
    }
    dated = exercise("date-semantics", date_case)
    if dated:
        by_key = {c["work_key"]: c for c in dated["changes"]}
        future = by_key.get("doi:10.1000/future")
        late = by_key.get("doi:10.1000/late-old")
        if not future or future["change_subtype"] != "new_publication":
            failures.append("future publication was misclassified as newly_indexed_old")
        if not late or late["change_subtype"] != "newly_indexed_old":
            failures.append("updated_at replaced the actual entry date in late-index detection")
        evidence = next((e for e in dated["evidence"]
                         if e.get("kind") == "change" and e.get("work_key") == "doi:10.1000/future"), {})
        source_record = next((r for r in evidence.get("records", []) if r.get("record_id") == "c:future"), {})
        if source_record.get("source") != "Crossref" or source_record.get("url") != "https://example.invalid/future":
            failures.append("record source/url provenance was not preserved")

    # Explicit title-valued relations link versions only when the target title
    # resolves to one unambiguous work cluster.
    relation_case = {
        "case_id": "synthetic-title-relation",
        "window": window,
        "previous_snapshot": [{"id": "p", "title": "Alpha beta gamma", "authors": ["A U Thor"],
                               "publication_type": "preprint", "status": "preprint", "added_at": "2026-02-01"}],
        "current_snapshot": [{"id": "c", "title": "Alpha beta gamma journal version", "authors": ["A U Thor"],
                              "publication_type": "journal-article", "status": "published",
                              "is_version_of": "Alpha beta gamma", "added_at": "2026-03-10"}],
    }
    related = exercise("title-relation", relation_case)
    if related:
        if (related["counts"]["updated"], related["counts"]["new"], related["counts"]["absent"]) != (1, 0, 0):
            failures.append("unambiguous title-valued version relation did not link the work")
        elif related["changes"][0]["change_subtype"] != "preprint_to_published":
            failures.append("title-linked version lost its preprint_to_published subtype")
    ambiguous_case = copy.deepcopy(relation_case)
    ambiguous_case["case_id"] = "synthetic-ambiguous-title-relation"
    ambiguous_case["previous_snapshot"] = [
        {"id": "p1", "title": "Alpha beta gamma", "authors": ["A U Thor"], "doi": "10.1000/one", "added_at": "2026-02-01"},
        {"id": "p2", "title": "Alpha beta gamma", "authors": ["A U Thor"], "doi": "10.1000/two", "added_at": "2026-02-01"},
    ]
    ambiguous = exercise("ambiguous-title-relation", ambiguous_case)
    if ambiguous and (ambiguous["counts"]["new"], ambiguous["counts"]["updated"], ambiguous["counts"]["absent"]) != (1, 0, 2):
        failures.append("ambiguous title-valued relation over-merged distinct work clusters")

    # A missing current snapshot is a failed retrieval, not a successful empty
    # result. An explicitly empty current snapshot remains a valid observation.
    previous_record = {"id": "p", "title": "Previous only", "authors": ["A U Thor"],
                       "doi": "10.1000/previous", "added_at": "2026-02-01"}
    missing_current = exercise("missing-current", {
        "case_id": "synthetic-missing-current", "window": window,
        "previous_snapshot": [previous_record],
    })
    if missing_current:
        if missing_current["status"] != "partial" or "current snapshot" not in missing_current["missing"]:
            failures.append("missing current snapshot did not produce an explicit partial failure")
        if missing_current["snapshots"]["current"].get("provided") is not False:
            failures.append("missing current snapshot was echoed as provided")
    empty_current = exercise("empty-current", {
        "case_id": "synthetic-empty-current", "window": window,
        "previous_snapshot": [previous_record], "current_snapshot": [],
    })
    if empty_current and empty_current["status"] != "ok":
        failures.append("explicitly empty current snapshot was confused with a missing snapshot")

    # Invalid input windows fail closed but remain structurally valid partial
    # outputs that validate.py can inspect.
    invalid = exercise("invalid-window", {
        "case_id": "synthetic-invalid-window",
        "window": {"start": "2026-04-01T00:00:00Z", "end": "2026-03-01T00:00:00Z", "timezone": "UTC"},
        "previous_snapshot": [],
        "current_snapshot": [{"id": "i", "title": "Invalid window", "authors": ["A U Thor"],
                              "doi": "10.1000/invalid", "added_at": "2026-03-15"}],
    })
    if invalid:
        if invalid["status"] != "partial" or invalid["window"].get("valid") is not False:
            failures.append("invalid window was not reported as a partial invalid window")
        if invalid["alerts"]["to_send"]:
            failures.append("invalid window emitted alerts")

    # Crossref + EuropePMC envelopes, date-parts parsing, update-to retraction,
    # relation preprint->published, retained reference graph, and zero-null contract
    provider_dir = tmp / "providers"
    provider_dir.mkdir(parents=True, exist_ok=True)
    (provider_dir / "doc_seed.md").write_text(
        "# Seed Paper on Perovskite Damp Heat\nDOI: 10.1000/seed.2025.01\n",
        encoding="utf-8",
    )
    provider_case = {
        "case_id": "synthetic-crossref-epmc-001",
        "research_question": "Perovskite damp-heat degradation and encapsulation",
        "window": window,
        "output_contract": {
            "required_fields": ["case_id", "result", "evidence", "status", "uncertainties", "custom_audit_slot"]
        },
        "local_import_states": {
            "baseline": {
                "status": "ok",
                "message": {
                    "items": [
                        {
                            "DOI": "10.1101/2026.01.10.001",
                            "title": ["Perovskite damp-heat barrier preprint"],
                            "author": [{"given": "Lin", "family": "Wang"}],
                            "type": "posted-content",
                            "indexed": {"date-parts": [[2026, 2, 10]], "date-time": "2026-02-10T08:00:00Z"},
                            "issued": {"date-parts": [[2026, 2, 9]]},
                            "reference": [{"DOI": "10.1000/seed.2025.01"}],
                        },
                        {
                            "DOI": "10.1000/retract.target.01",
                            "title": ["Clot retraction mechanics in hydrogels"],
                            "author": [{"given": "Eva", "family": "Berg"}],
                            "container-title": ["Synthetic Biomaterials"],
                            "type": "journal-article",
                            "indexed": {"date-time": "2026-02-15T10:00:00Z"},
                            "issued": {"date-parts": [[2026, 2, 12]]},
                        },
                    ]
                },
            },
            "incremental": [
                {
                    "status": "ok",
                    "message": {
                        "items": [
                            {
                                "DOI": "10.1038/s41467-026-00001-x",
                                "title": ["Perovskite damp-heat barrier published"],
                                "author": [{"given": "Lin", "family": "Wang"}],
                                "container-title": ["Nature Communications"],
                                "type": "journal-article",
                                "relation": {"is-preprint-of": [{"id-type": "doi", "id": "10.1101/2026.01.10.001"}]},
                                "indexed": {"date-time": "2026-03-12T09:00:00Z"},
                                "published-online": {"date-parts": [[2026, 3, 11]]},
                                "reference": [{"DOI": "10.1000/seed.2025.01"}],
                            },
                            {
                                "DOI": "10.1000/retract.target.01",
                                "title": ["Clot retraction mechanics in hydrogels"],
                                "author": [{"given": "Eva", "family": "Berg"}],
                                "container-title": ["Synthetic Biomaterials"],
                                "type": "journal-article",
                                "update-to": [{"DOI": "10.1000/retract.target.01", "type": "retraction"}],
                                "deposited": {"date-time": "2026-03-20T12:00:00Z"},
                                "issued": {"date-parts": [[2026, 2, 12]]},
                            },
                        ]
                    },
                },
                {
                    "resultList": {
                        "result": [
                            {
                                "pmid": "39900001",
                                "doi": "10.1000/epmc.2026.09",
                                "title": "Damp-heat encapsulation durability in perovskite cells",
                                "authorList": {"author": [{"fullName": "Hao Chen", "firstName": "Hao", "lastName": "Chen"}]},
                                "journalInfo": {"journal": {"title": "Synthetic Photovoltaics"}},
                                "pubTypeList": {"pubType": ["research-article"]},
                                "firstIndexDate": "2026-03-18",
                                "firstPublicationDate": "2026-03-15",
                            }
                        ]
                    }
                },
            ],
        },
    }
    p_case_path = provider_dir / "case.json"
    p_out = tmp / "providers_out"
    p_case_path.write_text(json.dumps(provider_case, ensure_ascii=False), encoding="utf-8")
    code, stdout, stderr = run([sys.executable, str(RUN), "--input", str(p_case_path),
                                "--task", str(tmp / "none.md"), "--out", str(p_out),
                                "--work", str(tmp / "providers_work")])
    if code != 0:
        failures.append(f"providers case failed: {stderr or stdout}")
    else:
        pr = load(p_out / "result.json")
        if pr["counts"]["updated"] != 1 or pr["counts"]["retracted"] != 1 or pr["counts"]["new"] != 1:
            failures.append(f"providers counts unexpected: {pr['counts']}")
        if pr.get("reference_graph", {}).get("edges_count", 0) < 2:
            failures.append("Crossref reference array was not extracted into reference_graph")
        if len(pr.get("local_documents", [])) != 1:
            failures.append("local scientific document was not inventoried")
        if pr.get("contract_compliance", {}).get("unmapped"):
            failures.append(f"contract had unmapped keys: {pr['contract_compliance']['unmapped']}")
        code, stdout, stderr = run([sys.executable, str(VALIDATE), "--input", str(p_case_path),
                                    "--result", str(p_out / "result.json")])
        if code != 0:
            failures.append(f"providers validate failed: {stderr or stdout}")

    print("SELF-TEST", "PASS" if not failures else "FAIL")
    for item in failures:
        print(" -", item)
    print("artifacts:", tmp)
    return 0 if not failures else 1


if __name__ == "__main__":
    sys.exit(main())
