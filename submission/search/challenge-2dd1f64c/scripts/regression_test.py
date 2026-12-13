#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Small regressions for review-found screening defects.

All inputs are synthetic and all artifacts live in fresh temporary directories.
Run with ``python -B scripts/regression_test.py``.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS))
import screen  # noqa: E402


def write_json(path: Path, value) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def read_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def run_cli(args):
    env = os.environ.copy()
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    return subprocess.run(
        [sys.executable, "-B", *map(str, args)],
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=env,
    )


def record(rid="r1", **overrides):
    value = {
        "id": rid,
        "title": "Effect of Drug X on blood pressure in adults with hypertension",
        "abstract": "Adults with hypertension received Drug X and blood pressure was assessed.",
        "authors": ["Alice Chen"],
        "year": 2024,
        "venue": "Synthetic Clinical Journal",
        "doi": "10.1000/regression.001",
        "publication_type": "journal article",
    }
    value.update(overrides)
    return value


def agent_judgment(rid="r1", **overrides):
    value = {
        "id": rid,
        "relevance": "direct",
        "label": "keep",
        "sublabel": "core_evidence",
        "confidence": 0.9,
        "facets": {
            "object": "match", "population": "match", "method": "match",
            "outcome": "match", "time": "match",
        },
        "reason_codes": ["R0"],
        "evidence": [],
        "notes": "synthetic reviewed judgment",
    }
    value.update(overrides)
    return value


class JudgmentInputRegressions(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="lit-screen-regression-")
        self.dir = Path(self.tmp.name)
        self.addCleanup(self.tmp.cleanup)
        self.case = {
            "case_id": "regression-input",
            "research_question": "Drug X blood pressure hypertension adults",
            "candidates": [record(
                "r1",
                title="Breast cancer genomic profiling",
                abstract="We profiled breast cancer samples and tumor genomics.",
                doi="10.1000/cancer.001",
            )],
        }
        self.case_path = self.dir / "case.json"
        write_json(self.case_path, self.case)

    def finalize(self, judgments: Path, name: str):
        out = self.dir / name
        proc = run_cli([
            SCRIPTS / "screen.py", "--input", self.case_path, "--task", "",
            "--out", out, "--judgments", judgments, "--stage", "finalize",
        ])
        self.assertEqual(proc.returncode, 0, proc.stderr or proc.stdout)
        return read_json(out / "result.json")

    def test_prepare_ignores_stale_and_untouched_template_is_not_agent(self):
        stale = self.dir / "stale.json"
        write_json(stale, {
            "case_id": "regression-input",
            "judgments": [agent_judgment("r1")],
        })
        out = self.dir / "prepare"
        proc = run_cli([
            SCRIPTS / "screen.py", "--input", self.case_path, "--task", "",
            "--out", out, "--judgments", stale, "--stage", "prepare",
        ])
        self.assertEqual(proc.returncode, 0, proc.stderr or proc.stdout)
        prepared = read_json(out / "result.json")
        self.assertEqual(prepared["status"], "partial")
        self.assertEqual(prepared["candidates"][0]["judged_by"], "heuristic")
        self.assertNotEqual(prepared["candidates"][0]["label"], "keep")
        self.assertTrue(prepared["judgment_input"]["ignored_for_prepare"])
        self.assertEqual(prepared["change_records"][0]["judgment_source"], "heuristic_only")

        finalized = self.finalize(out / "judgment_template.json", "untouched")
        self.assertEqual(finalized["status"], "partial")
        self.assertEqual(finalized["candidates"][0]["judged_by"], "heuristic")
        self.assertEqual(finalized["counts"]["unjudged_by_agent"], 1)
        self.assertEqual(finalized["judgment_input"]["unmodified_template_ids"], ["r1"])

    def test_case_id_mismatch_and_damaged_json_are_honest_partial(self):
        wrong = self.dir / "wrong-case.json"
        write_json(wrong, {"case_id": "another-case", "judgments": [agent_judgment("r1")]})
        rejected = self.finalize(wrong, "wrong-case")
        self.assertEqual(rejected["status"], "partial")
        self.assertEqual(rejected["judgment_input"]["status"], "rejected")
        self.assertEqual(rejected["candidates"][0]["judged_by"], "heuristic")

        damaged = self.dir / "damaged.json"
        damaged.write_text('{"case_id": "regression-input", "judgments": [', encoding="utf-8")
        partial = self.finalize(damaged, "damaged")
        self.assertEqual(partial["status"], "partial")
        self.assertEqual(partial["judgment_input"]["status"], "error")
        self.assertIn("could not read judgments JSON", " ".join(partial["uncertainty"]))
        self.assertEqual(partial["candidates"][0]["judged_by"], "heuristic")


