#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""End-to-end self-test for the coverage/omission Skill.

All references and records are synthetic. Checks the frozen denominator, legacy
matchable-only lists plus eligible-unmatchable extensions, duplicate metadata/
provenance merging, strong-ID versus weak-field conflicts, explicit records/match
contracts, JSON Schema keywords and conservative alias boundaries, phase-scoped
failure sources, four miss categories, supplemental gain/stop semantics, raw-input
anti-tamper validation, no-retrieval/no-supplemental cases and determinism.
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
sys.dont_write_bytecode = True
os.environ["PYTHONDONTWRITEBYTECODE"] = "1"
sys.path.insert(0, str(ROOT / "scripts"))
import run as engine  # noqa: E402


def run(cmd):
    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8",
                          errors="replace", env=env)
    return proc.returncode, (proc.stdout or "").strip(), (proc.stderr or "").strip()


def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def expect(failures, condition, message):
    if not condition:
        failures.append(message)


def match_case(ref_raw, record_raws):
    unit = engine.make_unit({"query_id": "match", "query": "match", "source": "test"},
                            record_raws, "main")
    records = engine.build_retrieval_records([unit])
    ref = engine.normalize_reference(ref_raw, 0)
    status, info, _candidate = engine.match_ref(ref, [unit], {r["record_id"]: r for r in records})
    return status, info, records


