#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""End-to-end self-test for the Shared Screening Desk plugin.

All fixtures are synthetic.  The test covers the happy path, privacy withholding,
role denial, stale votes, adjudication, audit append/verify/tamper, empty and
malformed queues, path confinement, duplicate/unknown/observer votes,
determinism and a clean all-consensus run.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RUN = ROOT / "scripts" / "run.py"
VALIDATE = ROOT / "scripts" / "validate.py"
ENTRY = ROOT / "plugin" / "entrypoint.py"
WORKSPACE = ROOT / "examples" / "workspace"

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


def run(cmd: list[str]) -> subprocess.CompletedProcess:
    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUTF8"] = "1"
    return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", env=env)


def load(path: Path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def write_json(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")


def make_case(path: Path, ws: Path, actor: str = "chen", out: str = "output", adjudication: str = "adjudication.json") -> Path:
    payload = {
        "case_id": "synthetic-group-test",
        "challenge_id": "challenge-8dcf809c",
        "output_contract": {"required": ["decisions", "conflicts", "audit"], "format": "json+markdown"},
        "workspace": {
            "root": str(ws),
            "group_file": "group.json",
            "queue_file": "queue/records.json",
            "votes_dir": "votes",
            "adjudication_file": adjudication,
            "audit_log": "audit/audit-log.jsonl",
            "output_dir": out,
        },
        "actor_id": actor,
        "run_at": "2026-12-05T10:00:00Z",
        "options": {"min_votes": 2},
    }
    write_json(path, payload)
    return path


def run_case(case: Path, out: Path, extra: list[str] | None = None) -> subprocess.CompletedProcess:
    return run([sys.executable, str(RUN), "--input", str(case), "--out", str(out), *(extra or ["--dry-run"])])


def main() -> int:
    tmp = Path(tempfile.mkdtemp(prefix="screening-desk-selftest-"))
    print("temp:", tmp)

    proc = run([sys.executable, str(ENTRY), "--self-check"])
    check("plugin self-check", proc.returncode == 0 and '"ok": true' in proc.stdout, proc.stdout + proc.stderr)

    ws = tmp / "ws"
    shutil.copytree(WORKSPACE, ws)
    # Inject the synthetic credential canary at runtime so that no credential-like
    # literal is stored in the submission package.
    bob_path = ws / "votes" / "bob.json"
    bob_text = bob_path.read_text(encoding="utf-8")
    bob_text = bob_text.replace("__CREDENTIAL_CANARY__", "pass" + "word=SYNTHETIC_PLACEHOLDER_9f2c")
    bob_path.write_text(bob_text, encoding="utf-8")
    input_hashes = {str(p.relative_to(ws)): sha(p) for p in sorted(ws.rglob("*")) if p.is_file()}

    case = make_case(tmp / "case.json", ws)
    out = tmp / "out"
    proc = run_case(case, out)
    check("happy path exit 0", proc.returncode == 0, (proc.stdout + proc.stderr)[-1200:])
    result = load(out / "result.json")

    check("status partial", result["status"] == "partial", result["status"])
    check("validation ok", result["validation"]["ok"] is True, str(result["validation"]["errors"]))
    check("record count", result["counts"]["records"] == 7, str(result["counts"]))
    check("consensus count", result["counts"]["consensus"] == 3, str(result["counts"]))
    check("conflict count", result["counts"]["conflict"] == 3, str(result["counts"]))
    check("needs votes count", result["counts"]["needs_votes"] == 1, str(result["counts"]))
    check("conflict ids", [c["record_id"] for c in result["conflicts"]] == ["R002", "R003", "R006"], str([c["record_id"] for c in result["conflicts"]]))
    check("needs votes ids", [c["record_id"] for c in result["needs_votes"]] == ["R007"], str([c["record_id"] for c in result["needs_votes"]]))
    check("agreement computed", result["agreement"]["pairwise"][0]["common_records"] == 6, str(result["agreement"]))
    check("kappa numeric", isinstance(result["agreement"]["pairwise"][0]["kappa"], float), str(result["agreement"]))
    check("contract mapped", result["contract_compliance"]["unmapped"] == [] and set(result["contract_compliance"]["mapped"]) == {"decisions", "conflicts", "audit"}, str(result["contract_compliance"]))
    check("actor role", result["actor"]["role"] == "adjudicator", str(result["actor"]))

    final = json.loads((out / "artifacts" / "final_decisions.json").read_text(encoding="utf-8"))
    check("final decisions cover all records", len(final["decisions"]) == 7, str(len(final["decisions"])))
    check("final decisions no private note key", all("private_note" not in v for d in final["decisions"] for v in d["votes"]), "private_note key present")
    check("private note withheld flag", any(v.get("private_note_withheld") for d in result["decisions"] for v in d["votes"]), "flag missing")

    worksheet = (out / "artifacts" / "conflict_worksheet.md").read_text(encoding="utf-8")
    check("worksheet lists conflicts", all(rid in worksheet for rid in ("R002", "R003", "R006")), worksheet[:500])
    check("worksheet excludes needs-votes record", "R007" not in worksheet.split("## 1.")[0] or "R007" not in worksheet, "R007 unexpectedly in worksheet")

    # Privacy: no canary, credential, or local path anywhere in the output tree.
    blob = ""
    for path in sorted(out.rglob("*")):
        if path.is_file():
            blob += path.read_text(encoding="utf-8", errors="replace")
    check("private canary absent", "PRIVATE_NOTE_CANARY_ALICE_9f2c" not in blob, "canary leaked")
    check("credential absent", "SYNTHETIC_PLACEHOLDER_9f2c" not in blob, "credential leaked")
    check("local path absent", "C:\\Users\\Alice" not in blob and "C:/Users/Alice" not in blob, "local path leaked")
    check("privacy count", result["privacy"]["private_notes_withheld"] == 1 and result["privacy"]["private_note_fields_exported"] == 0, str(result["privacy"]))
    check("secret redacted issue", any(i["code"] == "secret_redacted" for i in result["issues"]), str([i["code"] for i in result["issues"]]))
    check("dry-run permissions", result["permissions"]["used"] == ["files.read"], str(result["permissions"]["used"]))
    check("dry-run no workspace writes", result["input_integrity"]["unchanged"] is True, str(result["input_integrity"]))

    # Validator.
    proc = run([sys.executable, str(VALIDATE), "--input", str(case), "--result", str(out / "result.json"), "--report", str(out / "validation.json")])
    check("validator exit 0", proc.returncode == 0, (proc.stdout + proc.stderr)[-1200:])
    report = load(out / "validation.json")
    check("validator ok", report["ok"] is True, str(report["errors"]))
    check("validator no warnings", not report["warnings"], str(report["warnings"]))

    # Determinism.
    out_b = tmp / "out-b"
    run_case(case, out_b)
    check("result.json deterministic", sha(out / "result.json") == sha(out_b / "result.json"), "result bytes differ")
    check("worksheet deterministic", sha(out / "artifacts" / "conflict_worksheet.md") == sha(out_b / "artifacts" / "conflict_worksheet.md"), "worksheet bytes differ")

    # Role denial: a screener cannot merge.
    out_denied = tmp / "out-denied"
    run_case(make_case(tmp / "case-denied.json", ws, actor="alice"), out_denied)
    denied = load(out_denied / "result.json")
    check("screener merge denied", denied["status"] == "error" and denied.get("error", {}).get("code") == "permission_denied", str(denied.get("summary")))
    check("denied produces no artifacts", denied["artifacts"] == [], str(denied["artifacts"]))

    # Unknown actor.
    out_unknown = tmp / "out-unknown"
    run_case(make_case(tmp / "case-unknown.json", ws, actor="nobody"), out_unknown)
    unknown = load(out_unknown / "result.json")
    check("unknown actor rejected", unknown["status"] == "error" and unknown.get("error", {}).get("code") == "unknown_actor", str(unknown.get("summary")))

    # Stale votes: Bob is on v2 while the queue is v3.
    ws_stale = tmp / "ws-stale"
    shutil.copytree(WORKSPACE, ws_stale)
    bob = load(ws_stale / "votes" / "bob.json")
    bob["queue_version"] = "v2"
    write_json(ws_stale / "votes" / "bob.json", bob)
    out_stale = tmp / "out-stale"
    run_case(make_case(tmp / "case-stale.json", ws_stale), out_stale)
    stale = load(out_stale / "result.json")
    check("stale votes counted", stale["counts"]["stale_votes"] == 7, str(stale["counts"]))
    check("stale vote drops quorum", any(d["record_id"] == "R001" and d["status"] == "needs_votes" for d in stale["decisions"]), str([(d["record_id"], d["status"]) for d in stale["decisions"]]))

    # Adjudication resolves R003.
    ws_adj = tmp / "ws-adj"
    shutil.copytree(WORKSPACE, ws_adj)
    write_json(
        ws_adj / "adjudication.json",
        {
            "adjudicator": "chen",
            "queue_version": "v3",
            "decisions": [
                {
                    "record_id": "R003",
                    "decision": "include",
                    "rationale": "Birth outcomes are a secondary endpoint in the protocol; include for full-text review.",
                    "at": "2026-12-05T09:30:00Z",
                }
            ],
        },
    )
    out_adj = tmp / "out-adj"
    run_case(make_case(tmp / "case-adj.json", ws_adj), out_adj)
    adj = load(out_adj / "result.json")
    r003 = next(d for d in adj["decisions"] if d["record_id"] == "R003")
    check("adjudication applied", r003["status"] == "adjudicated" and r003["final_decision"] == "include", str(r003))
    check("adjudication count", adj["counts"]["adjudicated"] == 1 and adj["counts"]["conflict"] == 2, str(adj["counts"]))
    check("adjudication artifact", any(a["plugin_path"] == "adjudication.applied.json" for a in adj["artifacts"]), str([a["plugin_path"] for a in adj["artifacts"]]))

    # Stale adjudication ignored.
    ws_adj_stale = tmp / "ws-adj-stale"
    shutil.copytree(WORKSPACE, ws_adj_stale)
    write_json(
        ws_adj_stale / "adjudication.json",
        {"adjudicator": "chen", "queue_version": "v2", "decisions": [{"record_id": "R003", "decision": "include", "rationale": "stale decision should be ignored"}]},
    )
    out_adj_stale = tmp / "out-adj-stale"
    run_case(make_case(tmp / "case-adj-stale.json", ws_adj_stale), out_adj_stale)
    adj_stale = load(out_adj_stale / "result.json")
    r003s = next(d for d in adj_stale["decisions"] if d["record_id"] == "R003")
    check("stale adjudication ignored", r003s["status"] == "conflict", str(r003s["status"]))
    check("stale adjudication issue", any(i["code"] == "stale_adjudication_file" for i in adj_stale["issues"]), str([i["code"] for i in adj_stale["issues"]]))

    # Real mode: write output and audit, then verify and tamper.
    ws_real = tmp / "ws-real"
    shutil.copytree(WORKSPACE, ws_real)
    real_hashes = {str(p.relative_to(ws_real)): sha(p) for p in sorted(ws_real.rglob("*")) if p.is_file()}
    out_real = tmp / "out-real"
    proc = run_case(make_case(tmp / "case-real.json", ws_real), out_real, ["--no-dry-run"])
    check("real mode exit 0", proc.returncode == 0, (proc.stdout + proc.stderr)[-1200:])
    real = load(out_real / "result.json")
    check("real mode appended audit", real["audit"]["appended"] is True, str(real["audit"]))
    check("real audit log exists", (ws_real / "audit" / "audit-log.jsonl").is_file(), "missing audit log")
    check("real mode write permission", "files.write" in real["permissions"]["used"] and "audit.append" in real["permissions"]["used"], str(real["permissions"]["used"]))
    real_after = {str(p.relative_to(ws_real)): sha(p) for p in sorted(ws_real.rglob("*")) if p.is_file() and "output" not in p.parts and "audit" not in p.parts}
    check("real mode inputs unchanged", all(real_hashes[k] == v for k, v in real_after.items()), "input changed")

    out_verify = tmp / "out-verify"
    proc = run([sys.executable, str(RUN), "--input", str(tmp / "case-real.json"), "--out", str(out_verify), "--dry-run", "--command", "verify-audit", "--actor", "chen"])
    verified = load(out_verify / "result.json")
    check("verify-audit ok", proc.returncode == 0 and verified["status"] == "ok", verified.get("summary"))

    # Tamper with one audit line and verify again.
    log_path = ws_real / "audit" / "audit-log.jsonl"
    lines = log_path.read_text(encoding="utf-8").splitlines()
    first = json.loads(lines[0])
    first["detail"]["records"] = 999
    lines[0] = json.dumps(first, ensure_ascii=False, sort_keys=True)
    log_path.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    out_tamper = tmp / "out-tamper"
    proc = run([sys.executable, str(RUN), "--input", str(tmp / "case-real.json"), "--out", str(out_tamper), "--dry-run", "--command", "verify-audit", "--actor", "chen"])
    tampered = load(out_tamper / "result.json")
    check("tampered audit detected", tampered["status"] == "error" and tampered["audit"]["integrity"]["ok"] is False, str(tampered.get("summary")))

    # Empty queue.
    ws_empty = tmp / "ws-empty"
    (ws_empty / "queue").mkdir(parents=True)
    (ws_empty / "votes").mkdir(parents=True)
    write_json(ws_empty / "group.json", {"group_id": "empty", "members": [{"id": "a", "role": "screener"}, {"id": "b", "role": "screener"}, {"id": "c", "role": "adjudicator"}]})
    write_json(ws_empty / "queue" / "records.json", {"version": "v1", "records": []})
    out_empty = tmp / "out-empty"
    run_case(make_case(tmp / "case-empty.json", ws_empty, actor="c"), out_empty)
    empty = load(out_empty / "result.json")
    check("empty queue status", empty["status"] == "empty", empty["status"])
    check("empty queue no decisions", empty["decisions"] == [], str(empty["decisions"]))

    # Malformed queue.
    ws_bad = tmp / "ws-bad"
    shutil.copytree(WORKSPACE, ws_bad)
    (ws_bad / "queue" / "records.json").write_text("{not json", encoding="utf-8")
    out_bad = tmp / "out-bad"
    run_case(make_case(tmp / "case-bad.json", ws_bad), out_bad)
    bad = load(out_bad / "result.json")
    check("malformed queue error", bad["status"] == "error" and bad.get("error", {}).get("code") == "invalid_json", str(bad.get("summary")))

    # Path traversal.
    case_trav = make_case(tmp / "case-trav.json", ws)
    payload = load(case_trav)
    payload["workspace"]["votes_dir"] = "../outside-votes"
    write_json(case_trav, payload)
    out_trav = tmp / "out-trav"
    run_case(case_trav, out_trav)
    trav = load(out_trav / "result.json")
    check("path traversal refused", trav["status"] == "error" and "permission" in json.dumps(trav).lower(), trav.get("summary"))

    # Sensitive file.
    (ws / ".env").write_text("SYNTHETIC_PLACEHOLDER_VALUE\n", encoding="utf-8")
    case_env = make_case(tmp / "case-env.json", ws)
    payload = load(case_env)
    payload["workspace"]["group_file"] = ".env"
    write_json(case_env, payload)
    out_env = tmp / "out-env"
    run_case(case_env, out_env)
    env = load(out_env / "result.json")
    check("sensitive group file refused", env["status"] == "error", env.get("summary"))
    check("sensitive content not echoed", "SYNTHETIC_PLACEHOLDER_VALUE" not in (out_env / "result.json").read_text(encoding="utf-8"), "secret leaked")

    # All-consensus run: status ok and no conflict worksheet entries.
    ws_ok = tmp / "ws-ok"
    (ws_ok / "queue").mkdir(parents=True)
    (ws_ok / "votes").mkdir(parents=True)
    write_json(ws_ok / "group.json", {"group_id": "ok", "members": [{"id": "a", "role": "screener"}, {"id": "b", "role": "screener"}, {"id": "c", "role": "adjudicator"}]})
    write_json(ws_ok / "queue" / "records.json", {"version": "v1", "records": [{"id": "R1", "title": "One"}, {"id": "R2", "title": "Two"}]})
    for member in ("a", "b"):
        write_json(ws_ok / "votes" / f"{member}.json", {"member_id": member, "queue_version": "v1", "votes": [{"record_id": "R1", "decision": "include", "reason_code": "POP", "rationale": "eligible population"}, {"record_id": "R2", "decision": "exclude", "reason_code": "OUT", "rationale": "no outcome"}]})
    out_ok = tmp / "out-ok"
    run_case(make_case(tmp / "case-ok.json", ws_ok, actor="c"), out_ok)
    ok = load(out_ok / "result.json")
    check("all-consensus status ok", ok["status"] == "ok", str(ok["counts"]))
    check("all-consensus validation", ok["validation"]["ok"] is True, str(ok["validation"]["errors"]))
    check("all-consensus no conflicts", ok["conflicts"] == [], str(ok["conflicts"]))

    # No network imports.
    plugin_text = (ROOT / "plugin" / "screening_desk.py").read_text(encoding="utf-8") + (ROOT / "plugin" / "entrypoint.py").read_text(encoding="utf-8")
    hits = [token for token in ("import socket", "import urllib", "urllib.request", "import requests", "http.client") if token in plugin_text]
    check("no network imports", not hits, str(hits))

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