class HeuristicAndScoringRegressions(unittest.TestCase):
    def test_explicit_exclusions_and_confidence_gate(self):
        ctx = screen.Context({
            "case_id": "exclusions",
            "research_question": "Drug X blood pressure hypertension adults",
            "exclusion_criteria": ["Reviews and editorials", "Animal or in vitro studies"],
            "exclusion_terms": ["bronchitis"],
        })
        review = screen.normalize_record(record(
            "review",
            title="Drug X for hypertension: a systematic review",
            abstract="This systematic review studied Drug X for blood pressure in adults with hypertension.",
            publication_type="systematic review",
        ), 0)
        animal = screen.normalize_record(record(
            "animal",
            title="Drug X lowers blood pressure in hypertensive rats",
            abstract="Hypertensive rats received Drug X and blood pressure was assessed.",
        ), 1)
        term = screen.normalize_record(record(
            "term",
            title="Drug X for hypertension in adults with bronchitis",
            abstract="Adults with hypertension and bronchitis received Drug X; blood pressure was assessed.",
        ), 2)
        for rec in (review, animal, term):
            judged = screen.heuristic_judgment(rec, ctx)
            self.assertEqual(judged["label"], "exclude", rec["id"])
            self.assertIn("R10", judged["reason_codes"], rec["id"])

        direct_ctx = screen.Context({"research_question": "Drug X hypertension blood pressure adults"})
        direct = screen.normalize_record(record(
            "low-confidence",
            abstract="Drug X was studied in adults.",
        ), 3)
        judged = screen.heuristic_judgment(direct, direct_ctx)
        self.assertEqual(judged["relevance"], "direct")
        self.assertLess(judged["confidence"], 0.60)
        self.assertEqual(judged["label"], "maybe")
        merged = screen.merge_judgment(direct, agent_judgment("low-confidence", confidence=0.59), direct_ctx)
        self.assertEqual(merged["label"], "maybe")
        self.assertEqual(merged["sublabel"], "insufficient_info")

    def test_review_request_changes_method_score(self):
        rec = screen.normalize_record(record(
            "review-score",
            title="Drug X for hypertension: a systematic review",
            publication_type="systematic review",
        ), 0)
        judgment = agent_judgment("review-score")
        primary_ctx = screen.Context({"research_question": "A randomized trial of Drug X"})
        review_ctx = screen.Context({"research_question": "A systematic review of Drug X"})
        primary_score = screen.compute_score(rec, judgment, primary_ctx)[1]["method"]
        review_score = screen.compute_score(rec, judgment, review_ctx)[1]["method"]
        self.assertEqual(primary_score, 0.6)
        self.assertEqual(review_score, 1.0)
        self.assertEqual(screen.heuristic_judgment(rec, review_ctx)["facets"]["method"], "match")