def regression_api_and_matching(failures):
    api_case = {
        "retrieval": {"queries": [
            {"query_id": "cr", "query": "Crossref paper", "source": "crossref",
             "response": {"status": "ok", "message": {"items": [
                 {"id": "shared", "title": ["Crossref paper"],
                  "author": [{"given": "A", "family": "One"}],
                  "published": {"date-parts": [[2020, 1, 2]]}, "DOI": "10.1000/cr"}
             ]}}},
            {"query_id": "ep", "query": "Europe paper", "source": "europepmc",
             "resultList": {"result": [
                 {"id": "shared", "title": "Europe paper", "authorString": "B Two",
                  "pubYear": "2021", "doi": "10.1000/ep"}
             ]}},
            {"query_id": "opaque", "query": "opaque", "source": "crossref",
             "response": {"message": {"unexpected": {"payload": "nonempty"}}}},
            {"query_id": "false_success", "query": "failed", "source": "europepmc",
             "success": False, "records": []},
            {"query_id": "false_ok", "query": "failed", "source": "europepmc",
             "ok": False, "records": []},
        ]}
    }
    units, sources = engine.extract_retrieval(api_case)
    records = engine.build_retrieval_records(units)
    by_query = {u["query_id"]: u for u in units}
    expect(failures, by_query.get("cr", {}).get("status") == "ok",
           "Crossref response.message.items was not parsed")
    expect(failures, by_query.get("ep", {}).get("status") == "ok",
           "EuropePMC resultList.result was not parsed")
    expect(failures, by_query.get("opaque", {}).get("status") == "unparsed",
           "nonempty opaque response was reported as empty instead of unparsed")
    expect(failures, by_query.get("false_success", {}).get("status") == "error",
           "success:false was not recognised as failure")
    expect(failures, by_query.get("false_ok", {}).get("status") == "error",
           "ok:false was not recognised as failure")
    expect(failures, len(records) == 2 and len({r["record_id"] for r in records}) == 2,
           "record internal ids are not unique across queries")
    expect(failures, len(records) == 2 and {r["input_id"] for r in records} == {"shared"},
           "API regression did not reuse the same source id as intended")
    expect(failures, len(records) == 2 and records[0]["year"] == 2020 and records[1]["year"] == 2021,
           "Crossref/EuropePMC publication years were not normalised")
    opaque_only, _ = engine.extract_retrieval({"retrieval": {"response": {"unknown": {"x": 1}}}})
    expect(failures, len(opaque_only) == 1 and opaque_only[0]["status"] == "unparsed",
           "unnamed nonempty response did not produce an unparsed unit")
    for name, payload, expected_status in (
            ("success", {"message": "Success", "records": [{"id": "x", "title": "X"}]}, "ok"),
            ("empty", {"message": "No results", "records": []}, "empty")):
        message_units, message_sources = engine.extract_retrieval({
            "retrieval": {"query_id": name, **payload}})
        message_rows = engine.source_status_rows(message_units, message_sources)
        expect(failures, len(message_units) == 1
               and message_units[0]["status"] == expected_status
               and message_units[0]["error"] == ""
               and all(row["status"] == "ok" and not row["error"] for row in message_rows),
               f"ordinary API {name} message was misreported as a retrieval failure")
    precedence_units = [engine.make_unit(
        {"source": "s", "query_id": "q", "query": "q", "status": "partial"}, [], "main")]
    precedence_sources = [{"source": "s", "status": "error", "status_raw": "error",
                           "error": "connection failed", "phase": "main"}]
    precedence = engine.source_status_rows(precedence_units, precedence_sources)
    expect(failures, precedence[0]["status"] == "error"
           and precedence[0]["error"] == "connection failed",
           "less severe unit status overwrote a source-level failure")

    status, info, records = match_case(
        {"ref_id": "doi", "title": "Shared title", "authors": ["Alice Right"],
         "year": 2020, "doi": "10.1000/right"},
        [{"id": "bad-doi", "title": "Shared title", "authors": ["Alice Right"],
          "year": 2020, "doi": "10.1000/wrong"},
         {"id": "good", "title": "Shared title.", "authors": ["Alice Right"], "year": 2020}],
    )
    expect(failures, status == "hit" and info.get("match_method") == "title_author_year_exact"
           and info.get("matched_record_ids") == [records[1]["record_id"]],
           "DOI conflict blocked a later qualified title match or was itself accepted")

    status, info, records = match_case(
        {"ref_id": "author", "title": "Shared title", "authors": ["Alice Right"], "year": 2020},
        [{"id": "bad-author", "title": "Shared title", "authors": ["Bob Wrong"], "year": 2020},
         {"id": "good", "title": "Shared title.", "authors": ["Alice Right"], "year": 2020}],
    )
    expect(failures, status == "hit" and info.get("matched_record_ids") == [records[1]["record_id"]],
           "author conflict outranked a qualified candidate")

    status, info, _ = match_case(
        {"ref_id": "missing", "title": "Metadata light", "authors": ["Alice Right"], "year": 2020},
        [{"id": "light", "title": "Metadata light"}],
    )
    expect(failures, status == "hit" and info.get("match_method") == "title_only_needs_review"
           and info.get("needs_review") is True and info.get("match_confidence") == 0.70,
           "missing author/year received high-confidence title_author_year_exact")

    status, info, records = match_case(
        {"ref_id": "title-only", "title": "Metadata light", "authors": ["Alice Right"]},
        [{"id": "bad-author", "title": "Metadata light", "authors": ["Bob Wrong"], "year": 2020},
         {"id": "good", "title": "Metadata light"}],
    )
    expect(failures, status == "hit" and info.get("match_method") == "title_only_needs_review"
           and info.get("matched_record_ids") == [records[1]["record_id"]],
           "title_only ignored an author hard conflict")

    status, _info, _ = match_case(
        {"ref_id": "year", "title": "Year conflict", "authors": ["Alice Right"], "year": 2020},
        [{"id": "bad-year", "title": "Year conflict", "authors": ["Alice Right"], "year": 2024}],
    )
    expect(failures, status == "missed", "year hard conflict was accepted")

    status, info, records = match_case(
        {"ref_id": "same-doi", "title": "Shared title", "authors": ["Alice Right"],
         "year": 2020, "doi": "10.1000/same"},
        [{"id": "same-doi", "title": "Shared title", "authors": ["Bob Wrong"],
          "year": 2024, "doi": "10.1000/same"}],
    )
    expect(failures, status == "hit" and info.get("match_method") == "exact_doi"
           and info.get("needs_review") is True
           and info.get("metadata_conflicts") == [
               {"record_id": records[0]["record_id"], "fields": ["first_author", "year"]}],
           "equal DOI was rejected by weak metadata or its conflicts were hidden")

    wrong_ref = engine.normalize_reference(
        {"ref_id": "wrong-doi", "title": "Shared title", "authors": ["Alice Right"],
         "year": 2020, "doi": "10.1000/right"}, 0)
    wrong_unit = engine.make_unit({"query_id": "wrong", "query": "Shared title", "source": "test"},
                                  [{"id": "wrong", "title": "Shared title", "authors": ["Alice Right"],
                                    "year": 2020, "doi": "10.1000/wrong"}], "main")
    wrong_records = engine.build_retrieval_records([wrong_unit])
    status, _info, candidate = engine.match_ref(
        wrong_ref, [wrong_unit], {r["record_id"]: r for r in wrong_records})
    expect(failures, status == "missed" and candidate.get("conflict_filtered") is True
           and candidate.get("metadata_conflicts") == ["doi"],
           "title-only match overrode a different DOI or hid the rejection evidence")

    raw_refs = [
        {"ref_id": "d1", "title": "Different DOI work", "authors": ["A"], "year": 2020,
         "doi": "10.1000/d1"},
        {"ref_id": "d2", "title": "Different DOI work", "authors": ["A"], "year": 2020,
         "doi": "10.1000/d2"},
        {"ref_id": "bridge", "title": "Different DOI work", "authors": ["A"], "year": 2020},
        {"ref_id": "g1", "title": "Retraction duplicate", "authors": ["G"], "year": 2021,
         "doi": "10.1000/group"},
        {"ref_id": "g2", "title": "Retraction duplicate", "authors": ["G"], "year": 2021,
         "doi": "10.1000/group", "status": "retracted"},
    ]
    refs = [engine.normalize_reference(raw, i) for i, raw in enumerate(raw_refs)]
    unique, groups = engine.dedup_references(refs)
    by_id = {r["ref_id"]: r for r in unique}
    expect(failures, "d1" in by_id and "d2" in by_id,
           "different DOIs were deduplicated through a similar-title/title-only bridge")
    retracted_groups = [g for g in groups if g.get("retracted")]
    expect(failures, len(retracted_groups) == 1
           and retracted_groups[0].get("retracted_member_ids") == ["g2"]
           and by_id.get("g1", {}).get("is_retracted") is True,
           "duplicate group lost its retracted-member marker")
    nested, _ = engine.extract_reference_source({"reference_set": {"references": [
        "Bare title one", {"ref_id": "obj", "title": "Object title two"}
    ]}})
    expect(failures, len(nested) == 2 and nested[0].get("title") == "Bare title one",
           "nested reference_set.references title strings were dropped")


