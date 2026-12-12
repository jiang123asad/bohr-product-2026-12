#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Host adapter for the Bib Hygiene plugin.

Reads ``/input/case.json`` (or ``--input``), resolves the declared workspace,
invokes the installed plugin through its stdio JSON protocol in dry-run or
sandbox-write mode, and writes:

    /app/output/result.json          machine-readable contract result
    /app/output/plugin_report.json   full plugin response
    /app/output/artifacts/*          cleaned .bib, patched .tex, reports

The adapter never reads files outside the declared workspace for the plugin
payload, and it never writes to the input files.  A complete ``result.json`` is
written even when the plugin or the input fails.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path, PurePosixPath
from typing import Any

CHALLENGE_ID = "challenge-cc48cba0"
PLUGIN_ID = "org.bohrium.plugin.bib-hygiene"
PLUGIN_VERSION = "1.0.0"
HOST_VERSION = "1.0.0"
ROOT = Path(__file__).resolve().parent.parent
DEFAULT_PLUGIN = ROOT / "plugin"


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_text(text: str) -> str:
    return sha256_bytes(text.encode("utf-8"))


def read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8-sig")


def load_json(path: Path) -> Any:
    return json.loads(read_text(path))


def write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")


def error_result(case_id: str, contract: Any, message: str, code: str, detail: Any = None) -> dict[str, Any]:
    return {
        "case_id": case_id,
        "challenge_id": CHALLENGE_ID,
        "status": "error",
        "output_contract": contract,
        "summary": f"{code}: {message}",
        "plugin": {"id": PLUGIN_ID, "version": PLUGIN_VERSION, "protocol": "stdio-json-v1", "dry_run": True},
        "permissions": {"declared": ["files.read", "files.write"], "used": [], "denied": [], "network": False},
        "actions": [],
        "artifacts": [],
        "evidence": [],
        "uncertainty": ["The host adapter stopped before invoking the plugin; no library data was invented."],
        "missing": [],
        "sources": [],
        "change_records": [{"at": None, "action": "host_error", "version": HOST_VERSION, "detail": code}],
        "validation": {"ok": False, "errors": [message], "warnings": []},
        "metrics": {},
        "duplicates": [],
        "key_map": {},
        "issues": [],
        "citations": {},
        "privacy": {},
        "contract_compliance": {"present": contract is not None, "preserved": False, "unmapped": []},
        "error": {"code": code, "message": message, "detail": detail},
    }


def case_id_of(case: dict[str, Any]) -> str:
    for key in ("case_id", "id", "caseId"):
        value = case.get(key)
        if value not in (None, ""):
            return str(value)
    meta = case.get("metadata")
    if isinstance(meta, dict):
        for key in ("case_id", "id"):
            if meta.get(key):
                return str(meta[key])
    return "unknown"


def first_value(mapping: dict[str, Any], keys: list[str], default: Any = None) -> Any:
    for key in keys:
        if key in mapping and mapping[key] not in (None, ""):
            return mapping[key]
    return default


def relativize(root: Path, value: str) -> str:
    p = Path(value)
    if p.is_absolute():
        resolved = p.resolve(strict=False)
        if resolved.is_relative_to(root):
            return str(resolved.relative_to(root)).replace("\\", "/")
        return str(p)  # plugin will reject it with a clear permission error
    return str(PurePosixPath(value.replace("\\", "/")))


def resolve_workspace(case: dict[str, Any], case_path: Path) -> tuple[Path, dict[str, str]]:
    ws_value = case.get("workspace")
    if isinstance(ws_value, dict):
        root_value = first_value(ws_value, ["root", "path", "dir"])
        ws = ws_value
    else:
        root_value = ws_value if isinstance(ws_value, str) else None
        ws = {}
    if not root_value:
        root_value = first_value(case, ["workspace_root", "input_dir", "workspace_dir"], "/input/workspace")
    root = Path(str(root_value))
    if not root.is_absolute():
        root = (case_path.parent / root).resolve(strict=False)
    else:
        root = root.resolve(strict=False)

    bib = first_value(ws, ["bib_file", "bib", "library"], None) or first_value(
        case, ["bib_file", "bib_path", "library_file"], "library.bib"
    )
    tex = first_value(ws, ["manuscript_file", "manuscript", "tex"], None) or first_value(
        case, ["manuscript_file", "tex_path", "manuscript"], "manuscript.tex"
    )
    out_dir = first_value(ws, ["output_dir", "output"], None) or first_value(case, ["output_dir"], "output")
    return root, {
        "bib_file": relativize(root, str(bib)),
        "manuscript_file": relativize(root, str(tex)),
        "output_dir": relativize(root, str(out_dir)),
    }


def contract_compliance(result: dict[str, Any], contract: Any) -> dict[str, Any]:
    if contract is None:
        return {"present": False, "preserved": True, "mapped": [], "unmapped": []}
    aliases = {
        "entries_out": ("metrics", "entries_out"),
        "entries_in": ("metrics", "entries_in"),
        "duplicates": ("duplicates",),
        "unresolved_citations": ("citations", "unresolved_count"),
        "citations": ("citations",),
        "key_map": ("key_map",),
        "issues": ("issues",),
        "hygiene_report": ("artifacts",),
        "status": ("status",),
        "summary": ("summary",),
    }
    mapped: list[str] = []
    unmapped: list[str] = []
    values: dict[str, Any] = {}
    if not isinstance(contract, dict):
        return {"present": True, "preserved": True, "mapped": [], "unmapped": [], "note": "non-object contract echoed verbatim"}
    if isinstance(contract.get("required"), list):
        keys = [str(k) for k in contract["required"]]
        keys += [str(k) for k in contract.keys() if k not in ("required", "format") and str(k) not in keys]
    else:
        keys = [str(k) for k in contract.keys() if k not in ("format",)]
    mapped: list[str] = []
    unmapped: list[str] = []
    values: dict[str, Any] = {}
    for key in keys:
        path = aliases.get(key)
        value: Any = None
        found = False
        if path:
            cursor: Any = result
            for part in path:
                if isinstance(cursor, dict) and part in cursor:
                    cursor = cursor[part]
                else:
                    cursor = None
                    break
            if cursor is not None:
                value = cursor
                found = True
        if found:
            mapped.append(key)
            values[key] = value
        else:
            unmapped.append(key)
            values[key] = None
    return {
        "present": True,
        "preserved": True,
        "mapped": mapped,
        "unmapped": unmapped,
        "values": values,
        "required": keys,
        "format": contract.get("format") if isinstance(contract, dict) else None,
    }


def artifact_name(name: str) -> str:
    p = PurePosixPath(str(name).replace("\\", "/"))
    if p.is_absolute() or ".." in p.parts or not p.name:
        raise ValueError(f"unsafe artifact name: {name!r}")
    return p.name


def sanitize_paths(value: Any, root: Path) -> Any:
    """Replace the absolute workspace path before writing shareable JSON."""
    needles = [str(root), str(root).replace("\\", "/")]
    if isinstance(value, str):
        for needle in needles:
            if needle:
                value = value.replace(needle, "${WORKSPACE}")
        return value
    if isinstance(value, list):
        return [sanitize_paths(item, root) for item in value]
    if isinstance(value, dict):
        return {key: sanitize_paths(item, root) for key, item in value.items()}
    return value


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run the Bib Hygiene plugin on a case.")
    parser.add_argument("--input", default="/input/case.json")
    parser.add_argument("--task", default="/input/task.md")
    parser.add_argument("--out", default="/app/output")
    parser.add_argument("--plugin", default=str(DEFAULT_PLUGIN))
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", dest="dry_run", action="store_true", default=True, help="no workspace writes (default)")
    mode.add_argument("--no-dry-run", dest="dry_run", action="store_false", help="allow writes under workspace/output")
    parser.add_argument("--no-emit-artifacts", action="store_true", help="do not materialise artifact contents")
    parser.add_argument("--timeout", type=int, default=120)
    args = parser.parse_args(argv)

    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    case_path = Path(args.input)
    task_path = Path(args.task)

    case: dict[str, Any] = {}
    contract: Any = None
    cid = "unknown"
    try:
        if not case_path.exists():
            raise FileNotFoundError(f"input case not found: {case_path}")
        case = load_json(case_path)
        if not isinstance(case, dict):
            raise ValueError("case.json must be a JSON object")
        contract = case.get("output_contract")
        cid = case_id_of(case)
    except Exception as exc:  # noqa: BLE001 - always emit a structured result
        result = error_result(cid, contract, str(exc), "invalid_case", {"path": str(case_path)})
        write_json(out_dir / "result.json", result)
        write_json(out_dir / "plugin_report.json", {"status": "error", "error": result["error"]})
        print(json.dumps({"status": "error", "message": str(exc)}, ensure_ascii=False))
        return 1

    task_text = ""
    task_status = "missing"
    if task_path.exists():
        try:
            task_text = read_text(task_path)
            task_status = "ok"
        except OSError as exc:
            task_status = f"unreadable: {exc}"

    try:
        root, ws_paths = resolve_workspace(case, case_path)
    except Exception as exc:  # noqa: BLE001
        result = error_result(cid, contract, str(exc), "invalid_workspace", {"case": str(case_path)})
        write_json(out_dir / "result.json", result)
        write_json(out_dir / "plugin_report.json", {"status": "error", "error": result["error"]})
        print(json.dumps({"status": "error", "message": str(exc)}, ensure_ascii=False))
        return 1

    if not root.is_dir():
        result = error_result(
            cid,
            contract,
            f"workspace directory does not exist: {root}",
            "workspace_missing",
            {"root": str(root)},
        )
        result["actions"].append(
            {"seq": 1, "action": "resolve_workspace", "target": str(root), "permission": "files.read", "dry_run": True, "result": "missing", "detail": ""}
        )
        write_json(out_dir / "result.json", result)
        write_json(out_dir / "plugin_report.json", {"status": "error", "error": result["error"]})
        print(json.dumps({"status": "error", "message": result["summary"]}, ensure_ascii=False))
        return 1

    # Snapshot input hashes so dry-run can be checked independently.
    input_snapshot: list[dict[str, Any]] = []
    for rel in [ws_paths["bib_file"], ws_paths["manuscript_file"]]:
        path = (root / rel).resolve(strict=False)
        if path.is_file() and path.is_relative_to(root):
            data = path.read_bytes()
            input_snapshot.append({"path": rel, "sha256": sha256_bytes(data), "bytes": len(data), "status": "ok"})
        else:
            input_snapshot.append({"path": rel, "sha256": None, "bytes": None, "status": "missing"})

    request = {
        "protocol": "bohrium.plugin.request/v1",
        "case_id": cid,
        "challenge_id": CHALLENGE_ID,
        "output_contract": contract,
        "dry_run": args.dry_run,
        "workspace": {
            "root": str(root),
            "bib_file": ws_paths["bib_file"],
            "manuscript_file": ws_paths["manuscript_file"],
            "output_dir": ws_paths["output_dir"],
        },
        "options": case.get("options") if isinstance(case.get("options"), dict) else {},
        "run_at": case.get("run_at"),
        "task_chars": len(task_text),
    }

    entrypoint = Path(args.plugin) / "entrypoint.py"
    actions: list[dict[str, Any]] = [
        {
            "seq": 1,
            "action": "resolve_workspace",
            "target": str(root),
            "permission": "files.read",
            "dry_run": args.dry_run,
            "result": "ok",
            "detail": "workspace root resolved from case.json",
        },
        {
            "seq": 2,
            "action": "read_task",
            "target": "task.md",
            "permission": "files.read",
            "dry_run": args.dry_run,
            "result": task_status,
            "detail": f"{len(task_text)} characters" if task_status == "ok" else "",
        },
    ]

    if not entrypoint.is_file():
        result = error_result(cid, contract, f"plugin entrypoint not found: {entrypoint}", "plugin_missing")
        result["actions"] = actions
        write_json(out_dir / "result.json", result)
        write_json(out_dir / "plugin_report.json", {"status": "error", "error": result["error"]})
        return 1

    fd, request_path = tempfile.mkstemp(prefix="bibhygiene-request-", suffix=".json", dir=str(out_dir))
    os.close(fd)
    Path(request_path).write_text(json.dumps(request, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")

    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUTF8"] = "1"
    proc = subprocess.run(
        [sys.executable, str(entrypoint), "--request", request_path],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=env,
        timeout=args.timeout,
        cwd=str(entrypoint.parent),
    )
    try:
        Path(request_path).unlink(missing_ok=True)
    except OSError:
        pass

    plugin_response: dict[str, Any]
    parse_error = None
    try:
        plugin_response = json.loads(proc.stdout)
        if not isinstance(plugin_response, dict):
            raise ValueError("plugin response is not a JSON object")
    except Exception as exc:  # noqa: BLE001
        plugin_response = {}
        parse_error = f"{type(exc).__name__}: {exc}"

    if parse_error or proc.returncode != 0:
        message = parse_error or (proc.stderr.strip()[-800:] if proc.stderr else "plugin exited non-zero")
        result = error_result(
            cid,
            contract,
            f"plugin invocation failed (exit {proc.returncode}): {message}",
            "plugin_failed",
            {"stdout_tail": proc.stdout[-800:], "stderr_tail": proc.stderr[-800:]},
        )
        result["actions"] = actions
        write_json(out_dir / "result.json", result)
        write_json(out_dir / "plugin_report.json", {"status": "error", "error": result["error"], "stdout": proc.stdout[-4000:], "stderr": proc.stderr[-4000:]})
        return 1

    response = dict(plugin_response)
    actions.append(
        {
            "seq": len(actions) + 1,
            "action": "invoke_plugin",
            "target": "plugin/entrypoint.py",
            "permission": None,
            "dry_run": request["dry_run"],
            "result": response.get("status", "unknown"),
            "detail": f"exit {proc.returncode}; protocol {response.get('plugin', {}).get('protocol', '?')}",
        }
    )

    # Materialise artifacts in the host output sandbox.
    artifact_records: list[dict[str, Any]] = []
    artifacts_dir = out_dir / "artifacts"
    for item in response.get("artifacts", []):
        if not isinstance(item, dict) or "path" not in item:
            continue
        try:
            name = artifact_name(item["path"])
        except ValueError:
            continue
        content = item.pop("content", None)
        metadata = {
            "path": f"artifacts/{name}",
            "kind": item.get("kind", "text"),
            "sha256": item.get("sha256"),
            "bytes": item.get("bytes"),
            "plugin_path": item.get("path"),
            "written_to_workspace": bool(item.get("written_to_workspace")),
            "written": False,
        }
        if content is not None and not args.no_emit_artifacts and response.get("status") != "error":
            artifacts_dir.mkdir(parents=True, exist_ok=True)
            target = artifacts_dir / name
            target.write_text(content, encoding="utf-8", newline="\n")
            digest = sha256_bytes(target.read_bytes())
            if digest != metadata["sha256"]:
                actions.append(
                    {
                        "seq": len(actions) + 1,
                        "action": "write_artifact",
                        "target": metadata["path"],
                        "permission": "host.files.write",
                        "dry_run": request["dry_run"],
                        "result": "hash_mismatch",
                        "detail": f"expected {metadata['sha256']} got {digest}",
                    }
                )
            else:
                metadata["written"] = True
                actions.append(
                    {
                        "seq": len(actions) + 1,
                        "action": "write_artifact",
                        "target": metadata["path"],
                        "permission": "host.files.write",
                        "dry_run": request["dry_run"],
                        "result": "ok",
                        "detail": f"{metadata['bytes']} bytes",
                    }
                )
        else:
            actions.append(
                {
                    "seq": len(actions) + 1,
                    "action": "write_artifact",
                    "target": metadata["path"],
                    "permission": "host.files.write",
                    "dry_run": request["dry_run"],
                    "result": "skipped",
                    "detail": "content not supplied or emission disabled",
                }
            )
        artifact_records.append(metadata)

    # Input snapshot after the run.
    after_snapshot: list[dict[str, Any]] = []
    unchanged = True
    for before in input_snapshot:
        path = (root / before["path"]).resolve(strict=False)
        if path.is_file() and path.is_relative_to(root):
            digest = sha256_bytes(path.read_bytes())
            status = "ok" if digest == before["sha256"] else "changed"
            unchanged = unchanged and status == "ok"
            after_snapshot.append({**before, "sha256_after": digest, "status_after": status})
        else:
            # A file that was already missing is not a change; a missing file
            # that appeared would be.
            status = "missing" if before["status"] == "missing" else "missing_now"
            if before["status"] != "missing":
                unchanged = False
            after_snapshot.append({**before, "sha256_after": None, "status_after": status})

    result: dict[str, Any] = {
        "case_id": cid,
        "challenge_id": CHALLENGE_ID,
        "status": response.get("status", "error"),
        "output_contract": contract,
        "summary": response.get("summary", ""),
        "plugin": response.get("plugin", {"id": PLUGIN_ID, "version": PLUGIN_VERSION, "protocol": "stdio-json-v1", "dry_run": request["dry_run"]}),
        "permissions": response.get("permissions", {}),
        "actions": actions,
        "artifacts": artifact_records,
        "evidence": response.get("evidence", []),
        "uncertainty": response.get("uncertainty", []),
        "missing": response.get("missing", []),
        "sources": [
            {"path": "case.json", "role": "case", "sha256": sha256_bytes(case_path.read_bytes()), "status": "ok"},
            {"path": "task.md", "role": "task", "sha256": sha256_text(task_text) if task_status == "ok" else None, "status": task_status if task_status == "ok" else "missing"},
            *response.get("sources", []),
        ],
        "change_records": response.get("change_records", []),
        "validation": response.get("validation", {"ok": False, "errors": ["missing plugin validation"], "warnings": []}),
        "metrics": response.get("metrics", {}),
        "duplicates": response.get("duplicates", []),
        "key_map": response.get("key_map", {}),
        "issues": response.get("issues", []),
        "citations": response.get("citations", {}),
        "privacy": response.get("privacy", {}),
        "input_integrity": {
            "unchanged": unchanged,
            "plugin_reported_unchanged": response.get("input_integrity", {}).get("unchanged"),
            "dry_run": request["dry_run"],
            "workspace_writes": response.get("input_integrity", {}).get("dry_run_workspace_writes", 0),
            "files": after_snapshot,
        },
        "task": {"path": "task.md", "present": task_status == "ok", "chars": len(task_text)},
        "host": {"name": "bib-hygiene-host-adapter", "version": HOST_VERSION},
        "notes": response.get("notes", ""),
    }

    # Host-level validation.  Structural problems make validation.ok false.
    host_errors: list[str] = []
    if result["status"] not in ("ok", "partial", "empty", "error"):
        host_errors.append(f"invalid status: {result['status']}")
    if not result["case_id"] or result["case_id"] == "unknown":
        host_errors.append("case_id is missing from case.json")
    if result.get("output_contract") is not None and response.get("output_contract") != contract:
        host_errors.append("plugin did not echo output_contract verbatim")
    if not unchanged and request["dry_run"]:
        host_errors.append("dry-run changed an input file")
    for artifact in artifact_records:
        if artifact["written"]:
            target = out_dir / artifact["path"]
            if not target.is_file() or sha256_bytes(target.read_bytes()) != artifact["sha256"]:
                host_errors.append(f"artifact hash mismatch: {artifact['path']}")
    if not artifact_records and result["status"] not in ("error", "empty"):
        host_errors.append("no artifacts were produced")
    if response.get("permissions", {}).get("network"):
        host_errors.append("plugin reported network use, which is not declared")
    used = set(response.get("permissions", {}).get("used", []))
    if not used.issubset({"files.read", "files.write"}):
        host_errors.append(f"undeclared permission used: {sorted(used)}")
    if request["dry_run"] and "files.write" in used:
        host_errors.append("dry-run used files.write")

    plugin_validation = result.get("validation") or {}
    result["validation"] = {
        "ok": bool(plugin_validation.get("ok")) and not host_errors,
        "errors": list(plugin_validation.get("errors", [])) + host_errors,
        "warnings": list(plugin_validation.get("warnings", [])),
        "checks": list(plugin_validation.get("checks", []))
        + [
            {"name": "host_case_id", "ok": result["case_id"] != "unknown", "detail": result["case_id"]},
            {"name": "host_input_unchanged", "ok": unchanged, "detail": "before/after SHA-256"},
            {"name": "host_artifacts_hashed", "ok": all(a["written"] for a in artifact_records) if artifact_records else result["status"] in ("error", "empty"), "detail": f"{len(artifact_records)} artifacts"},
            {"name": "host_permissions_subset", "ok": used.issubset({"files.read", "files.write"}), "detail": sorted(used)},
        ],
    }
    result["contract_compliance"] = contract_compliance(result, contract)
    if isinstance(result.get("permissions"), dict):
        result["permissions"]["host_used"] = (
            ["files.write"] if any(a.get("written") for a in artifact_records) else []
        )
    result["change_records"] = [
        *result.get("change_records", []),
        {"at": case.get("run_at"), "action": "host_adapter_run", "version": HOST_VERSION, "detail": f"dry_run={request['dry_run']}"},
    ]

    shared_result = sanitize_paths(result, root)
    shared_report = sanitize_paths({"host": result["host"], "request": request, "response": response}, root)
    write_json(out_dir / "result.json", shared_result)
    write_json(out_dir / "plugin_report.json", shared_report)
    print(
        json.dumps(
            {
                "status": result["status"],
                "case_id": result["case_id"],
                "entries_in": result.get("metrics", {}).get("entries_in"),
                "entries_out": result.get("metrics", {}).get("entries_out"),
                "validation_ok": result["validation"]["ok"],
                "artifacts": [a["path"] for a in artifact_records],
            },
            ensure_ascii=False,
        )
    )
    return 0 if result["validation"]["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