class VersionAndMetadataRegressions(unittest.TestCase):
    def test_title_merge_guards_and_formal_arxiv_record(self):
        title = "Identical title for two distinct synthetic research records"
        year_conflict = [
            screen.normalize_record(record("old", title=title, year=2001, doi=""), 0),
            screen.normalize_record(record("new", title=title, year=2020, doi=""), 1),
        ]
        self.assertEqual(len(screen.cluster_versions(year_conflict)), 2)
        self.assertNotEqual(year_conflict[0]["version_group"], year_conflict[1]["version_group"])

        doi_conflict = [
            screen.normalize_record(record("doi-a", title=title, doi="10.1000/a"), 0),
            screen.normalize_record(record("doi-b", title=title, doi="10.1000/b"), 1),
        ]
        clusters = screen.cluster_versions(doi_conflict)
        self.assertEqual(len(clusters), 2)
        self.assertNotEqual(doi_conflict[0]["version_group"], doi_conflict[1]["version_group"])

        # An id-less lookalike must not bridge two contradictory DOI groups.
        bridge = [
            screen.normalize_record(record("bridge-a", title=title, doi="10.1000/a"), 0),
            screen.normalize_record(record("bridge-none", title=title, doi=""), 1),
            screen.normalize_record(record("bridge-b", title=title, doi="10.1000/b"), 2),
        ]
        screen.cluster_versions(bridge)
        self.assertNotEqual(bridge[0]["version_group"], bridge[2]["version_group"])

        formal = screen.normalize_record(record(
            "formal-arxiv", arxiv_id="2401.01234", doi="10.1000/formal",
            venue="Synthetic Journal", publication_type="journal article",
        ), 0)
        preprint = screen.normalize_record(record(
            "actual-preprint", arxiv_id="2401.01234", doi="10.48550/arXiv.2401.01234",
            venue="arXiv", publication_type="preprint",
        ), 1)
        self.assertFalse(formal["is_preprint"])
        self.assertTrue(preprint["is_preprint"])

    def test_transferred_evidence_names_donor_and_validates(self):
        with tempfile.TemporaryDirectory(prefix="lit-screen-transfer-") as tmp:
            root = Path(tmp)
            canonical_raw = record(
                "canonical",
                title="A synthetic cross-version evidence transfer study",
                abstract="The published canonical abstract uses different wording and has no donor quote.",
                doi="10.1000/shared-version",
            )
            donor_raw = record(
                "preprint",
                title="A synthetic cross-version evidence transfer study",
                abstract="Unique preprint-only sentence used as the evidence quote.",
                doi="10.1000/shared-version",
                venue="medRxiv",
                publication_type="preprint",
            )
            case = {
                "case_id": "transfer-case",
                "research_question": "Drug X hypertension blood pressure adults",
                "candidates": [canonical_raw, donor_raw],
            }
            case_path = root / "case.json"
            judgments_path = root / "judgments.json"
            write_json(case_path, case)
            write_json(judgments_path, {
                "case_id": "transfer-case",
                "judgments": [agent_judgment(
                    "preprint",
                    evidence=[{"field": "abstract", "quote": "Unique preprint-only sentence used as the evidence quote."}],
                )],
            })
            result = screen.run(case_path, root / "out", None, judgments_path, "finalize")
            rows = {row["id"]: row for row in result["candidates"]}
            self.assertEqual(rows["canonical"]["judged_by"], "version_transfer")
            self.assertEqual(rows["canonical"]["evidence"][0]["source_id"], "preprint")

            report_path = root / "out" / "validation.json"
            proc = run_cli([
                SCRIPTS / "validate.py", "--input", case_path,
                "--result", root / "out" / "result.json", "--report", report_path,
            ])
            self.assertEqual(proc.returncode, 0, proc.stderr or proc.stdout)
            validation = read_json(report_path)
            self.assertEqual(validation["errors"], [])
            self.assertFalse(any("canonical" in warning for warning in validation["warnings"]))


class TieAndMissingTitleRegressions(unittest.TestCase):
    def test_noncontiguous_ties_share_one_stable_group(self):
        rows = [
            {"label": "exclude", "score": 20.0, "sublabel": "out_of_scope"},
            {"label": "exclude", "score": 20.0, "sublabel": "duplicate_version"},
            {"label": "exclude", "score": 15.0, "sublabel": "conflict"},
            {"label": "exclude", "score": 20.0, "sublabel": "out_of_scope"},
        ]
        screen.assign_tie_groups(rows)
        self.assertEqual([row["tie_group"] for row in rows], ["T01", "T01", None, "T01"])

    def test_missing_title_is_not_backfilled_from_abstract(self):
        raw = {
            "id": "missing-title",
            "abstract": "This abstract is deliberately long enough to resemble a title but must remain an abstract.",
        }
        rec = screen.normalize_record(raw, 0)
        self.assertEqual(rec["title"], "")
        self.assertIn("title", rec["metadata_missing"])
        self.assertGreater(len(rec["abstract"]), 40)

        with tempfile.TemporaryDirectory(prefix="lit-screen-missing-title-") as tmp:
            root = Path(tmp)
            case_path = root / "case.json"
            write_json(case_path, {
                "case_id": "missing-title-case",
                "research_question": "abstract title metadata",
                "candidates": [raw],
            })
            result = screen.run(case_path, root / "out", None, None, "prepare")
            self.assertEqual(result["candidates"][0]["title"], "")
            self.assertEqual(result["candidates"][0]["label"], "maybe")
            self.assertEqual(result["candidates"][0]["sublabel"], "insufficient_info")
            self.assertEqual(result["missing"]["missing_title_ids"], ["missing-title"])
            self.assertEqual(result["status"], "partial")


if __name__ == "__main__":
    unittest.main(verbosity=2)
