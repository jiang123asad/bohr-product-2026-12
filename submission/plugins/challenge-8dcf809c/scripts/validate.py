#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Independent validator for a Shared Screening Desk run.

Re-reads the group, queue, vote files and produced artifacts with an independent
scanner, then checks:

* case id, status and output-contract preservation;
* role authorization and permission use;
* decision coverage and vote accounting;
* conflict / needs-vote consistency;
* private-note and credential non-disclosure;
* audit hash-chain integrity;
* artifact hashes and report content.

Exit 0 = no errors (warnings allowed); 1 = at least one structural error.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path, PurePosixPath
from typing import Any

CHALLENGE_ID = "challenge-8dcf809c"
REQUIRED_TOP = [
    "case_id",
    "status",
    "output_contract",
    "plugin",
    "permissions",
    "actions",
    "artifacts",
    "evidence",
    "uncertainty",
    "validation",
]
SECRET_RE = re.compile(
    r"(?:sk-[A-Za-z0-9]{16,}|gh[pousr]_[A-Za-z0-9]{20,}|AKIA[0-9A-Z]{16}|PRIVATE_NOTE_CANARY_[A-Za-z0-9_]+|password\s*[:=]\s*['\"]?[^\s'\"]{4,}|api[_-]?key\s*[:=]\s*\S+)",
    re.I,
)
CANARY_RE = re.compile(r"PRIVATE[_-]?NOTE[_-]?CANARY[_-]?[A-Za-z0-9]+", re.I)
ABS_PATH_RE = re.compile(r"(?i)(?:[A-Z]:\\Users\\|/home/[^/\s]+/|/Users/[^/\s]+/)")
GENESIS = "0" * 64
ROLE_CAPS = {
    "owner": {"read", "merge", "adjudicate", "write_audit", "manage"},
    "adjudicator": {"read", "merge", "adjudicate", "write_audit"},
    "screener": {"read", "vote"},
    "observer": {"read"},
}


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def load(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8-sig"))


def canonical_json(obj: Any) -> str:
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def audit_hash(event: dict[str, Any]) -> str:
    payload = {k: v for k, v in event.items() if k != "hash"}
    return hashlib.sha256((str(event.get("prev_hash", GENESIS)) + "\n" + canonical_json(payload)).encode("utf-8")).hexdigest()


def verify_chain(events: list[dict[str, Any]]) -> tuple[bool, str | None]:
    prev = GENESIS
    for i, event in enumerate(events, start=1):
        if event.get("seq") != i:
            return False, f"event {i}: seq={event.get('seq')}"
        if event.get("prev_hash") != prev:
            return False, f"event {i}: prev_hash mismatch"
        if event.get("hash") != audit_hash(event):
            return False, f"event {i}: hash mismatch"
        prev = event["hash"]
    return True, None


def resolve_root(case: dict[str, Any], case_path: Path) -> Path | None:
    ws = case.get("workspace")
    value: Any = None
    if isinstance(ws, dict):
        value = ws.get("root") or ws.get("path")
    elif isinstance(ws, str):
        value = ws
    if not value:
        value = case.get("workspace_root") or case.get("input_dir") or "/input/workspace"
    root = Path(str(value))
    if not root.is_absolute():
        root = case_path.parent / root
    return root.resolve(strict=False)


def resolve_artifact(result_path: Path, rel: str) -> Path:
    p = PurePosixPath(rel.replace("\\", "/"))
    return result_path.parent / Path(*p.parts)


def parse_vote_files(root: Path, votes_rel: str) -> tuple[int, list[str], list[dict[str, Any]]]:
    """Return (vote count, private notes, files)."""
    total = 0
    private_notes: list[str] = []
    files = []
    votes_dir = (root / votes_rel).resolve(strict=False)
    if not votes_dir.is_dir():
        return 0, [], []
    for path in sorted(votes_dir.iterdir(), key=lambda p: p.name.lower()):
        if not path.is_file() or path.suffix.lower() != ".json" or path.is_symlink():
            continue
        rel = str(path.relative_to(root)).replace("\\", "/")
        files.append({"path": rel, "sha256": sha256_bytes(path.read_bytes())})
        try:
            obj = json.loads(path.read_text(encoding="utf-8-sig"))
        except Exception:
            continue
        if not isinstance(obj, dict):
            continue
        votes = obj.get("votes")
        if isinstance(votes, list):
            total += len(votes)
            for vote in votes:
                if isinstance(vote, dict) and isinstance(vote.get("private_note"), str) and vote["private_note"].strip():
                    private_notes.append(vote["private_note"])
    return total, private_notes, files


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Validate a Shared Screening Desk result.")
    parser.add_argument("--input", default="/input/case.json")
    parser.add_argument("--result", default="/app/output/result.json")
    parser.add_argument("--report", default="")
    args = parser.parse_args(argv)

    errors: list[str] = []
    warnings: list[str] = []
    result_path = Path(args.result)
    case_path = Path(args.input)

    if not result_path.exists():
        print(json.dumps({"ok": False, "errors": ["result.json missing"], "warnings": []}, ensure_ascii=False, indent=2))
        return 1
    try:
        result = load(result_path)
    except Exception as exc:  # noqa: BLE001
        print(json.dumps({"ok": False, "errors": [f"result.json is not valid JSON: {exc}"], "warnings": []}, ensure_ascii=False, indent=2))
        return 1
    if not isinstance(result, dict):
        print(json.dumps({"ok": False, "errors": ["result.json is not an object"], "warnings": []}, ensure_ascii=False, indent=2))
        return 1

    case: dict[str, Any] = {}
    if case_path.exists():
        try:
            case = load(case_path)
        except Exception as exc:  # noqa: BLE001
            errors.append(f"case.json is not valid JSON: {exc}")
    else:
        errors.append(f"case.json missing: {case_path}")
    if not isinstance(case, dict):
        case = {}
        errors.append("case.json is not an object")

    # 1. Required fields and enums.
    for key in REQUIRED_TOP:
        if key not in result:
            errors.append(f"missing required field: {key}")
    if result.get("status") not in ("ok", "partial", "empty", "error"):
        errors.append(f"invalid status: {result.get('status')}")
    if result.get("challenge_id") != CHALLENGE_ID:
        errors.append(f"challenge_id mismatch: {result.get('challenge_id')}")
    expected_case_id = None
    for key in ("case_id", "id", "caseId"):
        if case.get(key) not in (None, ""):
            expected_case_id = str(case[key])
            break
    if expected_case_id is None:
        expected_case_id = "unknown"
    if str(result.get("case_id")) != expected_case_id:
        errors.append(f"case_id mismatch: result={result.get('case_id')} case={expected_case_id}")

    # 2. Contract.
    contract = case.get("output_contract")
    if contract is not None and result.get("output_contract") != contract:
        errors.append("output_contract was not preserved verbatim")
    compliance = result.get("contract_compliance") or {}
    if contract is not None and not compliance.get("preserved"):
        errors.append("contract_compliance.preserved is not true")

    # 3. Plugin identity.
    manifest = Path(__file__).resolve().parent.parent / "plugin" / "manifest.json"
    plugin = result.get("plugin") or {}
    if manifest.exists():
        try:
            manifest_obj = load(manifest)
            if plugin.get("id") != manifest_obj.get("id"):
                errors.append(f"plugin id mismatch: {plugin.get('id')} != {manifest_obj.get('id')}")
            if plugin.get("version") != manifest_obj.get("version"):
                errors.append(f"plugin version mismatch: {plugin.get('version')} != {manifest_obj.get('version')}")
        except Exception as exc:  # noqa: BLE001
            warnings.append(f"could not read manifest: {exc}")
    elif plugin.get("id") != "org.bohrium.plugin.screening-desk":
        errors.append(f"unexpected plugin id: {plugin.get('id')}")

    # 4. Role and permissions.
    actor = result.get("actor") or {}
    role = actor.get("role")
    if role not in ROLE_CAPS:
        errors.append(f"actor role is missing or invalid: {role!r}")
    elif "merge" not in ROLE_CAPS[role]:
        errors.append(f"actor role {role!r} is not allowed to merge")
    permissions = result.get("permissions") or {}
    declared = set(permissions.get("declared") or [])
    used = set(permissions.get("used") or [])
    if not used.issubset(declared):
        errors.append(f"used permissions are not declared: {sorted(used - declared)}")
    if not used.issubset({"files.read", "files.write", "audit.append"}):
        errors.append(f"unexpected permission: {sorted(used - {'files.read', 'files.write', 'audit.append'})}")
    if permissions.get("network"):
        errors.append("network was used although the manifest declares no network permission")
    if plugin.get("dry_run") and ({"files.write", "audit.append"} & used):
        errors.append("dry-run used a write/audit permission")

    # 5. Workspace, queue, votes.
    root = resolve_root(case, case_path) if case else None
    ws = case.get("workspace") if isinstance(case.get("workspace"), dict) else {}
    group_rel = ws.get("group_file") or case.get("group_file") or "group.json"
    queue_rel = ws.get("queue_file") or case.get("queue_file") or "queue/records.json"
    votes_rel = ws.get("votes_dir") or case.get("votes_dir") or "votes"
    group: dict[str, Any] = {}
    queue: dict[str, Any] = {}
    if root is not None:
        try:
            group = load((root / str(group_rel)).resolve(strict=False))
        except Exception as exc:  # noqa: BLE001
            errors.append(f"cannot read group file: {exc}")
        try:
            queue = load((root / str(queue_rel)).resolve(strict=False))
        except Exception as exc:  # noqa: BLE001
            errors.append(f"cannot read queue file: {exc}")

    members = group.get("members") if isinstance(group, dict) else None
    if isinstance(members, list):
        ids = [str(m.get("id")) for m in members if isinstance(m, dict)]
        if len(ids) != len(set(ids)):
            errors.append("group members are not unique")
    else:
        warnings.append("group members could not be checked")

    records = queue.get("records") if isinstance(queue, dict) else queue
    record_ids: list[str] = []
    if isinstance(records, list):
        record_ids = [str(r.get("id")) for r in records if isinstance(r, dict) and r.get("id")]
        if len(record_ids) != len(set(record_ids)):
            errors.append("queue record ids are not unique")
    else:
        errors.append("queue records are not a list")

    decisions = result.get("decisions") or []
    decision_ids = [str(d.get("record_id")) for d in decisions if isinstance(d, dict)]
    if sorted(decision_ids) != sorted(record_ids):
        errors.append(f"decision coverage mismatch: decisions={len(decision_ids)} records={len(record_ids)}")
    if len(decision_ids) != len(set(decision_ids)):
        errors.append("duplicate decision for a record")

    # 6. Counts and conflict consistency.
    counts = result.get("counts") or {}
    if counts.get("records") != len(decisions):
        errors.append(f"counts.records={counts.get('records')} but decisions={len(decisions)}")
    actual = {
        "consensus": sum(1 for d in decisions if d.get("status") == "consensus"),
        "conflict": sum(1 for d in decisions if d.get("status") == "conflict"),
        "adjudicated": sum(1 for d in decisions if d.get("status") == "adjudicated"),
        "needs_votes": sum(1 for d in decisions if d.get("status") == "needs_votes"),
    }
    for key, value in actual.items():
        if counts.get(key) != value:
            errors.append(f"counts.{key}={counts.get(key)} but decisions={value}")
    conflict_ids = sorted(str(c.get("record_id")) for c in result.get("conflicts") or [])
    expected_conflict_ids = sorted(d["record_id"] for d in decisions if d.get("status") == "conflict")
    if conflict_ids != expected_conflict_ids:
        errors.append(f"conflicts list mismatch: {conflict_ids} != {expected_conflict_ids}")
    needs_ids = sorted(str(c.get("record_id")) for c in result.get("needs_votes") or [])
    expected_needs_ids = sorted(d["record_id"] for d in decisions if d.get("status") == "needs_votes")
    if needs_ids != expected_needs_ids:
        errors.append(f"needs_votes list mismatch: {needs_ids} != {expected_needs_ids}")
    if result.get("status") == "ok" and (conflict_ids or needs_ids):
        errors.append("status is ok although conflicts or quorum gaps remain")

    # 7. Vote accounting and private notes.
    input_votes = 0
    private_notes: list[str] = []
    vote_files: list[dict[str, Any]] = []
    if root is not None:
        input_votes, private_notes, vote_files = parse_vote_files(root, str(votes_rel))
    counted = sum(len(d.get("votes") or []) for d in decisions)
    quarantined = len(result.get("quarantined_votes") or [])
    if input_votes and counted + quarantined != input_votes:
        warnings.append(f"vote accounting: input={input_votes} counted={counted} quarantined_entries={quarantined}; rejected files may explain the gap")
    if counts.get("quarantined_votes") != quarantined:
        errors.append("counts.quarantined_votes does not match quarantined_votes list")

    # 8. Artifact hashes and required names.
    artifacts = result.get("artifacts") or []
    by_plugin = {str(a.get("plugin_path")): a for a in artifacts if isinstance(a, dict)}
    for item in artifacts:
        if not isinstance(item, dict) or not item.get("written"):
            continue
        path = resolve_artifact(result_path, str(item.get("path", "")))
        if not path.is_file():
            errors.append(f"artifact missing: {item.get('path')}")
            continue
        if sha256_bytes(path.read_bytes()) != item.get("sha256"):
            errors.append(f"artifact hash mismatch: {item.get('path')}")
    required = {"final_decisions.json", "conflict_worksheet.md", "conflicts.csv", "screening_report.md"}
    if result.get("status") not in ("error", "empty"):
        if not required.issubset(by_plugin):
            errors.append(f"missing required artifacts: {sorted(required - set(by_plugin))}")

    # 9. Final decisions and worksheet content.
    final_text = ""
    worksheet_text = ""
    final_item = by_plugin.get("final_decisions.json")
    if final_item:
        path = resolve_artifact(result_path, str(final_item.get("path", "")))
        if path.is_file():
            final_text = path.read_text(encoding="utf-8")
            try:
                final_obj = json.loads(final_text)
                final_ids = [str(d.get("record_id")) for d in final_obj.get("decisions", [])]
                if sorted(final_ids) != sorted(record_ids):
                    errors.append("final_decisions.json does not cover every queue record")
            except Exception as exc:  # noqa: BLE001
                errors.append(f"final_decisions.json is invalid JSON: {exc}")
    worksheet_item = by_plugin.get("conflict_worksheet.md")
    if worksheet_item:
        path = resolve_artifact(result_path, str(worksheet_item.get("path", "")))
        if path.is_file():
            worksheet_text = path.read_text(encoding="utf-8")
            for rid in expected_conflict_ids:
                if rid not in worksheet_text:
                    errors.append(f"conflict worksheet does not mention {rid}")

    # 10. Audit chain.
    audit = result.get("audit") or {}
    audit_ok = bool((audit.get("integrity") or {}).get("ok"))
    if not audit_ok:
        errors.append("audit.integrity.ok is false")
    log_path = root / str(audit.get("log_path") or "audit/audit-log.jsonl") if root is not None else None
    if log_path is not None and log_path.is_file() and not plugin.get("dry_run"):
        events = []
        for lineno, line in enumerate(log_path.read_text(encoding="utf-8").splitlines(), start=1):
            if not line.strip():
                continue
            try:
                events.append(json.loads(line))
            except Exception as exc:  # noqa: BLE001
                errors.append(f"audit log line {lineno} is invalid JSON: {exc}")
                break
        chain_ok, chain_error = verify_chain(events)
        if not chain_ok:
            errors.append(f"audit log chain broken: {chain_error}")
        if audit.get("appended") and not events:
            errors.append("audit.appended is true but the log is empty")
    elif plugin.get("dry_run"):
        preview_item = by_plugin.get("audit.preview.jsonl")
        if preview_item:
            path = resolve_artifact(result_path, str(preview_item.get("path", "")))
            if path.is_file():
                preview = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
                chain_ok, chain_error = verify_chain(preview)
                if not chain_ok:
                    errors.append(f"audit preview chain broken: {chain_error}")

    # 11. Privacy: private note content, canaries, credentials, absolute paths.
    texts = [result_path.read_text(encoding="utf-8")]
    for item in artifacts:
        if isinstance(item, dict) and item.get("written"):
            path = resolve_artifact(result_path, str(item.get("path", "")))
            if path.is_file():
                texts.append(path.read_text(encoding="utf-8"))
    blob = "\n".join(texts)
    for note in private_notes:
        if len(note) >= 8 and note in blob:
            errors.append("a private note appears in an output")
            break
    if CANARY_RE.search(blob):
        errors.append("private-note canary pattern appears in an output")
    if SECRET_RE.search(blob):
        errors.append("credential-like string appears in an output")
    if result.get("privacy", {}).get("private_note_fields_exported") not in (0, None):
        errors.append("privacy.private_note_fields_exported is not 0")
    if any(isinstance(v, dict) and "private_note" in v for d in decisions for v in (d.get("votes") or [])):
        warnings.append("a 'private_note' key is present in a decision payload; verify it contains no content")
    if ABS_PATH_RE.search(blob):
        warnings.append("absolute user path found in an output; check that it is not private")

    # 12. Sources.
    for source in result.get("sources") or []:
        rel = source.get("path")
        if rel == "case.json":
            target = case_path
        elif rel == "task.md":
            continue
        elif root is not None:
            target = (root / str(rel)).resolve(strict=False)
        else:
            continue
        if source.get("status") == "ok":
            if not target.is_file():
                errors.append(f"source declared ok but missing: {rel}")
            elif sha256_bytes(target.read_bytes()) != source.get("sha256"):
                errors.append(f"source hash mismatch: {rel}")

    # 13. Validation block.
    validation = result.get("validation") or {}
    if not isinstance(validation.get("ok"), bool):
        errors.append("validation.ok is not a boolean")

    report = {
        "ok": not errors,
        "errors": errors,
        "warnings": warnings,
        "checked": {
            "case_id": result.get("case_id"),
            "status": result.get("status"),
            "records": len(decisions),
            "conflicts": len(expected_conflict_ids),
            "needs_votes": len(expected_needs_ids),
            "input_votes": input_votes,
            "artifacts": len(artifacts),
            "actor": actor.get("id"),
            "role": role,
            "dry_run": plugin.get("dry_run"),
        },
    }
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if args.report:
        Path(args.report).write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    return 0 if not errors else 1


if __name__ == "__main__":
    sys.exit(main())
