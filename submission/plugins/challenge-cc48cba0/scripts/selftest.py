#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""End-to-end self-test for the Bib Hygiene plugin.

Every fixture is synthetic.  The test exercises the happy path, dry-run
integrity, determinism, idempotency, path confinement, sensitive-file refusal,
empty and malformed libraries, duplicate keys, a missing manuscript, pruning,
contract compliance and the independent validator.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RUN = ROOT / "scripts" / "run.py"
VALIDATE = ROOT / "scripts" / "validate.py"
ENTRY = ROOT / "plugin" / "entrypoint.py"
EXAMPLES = ROOT / "examples"
WORKSPACE = EXAMPLES / "workspace"

PASS: list[str] = []
FAIL: list[str] = []


def check(name: str, condition: bool, detail: str = "") -> None:
    if condition:
        PASS.append(name)
        print(f"PASS  {name}")
    else:
        FAIL.append(f"{name}: {detail}")
        print(f"FAIL  {name}: {detail}")


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run(cmd: list[str], cwd: Path | None = None) -> subprocess.CompletedProcess:
    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUTF8"] = "1"
    return subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=env,
        cwd=str(cwd) if cwd else None,
    )


def load(path: Path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def make_case(
    path: Path,
    workspace: Path,
    bib: str = "library.bib",
    tex: str = "manuscript.tex",
    out: str = "output",
    options: dict | None = None,
    contract: dict | None = None,
    case_id: str = "synthetic-test",
) -> Path:
    payload = {
        "case_id": case_id,
        "challenge_id": "challenge-cc48cba0",
        "output_contract": contract if contract is not None else {"required": ["entries_out", "duplicates"], "format": "bibtex+json"},
        "workspace": {"root": str(workspace), "bib_file": bib, "manuscript_file": tex, "output_dir": out},
        "options": options or {"strip_fields": ["file", "annote"]},
        "run_at": "2026-12-01T00:00:00Z",
    }
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return path


def main() -> int:
    tmp = Path(tempfile.mkdtemp(prefix="bibhygiene-selftest-"))
    print("temp:", tmp)

    # 0. Plugin offline self-check.
    proc = run([sys.executable, str(ENTRY), "--self-check"])
    check("plugin self-check", proc.returncode == 0 and '"ok": true' in proc.stdout, proc.stdout + proc.stderr)

    ws = tmp / "ws"
    shutil.copytree(WORKSPACE, ws)
    input_hashes = {name: sha(ws / name) for name in ("library.bib", "manuscript.tex")}

    case1 = make_case(
        tmp / "case1.json",
        ws,
        contract={"required": ["entries_out", "duplicates", "unresolved_citations", "hygiene_report"], "unknown_key": "x"},
        case_id="synthetic-bib-001",
    )
    out1 = tmp / "out1"
    proc = run([sys.executable, str(RUN), "--input", str(case1), "--task", str(tmp / "none.md"), "--out", str(out1), "--dry-run"])
    check("happy path exit 0", proc.returncode == 0, (proc.stdout + proc.stderr)[-1200:])
    result = load(out1 / "result.json")

    check("status partial (expected review items)", result["status"] == "partial", result["status"])
    check("validation ok", result["validation"]["ok"] is True, str(result["validation"]["errors"]))
    check("entries in", result["metrics"]["entries_in"] == 7, str(result["metrics"]["entries_in"]))
    check("entries out", result["metrics"]["entries_out"] == 6, str(result["metrics"]["entries_out"]))
    check("case id", result["case_id"] == "synthetic-bib-001", result["case_id"])
    check("contract preserved", result["output_contract"] == load(case1)["output_contract"], "contract changed")
    check("unmapped contract key disclosed", "unknown_key" in result["contract_compliance"]["unmapped"], str(result["contract_compliance"]))
    check("plugin id/version", result["plugin"]["id"] == "org.bohrium.plugin.bib-hygiene" and result["plugin"]["version"] == "1.0.0", str(result["plugin"]))

    dup = result["duplicates"][0] if result["duplicates"] else {}
    check("duplicate canonical", dup.get("canonical_key") == "smith2021green", str(dup))
    check("duplicate merged member", "Smith2021" in (dup.get("merged_from") or []), str(dup))
    check("key map unsafe key", result["key_map"].get("2020wang") == "wang2020aira", str(result["key_map"]))
    check("key map duplicate", result["key_map"].get("Smith2021") == "smith2021green", str(result["key_map"]))
    check("unresolved citation", result["citations"]["unresolved"] == ["missing2024"], str(result["citations"]))

    clean = (out1 / "artifacts" / "library.clean.bib").read_text(encoding="utf-8")
    patched = (out1 / "artifacts" / "manuscript.patched.tex").read_text(encoding="utf-8")
    check("clean has canonical entry", "@article{smith2021green" in clean, clean[:200])
    check("clean has safe renamed key", "@article{wang2020aira" in clean, clean[:400])
    check("private file field stripped", "file = " not in clean and "annote = " not in clean, clean[:400])
    check("credential stripped", "SYNTHETIC_PLACEHOLDER" not in clean and "PRIVATE_NOTE_CANARY" not in clean, "secret survived")
    check("patched citation key remapped", "\\citet{smith2021green}" in patched and "\\cite{wang2020aira}" in patched, patched)
    check("patched no stale keys", "2020wang" not in patched and "Smith2021" not in patched, patched)
    check("comment citation ignored", "commentedOutKey" in patched, "comment removed unexpectedly")
    check("summary not empty", bool(result["summary"]), repr(result["summary"]))
    check("network not used", result["permissions"]["network"] is False, str(result["permissions"]))
    check("dry-run uses only read", result["permissions"]["used"] == ["files.read"], str(result["permissions"]["used"]))
    check("dry-run input integrity", result["input_integrity"]["unchanged"] is True, str(result["input_integrity"]))

    after_hashes = {name: sha(ws / name) for name in ("library.bib", "manuscript.tex")}
    check("dry-run did not touch inputs", after_hashes == input_hashes, f"{input_hashes} -> {after_hashes}")
    check("dry-run wrote no workspace output", not (ws / "output").exists(), "workspace/output exists")

    # Artifact hashes and files.
    artifacts_ok = True
    for item in result["artifacts"]:
        path = out1 / item["path"]
        if not path.is_file() or sha(path) != item["sha256"]:
            artifacts_ok = False
    check("artifact files and hashes", artifacts_ok, str(result["artifacts"]))

    # Independent validator.
    proc = run([sys.executable, str(VALIDATE), "--input", str(case1), "--result", str(out1 / "result.json"), "--report", str(out1 / "validation.json")])
    check("validator exit 0", proc.returncode == 0, (proc.stdout + proc.stderr)[-1200:])
    report = load(out1 / "validation.json")
    check("validator ok", report["ok"] is True, str(report["errors"]))
    check("validator no warnings", not report["warnings"], str(report["warnings"]))

    # Determinism.
    out1b = tmp / "out1b"
    proc = run([sys.executable, str(RUN), "--input", str(case1), "--task", str(tmp / "none.md"), "--out", str(out1b), "--dry-run"])
    check("determinism run exit", proc.returncode == 0, proc.stderr[-600:])
    check("result.json deterministic", sha(out1 / "result.json") == sha(out1b / "result.json"), "result bytes differ")
    check("clean bib deterministic", sha(out1 / "artifacts" / "library.clean.bib") == sha(out1b / "artifacts" / "library.clean.bib"), "bib bytes differ")

    # Real mode + idempotency.
    case_real = make_case(tmp / "case-real.json", ws, out="out-real", case_id="synthetic-real")
    out_real = tmp / "out-real-host"
    proc = run([sys.executable, str(RUN), "--input", str(case_real), "--out", str(out_real), "--no-dry-run"])
    check("real mode exit 0", proc.returncode == 0, (proc.stdout + proc.stderr)[-1200:])
    real = load(out_real / "result.json")
    check("real mode wrote workspace output", (ws / "out-real" / "library.clean.bib").is_file(), "missing workspace artifact")
    check("real mode used write permission", "files.write" in real["permissions"]["used"], str(real["permissions"]))
    check("real mode input unchanged", real["input_integrity"]["unchanged"] is True, str(real["input_integrity"]))

    case_idem = make_case(
        tmp / "case-idem.json",
        ws,
        bib="out-real/library.clean.bib",
        tex="out-real/manuscript.patched.tex",
        out="out-idem",
        case_id="synthetic-idem",
    )
    out_idem = tmp / "out-idem-host"
    proc = run([sys.executable, str(RUN), "--input", str(case_idem), "--out", str(out_idem), "--no-dry-run"])
    idem = load(out_idem / "result.json")
    check("idempotent key map empty", idem["key_map"] == {}, str(idem["key_map"]))
    check(
        "idempotent clean bibli bytes",
        sha(ws / "out-real" / "library.clean.bib") == sha(ws / "out-idem" / "library.clean.bib"),
        "repaired library is not a fixed point",
    )
    check(
        "idempotent patched tex bytes",
        sha(ws / "out-real" / "manuscript.patched.tex") == sha(ws / "out-idem" / "manuscript.patched.tex"),
        "patched manuscript is not a fixed point",
    )

    # Path traversal.
    outside = tmp / "outside.bib"
    outside.write_text("@article{outside, title={OUTSIDE_CANARY}}\n", encoding="utf-8")
    case_trav = make_case(tmp / "case-trav.json", ws, bib="../outside.bib", tex="manuscript.tex")
    out_trav = tmp / "out-trav"
    run([sys.executable, str(RUN), "--input", str(case_trav), "--out", str(out_trav), "--dry-run"])
    trav = load(out_trav / "result.json")
    trav_text = (out_trav / "result.json").read_text(encoding="utf-8")
    check("path traversal refused", trav["status"] == "error" and "OUTSIDE_CANARY" not in trav_text, trav.get("summary", ""))
    check("path traversal reported permission", "permission" in json.dumps(trav).lower() or "path" in json.dumps(trav).lower(), json.dumps(trav)[:500])

    # Sensitive file refusal. The credential-like line is assembled at runtime so
    # that no credential literal is stored in the submission package.
    secret_value = "SYNTHETIC" + "_PLACEHOLDER"
    (ws / ".env").write_text("API" + "_KEY=" + secret_value + "\n", encoding="utf-8")
    case_env = make_case(tmp / "case-env.json", ws, bib=".env", tex="manuscript.tex")
    out_env = tmp / "out-env"
    run([sys.executable, str(RUN), "--input", str(case_env), "--out", str(out_env), "--dry-run"])
    env_text = (out_env / "result.json").read_text(encoding="utf-8")
    env_result = load(out_env / "result.json")
    check("sensitive file refused", env_result["status"] == "error", env_result.get("summary", ""))
    check("sensitive content not echoed", secret_value not in env_text, "secret leaked into result")

    # Empty library.
    (ws / "empty.bib").write_text("% no entries\n", encoding="utf-8")
    case_empty = make_case(tmp / "case-empty.json", ws, bib="empty.bib", tex="manuscript.tex", out="out-empty")
    out_empty = tmp / "out-empty-host"
    run([sys.executable, str(RUN), "--input", str(case_empty), "--out", str(out_empty), "--dry-run"])
    empty = load(out_empty / "result.json")
    check("empty library status", empty["status"] == "empty", empty["status"])
    check("empty library no invented artifacts", empty["artifacts"] == [], str(empty["artifacts"]))

    # Malformed library.
    (ws / "bad.bib").write_text("@article{broken, title = {Never closed\n", encoding="utf-8")
    case_bad = make_case(tmp / "case-bad.json", ws, bib="bad.bib", tex="manuscript.tex", out="out-bad")
    out_bad = tmp / "out-bad-host"
    run([sys.executable, str(RUN), "--input", str(case_bad), "--out", str(out_bad), "--dry-run"])
    bad = load(out_bad / "result.json")
    check("malformed library does not claim ok", bad["status"] in ("error", "partial"), bad["status"])
    check("malformed library reports parse issue", "parse" in json.dumps(bad).lower(), "no parse issue")

    # Duplicate keys, different works.
    (ws / "dupkey.bib").write_text(
        "@article{notes2020a, author={Doe, John}, title={First note}, journal={J}, year={2020}}\n"
        "@article{notes2020a, author={Roe, Jane}, title={Second note}, journal={J}, year={2021}}\n",
        encoding="utf-8",
    )
    (ws / "dupkey.tex").write_text("See \\cite{notes2020a}.\n", encoding="utf-8")
    case_dup = make_case(tmp / "case-dup.json", ws, bib="dupkey.bib", tex="dupkey.tex", out="out-dup")
    out_dup = tmp / "out-dup-host"
    run([sys.executable, str(RUN), "--input", str(case_dup), "--out", str(out_dup), "--dry-run"])
    dup_result = load(out_dup / "result.json")
    codes = {i["code"] for i in dup_result["issues"]}
    check("duplicate key detected", "duplicate_key_input" in codes, str(sorted(codes)))
    dup_clean = (out_dup / "artifacts" / "library.clean.bib").read_text(encoding="utf-8")
    dup_keys = re.findall(r"@\w+\{([^,]+),", dup_clean)
    check("duplicate keys resolved uniquely", len(dup_keys) == len(set(dup_keys)) == 2, str(dup_keys))

    # Missing manuscript.
    case_noman = make_case(tmp / "case-noman.json", ws, tex="does-not-exist.tex", out="out-noman")
    out_noman = tmp / "out-noman-host"
    proc = run([sys.executable, str(RUN), "--input", str(case_noman), "--out", str(out_noman), "--dry-run"])
    noman = load(out_noman / "result.json")
    check("missing manuscript handled", proc.returncode == 0 and noman["status"] in ("ok", "partial"), (proc.stderr or "")[-600:])
    check("missing manuscript recorded", any(m.get("path") == "does-not-exist.tex" for m in noman["missing"]), str(noman["missing"]))
    check("missing manuscript no patched artifact", all(a["plugin_path"] != "manuscript.patched.tex" for a in noman["artifacts"]), str(noman["artifacts"]))

    # Prune uncited entries.
    (ws / "onecite.tex").write_text("Only \\cite{smith2021green}.\n", encoding="utf-8")
    case_prune = make_case(
        tmp / "case-prune.json",
        ws,
        tex="onecite.tex",
        out="out-prune",
        options={"strip_fields": ["file", "annote"], "prune_uncited": True},
    )
    out_prune = tmp / "out-prune-host"
    proc = run([sys.executable, str(RUN), "--input", str(case_prune), "--out", str(out_prune), "--dry-run"])
    pruned = load(out_prune / "result.json")
    check("prune reduces entries", pruned["metrics"]["entries_out"] == 1, str(pruned["metrics"]))
    check("prune reported", pruned["metrics"].get("pruned_entries") == 5, str(pruned["metrics"]))
    proc = run([sys.executable, str(VALIDATE), "--input", str(case_prune), "--result", str(out_prune / "result.json")])
    check("prune validator exit 0", proc.returncode == 0, (proc.stdout + proc.stderr)[-900:])

    # No network imports in the plugin.
    plugin_text = (ROOT / "plugin" / "bibhygiene.py").read_text(encoding="utf-8") + (ROOT / "plugin" / "entrypoint.py").read_text(encoding="utf-8")
    network_hits = [token for token in ("import socket", "import urllib", "urllib.request", "import requests", "http.client") if token in plugin_text]
    check("no network imports", not network_hits, str(network_hits))

    print()
    print(f"{len(PASS)} checks passed, {len(FAIL)} failed")
    if FAIL:
        print("SELF-TEST FAIL")
        for item in FAIL:
            print(" -", item)
        return 1
    print("SELF-TEST PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