def regression_attribution_and_supplemental(failures):
    failed_case = {"retrieval": {"sources": [
        {"name": "crossref", "success": False, "records": []}
    ]}}
    units, sources = engine.extract_retrieval(failed_case)
    rows = engine.source_status_rows(units, sources)
    ref = engine.normalize_reference({"ref_id": "sf", "title": "Source failure",
                                      "source_db": "crossref"}, 0)
    miss = engine.attribute_miss(ref, units, rows, None)
    expect(failures, miss["category"] == "source_unavailable" and miss["source"] == "crossref",
           "source_unavailable requires query text")

    field_ref = engine.normalize_reference({
        "ref_id": "field", "title": "alpha beta gamma delta",
        "abstract": "alpha beta omega one two three four five six"
    }, 0)
    field_unit = engine.make_unit({
        "query_id": "field-q", "query": "alpha beta omega one two three four five six",
        "field": "title", "status": "empty"
    }, [], "main")
    field_miss = engine.attribute_miss(field_ref, [field_unit], [], None)
    expect(failures, field_miss["category"] == "field_restriction",
           "field_restriction did not use query_in_title")

    ref = engine.normalize_reference({"ref_id": "one", "title": "Only reference",
                                      "authors": ["A"], "year": 2020}, 0)
    later_record = {"id": "later", "title": "Only reference", "authors": ["A"], "year": 2020}
    sup_units = [
        engine.make_unit({"query_id": "empty", "query": "none", "round": 1, "status": "ok"},
                         [], "supplemental"),
        engine.make_unit({"query_id": "later", "query": "Only reference", "round": 2,
                          "status": "ok"}, [later_record], "supplemental"),
    ]
    records = engine.build_retrieval_records(sup_units)
    sup = engine.evaluate_supplemental([ref], sup_units, [], {r["record_id"]: r for r in records})
    expect(failures, sup["stop_rule"]["reason"] == "no_new_hits"
           and sup["stop_rule"]["at_round"] == 1,
           "supplemental [0,1] stop rule did not stop at the first empty successful round")
    expect(failures, sup["coverage_at_stop"] == 0.0 and sup["full_log"]["coverage_after"] == 1.0
           and sup["coverage_after"] == 1.0,
           "coverage_at_stop and full_log coverage were conflated")
    expect(failures, sup["stop_rule"].get("stop_condition_met") is True
           and sup["stop_rule"].get("saturated") is None
           and sup["stop_rule"].get("saturation_status") == "not_established_from_supplied_log",
           "a zero-gain stopping rule overclaimed exhaustive saturation")
    expect(failures, all(0 <= row["marginal_gain"] <= 1 for row in sup["per_round"]),
           "supplemental marginal gains are not coverage fractions in [0,1]")

    failed_units = [
        engine.make_unit({"query_id": "failed", "query": "", "round": 1,
                          "status": "timeout", "error": "timed out"}, [], "supplemental"),
        engine.make_unit({"query_id": "later", "query": "Only reference", "round": 2,
                          "status": "ok"}, [later_record], "supplemental"),
    ]
    records = engine.build_retrieval_records(failed_units)
    failed_sup = engine.evaluate_supplemental([ref], failed_units, [],
                                               {r["record_id"]: r for r in records})
    expect(failures, failed_sup["stop_rule"]["decision"] != "stop"
           and failed_sup["stop_rule"]["ignored_failed_rounds"] == [1],
           "failed supplemental round was treated as saturation")

    many_refs = [engine.normalize_reference({
        "ref_id": f"r{i}", "title": f"Unique paper {i}", "authors": ["A"], "year": 2020,
        "doi": f"10.1000/{i}"
    }, i) for i in range(150)]
    threshold_unit = engine.make_unit({"query_id": "small", "query": "small", "round": 1,
                                       "status": "ok"}, [{
        "id": "small", "title": "Unique paper 140", "authors": ["A"], "year": 2020,
        "doi": "10.1000/140"
    }], "supplemental")
    records = engine.build_retrieval_records([threshold_unit])
    threshold = engine.evaluate_supplemental(
        many_refs, [threshold_unit], [f"r{i}" for i in range(140)],
        {r["record_id"]: r for r in records})
    expect(failures, threshold["stop_rule"]["reason"] == "below_threshold"
           and threshold["per_round"][0]["marginal_gain"] == 0.0067
           and threshold["stop_rule"].get("stop_condition_met") is True
           and threshold["stop_rule"].get("saturated") is None,
           "below_threshold stop used the wrong units or claimed proven saturation")

    # Compatibility with the best-scoring stop rule: a small first round does not
    # trigger below_threshold when later rounds lift full-log gain above 0.01.
    later_threshold_unit = engine.make_unit({"query_id": "larger", "query": "larger", "round": 2,
                                              "status": "ok"}, [{
        "id": f"large-{i}", "title": f"Unique paper {i}", "authors": ["A"], "year": 2020,
        "doi": f"10.1000/{i}"
    } for i in range(141, 144)], "supplemental")
    multi_units = [threshold_unit, later_threshold_unit]
    multi_records = engine.build_retrieval_records(multi_units)
    multi_threshold = engine.evaluate_supplemental(
        many_refs, multi_units, [f"r{i}" for i in range(140)],
        {r["record_id"]: r for r in multi_records})
    expect(failures, multi_threshold["stop_rule"]["decision"] == "end_of_log"
           and multi_threshold["absolute_gain"] == 0.0267
           and multi_threshold["coverage_at_stop"] == multi_threshold["coverage_after"],
           "an isolated low-gain round changed the legacy full-log threshold decision")

    empty_sup = engine.evaluate_supplemental([], sup_units[:1], [], {})
    expect(failures, empty_sup["coverage_before"] is None and empty_sup["coverage_after"] is None
           and empty_sup["coverage_at_stop"] is None
           and empty_sup["stop_rule"]["decision"] == "end_of_log",
           "empty supplemental denominator crashed or produced a false saturation claim")


