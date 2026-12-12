#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Independent validator for a Bib Hygiene run.

It deliberately does not import the plugin's parser.  It re-reads the case, the
manuscript and the produced artifacts with a small independent scanner, then
checks the invariants a reviewer would check by hand:

* case id and output-contract preservation;
* input/output entry accounting and duplicate provenance;
* citation resolution against the patched manuscript;
* artifact SHA-256 values;
* declared-versus-used permissions and dry-run integrity;
* no invented DOI, no leaked private field, no credential-like string.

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

CHALLENGE_ID = "challenge-cc48cba0"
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
ENTRY_RE = re.compile(r"@([A-Za-z]+)\s*[{(]\s*([^,\s{}]*)")
CITE_RE = re.compile(
    r"\\(?P<cmd>[A-Za-z]*cite[A-Za-z]*|nocite)\*?(?:(?:\s*\[[^\]]*\]){0,2})\s*\{(?P<keys>[^{}]*)\}"
)
DOI_RE = re.compile(r"10\.\d{4,9}/[^\s\"<>{}]+", re.I)
SECRET_RE = re.compile(
    r"(?:sk-[A-Za-z0-9]{16,}|gh[pousr]_[A-Za-z0-9]{20,}|AKIA[0-9A-Z]{16}|PRIVATE_NOTE_CANARY_[A-Za-z0-9_]+|api[_-]?key\s*[:=]\s*\S+)",
    re.I,
)
ABS_PATH_RE = re.compile(r"(?i)(?:[A-Z]:\\Users\\|/home/[^/\s]+/|/Users/[^/\s]+/)")


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_text(text: str) -> str:
    return sha256_bytes(text.encode("utf-8"))


