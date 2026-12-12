#!/usr/bin/env python3
"""Independent validator for the G03 local-edit package."""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import figurekit as fk  # noqa: E402


def merge(spans):
    spans = sorted(spans)
    out = []
    for a, b in spans:
        if out and a <= out[-1][1]:
            out[-1] = (out[-1][0], max(out[-1][1], b))
        else:
            out.append((a, b))
    return out


def strip_spans(text, spans):
    for a, b in reversed(merge(spans)):
        text = text[:a] + text[b:]
    return text


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", default="/input/case.json")
    ap.add_argument("--result", default="/app/output/result.json")
    ap.add_argument("--report", default="/app/output/validation.json")
    args = ap.parse_args(argv)
    out = os.path.dirname(os.path.abspath(args.result))
    case = fk.load_case(args.input)
    result = fk.read_json(args.result, {}) or {}
    val = fk.Validation()

    val.check("result-present", bool(result), "result.json missing")
    val.check("case-id", str(result.get("case_id")) == fk.case_id_of(case),
              f"{result.get('case_id')} != {fk.case_id_of(case)}")
    val.check("status", result.get("status") in ("ok", "partial", "empty", "error"),
              str(result.get("status")))
    contract = fk.contract_copy(case)
    if contract is not None:
        val.check("contract-preserved", result.get("output_contract") == contract,
                  "output_contract not verbatim")
    for a in result.get("artifacts") or []:
        p = os.path.join(out, a.get("path", ""))
        if not os.path.isfile(p):
            val.check(f"artifact:{a.get('path')}", False, "missing")
        else:
            val.check(f"hash:{os.path.basename(p)}", fk.sha256(p) == a.get("sha256"), "sha mismatch")

    final = os.path.join(out, "figure.svg")
    base = None
    for key in ("base", "base_figure", "figure", "svg"):
        p = fk.resolve_path(fk.case_get(case, key), os.path.dirname(os.path.abspath(args.input)))
        if p and os.path.isfile(p):
            base = p
            break
    if not base:
        base = None
    val.check("figure-svg", os.path.isfile(final), "figure.svg missing")
    if os.path.isfile(final):
        try:
            fk.SVGDocument(final)
        except Exception as exc:  # noqa: BLE001
            val.check("svg-parse", False, str(exc))

    manifest = fk.read_json(os.path.join(out, "version_manifest.json"), {}) or {}
    versions = manifest.get("versions") or []
    val.check("manifest-versions", len(versions) >= 2, f"{len(versions)} versions")
    ids = [v.get("id") for v in versions]
    for v in versions:
        p = v.get("path")
        if p and os.path.isfile(p):
            val.check(f"version-hash:{v.get('id')}", fk.sha256(p) == v.get("sha256"),
                      "version hash mismatch")
    # chain: every edited version names the previous id as parent
    for prev, cur in zip(versions, versions[1:]):
        val.check(f"chain:{cur.get('id')}", cur.get("parent") == prev.get("id"),
                  f"parent {cur.get('parent')} != {prev.get('id')}")

    # protected elements unchanged
    if base and os.path.isfile(base) and os.path.isfile(final):
        try:
            bdoc = fk.SVGDocument(base)
            fdoc = fk.SVGDocument(final)
            protected = []
            for key in ("protected", "protect", "locked", "protected_elements"):
                v = fk.case_get(case, key)
                if isinstance(v, list):
                    protected.extend(x.lstrip("#") if isinstance(x, str) else (x.get("id") if isinstance(x, dict) else None)
                                     for x in v)
            for eid in [p for p in protected if p]:
                b = bdoc.get_element_by_id(eid)
                f = fdoc.get_element_by_id(eid)
                if b is None or f is None:
                    val.check(f"protected-present:{eid}", False, "missing in base/final")
                else:
                    val.check(f"protected-hash:{eid}", fk.stable_hash_subtree(b) == fk.stable_hash_subtree(f),
                              "protected element changed")
            # outside-target bytes
            targets = set()
            for rnd in manifest.get("rounds") or []:
                pass
            changes = fk.read_json(os.path.join(out, "changes.json"), {}) or {}
            for a in changes.get("applied") or []:
                targets.add(a["target"].lstrip("#"))
            sa, sb = [], []
            for eid in targets:
                # attribute edits are proven on start tags; text edits on inner text
                kind = "attribute"
                for a in changes.get("applied") or []:
                    if a["target"].lstrip("#") == eid:
                        kind = a.get("kind", "attribute")
                if kind == "text":
                    x = fk.inner_span(Path(base).read_text(encoding="utf-8", errors="replace"), eid)
                    y = fk.inner_span(Path(final).read_text(encoding="utf-8", errors="replace"), eid)
                else:
                    x = fk.attr_span(Path(base).read_text(encoding="utf-8", errors="replace"), eid)
                    y = fk.attr_span(Path(final).read_text(encoding="utf-8", errors="replace"), eid)
                if x:
                    sa.append(x)
                if y:
                    sb.append(y)
            if sa and sb:
                left = strip_spans(Path(base).read_text(encoding="utf-8", errors="replace"), sa)
                right = strip_spans(Path(final).read_text(encoding="utf-8", errors="replace"), sb)
                val.check("outside-bytes-preserved", left == right,
                          f"{len(left)} vs {len(right)} chars outside edited spans")
        except Exception as exc:  # noqa: BLE001
            val.check("protected-check", False, str(exc))

    diff = os.path.join(out, "diff.patch")
    val.check("diff-present", os.path.isfile(diff), "diff.patch missing")
    if os.path.isfile(diff):
        val.check("diff-content", "---" in Path(diff).read_text(encoding="utf-8"),
                  "diff has no unified-diff header")
    png = os.path.join(out, "figure.png")
    if os.path.isfile(png):
        info = fk.png_info(png)
        val.check("png-readable", "error" not in info, info.get("error", ""))
        val.check("png-nonblank", info.get("nonwhite_fraction", 0) > 0.005, "blank")
    else:
        val.check("png-present", False, "figure.png missing")
    val.check("result-validation", bool((result.get("validation") or {}).get("ok")),
              "result.validation.ok false")
    rep = val.as_dict()
    fk.write_json(args.report, rep)
    print(json.dumps({"ok": rep["ok"], "errors": len(rep["errors"]),
                      "warnings": len(rep["warnings"])}, ensure_ascii=False))
    for e in rep["errors"]:
        print("ERROR:", e)
    return 0 if rep["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
