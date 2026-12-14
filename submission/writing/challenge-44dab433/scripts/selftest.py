#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Synthetic end-to-end regression tests for the defensive-language editor."""

from __future__ import annotations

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
TASK = ROOT / "examples" / "none.md"
sys.path.insert(0, str(ROOT / "scripts"))
import run as engine  # noqa: E402


def call(cmd):
    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8",
                       errors="replace", env=env)
    return p.returncode, p.stdout or "", p.stderr or ""


def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def main():
    failures = []
    tmp = Path(tempfile.mkdtemp(prefix="defensive-edit-selftest-"))
    mini = json.loads(CASE.read_text(encoding="utf-8"))

    def run_case(name, case, task_text=None, validate=True, edits=None):
        case_dir = tmp / name / "input"
        case_dir.mkdir(parents=True, exist_ok=True)
        case_path = case_dir / "case.json"
        case_path.write_text(json.dumps(case, ensure_ascii=False, indent=2), encoding="utf-8")
        if task_text is None:
            task_path = TASK
        else:
            task_path = case_dir / "task.md"
            task_path.write_text(task_text, encoding="utf-8", newline="")
        out = tmp / name / "out"
        command = [
            sys.executable, "-B", str(RUN), "--input", str(case_path),
            "--task", str(task_path), "--out", str(out), "--work", str(tmp / name / "work"),
        ]
        edits_path = None
        if edits is not None:
            edits_path = tmp / name / "agent-edit.md"
            with edits_path.open("w", encoding="utf-8", newline="") as handle:
                handle.write(edits)
            command.extend(["--edits", str(edits_path)])
        code, stdout, stderr = call(command)
        if code != 0:
            failures.append(f"{name}: run.py failed: {stderr[-800:] or stdout[-800:]}")
            return {"code": code, "out": out, "case_path": case_path, "task_path": task_path}
        result = load(out / "result.json")
        revised_path = out / "revised.md"
        if revised_path.exists():
            with revised_path.open("r", encoding="utf-8", newline="") as handle:
                text = handle.read()
        else:
            text = None
        payload = {"code": code, "out": out, "case_path": case_path, "task_path": task_path,
                   "edits_path": edits_path, "result": result, "text": text}
        if validate:
            vcode, vstdout, vstderr = call([
                sys.executable, "-B", str(VALIDATE), "--input", str(case_path),
                "--task", str(task_path), "--result", str(out / "result.json"),
                "--report", str(out / "validation.json"),
            ])
            payload.update({"validation_code": vcode, "validation_stdout": vstdout,
                            "validation_stderr": vstderr})
            if vcode != 0:
                failures.append(f"{name}: validate.py failed: {vstdout[-1400:] or vstderr[-800:]}")
        return payload

    # Bundled mini example: the historical observable contract remains intact.
    first = run_case("mini", mini)
    if "result" in first:
        result = first["result"]
        revised = first["text"] or ""
        if result.get("status") != "ok":
            failures.append(f"mini: expected status ok, got {result.get('status')}")
        for phrase in ("38%", "82%", "10 mg/L", "single synthetic feed", "may reduce"):
            if phrase not in revised:
                failures.append(f"mini: needed content missing: {phrase}")
        for phrase in ("It is important to note", "Several unmeasured factors",
                       "should be interpreted with caution", "Further research is needed",
                       "may potentially", "also means that natural surface water"):
            if phrase in revised:
                failures.append(f"mini: redundant content survived: {phrase}")
        counts = result.get("counts", {})
        if counts.get("keep") != 1 or counts.get("rewrite") != 1:
            failures.append(f"mini: unexpected counts: {counts}")
        if len(result.get("rationale", [])) != 7:
            failures.append(f"mini: rationale has {len(result.get('rationale', []))} rows, expected 7")
        if not result.get("fidelity", {}).get("ok"):
            failures.append("mini: fidelity report is not ok")
        if result.get("fidelity", {}).get("necessary_limitations", {}).get("retained") != 1:
            failures.append("mini: necessary limitation was not retained")
        if result.get("text") != revised or not isinstance(result.get("uncertainties"), list):
            failures.append("mini: default result.text/uncertainties contract is broken")
        if not any(row.get("material_id") == "M03" and row.get("quote")
                   for row in result.get("evidence", [])):
            failures.append("mini: material M03 id/quote was not exposed in evidence")

    # P0: no-detection means exact source return, regardless of length/language/Markdown.
    verbatim_cases = {
        "short": "OK.",
        "chinese": "这是一个不需要编辑的中文段落。",
        "markdown": "# 标题\r\n\r\n**保留** [链接](https://example.com) 与 `代码`。\r\n",
    }
    for name, source in verbatim_cases.items():
        case = {"case_id": f"synthetic-verbatim-{name}", "manuscript": source, "materials": []}
        run = run_case(f"verbatim_{name}", case)
        if "result" in run:
            if run["result"].get("text") != source:
                failures.append(f"{name}: result.text changed a no-edit manuscript")
            if run["text"] != source:
                failures.append(f"{name}: revised.md did not preserve exact text/newlines")
            if run["result"].get("diff_text"):
                failures.append(f"{name}: no-edit manuscript has a diff")

    # P0: sentence-level boilerplate must not leave "to validate" residue.
    residue = run_case("whole_sentence", {
        "case_id": "synthetic-whole-sentence-001",
        "manuscript": "Further research is needed to validate the mechanism.",
        "materials": [],
    })
    if "result" in residue:
        if residue["text"] != "" or residue["result"].get("text") != "":
            failures.append(f"whole-sentence removal left a fragment: {residue['text']!r}")
        if not (residue["out"] / "revised.md").exists():
            failures.append("whole-sentence removal did not write the empty complete revised.md")

    # P0: negative results, design boundaries and supported resource limits win
    # over generic-caution/future-work/resource removal rules.
    protected_source = (
        "No significant difference was observed, so the results should be interpreted with caution. "
        "The study used a single center; further research is needed. "
        "Due to limited resources, the analysis should be interpreted with caution."
    )
    protected = run_case("protected", {
        "case_id": "synthetic-protected-001", "manuscript": protected_source,
        "materials": [{"id": "R01", "text": "Due to limited resources, the analysis should be interpreted with caution."}],
    })
    if "result" in protected:
        if protected["text"] != protected_source:
            failures.append("a negative result/design boundary/supported resource constraint was edited")
        if protected["result"].get("status") != "ok":
            failures.append("protected statements should be retained without a review flag")
        if not any(row.get("material_id") == "R01" and row.get("quote")
                   for row in protected["result"].get("evidence", [])):
            failures.append("supported resource constraint lacks R01 evidence quote")

    # P0: no generic none/all -> "the tested" substitution; ambiguity is kept+flagged.
    universal_source = "All treatments worked in one assay, but none worked in another."
    universal = run_case("universal", {
        "case_id": "synthetic-universal-001", "manuscript": universal_source, "materials": [],
    })
    if "result" in universal:
        if universal["text"] != universal_source or "the tested" in (universal["text"] or ""):
            failures.append("universal quantifier was automatically rewritten")
        if universal["result"].get("status") != "partial" or not universal["result"].get("counts", {}).get("flag"):
            failures.append("unsafe universal rewrite was not kept and flagged")

    # P0: execute case locks and paragraph scope.  The locked and out-of-scope
    # sentences stay verbatim while an editable sentence in the same scope changes.
    locked_text = "Further research is needed to validate locked."
    outside_text = "Further research is needed to validate outside."
    scoped_source = (f"# Discussion\n\n{locked_text} Further research is needed to validate editable."
                     f"\n\n{outside_text}")
    scoped = run_case("scope_lock", {
        "case_id": "synthetic-scope-lock-001", "manuscript": scoped_source,
        "materials": [], "locked_text": [locked_text], "edit_scope": {"paragraphs": [2]},
    })
    if "result" in scoped:
        text = scoped["text"] or ""
        if locked_text not in text or outside_text not in text:
            failures.append("locked or out-of-scope text was changed")
        if "validate editable" in text:
            failures.append("authorized in-scope edit was not executed")
        if not text.startswith("# Discussion\n\n"):
            failures.append("Markdown bytes outside the edit scope changed")
        if scoped["result"].get("status") != "partial":
            failures.append("locked/out-of-scope edit attempts did not produce partial status")

    # A task scope takes precedence over a conflicting case scope and is visible.
    conflict = run_case("scope_conflict", {
        "case_id": "synthetic-scope-conflict-001",
        "manuscript": "Further research is needed to validate first.\n\nFurther research is needed to validate second.",
        "materials": [], "edit_scope": {"paragraphs": [1]},
    }, task_text="# Edit scope\nOnly edit paragraph 2.\n")
    if "result" in conflict:
        text = conflict["text"] or ""
        if "validate first" not in text or "validate second" in text:
            failures.append("conflicting task scope did not take precedence")
        if conflict["result"].get("status") != "partial" or not any(
                "different edit scopes" in item for item in conflict["result"].get("uncertainties", [])):
            failures.append("case/task scope conflict was not reported as partial")

    # Task-file locks and natural section scopes are executable inputs too.
    task_locked_text = "Further research is needed to validate task locked."
    task_lock = run_case("task_lock", {
        "case_id": "synthetic-task-lock-001", "manuscript": task_locked_text, "materials": [],
    }, task_text=f"# Locked text\n- `{task_locked_text}`\n")
    if "result" in task_lock:
        if task_lock["text"] != task_locked_text or task_lock["result"].get("status") != "partial":
            failures.append("task.md locked text was not kept and flagged")
        if any("not found verbatim" in item for item in task_lock["result"].get("uncertainties", [])):
            failures.append("task.md inline-code lock was parsed with backticks as source text")

    narrative_lock_text = "The study used a single center."
    narrative_lock = run_case("task_lock_narrative", {
        "case_id": "synthetic-task-lock-narrative-001",
        "manuscript": narrative_lock_text, "materials": [],
    }, task_text=f"# Locked text\n- Keep `{narrative_lock_text}` unchanged.\n")
    if "result" in narrative_lock:
        if narrative_lock["text"] != narrative_lock_text or narrative_lock["result"].get("status") != "ok":
            failures.append("task.md narrative around an inline-code lock changed the text or status")
        if any("not found verbatim" in item for item in narrative_lock["result"].get("uncertainties", [])):
            failures.append("task.md instructional bullet was misread as an additional literal lock")

    agent_task_lock = run_case("agent_task_lock", {
        "case_id": "synthetic-agent-task-lock-001", "manuscript": task_locked_text, "materials": [],
    }, task_text=f"# Locked text\n- `{task_locked_text}`\n", edits="")
    if "result" in agent_task_lock:
        if agent_task_lock["text"] != task_locked_text or not agent_task_lock["result"].get("edits_rejected"):
            failures.append("--edits bypassed a task.md verbatim lock")

    section_source = ("# Discussion\n\nFurther research is needed to validate section scope."
                      "\n\n# Other\n\nKeep this section byte-for-byte.")
    section = run_case("task_section", {
        "case_id": "synthetic-task-section-001", "manuscript": section_source, "materials": [],
    }, task_text="# Edit scope\nOnly edit the Discussion section.\n")
    if "result" in section:
        text = section["text"] or ""
        if "validate section scope" in text or "Keep this section byte-for-byte." not in text:
            failures.append("task.md Discussion section scope was not executed")
        if any("unrecognized edit scope" in item for item in section["result"].get("uncertainties", [])):
            failures.append("task.md section heading created a spurious scope conflict")

    # Multiset fidelity: deleting one of two identical numeric tokens is still a
    # loss, even though a set comparison would see the value in the remainder.
    duplicate_source = "Several factors in 2 batches may have contributed to the decline. The second value was 2."
    duplicate = run_case("duplicate_guard", {
        "case_id": "synthetic-duplicate-guard-001", "manuscript": duplicate_source, "materials": [],
    })
    if "result" in duplicate:
        if duplicate["text"] != duplicate_source or not duplicate["result"].get("counts", {}).get("blocked"):
            failures.append("duplicate-number deletion was not blocked by the multiset safeguard")
    direct_numbers = engine.fidelity_report("2 and 2.", "2.", [])
    direct_cites = engine.fidelity_report("[1] [1].", "[1].", [])
    if direct_numbers["numbers"]["lost"] != ["2"]:
        failures.append(f"numeric multiset delta is wrong: {direct_numbers['numbers']}")
    if direct_cites["citations"]["lost"] != ["[1]"]:
        failures.append(f"citation multiset delta is wrong: {direct_cites['citations']}")

    blocked_pair_source = (
        "Further research is needed to validate 2 mechanisms, and the treatment may potentially improve outcomes."
    )
    blocked_pair = run_case("blocked_pair_counts", {
        "case_id": "synthetic-blocked-pair-counts-001",
        "manuscript": blocked_pair_source, "materials": [],
    })
    if "result" in blocked_pair:
        result = blocked_pair["result"]
        blocked_rows = [row for row in result.get("rationale", []) if "[blocked:" in row.get("reason", "")]
        if (blocked_pair["text"] != blocked_pair_source or len(blocked_rows) != 2
                or result.get("counts", {}).get("blocked") != len(blocked_rows)
                or result.get("status") != "partial"):
            failures.append(f"blocked decision counts/status do not match rationale: {result.get('counts')}")

    # P0: --edits must describe the final response, not merely carry baseline
    # counts.  No-op/truncating/necessary-limitation-deleting candidates are
    # rejected, leaving a complete deterministic revision and truthful rows.
    agent_source = "Treatment improved outcomes. Further research is needed to validate the mechanism."
    agent_noop = run_case("agent_noop", {
        "case_id": "synthetic-agent-noop-001", "manuscript": agent_source, "materials": [],
    }, edits=agent_source)
    if "result" in agent_noop:
        result = agent_noop["result"]
        if ("Further research is needed" in (agent_noop["text"] or "")
                or "Treatment improved outcomes." not in (agent_noop["text"] or "")):
            failures.append("a no-op --edits candidate replaced the complete deterministic revision")
        if result.get("status") != "partial" or not result.get("edits_rejected"):
            failures.append("a no-op --edits candidate was not visibly rejected")
        if result.get("counts", {}).get("remove") != 1:
            failures.append("counts do not describe the retained deterministic final response")

    agent_truncated = run_case("agent_truncated", {
        "case_id": "synthetic-agent-truncated-001", "manuscript": agent_source, "materials": [],
    }, edits="")
    if "result" in agent_truncated:
        if (not agent_truncated["text"] or "Treatment improved outcomes." not in agent_truncated["text"]
                or not agent_truncated["result"].get("edits_rejected")):
            failures.append("an empty --edits candidate erased non-target findings")

    necessary_agent_source = agent_source + " The study used a single center."
    agent_necessary = run_case("agent_necessary", {
        "case_id": "synthetic-agent-necessary-001", "manuscript": necessary_agent_source, "materials": [],
    }, edits="Treatment improved outcomes.")
    if "result" in agent_necessary:
        if ("The study used a single center." not in (agent_necessary["text"] or "")
                or not agent_necessary["result"].get("edits_rejected")
                or not agent_necessary["result"].get("fidelity", {}).get("ok")):
            failures.append("--edits deleted a necessary design boundary instead of using the safe revision")

    agent_rewrite_source = ("Further research is needed to validate the mechanism. "
                            "The treatment may potentially reduce membrane life.")
    agent_rewrite_text = "The treatment might reduce membrane life."
    agent_valid = run_case("agent_valid", {
        "case_id": "synthetic-agent-valid-001", "manuscript": agent_rewrite_source, "materials": [
            {"id": "M01", "text": "The treatment might reduce membrane life."}],
    }, edits=agent_rewrite_text)
    if "result" in agent_valid:
        result = agent_valid["result"]
        if agent_valid["text"] != agent_rewrite_text or not result.get("edits_source"):
            failures.append("a safe in-target agent revision was not accepted")
        if result.get("counts", {}).get("remove") != 1 or result.get("counts", {}).get("rewrite") != 1:
            failures.append("accepted --edits counts do not match final actions")
        rewrite_rows = [row for row in result.get("rationale", []) if row.get("proposed_action") == "rewrite"]
        if (len(rewrite_rows) != 1 or rewrite_rows[0].get("action") != "rewrite"
                or rewrite_rows[0].get("replacement") != agent_rewrite_text
                or rewrite_rows[0].get("replacement_scope") != "sentence"):
            failures.append("accepted --edits rewrite lacks the complete final-response sentence")

    # End-to-end clause/multilingual/paragraph coverage: the complete response
    # aliases retain every finding while each disposable clause is removed.
    complete_source = (
        "# Discussion\n\nTreatment improved outcomes; further research is needed to validate the mechanism."
        "\n\n处理改善了结局，但结果应谨慎解读。"
        "\n\nThe exact mechanism is unclear, but further research is needed."
    )
    complete_expected = (
        "# Discussion\n\nTreatment improved outcomes.\n\n处理改善了结局。\n\n"
        "The exact mechanism is unclear."
    )
    complete = run_case("complete_multilingual_clauses", {
        "case_id": "synthetic-complete-multilingual-001",
        "manuscript": complete_source, "materials": [],
    })
    if "result" in complete:
        result = complete["result"]
        if complete["text"] != complete_expected:
            failures.append(f"complete multilingual clause revision is wrong: {complete['text']!r}")
        for key in ("text", "manuscript", "revised_manuscript", "main_result"):
            if result.get(key) != complete_expected:
                failures.append(f"complete response alias {key} is stale or truncated")
        counts = result.get("counts", {})
        action_total = sum(counts.get(key, 0) for key in
                           ("keep", "remove", "rewrite", "flag", "remove_unverified"))
        if (counts.get("issues") != 3 or action_total != 3
                or counts.get("blocked") != 0 or result.get("status") != "ok"):
            failures.append(f"complete response counts/status are inconsistent: {counts}; {result.get('status')}")
        for row in result.get("rationale", []):
            start, end = row.get("source_span_start"), row.get("source_span_end")
            if not isinstance(start, int) or complete_source[start:end] != row.get("span"):
                failures.append(f"rationale source offsets do not locate the span: {row}")

    # A complete agent edit may remove the deleted paragraph's adjacent blank
    # lines.  It must be accepted, remain complete, and pass independent audit.
    agent_paragraph_source = (
        "First finding remains.\n\nFurther research is needed to validate the mechanism."
        "\n\nLast finding remains."
    )
    agent_paragraph_text = "First finding remains.\n\nLast finding remains."
    agent_paragraph = run_case("agent_paragraph_whitespace", {
        "case_id": "synthetic-agent-paragraph-whitespace-001",
        "manuscript": agent_paragraph_source, "materials": [],
    }, edits=agent_paragraph_text)
    if "result" in agent_paragraph:
        result = agent_paragraph["result"]
        if (agent_paragraph["text"] != agent_paragraph_text
                or not result.get("edits_source") or result.get("edits_rejected")
                or result.get("counts", {}).get("remove") != 1):
            failures.append("a legal complete agent paragraph deletion was falsely rejected or miscounted")

    # Structural natural-language locks protect the selected paragraph while
    # another authorized defensive sentence is still edited.
    natural_lock = run_case("natural_paragraph_lock", {
        "case_id": "synthetic-natural-paragraph-lock-001",
        "manuscript": "Further research is needed to validate first.\n\nFurther research is needed to validate second.",
        "materials": [],
    }, task_text="Do not edit paragraph 2.\n")
    if "result" in natural_lock:
        text = natural_lock["text"] or ""
        if "validate first" in text or "validate second" not in text:
            failures.append("natural-language paragraph lock did not preserve the locked source")
        if natural_lock["result"].get("status") != "partial":
            failures.append("locked defensive target was not visibly marked partial")

    # Evidence support must come from one locatable record, not from pooling
    # generic words across unrelated records.  Quotes remain verbatim.
    cross_record = run_case("cross_record_evidence", {
        "case_id": "synthetic-cross-record-evidence-001",
        "manuscript": "Further research is needed to validate membrane transport mechanisms.",
        "materials": [
            {"id": "E01", "text": "Membrane flux was measured."},
            {"id": "E02", "text": "Transport coefficients were described."},
        ],
    })
    if "result" in cross_record:
        result = cross_record["result"]
        if cross_record["text"] != "" or result.get("counts", {}).get("remove") != 1:
            failures.append("cross-record token pooling created unsupported necessary evidence")
        for row in result.get("evidence", []):
            if row.get("supported") or not row.get("source") or not row.get("quote"):
                failures.append(f"evidence localization/support is inconsistent: {row}")

    # The validator must reject a tampered original rather than trusting result.json.
    if "result" in first:
        tampered = dict(first["result"])
        tampered["original_manuscript"] = "tampered source"
        tampered_path = first["out"] / "tampered_result.json"
        tampered_path.write_text(json.dumps(tampered, ensure_ascii=False), encoding="utf-8")
        code, stdout, stderr = call([
            sys.executable, "-B", str(VALIDATE), "--input", str(first["case_path"]),
            "--task", str(first["task_path"]), "--result", str(tampered_path),
        ])
        if code == 0 or "does not match the manuscript re-read" not in stdout:
            failures.append("validator trusted result.original_manuscript instead of the case source")

        # A truncated main_result used to pass even when text/revised.md were
        # complete.  All public full-response views must carry identical text.
        alias_tampered = json.loads(json.dumps(first["result"]))
        alias_tampered["main_result"] = "truncated"
        alias_path = first["out"] / "tampered_main_result.json"
        alias_path.write_text(json.dumps(alias_tampered, ensure_ascii=False), encoding="utf-8")
        code, stdout, stderr = call([
            sys.executable, "-B", str(VALIDATE), "--input", str(first["case_path"]),
            "--task", str(first["task_path"]), "--result", str(alias_path),
        ])
        if code == 0 or "main_result" not in stdout:
            failures.append("validator accepted a truncated final main_result")

    # Forge a superficially consistent no-op result: aliases, file bytes, diff,
    # counts and self-reported fidelity all look plausible.  Independent source
    # offsets must still catch the unapplied removal (no validator green wash).
    if "result" in agent_noop:
        forged = json.loads(json.dumps(agent_noop["result"]))
        for key in ("text", "manuscript", "revised_manuscript", "main_result"):
            forged[key] = agent_source
        forged["status"] = "ok"
        forged["diff_text"] = ""
        forged["artifacts"] = []
        forged["uncertainty"] = []
        forged["uncertainties"] = []
        forged_path = agent_noop["out"] / "forged_noop_result.json"
        forged_path.write_text(json.dumps(forged, ensure_ascii=False), encoding="utf-8")
        with (agent_noop["out"] / "revised.md").open("w", encoding="utf-8", newline="") as handle:
            handle.write(agent_source)
        code, stdout, stderr = call([
            sys.executable, "-B", str(VALIDATE), "--input", str(agent_noop["case_path"]),
            "--task", str(agent_noop["task_path"]), "--result", str(forged_path),
        ])
        if code == 0 or "leaves proposed remove target unchanged" not in stdout:
            failures.append("validator gave a green result to a no-op response with removal counts")

    # Empty and missing inputs remain honest, structured results.
    empty = run_case("empty", {"case_id": "synthetic-empty-001", "manuscript": "", "materials": []},
                     validate=False)
    if "result" in empty and empty["result"].get("status") != "empty":
        failures.append("empty manuscript status is not empty")
    out_missing = tmp / "missing" / "out"
    code, stdout, stderr = call([
        sys.executable, "-B", str(RUN), "--input", str(tmp / "missing" / "nope.json"),
        "--task", str(TASK), "--out", str(out_missing), "--work", str(tmp / "missing" / "work"),
    ])
    if code != 0:
        failures.append("missing input crashed")
    else:
        missing_result = load(out_missing / "result.json")
        if missing_result.get("status") != "error" or not isinstance(missing_result.get("uncertainties"), list):
            failures.append("missing input lacks error status/uncertainties")

    return finish(failures, tmp)


def finish(failures, tmp):
    print("SELF-TEST", "PASS" if not failures else "FAIL")
    for item in failures:
        print(" -", item)
    print("artifacts:", tmp)
    return 0 if not failures else 1


if __name__ == "__main__":
    raise SystemExit(main())