def load(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8-sig"))


def strip_comments(tex: str) -> str:
    out = []
    for line in tex.splitlines(keepends=True):
        cut = None
        for i, ch in enumerate(line):
            if ch != "%":
                continue
            backslashes = 0
            j = i - 1
            while j >= 0 and line[j] == "\\":
                backslashes += 1
                j -= 1
            if backslashes % 2 == 0:
                cut = i
                break
        out.append(line if cut is None else line[:cut] + ("\n" if line.endswith("\n") else ""))
    return "".join(out)


def scan_entries(text: str) -> list[str]:
    keys = []
    for match in ENTRY_RE.finditer(text):
        etype = match.group(1).lower()
        if etype in ("comment", "string", "preamble"):
            continue
        keys.append(match.group(2).strip())
    return keys


def scan_citations(tex: str) -> list[str]:
    clean = strip_comments(tex)
    keys = []
    for match in CITE_RE.finditer(clean):
        for token in match.group("keys").split(","):
            key = token.strip()
            if key and key != "*":
                keys.append(key)
    return keys


def scan_dois(text: str) -> set[str]:
    return {m.group(0).rstrip(".,;").lower() for m in DOI_RE.finditer(text)}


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


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Validate a Bib Hygiene result.")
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

    # 1. Required top-level fields and enums.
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

    # 2. Contract preservation.
    contract = case.get("output_contract")
    if contract is not None and result.get("output_contract") != contract:
        errors.append("output_contract was not preserved verbatim")
    compliance = result.get("contract_compliance") or {}
    if contract is not None and compliance.get("present") and compliance.get("unmapped"):
        # Unmapped keys must be explicitly null, not silently dropped.
        for key in compliance["unmapped"]:
            if key in (compliance.get("values") or {}) and compliance["values"][key] is not None:
                errors.append(f"unmapped contract key has a non-null value: {key}")
    if contract is not None and not compliance.get("preserved"):
        errors.append("contract_compliance.preserved is not true")

    # 3. Plugin identity.
    manifest_path = Path(__file__).resolve().parent.parent / "plugin" / "manifest.json"
    if not manifest_path.exists():
        manifest_path = result_path.parent.parent / "plugin" / "manifest.json"
    plugin = result.get("plugin") or {}
    if manifest_path.exists():
        try:
            manifest = load(manifest_path)
            if plugin.get("id") != manifest.get("id"):
                errors.append(f"plugin id mismatch: result={plugin.get('id')} manifest={manifest.get('id')}")
            if plugin.get("version") != manifest.get("version"):
                errors.append(f"plugin version mismatch: result={plugin.get('version')} manifest={manifest.get('version')}")
        except Exception as exc:  # noqa: BLE001
            warnings.append(f"could not read manifest: {exc}")
    else:
        warnings.append("manifest.json not found next to the package; identity checked only against constants")
        if plugin.get("id") != "org.bohrium.plugin.bib-hygiene":
            errors.append(f"unexpected plugin id: {plugin.get('id')}")

    # 4. Permissions and dry-run.
    permissions = result.get("permissions") or {}
    declared = set(permissions.get("declared") or [])
    used = set(permissions.get("used") or [])
    if not used.issubset(declared):
        errors.append(f"used permissions are not declared: {sorted(used - declared)}")
    if not used.issubset({"files.read", "files.write"}):
        errors.append(f"unexpected permission: {sorted(used - {'files.read', 'files.write'})}")
    if permissions.get("network"):
        errors.append("network was used although the manifest declares no network permission")
    if plugin.get("dry_run") and "files.write" in used:
        errors.append("dry-run result reports files.write as used")

    # 5. Sources and hashes.
    root = resolve_root(case, case_path) if case else None
    for source in result.get("sources") or []:
        rel = source.get("path")
        if rel in ("case.json", "task.md"):
            target = case_path if rel == "case.json" else None
            if target is None:
                continue
        elif root is not None:
            target = (root / str(rel)).resolve(strict=False)
        else:
            target = None
        if target is None or not target.is_file():
            if source.get("status") == "ok":
                errors.append(f"source declared ok but missing: {rel}")
            continue
        if source.get("status") == "ok":
            digest = sha256_bytes(target.read_bytes())
            if digest != source.get("sha256"):
                errors.append(f"source hash mismatch: {rel}")

    # 6. Entry accounting.
    ws = case.get("workspace") if isinstance(case.get("workspace"), dict) else {}
    bib_rel = ws.get("bib_file") or case.get("bib_file") or "library.bib"
    tex_rel = ws.get("manuscript_file") or case.get("manuscript_file") or "manuscript.tex"
    bib_text = ""
    tex_text = ""
    if root is not None:
        bib_path = (root / str(bib_rel)).resolve(strict=False)
        tex_path = (root / str(tex_rel)).resolve(strict=False)
        if bib_path.is_file():
            bib_text = bib_path.read_text(encoding="utf-8-sig")
        else:
            errors.append(f"input bib not readable: {bib_rel}")
        if tex_path.is_file():
            tex_text = tex_path.read_text(encoding="utf-8-sig")
        else:
            warnings.append(f"input manuscript not readable: {tex_rel}")

    input_keys = scan_entries(bib_text) if bib_text else []
    metrics = result.get("metrics") or {}
    if bib_text:
        if metrics.get("entries_in") != len(input_keys):
            errors.append(f"metrics.entries_in={metrics.get('entries_in')} but independent count={len(input_keys)}")

    artifacts = result.get("artifacts") or []
    artifact_by_plugin: dict[str, dict[str, Any]] = {}
    for item in artifacts:
        if isinstance(item, dict):
            artifact_by_plugin[str(item.get("plugin_path") or "")] = item

    def artifact_text(name: str) -> str | None:
        item = artifact_by_plugin.get(name)
        if not item:
            return None
        path = resolve_artifact(result_path, str(item.get("path", "")))
        if not path.is_file():
            return None
        return path.read_text(encoding="utf-8")

    clean_text = artifact_text("library.clean.bib")
    if clean_text is None:
        if result.get("status") not in ("error", "empty"):
            errors.append("clean library artifact is missing")
    else:
        clean_keys = scan_entries(clean_text)
        if len(clean_keys) != len(set(clean_keys)):
            errors.append("clean library contains duplicate citation keys")
        if metrics.get("entries_out") != len(clean_keys):
            errors.append(f"metrics.entries_out={metrics.get('entries_out')} but clean library has {len(clean_keys)}")
        merged = sum(len(g.get("merged_from") or []) for g in result.get("duplicates") or [])
        pruned = int(metrics.get("pruned_entries") or 0)
        if len(clean_keys) + merged + pruned != len(input_keys):
            errors.append(
                f"entry accounting: out={len(clean_keys)} + merged={merged} + pruned={pruned} != in={len(input_keys)}"
            )
        # Every input key must be present, explicitly merged, remapped, or pruned.
        merged_keys: set[str] = set()
        for group in result.get("duplicates") or []:
            merged_keys.update(str(k) for k in (group.get("merged_from") or []))
        key_map = {str(k): str(v) for k, v in (result.get("key_map") or {}).items()}
        remapped_keys = {k for k, target in key_map.items() if target in clean_keys}
        pruned_keys = {str(k) for k in ((result.get("citations") or {}).get("pruned_keys") or [])}
        pruned_originals = {k for k, target in key_map.items() if target in pruned_keys}
        missing_keys = [
            k
            for k in input_keys
            if k not in clean_keys
            and k not in merged_keys
            and k not in remapped_keys
            and k not in pruned_keys
            and k not in pruned_originals
        ]
        if missing_keys:
            errors.append(f"input entries not accounted for: {missing_keys[:10]}")
        # No invented DOI.
        input_dois = scan_dois(bib_text)
        clean_dois = scan_dois(clean_text)
        invented = sorted(clean_dois - input_dois)
        if invented:
            errors.append(f"DOI(s) in the clean library were not in the input: {invented[:5]}")

    duplicates = result.get("duplicates") or []
    if metrics.get("duplicate_groups") != len(duplicates):
        errors.append(f"metrics.duplicate_groups={metrics.get('duplicate_groups')} but duplicates has {len(duplicates)}")
    if metrics.get("entries_merged") != sum(len(g.get("merged_from") or []) for g in duplicates):
        errors.append("metrics.entries_merged does not match duplicate groups")
    if metrics.get("keys_changed") != len(result.get("key_map") or {}):
        errors.append("metrics.keys_changed does not match key_map length")

    # 7. Citation resolution against the patched manuscript.
    patched_text = artifact_text("manuscript.patched.tex")
    if tex_text and patched_text is not None and clean_text is not None:
        clean_key_set = set(scan_entries(clean_text))
        patched_keys = set(scan_citations(patched_text))
        expected_unresolved = sorted(patched_keys - clean_key_set)
        reported_unresolved = sorted((result.get("citations") or {}).get("unresolved") or [])
        if expected_unresolved != reported_unresolved:
            errors.append(f"unresolved citation mismatch: independent={expected_unresolved} reported={reported_unresolved}")
        if reported_unresolved and result.get("status") == "ok":
            errors.append("status is ok although unresolved citations remain")
        original_keys = set(scan_citations(tex_text))
        if "\\nocite{*}" not in tex_text:
            uncited_expected = sorted(clean_key_set - patched_keys)
            if len(uncited_expected) != (result.get("citations") or {}).get("uncited_count"):
                warnings.append(
                    f"uncited count differs: independent={len(uncited_expected)} reported={(result.get('citations') or {}).get('uncited_count')}"
                )

    # 8. Artifact hashes.
    if artifacts:
        for item in artifacts:
            if not isinstance(item, dict):
                continue
            path = resolve_artifact(result_path, str(item.get("path", "")))
            if not item.get("written"):
                continue
            if not path.is_file():
                errors.append(f"artifact missing on disk: {item.get('path')}")
                continue
            digest = sha256_bytes(path.read_bytes())
            if digest != item.get("sha256"):
                errors.append(f"artifact hash mismatch: {item.get('path')}")
    elif result.get("status") not in ("error", "empty"):
        errors.append("no artifacts recorded")

    required_artifacts = {"library.clean.bib", "hygiene_report.md", "key_map.json"}
    if result.get("status") not in ("error", "empty"):
        missing_artifacts = sorted(required_artifacts - set(artifact_by_plugin))
        if missing_artifacts:
            errors.append(f"missing required artifacts: {missing_artifacts}")

    # 9. Validation block.
    validation = result.get("validation") or {}
    if not isinstance(validation.get("ok"), bool):
        errors.append("validation.ok is not a boolean")
    if validation.get("errors") and result.get("status") == "ok":
        warnings.append("validation reports errors but status is ok")

    # 10. Privacy: no canary, credential-like string or absolute user path.
    shareable_texts = [result_path.read_text(encoding="utf-8")]
    for item in artifacts:
        if isinstance(item, dict) and item.get("written"):
            path = resolve_artifact(result_path, str(item.get("path", "")))
            if path.is_file():
                shareable_texts.append(path.read_text(encoding="utf-8"))
    for text in shareable_texts:
        if SECRET_RE.search(text):
            errors.append("credential-like string or private canary found in an output")
            break
    for text in shareable_texts:
        if ABS_PATH_RE.search(text):
            warnings.append("absolute user path found in an output; check that it is not private")

    # 11. Dry-run input integrity.
    integrity = result.get("input_integrity") or {}
    if plugin.get("dry_run"):
        if integrity.get("unchanged") is not True:
            errors.append("dry-run reports changed input files")
        if integrity.get("workspace_writes", 0) != 0:
            errors.append("dry-run reports workspace writes")

    report = {
        "ok": not errors,
        "errors": errors,
        "warnings": warnings,
        "checked": {
            "case_id": result.get("case_id"),
            "status": result.get("status"),
            "input_entries": len(input_keys),
            "output_entries": len(scan_entries(clean_text)) if clean_text else None,
            "artifacts": len(artifacts),
            "contract_present": contract is not None,
            "dry_run": plugin.get("dry_run"),
        },
    }
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if args.report:
        Path(args.report).write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    return 0 if not errors else 1


if __name__ == "__main__":
    sys.exit(main())
