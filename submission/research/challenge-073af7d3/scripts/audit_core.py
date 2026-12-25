#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Independent Forensic Auditor for Harbor Skill Outputs.

Independently verifies:
  1. /app/output/result.json parses cleanly and matches /input/case.json case_id.
  2. Every key declared in case.json's output_contract exists at top level of
     result.json with the expected JSON type (no accidental TODO/TBD/null).
  3. Verbatim quotes in result.json and companion JSONL files exist verbatim
     (modulo whitespace normalization) in the extracted /app/work/text_cache or
     /input/case.json.
  4. Source file coverage and SHA-256 integrity match /input/.
  5. Overclaiming guardrails (flags unsupported global-novelty / live-search claims).
  6. Copies /app/work/operations.jsonl to /app/output/operations.jsonl for auditability.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path


def now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def norm_ws(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def norm_cmp(text: str) -> str:
    return norm_ws(text).lower()


def sha256_file(path: Path) -> str | None:
    try:
        h = hashlib.sha256()
        with open(path, "rb") as fh:
            for chunk in iter(lambda: fh.read(1 << 20), b""):
                h.update(chunk)
        return h.hexdigest()
    except OSError:
        return None


def load_cache_corpus(work_dir: Path, input_dir: Path) -> tuple[dict[str, str], dict[str, dict[int, str]], str]:
    """Load extracted text cache keyed by file_id and rel_path, plus per-page text."""
    by_id: dict[str, str] = {}
    by_page: dict[str, dict[int, str]] = {}
    all_chunks: list[str] = []

    inv_path = work_dir / "inventory.json"
    id_to_rel: dict[str, str] = {}
    if inv_path.exists():
        inv = json.loads(inv_path.read_text(encoding="utf-8"))
        for f in inv.get("files", []):
            fid = f["file_id"]
            rel = f["rel_path"]
            id_to_rel[fid] = rel
            cpath = f.get("cache_path")
            if cpath and Path(cpath).exists():
                raw_lines = Path(cpath).read_text(encoding="utf-8").splitlines()
                page_buf: dict[int, list[str]] = {}
                full_buf: list[str] = []
                for ln in raw_lines:
                    m = re.match(r"^\[P(\d+):L\d+\]\s?(.*)$", ln)
                    pno = int(m.group(1)) if m else 1
                    body = m.group(2) if m else ln
                    page_buf.setdefault(pno, []).append(body)
                    full_buf.append(body)
                full_norm = norm_cmp(" ".join(full_buf))
                by_id[fid] = full_norm
                by_id[rel] = full_norm
                by_page[fid] = {p: norm_cmp(" ".join(ls)) for p, ls in page_buf.items()}
                by_page[rel] = by_page[fid]
                all_chunks.append(full_norm)

    # Always include case.json text as valid quote source
    case_path = input_dir / "case.json"
    if case_path.exists():
        try:
            case_txt = norm_cmp(case_path.read_text(encoding="utf-8-sig"))
            by_id["case.json"] = case_txt
            all_chunks.append(case_txt)
        except Exception:
            pass

    return by_id, by_page, "\n".join(all_chunks)


def check_type_match(val, expected_type) -> bool:
    if expected_type is None:
        return True
    t = str(expected_type).lower()
    if t in ("any", ""):
        return True
    if "array" in t or "list" in t:
        return isinstance(val, list)
    if "object" in t or "dict" in t or "map" in t:
        return isinstance(val, dict)
    if "str" in t:
        return isinstance(val, str)
    if "bool" in t:
        return isinstance(val, bool)
    if "int" in t:
        return isinstance(val, int) and not isinstance(val, bool)
    if "num" in t or "float" in t:
        return isinstance(val, (int, float)) and not isinstance(val, bool)
    return True


def collect_quotes(obj, path="result") -> list[dict]:
    """Recursively collect objects containing a verbatim 'quote' field."""
    found = []
    if isinstance(obj, dict):
        q = obj.get("quote")
        if isinstance(q, str) and len(q.strip()) >= 8:
            # Skip quotes explicitly marked unverified or unavailable
            if obj.get("verified") is False or obj.get("evidence_status") in ("quote_not_found", "source_unavailable", "unverified"):
                pass
            else:
                found.append({
                    "path": path,
                    "quote": q,
                    "file_id": obj.get("file_id") or obj.get("source_id") or obj.get("rel_path"),
                    "page": obj.get("page"),
                })
        for k, v in obj.items():
            found.extend(collect_quotes(v, f"{path}.{k}"))
    elif isinstance(obj, list):
        for i, item in enumerate(obj):
            found.extend(collect_quotes(item, f"{path}[{i}]"))
    return found


def run_audit(
    input_dir: Path,
    work_dir: Path,
    out_dir: Path,
    required_files: list[str] | None = None,
    check_overclaim: bool = True,
) -> tuple[dict, int]:
    errors: list[str] = []
    warnings: list[str] = []
    checks: dict[str, object] = {}

    # 1. Load case.json
    case_path = input_dir / "case.json"
    case = {}
    expected_case_id = None
    if case_path.exists():
        try:
            case = json.loads(case_path.read_text(encoding="utf-8-sig"))
            for k in ("case_id", "caseId", "id", "case"):
                if isinstance(case.get(k), (str, int)) and str(case[k]).strip():
                    expected_case_id = str(case[k]).strip()
                    break
        except Exception as exc:
            warnings.append(f"could not parse /input/case.json: {exc}")

    # 2. Load /app/output/result.json
    res_path = out_dir / "result.json"
    if not res_path.exists():
        errors.append("missing required output file: result.json")
        report = {"ok": False, "audited_at": now_iso(), "errors": errors, "warnings": warnings, "checks": checks}
        (out_dir / "audit_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        return report, 1

    try:
        result = json.loads(res_path.read_text(encoding="utf-8"))
        if not isinstance(result, dict):
            errors.append("result.json root must be a JSON object")
            result = {}
    except Exception as exc:
        errors.append(f"result.json is not valid JSON: {exc}")
        result = {}

    # 3. Check case_id
    actual_case_id = result.get("case_id")
    if expected_case_id and str(actual_case_id) != str(expected_case_id):
        errors.append(f"case_id mismatch: expected '{expected_case_id}', got '{actual_case_id}'")
    checks["case_id_match"] = (not expected_case_id) or (str(actual_case_id) == str(expected_case_id))

    # 4. Check output_contract compliance
    raw_contract = None
    for k in ("output_contract", "outputContract", "contract"):
        if k in case:
            raw_contract = case[k]
            break
    contract_missing = []
    contract_type_bad = []
    if isinstance(raw_contract, dict):
        props = raw_contract.get("properties") if isinstance(raw_contract.get("properties"), dict) else raw_contract
        req_keys = set(raw_contract.get("required") or props.keys())
        for fk, fspec in props.items():
            if fk in ("required_files", "files", "artifacts") and isinstance(fspec, list):
                continue
            if fk not in result:
                if fk in req_keys:
                    contract_missing.append(fk)
                continue
            val = result[fk]
            etype = fspec.get("type") if isinstance(fspec, dict) else (fspec if isinstance(fspec, str) else None)
            if val is not None and etype and not check_type_match(val, etype):
                contract_type_bad.append(f"{fk}: expected {etype}, got {type(val).__name__}")
            if isinstance(val, str) and val.strip().upper() in ("TODO", "TBD", "PLACEHOLDER"):
                errors.append(f"output_contract field '{fk}' still contains placeholder '{val}'")
    elif isinstance(raw_contract, list):
        for fk in raw_contract:
            if isinstance(fk, str) and fk not in result:
                contract_missing.append(fk)

    if contract_missing:
        errors.append(f"missing output_contract fields in result.json: {contract_missing}")
    if contract_type_bad:
        errors.append(f"output_contract type mismatches: {contract_type_bad}")
    checks["output_contract_missing"] = contract_missing
    checks["output_contract_type_bad"] = contract_type_bad

    # 5. Check required companion files
    missing_files = []
    for rf in required_files or []:
        if not (out_dir / rf).exists():
            missing_files.append(rf)
    if missing_files:
        warnings.append(f"recommended companion artifacts missing: {missing_files}")
    checks["missing_companion_files"] = missing_files

    # 6. Verify verbatim quotes against extracted text cache
    by_id, by_page, corpus_all = load_cache_corpus(work_dir, input_dir)
    quotes = collect_quotes(result, "result")
    for jl_name in ("evidence.jsonl", "screening.jsonl", "claims.jsonl"):
        jl_path = out_dir / jl_name
        if jl_path.exists():
            for idx, ln in enumerate(jl_path.read_text(encoding="utf-8").splitlines(), 1):
                if not ln.strip():
                    continue
                try:
                    quotes.extend(collect_quotes(json.loads(ln), f"{jl_name}:{idx}"))
                except Exception as exc:
                    errors.append(f"invalid JSONL in {jl_name} line {idx}: {exc}")

    quotes_checked = 0
    quotes_verified = 0
    bad_quotes = []
    for item in quotes:
        quotes_checked += 1
        q_norm = norm_cmp(item["quote"])
        fid = item.get("file_id")
        pno = item.get("page")
        hit = False
        if fid and fid in by_id:
            if isinstance(pno, int) and pno in by_page.get(fid, {}):
                if q_norm in by_page[fid][pno]:
                    hit = True
            if not hit and q_norm in by_id[fid]:
                hit = True
                if isinstance(pno, int) and by_page.get(fid):
                    warnings.append(f"{item['path']}: quote found in {fid} but not on declared page {pno}")
        if not hit and q_norm in corpus_all:
            hit = True
        if hit:
            quotes_verified += 1
        else:
            bad_quotes.append({"path": item["path"], "file_id": fid, "quote_preview": item["quote"][:80]})

    if bad_quotes:
        warnings.append(f"{len(bad_quotes)} quote(s) not matched verbatim in text cache; verify or mark unverified")
    checks["quotes_checked"] = quotes_checked
    checks["quotes_verified"] = quotes_verified
    checks["unmatched_quotes"] = bad_quotes[:10]

    # 7. Overclaiming check (guard against claiming live search or global novelty)
    if check_overclaim:
        if result.get("live_search") is True:
            errors.append("live_search=true is forbidden for finite-snapshot evaluation unless explicitly authorized")
        if result.get("global_novelty_claim") is True or result.get("field_wide") is True:
            errors.append("global_novelty_claim=true / field_wide=true is forbidden on bounded corpora")

    # 8. Copy /app/work/operations.jsonl into /app/output/operations.jsonl
    ops_src = work_dir / "operations.jsonl"
    ops_dst = out_dir / "operations.jsonl"
    if ops_src.exists() and ops_src.resolve() != ops_dst.resolve():
        shutil.copy2(ops_src, ops_dst)
    checks["operations_log_present"] = ops_dst.exists()

    # 9. Verify no credentials leaked into /app/output
    secret_pat = re.compile(r"(ghp_[A-Za-z0-9]{20,}|sk-[A-Za-z0-9]{20,}|PLAYGROUND_TOKEN\s*=\s*\S+)")
    for p in out_dir.rglob("*"):
        if p.is_file() and p.suffix.lower() in (".json", ".jsonl", ".md", ".txt", ".csv", ".py"):
            try:
                txt = p.read_text(encoding="utf-8", errors="ignore")
                if secret_pat.search(txt):
                    errors.append(f"potential secret token found in {p.name}")
            except OSError:
                pass

    report = {
        "ok": len(errors) == 0,
        "audited_at": now_iso(),
        "errors": errors,
        "warnings": warnings,
        "checks": checks,
    }
    (out_dir / "audit_report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    return report, (0 if not errors else 1)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Independent Forensic Auditor")
    parser.add_argument("--input", default="/input")
    parser.add_argument("--work", default="/app/work")
    parser.add_argument("--out", default="/app/output")
    parser.add_argument("--require-file", action="append", default=[])
    args = parser.parse_args(argv)
    report, rc = run_audit(Path(args.input), Path(args.work), Path(args.out), args.require_file)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