def regression_metadata_contract_raw_validation(failures, tmp):
    case = {
        "case_id": "synthetic-metadata-contract-audit",
        "reference_set": {"references": [
            {"ref_id": "d1", "title": "Shared Work", "authors": ["Alice One"],
             "year": 2020, "doi": "10.1000/shared", "source_db": "crossref"},
            {"ref_id": "d2", "title": "Shared Work.", "authors": ["Alice One", "Bob Two"],
             "year": 2020, "doi": "10.1000/shared", "pmid": "12345678",
             "abstract": "Metadata supplied only by the duplicate.", "venue": "Merged Venue",
             "source_db": "pubmed", "ref_source": "synthetic guideline"},
            {"ref_id": "u1", "authors": ["Metadata Missing"], "year": 2021},
        ]},
        "retrieval": {"queries": [{
            "query_id": "q1", "query": "Shared Work", "source": "test",
            "records": [
                {"id": "rec1", "title": "Shared Work", "authors": ["Alice One", "Bob Two"],
                 "year": 2020, "doi": "10.1000/shared"},
                {"id": "other", "title": "Other Work", "authors": ["Other Author"],
                 "year": 2020, "doi": "10.1000/other"},
            ],
        }]},
        "output_contract": {
            "type": "object",
            "required": ["records", "match", "record_count", "unmatchable_references"],
            "properties": {
                "records": {"type": "array"},
                "match": {"type": "array"},
                "record_count": {"type": "integer"},
                "unmatchable_references": {"type": "array"},
            },
        },
    }
    case_path = tmp / "metadata_contract.json"
    case_path.write_text(json.dumps(case, ensure_ascii=False), encoding="utf-8")
    out = tmp / "metadata_contract"
    code, stdout, stderr = run([sys.executable, str(RUN), "--input", str(case_path),
                                "--task", str(tmp / "none.md"), "--out", str(out)])
    if code != 0:
        expect(failures, False, f"metadata/contract regression run failed: {stderr or stdout}")
        return
    result = load(out / "result.json")
    refs = {r["ref_id"]: r for r in result["references"]}
    merged = refs.get("d1", {})
    expect(failures, result["counts"].get("reference_unique") == 2
           and result["counts"].get("reference_duplicates") == 1,
           "DOI duplicate was not merged in metadata regression")
    expect(failures, merged.get("abstract") == "Metadata supplied only by the duplicate."
           and merged.get("pmid") == "12345678" and merged.get("venue") == "Merged Venue"
           and merged.get("authors") == ["Alice One", "Bob Two"],
           "duplicate complementary metadata/authors were not merged")
    expect(failures, merged.get("source_db") == "crossref"
           and merged.get("source_dbs") == ["crossref", "pubmed"]
           and merged.get("metadata_merged_from", {}).get("abstract") == ["d2"],
           "duplicate representative was overwritten or merge provenance was lost")
    groups = result["reference_set"].get("duplicate_groups", [])
    expect(failures, len(groups) == 1 and groups[0].get("merged_from", {}).get("pmid") == ["d2"]
           and any(v.get("field") == "source_db" for v in groups[0].get("metadata_variants", [])),
           "duplicate group lacks merge evidence or source variants")
    expect(failures, refs.get("u1", {}).get("status") == "unmatchable"
           and result.get("missed") == [] and result.get("baseline_missed") == []
           and result.get("eligible_missed") == ["u1"]
           and result.get("baseline_eligible_missed") == ["u1"]
           and result["coverage"].get("missed_count") == 0
           and result["coverage"].get("eligible_missed_count") == 1
           and result["coverage"].get("baseline_missed_count") == 0
           and result["coverage"].get("baseline_eligible_missed_count") == 1
           and result["coverage"].get("matchable_missed_count") == 0
           and result["coverage"].get("denominator_eligible") == 2
           and result["coverage"].get("denominator_matchable") == 1,
           "eligible unmatchable row is absent or legacy matchable-only fields changed scope")
    misses = result.get("miss_analysis", [])
    expect(failures, len(misses) == 1 and misses[0].get("ref_id") == "u1"
           and misses[0].get("category") == "unmatchable_reference"
           and misses[0].get("omission_scope") == "eligible_unmatchable",
           "eligible unmatchable row lacks explicit miss_analysis evidence")
    expect(failures, result.get("records") == result["retrieval"].get("records_index")
           and result.get("match") == result.get("references")
           and result.get("record_count") == 2 and result.get("unmatchable_references") == ["u1"],
           "explicit records/match contract aliases have wrong content")
    expect(failures, isinstance(result.get("records"), list)
           and isinstance(result.get("match"), list)
           and isinstance(result.get("record_count"), int)
           and not result["contract_compliance"].get("type_errors")
           and result["contract_compliance"].get("filled", {}).get("records") == "retrieval.records_index"
           and result["contract_compliance"].get("filled", {}).get("match") == "references",
           "contract declared types or explicit mapping provenance are wrong")
    object_result = {"references": copy.deepcopy(result["references"]),
                     "retrieval": copy.deepcopy(result["retrieval"])}
    _contract, object_compliance = engine.apply_contract({"properties": {
        "records": {"type": "object"}, "match": {"type": "object"}}}, object_result)
    expect(failures, isinstance(object_result.get("records"), dict)
           and set(object_result["records"]) == {"m:rec1", "m:other"}
           and isinstance(object_result.get("match"), dict)
           and set(object_result["match"]) == {"d1", "u1"}
           and not object_compliance.get("type_errors"),
           "declared object type did not produce ID-keyed records/match mappings")
    schema_result = {"case_id": "schema", "status": "ok", "coverage": {}, "references": [],
                     "retrieval": {"records_index": [], "records": 0}}
    schema_contract = {
        "$schema": "https://json-schema.org/draft/2020-12/schema", "type": "object",
        "title": "Coverage result", "description": "annotation", "additionalProperties": False,
        "required": ["records", "required_unknown"],
        "properties": {"records": {"type": "array"}, "required_unknown": {"type": "string"},
                       "optional_unknown": {"type": "string"}},
    }
    _echo, schema_compliance = engine.apply_contract(schema_contract, schema_result)
    expect(failures, schema_result.get("records") == []
           and not any(key in schema_result for key in
                       ("$schema", "type", "title", "description", "additionalProperties"))
           and schema_compliance.get("required_unmapped") == ["required_unknown"]
           and "optional_unknown" in schema_compliance.get("unmapped", []),
           "JSON Schema annotations became fields or required/optional unmapped fields were conflated")
    expect(failures, engine.coerce_contract_type("2.0", "integer") == (2, True)
           and engine.coerce_contract_type("2.5", "integer")[1] is False,
           "safe integral numeric-string adaptation is broken or rounded a non-integer")
    unknown_keys = ["unknown", "white", "foundation", "commission", "resource",
                    "background", "showcase"]
    unknown_result = {"case_id": "c", "status": "ok", "coverage": {}, "references": [],
                      "reference_set": {}, "miss_analysis": [], "supplemental_search": {},
                      "sources": []}
    _echo, unknown_compliance = engine.apply_contract(
        {key: "string" for key in unknown_keys}, unknown_result)
    expect(failures, set(unknown_compliance.get("unmapped", [])) == set(unknown_keys)
           and not unknown_compliance.get("filled")
           and all(unknown_result.get(key) is None for key in unknown_keys),
           "substring aliases invented meanings for unknown contract fields")
    code, stdout, stderr = run([sys.executable, str(VALIDATE), "--input", str(case_path),
                                "--result", str(out / "result.json")])
    expect(failures, code == 0 and not json.loads(stdout).get("errors"),
           f"metadata/contract valid result was rejected: {stderr or stdout}")

    def reject(name, mutate, needle):
        bad = copy.deepcopy(result)
        mutate(bad)
        path = tmp / f"{name}.json"
        path.write_text(json.dumps(bad, ensure_ascii=False), encoding="utf-8")
        code, stdout, stderr = run([sys.executable, str(VALIDATE), "--input", str(case_path),
                                    "--result", str(path)])
        expect(failures, code != 0 and needle in (stdout + stderr),
               f"validator accepted {name} or omitted expected error {needle}")

    def inject_record(bad):
        fake = {"record_id": "m:invented", "title": "Invented", "doi": "10.1000/fake",
                "pmid": "", "arxiv_id": "", "year": 2020, "source": "test",
                "query_id": "q1", "phase": "main"}
        bad["retrieval"]["records_index"].append(fake)
        bad["records"] = copy.deepcopy(bad["retrieval"]["records_index"])

    def unrelated_match(bad):
        row = next(r for r in bad["references"] if r["ref_id"] == "d1")
        row["matched_record_ids"] = ["m:other"]
        bad["match"] = copy.deepcopy(bad["references"])

    reject("invented_raw_record", inject_record, "records_index raw-input mismatch")
    reject("unrelated_raw_match", unrelated_match, "matched_record_ids does not match raw-input matching")
    reject("wrong_records_type", lambda bad: bad.__setitem__("records", {}),
           "contract field records must be array")
    reject("dropped_unmatchable_omission", lambda bad: bad.__setitem__("eligible_missed", []),
           "eligible_missed mismatch")


def regression_phase_failure_and_validator(failures, tmp):
    """Baseline/source scopes and JSON Schema must survive end-to-end validation."""
    case = {
        "case_id": "synthetic-phase-failure-schema",
        "reference_set": [{"ref_id": "known", "title": "needle", "authors": ["A"],
                           "year": 2020, "source_db": "pubmed"}],
        "retrieval": {"queries": [{"query_id": "main", "query": "needle",
                                    "source": "crossref", "records": []}]},
        "supplemental_queries": [{"query_id": "sup", "query": "", "source": "pubmed",
                                   "status": "timeout", "error": "timed out", "records": []}],
        "output_contract": {
            "$schema": "https://json-schema.org/draft/2020-12/schema", "type": "object",
            "title": "Annotation, not an output key", "description": "schema metadata",
            "additionalProperties": False,
            "required": ["records", "missed", "eligible_missed"],
            "properties": {"records": {"type": "array"}, "missed": {"type": "array"},
                           "eligible_missed": {"type": "array"}},
        },
    }
    case_path = tmp / "phase_failure_schema.json"
    case_path.write_text(json.dumps(case, ensure_ascii=False), encoding="utf-8")
    out = tmp / "phase_failure_schema"
    code, stdout, stderr = run([sys.executable, str(RUN), "--input", str(case_path),
                                "--task", str(tmp / "none.md"), "--out", str(out)])
    if code != 0:
        expect(failures, False, f"phase/source regression run failed: {stderr or stdout}")
        return
    result = load(out / "result.json")
    expect(failures, result.get("missed") == ["known"]
           and result.get("eligible_missed") == ["known"]
           and result["miss_analysis"][0].get("category") == "source_gap"
           and result["miss_analysis"][0].get("source") == "pubmed",
           "supplemental-only failure contaminated baseline source_unavailable attribution")
    expect(failures, result["supplemental_search"]["stop_rule"].get("decision") == "end_of_log"
           and result["supplemental_search"]["stop_rule"].get("saturated") is None
           and result["supplemental_search"]["stop_rule"].get("ignored_failed_rounds") == [1],
           "failed supplemental-only round triggered a false stop/saturation claim")
    expect(failures, result.get("records") == [] and result.get("missed") == ["known"]
           and result.get("eligible_missed") == ["known"]
           and not any(key in result for key in ("title", "description", "additionalProperties")),
           "end-to-end JSON Schema adaptation produced phantom fields or wrong aliases")
    result_path = out / "result.json"
    code, stdout, stderr = run([sys.executable, str(VALIDATE), "--input", str(case_path),
                                "--result", str(result_path)])
    expect(failures, code == 0 and not json.loads(stdout).get("errors"),
           f"phase/source/schema valid result was rejected: {stderr or stdout}")

    def reject(name, mutate, needle):
        bad = copy.deepcopy(result)
        mutate(bad)
        path = tmp / f"phase_{name}.json"
        path.write_text(json.dumps(bad, ensure_ascii=False), encoding="utf-8")
        code, stdout, stderr = run([sys.executable, str(VALIDATE), "--input", str(case_path),
                                    "--result", str(path)])
        expect(failures, code != 0 and needle in (stdout + stderr),
               f"validator accepted {name} or omitted expected error {needle}")

    reject("miss_source", lambda bad: bad["miss_analysis"][0].__setitem__("source", "crossref"),
           "miss source differs")
    reject("source_status", lambda bad: bad["retrieval"]["source_status"].__setitem__(
        1, {**bad["retrieval"]["source_status"][1], "status": "ok", "error": ""}),
           "source_status differs")
    reject("saturation", lambda bad: bad["supplemental_search"]["stop_rule"].__setitem__(
        "saturated", True), "supplemental_search.stop_rule differs")


def main():
    failures = []
    regression_api_and_matching(failures)
    regression_attribution_and_supplemental(failures)
    tmp = Path(tempfile.mkdtemp(prefix="coverage-selftest-"))
    regression_metadata_contract_raw_validation(failures, tmp)
    regression_phase_failure_and_validator(failures, tmp)
    out1, out2 = tmp / "run1", tmp / "run2"

    code, stdout, stderr = run([sys.executable, str(RUN), "--input", str(CASE),
                                "--task", str(tmp / "none.md"), "--out", str(out1)])
    if code != 0:
        print("SELF-TEST FAIL")
        print(" - run.py failed:", stderr or stdout)
        return 1
    result = load(out1 / "result.json")
    counts = result.get("counts", {})
    cov = result.get("coverage", {})

    if result.get("status") != "partial":
        failures.append(f"status {result.get('status')} != partial (scopus timeout)")
    expected = {"reference_total_raw": 9, "reference_unique": 8, "reference_duplicates": 1,
                "reference_ineligible": 1, "reference_eligible": 7, "reference_matchable": 7,
                "reference_hits": 7, "reference_missed": 0, "reference_missed_baseline": 4,
                "reference_resolved_by_supplemental": 4}
    for key, value in expected.items():
        if counts.get(key) != value:
            failures.append(f"counts.{key}={counts.get(key)} != {value}")
    if cov.get("baseline_coverage_matchable") != 0.4286:
        failures.append(f"baseline coverage {cov.get('baseline_coverage_matchable')} != 0.4286")
    if cov.get("coverage_matchable") != 1.0:
        failures.append(f"final coverage {cov.get('coverage_matchable')} != 1.0")
    if cov.get("denominator_retrieval_dependent") is not False:
        failures.append("denominator is marked retrieval-dependent")
    if "reference set" not in (cov.get("denominator_origin") or "").lower():
        failures.append("denominator origin does not name the frozen reference set")

    cats = result.get("miss_categories", {})
    for category in ("query_term_gap", "time_window_gap", "source_gap", "field_restriction"):
        if cats.get(category) != 1:
            failures.append(f"miss category {category}={cats.get(category)} != 1")
    misses = {m["ref_id"]: m for m in result.get("miss_analysis", [])}
    checks = {
        "r4": ("query_term_gap", "q3"),
        "r5": ("time_window_gap", "q4"),
        "r6": ("source_gap", "q4"),
        "r7": ("field_restriction", "q3"),
    }
    for rid, (category, query_id) in checks.items():
        miss = misses.get(rid)
        if not miss:
            failures.append(f"{rid} has no miss analysis")
            continue
        if miss["category"] != category:
            failures.append(f"{rid} category {miss['category']} != {category}")
        if miss["query_id"] != query_id:
            failures.append(f"{rid} query {miss['query_id']} != {query_id}")
        if not miss.get("evidence"):
            failures.append(f"{rid} miss has no evidence")
    if not misses.get("r5", {}).get("time_window"):
        failures.append("time_window_gap does not carry a window")
    if misses.get("r6", {}).get("source") != "embase":
        failures.append("source_gap does not name embase")

    refs = {r["ref_id"]: r for r in result.get("references", [])}
    if refs.get("r8", {}).get("status") != "ineligible":
        failures.append("r8 (retracted) was not excluded from the denominator")
    if "r1dup" in refs:
        failures.append("duplicate reference r1dup was not merged")
    if refs.get("r1", {}).get("matched_record_ids") != ["m:cr-1"]:
        failures.append("non-conflicting record id lost the legacy output format")

    sup = result.get("supplemental_search", {})
    if not sup.get("performed"):
        failures.append("supplemental search was not recognised")
    else:
        if sup.get("denominator_fixed") is not True or sup.get("denominator") != 7:
            failures.append("supplemental search does not use the fixed denominator 7")
        if sup.get("coverage_before") != 0.4286 or sup.get("coverage_after") != 1.0:
            failures.append("supplemental before/after coverage is wrong")
        if sup.get("absolute_gain") != 0.5714:
            failures.append(f"absolute gain {sup.get('absolute_gain')} != 0.5714")
        if sup.get("new_hit_count") != 4:
            failures.append("supplemental new_hit_count != 4")
        if len(sup.get("per_query", [])) != 5:
            failures.append("supplemental per-query log incomplete")
        rounds = sup.get("per_round", [])
        if [r["new_hit_count"] for r in rounds] != [3, 1, 0]:
            failures.append(f"per-round gains {[r['new_hit_count'] for r in rounds]} != [3, 1, 0]")
        stop = sup.get("stop_rule", {})
        if stop.get("reason") != "no_new_hits" or stop.get("at_round") != 3:
            failures.append(f"stop rule {stop} is not no_new_hits at round 3")

    contract = load(CASE).get("output_contract")
    if result.get("output_contract") != contract:
        failures.append("output_contract was not preserved verbatim")
    if result.get("notes") != result.get("summary"):
        failures.append("contract alias 'notes' was not filled")

    code, stdout, stderr = run([sys.executable, str(VALIDATE), "--input", str(CASE),
                                "--result", str(out1 / "result.json")])
    if code != 0:
        failures.append(f"validate.py failed: {stderr or stdout}")
    else:
        report = json.loads(stdout)
        if report.get("errors"):
            failures.append(f"validator errors: {report['errors']}")

    # Structurally plausible but false results must not pass validation.
    bad_ratio = copy.deepcopy(result)
    bad_ratio["coverage"]["coverage_matchable"] = 0.5
    bad_ratio_path = tmp / "bad_ratio.json"
    bad_ratio_path.write_text(json.dumps(bad_ratio, ensure_ascii=False), encoding="utf-8")
    code, stdout, stderr = run([sys.executable, str(VALIDATE), "--input", str(CASE),
                                "--result", str(bad_ratio_path)])
    if code == 0 or "coverage_matchable" not in stdout:
        failures.append("validator accepted an incorrect coverage_matchable ratio")

    empty_ids = copy.deepcopy(result)
    hit_row = next(r for r in empty_ids["references"] if r["status"] == "hit")
    hit_row["matched_record_ids"] = []
    empty_ids_path = tmp / "empty_matched_ids.json"
    empty_ids_path.write_text(json.dumps(empty_ids, ensure_ascii=False), encoding="utf-8")
    code, stdout, stderr = run([sys.executable, str(VALIDATE), "--input", str(CASE),
                                "--result", str(empty_ids_path)])
    if code == 0 or "matched_record_ids" not in stdout:
        failures.append("validator accepted a hit with empty matched_record_ids")

    # Determinism
    code, stdout, stderr = run([sys.executable, str(RUN), "--input", str(CASE),
                                "--task", str(tmp / "none.md"), "--out", str(out2)])
    if code != 0:
        failures.append(f"second run failed: {stderr or stdout}")
    else:
        result2 = load(out2 / "result.json")
        sig1 = [(r["ref_id"], r["status"], r.get("match_method"), r.get("miss_category"))
                for r in result["references"]]
        sig2 = [(r["ref_id"], r["status"], r.get("match_method"), r.get("miss_category"))
                for r in result2["references"]]
        if sig1 != sig2:
            failures.append("reference matching is not deterministic across runs")

    # The denominator must stay frozen when retrieval is removed: 7, not 0.
    no_retrieval = copy.deepcopy(load(CASE))
    no_retrieval["case_id"] = "synthetic-coverage-no-retrieval"
    no_retrieval.pop("retrieval", None)
    no_retrieval.pop("supplemental_queries", None)
    nr_path = tmp / "no_retrieval.json"
    nr_path.write_text(json.dumps(no_retrieval, ensure_ascii=False), encoding="utf-8")
    out3 = tmp / "no_retrieval"
    code, stdout, stderr = run([sys.executable, str(RUN), "--input", str(nr_path),
                                "--task", str(tmp / "none.md"), "--out", str(out3)])
    if code != 0:
        failures.append(f"no-retrieval run failed: {stderr or stdout}")
    else:
        nr = load(out3 / "result.json")
        if nr["coverage"]["denominator_matchable"] != 7:
            failures.append("denominator changed when retrieval was removed")
        if nr["coverage"]["numerator"] != 0:
            failures.append("no-retrieval run reports hits")
        if nr["coverage"]["coverage_matchable"] != 0.0:
            failures.append("no-retrieval coverage is not 0.0")
        if nr["supplemental_search"].get("marginal_gain") is not None:
            failures.append("no-retrieval run claims marginal gain")

    # Without supplemental queries, no gain is claimed and four misses remain.
    no_sup = copy.deepcopy(load(CASE))
    no_sup["case_id"] = "synthetic-coverage-no-supplemental"
    no_sup.pop("supplemental_queries", None)
    ns_path = tmp / "no_sup.json"
    ns_path.write_text(json.dumps(no_sup, ensure_ascii=False), encoding="utf-8")
    out4 = tmp / "no_sup"
    code, stdout, stderr = run([sys.executable, str(RUN), "--input", str(ns_path),
                                "--task", str(tmp / "none.md"), "--out", str(out4)])
    if code != 0:
        failures.append(f"no-supplemental run failed: {stderr or stdout}")
    else:
        ns = load(out4 / "result.json")
        if ns["coverage"]["numerator"] != 3 or ns["coverage"]["missed_count"] != 4:
            failures.append("no-supplemental coverage should be 3 hits / 4 misses")
        if ns["supplemental_search"].get("performed") is not False:
            failures.append("no-supplemental run claims a supplemental search")
        if ns["supplemental_search"].get("marginal_gain") is not None:
            failures.append("no-supplemental run claims marginal gain")

    # Empty and missing cases
    empty_path = tmp / "empty.json"
    empty_path.write_text(json.dumps({"case_id": "synthetic-coverage-empty",
                                      "reference_set": [], "retrieval": {"records": []},
                                      "supplemental_queries": [{"query_id": "empty-sup",
                                                                "query": "none", "records": []}]}),
                          encoding="utf-8")
    out5 = tmp / "empty"
    code, stdout, stderr = run([sys.executable, str(RUN), "--input", str(empty_path),
                                "--task", str(tmp / "none.md"), "--out", str(out5)])
    if code != 0:
        failures.append(f"empty run failed: {stderr or stdout}")
    else:
        empty_result = load(out5 / "result.json")
        if empty_result["status"] != "empty":
            failures.append("empty reference set did not produce status empty")
        empty_sup = empty_result.get("supplemental_search", {})
        if (empty_sup.get("coverage_after") is not None or empty_sup.get("coverage_at_stop") is not None
                or empty_sup.get("stop_rule", {}).get("decision") != "end_of_log"):
            failures.append("empty-denominator supplemental output has non-null coverage or false saturation")
        code, stdout, stderr = run([sys.executable, str(VALIDATE), "--input", str(empty_path),
                                    "--result", str(out5 / "result.json")])
        if code != 0:
            failures.append(f"empty-denominator result failed validation: {stderr or stdout}")

    opaque_path = tmp / "opaque.json"
    opaque_path.write_text(json.dumps({
        "case_id": "synthetic-opaque-response",
        "reference_set": {"references": ["Known title"]},
        "retrieval": {"query_id": "opaque-e2e", "response": {"unknown": {"payload": "nonempty"}}},
    }, ensure_ascii=False), encoding="utf-8")
    opaque_out = tmp / "opaque"
    code, stdout, stderr = run([sys.executable, str(RUN), "--input", str(opaque_path),
                                "--task", str(tmp / "none.md"), "--out", str(opaque_out)])
    if code != 0:
        failures.append(f"opaque-response run failed: {stderr or stdout}")
    else:
        opaque_result = load(opaque_out / "result.json")
        opaque_units = opaque_result.get("retrieval", {}).get("units", [])
        if (opaque_result.get("status") != "partial" or len(opaque_units) != 1
                or opaque_units[0].get("status") != "unparsed"
                or opaque_units[0].get("records") != 0):
            failures.append("nonempty opaque response did not produce unparsed/partial end to end")

    out6 = tmp / "missing"
    code, stdout, stderr = run([sys.executable, str(RUN), "--input", str(tmp / "absent.json"),
                                "--task", str(tmp / "none.md"), "--out", str(out6)])
    if code != 0:
        failures.append(f"missing-case run failed: {stderr or stdout}")
    else:
        if load(out6 / "result.json")["status"] != "error":
            failures.append("missing case did not produce status error")

    print("SELF-TEST", "PASS" if not failures else "FAIL")
    for item in failures:
        print(" -", item)
    print("artifacts:", tmp)
    return 0 if not failures else 1


if __name__ == "__main__":
    sys.exit(main())
