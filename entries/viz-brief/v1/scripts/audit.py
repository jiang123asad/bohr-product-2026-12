#!/usr/bin/env python3
"""Independent post-run audit for the semantic figure builder.

Reads only the written artifacts (result.json, chart_spec.json, data_used.csv,
caption.md, figure.svg, figure.png, figure.pdf) and the original input, then
checks:

1. output_contract field checklist: every contract key is present, has the
   expected type, is non-empty and is recorded in contract_compliance;
2. per-panel evidence locators: caption paragraph, SVG panel label, SVG group
   and n labels, data_used rows, source_row span and source table columns;
3. numeric and unit re-check: group means / SD / CI / n are recomputed from
   data_used.csv and compared with chart_spec.json; every plotted value is
   matched to the exact source row and source column; column unit and caption
   unit are compared;
4. export checks: SVG keeps editable text and no raster/script, PNG pHYs dpi,
   PNG and SVG physical width agree, PDF header and embedded fonts;
5. anomaly split: hard inconsistencies stay in ``errors``; outliers, excluded
   rows, duplicates, degradation and palette failures are listed separately
   under ``anomalies`` / ``uncertainty`` / ``missing``.

The checks are plain functions over data, so they can be reused without IO
(``contract_checklist``, ``detect_outliers``, ``_recompute_panel``,
``png_info``, ``svg_info``, ``pdf_info``).

    python audit.py --input /input/case.json --out /app/output
    python audit.py --input case.json --out out --input-dir input --report audit.json
"""
from __future__ import annotations

import argparse
import csv
import html
import json
import math
import re
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as C  # noqa: E402

CHALLENGE_ID = "challenge-9562cc8d"

RESULT_REQUIRED = ["case_id", "challenge_id", "status", "summary", "artifacts", "evidence",
                   "uncertainty", "missing", "sources", "change_records", "validation"]

TYPE_WORDS = {"array": "list", "list": "list", "object": "dict", "dict": "dict", "string": "str",
              "str": "str", "number": "number", "float": "number", "integer": "int", "int": "int",
              "boolean": "bool", "bool": "bool", "null": "null"}

# Copied characters produced when UTF-8 text ("±", "×", "Δ", "—") is mis-decoded as
# GBK/CP936. Kept as escapes so this source file itself stays clean UTF-8.
MOJIBAKE_MARKERS = "\u9357\u9474\u95b3\u94fb\u77f7"


# --------------------------------------------------------------------------- #
# pure type / contract helpers
# --------------------------------------------------------------------------- #


def type_name(value) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "bool"
    if isinstance(value, int):
        return "int"
    if isinstance(value, float):
        return "number"
    if isinstance(value, str):
        return "str"
    if isinstance(value, list):
        return "list"
    if isinstance(value, dict):
        return "dict"
    return type(value).__name__


def expected_type(spec):
    if isinstance(spec, str):
        return TYPE_WORDS.get(spec.strip().lower())
    if isinstance(spec, bool):
        return "bool"
    if isinstance(spec, dict):
        return "dict"
    if isinstance(spec, list):
        return "list"
    if isinstance(spec, (int, float)):
        return "number"
    return None


def contract_keys(contract) -> list[tuple[str, object]]:
    if isinstance(contract, dict):
        return [(str(k), contract[k]) for k in contract]
    if isinstance(contract, list):
        return [(str(k), None) for k in contract]
    if isinstance(contract, str) and contract.strip():
        return [(contract.strip(), None)]
    return []


def _non_empty(value) -> bool:
    if value is None:
        return False
    if isinstance(value, (str, list, dict)):
        return len(value) > 0
    return True


def contract_checklist(case: dict, result: dict) -> dict:
    """Check every output_contract key and the fixed result.json fields."""
    contract = case.get("output_contract") if isinstance(case, dict) else None
    result = result if isinstance(result, dict) else {}
    mapped = (result.get("contract_compliance") or {}).get("mapped") or {}
    items = []
    for key, spec in contract_keys(contract):
        exp = expected_type(spec)
        present = key in result and result.get(key) is not None
        actual = type_name(result.get(key)) if present else "absent"
        type_ok = exp is None or actual == exp
        ne = _non_empty(result.get(key)) if present else False
        ok = bool(present and type_ok and ne)
        detail = f"present={present} expected={exp or 'any'} actual={actual} non_empty={ne}"
        items.append({"key": key, "expected": exp or "any", "present": present, "actual_type": actual,
                      "non_empty": ne, "mapped_to": mapped.get(key), "ok": ok, "detail": detail})
    fixed = []
    for key in RESULT_REQUIRED:
        present = key in result and result.get(key) is not None
        fixed.append({"key": key, "present": present,
                      "actual_type": type_name(result.get(key)) if present else "absent", "ok": present})
    return {"contract_present": contract is not None, "contract_type": type_name(contract),
            "items": items, "required_fields": fixed,
            "ok": all(i["ok"] for i in items) and all(f["ok"] for f in fixed)}


# --------------------------------------------------------------------------- #
# pure file metadata helpers
# --------------------------------------------------------------------------- #


_TEXT_RE = re.compile(r"<text\b[^>]*>(.*?)</text>", re.S | re.I)
_TAG_RE = re.compile(r"<[^>]+>")
_SVG_W = re.compile(r"<svg\b[^>]*\bwidth=\"\s*([0-9.]+)pt\"", re.I)
_SVG_H = re.compile(r"<svg\b[^>]*\bheight=\"\s*([0-9.]+)pt\"", re.I)


def svg_info(path) -> dict:
    p = Path(path)
    out = {"path": str(p), "exists": p.exists()}
    if not p.exists():
        return out
    raw = p.read_text(encoding="utf-8", errors="replace")
    nodes = []
    for m in _TEXT_RE.finditer(raw):
        txt = html.unescape(_TAG_RE.sub("", m.group(1))).strip()
        if txt:
            nodes.append(txt)
    out.update({
        "bytes": p.stat().st_size,
        "text_nodes": nodes,
        "text_count": len(nodes),
        "image_count": len(re.findall(r"<image\b", raw, re.I)),
        "script_count": len(re.findall(r"<script\b", raw, re.I)),
        "foreign_object_count": len(re.findall(r"<foreignObject\b", raw, re.I)),
        "width_pt": None, "height_pt": None,
    })
    w, h = _SVG_W.search(raw), _SVG_H.search(raw)
    if w:
        out["width_pt"] = float(w.group(1))
        out["width_mm"] = round(out["width_pt"] * 25.4 / 72.0, 2)
    if h:
        out["height_pt"] = float(h.group(1))
        out["height_mm"] = round(out["height_pt"] * 25.4 / 72.0, 2)
    return out


def png_info(path) -> dict:
    p = Path(path)
    out = {"path": str(p), "exists": p.exists()}
    if not p.exists():
        return out
    data = p.read_bytes()
    out.update({"bytes": len(data), "magic": data[:8] == b"\x89PNG\r\n\x1a\n",
                "width": None, "height": None, "dpi": None, "dpi_x": None})
    if not out["magic"]:
        return out
    pos = 8
    while pos + 8 <= len(data):
        length = struct.unpack(">I", data[pos:pos + 4])[0]
        ctype = data[pos + 4:pos + 8]
        chunk = data[pos + 8:pos + 8 + length]
        if ctype == b"IHDR" and length >= 8:
            out["width"], out["height"] = struct.unpack(">II", chunk[:8])
        elif ctype == b"pHYs" and length >= 9:
            xppm, _yppm, unit = struct.unpack(">IIB", chunk[:9])
            if unit == 1:
                out["dpi_x"] = round(xppm * 0.0254, 2)
                out["dpi"] = round(xppm * 0.0254)
        elif ctype == b"IEND":
            break
        pos += 12 + length
    return out


def pdf_info(path) -> dict:
    p = Path(path)
    out = {"path": str(p), "exists": p.exists()}
    if not p.exists():
        return out
    data = p.read_bytes()
    out.update({
        "bytes": len(data),
        "magic": data[:5] == b"%PDF-",
        "font_embedded": bool(re.search(rb"/FontFile[23]?", data)),
        "raster_image": bool(re.search(rb"/Subtype\s*/Image", data)),
        "page_count": len(re.findall(rb"/Type\s*/Page[^s]", data)),
    })
    return out


def detect_outliers(pairs, min_n: int = 4):
    """Tukey 1.5xIQR fence within one group.

    ``pairs`` is a list of ``(key, value)``; returns ``(flagged, low, high)``
    where ``flagged`` lists the ``(key, value)`` pairs outside the fences.
    Groups smaller than ``min_n`` or with zero IQR are not screened (no flag).
    """
    clean = []
    for key, value in pairs:
        try:
            v = float(value)
        except (TypeError, ValueError):
            continue
        if math.isfinite(v):
            clean.append((key, v))
    if len(clean) < min_n:
        return [], None, None
    st = C.summary_stats([v for _, v in clean])
    iqr = st["q3"] - st["q1"]
    if iqr <= 0:
        return [], None, None
    low, high = st["q1"] - 1.5 * iqr, st["q3"] + 1.5 * iqr
    flagged = [(k, v) for k, v in clean if v < low or v > high]
    return flagged, low, high


def column_unit(column):
    """Split an optional unit from a column header; same rule as run.header_unit."""
    if not column:
        return column, None
    m = re.match(r"^(.*?)[\s_]*[\(\[]([^\)\]]+)[\)\]]\s*$", str(column))
    if m:
        return m.group(1).strip(), m.group(2).strip()
    toks = re.split(r"[_\s]+", str(column))
    for i in range(1, len(toks)):
        cand = C.normalize_unit("/".join(toks[i:]))
        if cand in C.UNIT_BASE:
            return "_".join(toks[:i]), cand
    return str(column), None


# --------------------------------------------------------------------------- #
# numeric re-check
# --------------------------------------------------------------------------- #


def _close(a, b, rel: float = 1e-6, abs_: float = 1e-6) -> bool:
    if a is None or b is None:
        return a is None and b is None
    try:
        return math.isclose(float(a), float(b), rel_tol=rel, abs_tol=abs_)
    except (TypeError, ValueError):
        return str(a) == str(b)


def _xkey(x):
    try:
        return ("n", round(float(x), 9))
    except (TypeError, ValueError):
        return ("s", str(x).strip().replace("T", " ")[:19])


def _crit(n: int, alpha: float = 0.05) -> float:
    if n > 1:
        try:
            from scipy import stats as st  # type: ignore
            return float(st.t.ppf(1 - alpha / 2, n - 1))
        except Exception:
            pass
    return 1.96


def _mean_sd(vals):
    n = len(vals)
    m = sum(vals) / n
    sd = math.sqrt(sum((v - m) ** 2 for v in vals) / (n - 1)) if n > 1 else 0.0
    return n, m, sd


def _error_bounds(vals, rule: str):
    n, m, sd = _mean_sd(vals)
    se = sd / math.sqrt(n)
    rule = str(rule or "ci").lower()
    if rule == "sd":
        return m - sd, m + sd
    if rule == "se":
        return m - se, m + se
    if rule == "none":
        return m, m
    if rule == "iqr":
        st = C.summary_stats(vals)
        return st["q1"], st["q3"]
    half = _crit(n) * se
    return m - half, m + half


def _recompute_panel(panel: dict, rows: list[dict], error: str = "ci") -> list[dict]:
    """Recompute summaries from data_used rows and compare with chart_spec."""
    chart = str(panel.get("chart") or "").lower()
    checks: list[dict] = []

    def add(name, ok, detail=""):
        checks.append({"check": name, "ok": bool(ok), "detail": detail})

    if chart in {"bar", "dot", "box", "violin"}:
        buckets: dict[str, list[float]] = {}
        for r in rows:
            try:
                buckets.setdefault(str(r.get("group") or "all"), []).append(float(r.get("y")))
            except (TypeError, ValueError):
                continue
        spec_map = {str(g.get("group")): g for g in (panel.get("groups") or []) if isinstance(g, dict)}
        add("groups-match", set(buckets) == set(spec_map),
            f"data_used={sorted(buckets)} chart_spec={sorted(spec_map)}")
        for g, vals in buckets.items():
            sg = spec_map.get(g)
            if not sg:
                continue
            n, m, sd = _mean_sd(vals)
            ok = int(sg.get("n", -1)) == n
            if "mean" in sg:
                ok = ok and _close(sg.get("mean"), m)
            if "sd" in sg:
                ok = ok and _close(sg.get("sd"), sd)
            detail = f"{g}: n={n}, mean={m:.6g}, sd={sd:.6g}"
            if chart in {"bar", "dot"}:
                lo, hi = _error_bounds(vals, error)
                ci_lo, ci_hi = _error_bounds(vals, "ci")
                if "ci_low" in sg:
                    ok = ok and _close(sg.get("ci_low"), ci_lo) and _close(sg.get("ci_high"), ci_hi)
                if "error_low" in sg:
                    ok = ok and _close(sg.get("error_low"), lo) and _close(sg.get("error_high"), hi)
                detail += f", error={lo:.6g}..{hi:.6g}"
            add(f"summary:{g}", ok, detail)
    elif chart == "line":
        buckets: dict[str, dict] = {}
        for r in rows:
            try:
                y = float(r.get("y"))
            except (TypeError, ValueError):
                continue
            g = str(r.get("group") if r.get("group") not in (None, "") else "all")
            buckets.setdefault(g, {}).setdefault(_xkey(r.get("x")), []).append(y)
        spec_groups = {str(sg.get("group")): sg for sg in (panel.get("groups") or []) if isinstance(sg, dict)}
        add("line-groups-match", set(buckets) == set(spec_groups),
            f"data_used={sorted(buckets)} chart_spec={sorted(spec_groups)}")
        for g, sg in spec_groups.items():
            pts = sg.get("points") or []
            by_x = buckets.get(g, {})
            add(f"line-points:{g}", len(pts) == len(by_x), f"{len(pts)} vs {len(by_x)}")
            bad = []
            for p in pts:
                vals = by_x.get(_xkey(p.get("x")))
                if not vals:
                    bad.append(f"x={p.get('x')} missing")
                    continue
                n, m, _sd = _mean_sd(vals)
                if int(p.get("n", -1)) != n or not _close(p.get("mean"), m):
                    bad.append(f"x={p.get('x')}: spec n={p.get('n')} mean={p.get('mean')} vs data n={n} mean={m:.6g}")
            add(f"line-summary:{g}", not bad, "; ".join(bad[:5]))
    elif chart == "histogram":
        vals = []
        for r in rows:
            try:
                vals.append(float(r.get("y")))
            except (TypeError, ValueError):
                continue
        ok = len(vals) == int(panel.get("n", -1)) and len(vals) > 0
        detail = f"data_used n={len(vals)} vs chart_spec n={panel.get('n')}"
        if vals and panel.get("median") is not None:
            med = C.summary_stats(vals)["median"]
            ok = ok and _close(panel.get("median"), med)
            detail += f", median={med:.6g}"
        if panel.get("bins") is not None:
            ok = ok and int(panel.get("bins")) > 0
        add("histogram-summary", ok, detail)
    elif chart == "scatter":
        buckets: dict[str, int] = {}
        for r in rows:
            g = str(r.get("group") if r.get("group") not in (None, "") else "all")
            buckets[g] = buckets.get(g, 0) + 1
        for sg in panel.get("groups") or []:
            if not isinstance(sg, dict):
                continue
            g = str(sg.get("group"))
            if sg.get("n") is not None:
                add(f"scatter-n:{g}", int(sg.get("n")) == buckets.get(g, 0),
                    f"{sg.get('n')} vs {buckets.get(g, 0)}")
    elif chart == "stacked_bar":
        x_levels = [str(v) for v in (panel.get("x_levels") or [])]
        g_levels = [str(v) for v in (panel.get("group_levels") or [])]
        counts: dict = {x: {g: 0 for g in g_levels} for x in x_levels}
        for r in rows:
            x, g = str(r.get("x")), str(r.get("group"))
            counts.setdefault(x, {})
            counts[x][g] = counts[x].get(g, 0) + 1
        spec_counts = {str(k): {str(gk): int(gv) for gk, gv in (v or {}).items()}
                       for k, v in (panel.get("counts") or {}).items()}
        add("stacked-counts", counts == spec_counts, f"{len(counts)} x-levels recomputed from data_used")
    elif chart == "heatmap":
        add("heatmap-matrix", bool(panel.get("matrix")), "correlation matrix recorded in chart_spec")
    return checks


# --------------------------------------------------------------------------- #
# source tables
# --------------------------------------------------------------------------- #


def _load_source_tables(input_path, input_dir, case: dict, spec: dict):
    ip = Path(input_path)
    idir = Path(input_dir) if input_dir else (ip.parent if ip.exists() else Path("/input"))
    tables = []
    for f in C.discover_files(idir, case, C.DATA_SUFFIXES):
        try:
            if ip.exists() and f.exists() and f.resolve() == ip.resolve():
                continue
        except OSError:
            pass
        for t in C.read_tables(f):
            if t.columns and t.rows:
                tables.append((f, t))
    src = (spec or {}).get("source") or {}
    chosen = None
    if src.get("table"):
        for f, t in tables:
            if t.name == src["table"] and (not src.get("file") or C.rel_to(f, idir) == src["file"] or f.name == Path(src["file"]).name):
                chosen = (f, t)
                break
        if chosen is None:
            for f, t in tables:
                if t.name == src["table"]:
                    chosen = (f, t)
                    break
    if chosen is None and tables:
        chosen = max(tables, key=lambda ft: len(ft[1]))
    return chosen, tables, idir


# --------------------------------------------------------------------------- #
# main audit
# --------------------------------------------------------------------------- #


def audit_run(input_path, out_dir, result: dict | None = None, input_dir=None,
              result_path=None) -> dict:
    out = Path(out_dir)
    case, err = C.load_case(input_path)
    if not isinstance(case, dict):
        case = {}
    if result is None:
        rp = Path(result_path) if result_path else out / "result.json"
        if rp.exists():
            try:
                result = C.read_json(rp)
            except Exception:
                result = {}
        else:
            result = {}
    result = result if isinstance(result, dict) else {}

    errors: list[str] = []
    warnings: list[str] = []
    checks: list[dict] = []

    def check(cid: str, ok, detail: str = "", severity: str = "error"):
        checks.append({"id": cid, "ok": bool(ok), "detail": detail, "severity": severity})
        if not ok:
            (errors if severity == "error" else warnings).append(f"{cid}: {detail}")

    check("case-readable", not err, err)
    check("result-present", bool(result), "result.json missing or empty")

    status = str(result.get("status") or "")
    cc = contract_checklist(case, result)
    for item in cc["items"]:
        # in an honest partial result an unfilled contract field is a warning,
        # not a contradiction; the degraded branch is checked separately below
        sev = "warning" if (status == "partial" and not item["present"]) else "error"
        check(f"contract:{item['key']}", item["ok"], item["detail"], severity=sev)
        if item["ok"] and not item["mapped_to"]:
            warnings.append(f"contract:{item['key']}: present but not listed in contract_compliance.mapped")
    for item in cc["required_fields"]:
        check(f"result-field:{item['key']}", item["ok"], "missing required top-level field")

    artifacts = result.get("artifacts") or []
    for art in artifacts:
        if not isinstance(art, dict):
            continue
        rel = str(art.get("path", ""))
        p = out / rel
        exists = p.exists()
        check(f"artifact:{rel}", exists, "artifact file missing")
        if exists and art.get("sha256"):
            check(f"artifact-sha:{rel}", C.sha256_file(p) == art.get("sha256"), "sha256 mismatch")

    spec: dict = {}
    spec_path = out / "chart_spec.json"
    if spec_path.exists():
        try:
            spec = C.read_json(spec_path)
        except Exception as exc:
            check("chart-spec-readable", False, str(exc))
    else:
        check("chart-spec-exists", False, "chart_spec.json missing", severity="warning" if status == "partial" else "error")

    used_rows: list[dict] = []
    used_path = out / "data_used.csv"
    if used_path.exists():
        with open(used_path, encoding="utf-8", newline="") as fh:
            used_rows = list(csv.DictReader(fh))
    else:
        check("data-used-exists", False, "data_used.csv missing", severity="warning" if status == "partial" else "error")

    caption_path = out / "caption.md"
    caption = caption_path.read_text(encoding="utf-8", errors="replace") if caption_path.exists() else ""
    check("caption-exists", bool(caption.strip()), "caption.md missing or empty")

    degraded = result.get("degraded") if isinstance(result.get("degraded"), dict) else {}
    panels = spec.get("panels") if isinstance(spec.get("panels"), list) else []
    stem = (spec.get("figure") or {}).get("stem") or "figure"
    svg = {"exists": False}
    png = {"exists": False}
    pdf = {"exists": False}
    evidence: list[dict] = []

    chosen, _tables, idir = _load_source_tables(input_path, input_dir, case, spec)
    src_file, src_table = chosen if chosen else (None, None)

    figure_expected = (out / f"{stem}.svg").exists() or status == "ok"

    if figure_expected:
        svg = svg_info(out / f"{stem}.svg")
        check("svg-exists", svg.get("exists", False) and svg.get("bytes", 0) > 0, f"{stem}.svg missing")
        check("svg-text-editable", svg.get("text_count", 0) > 0,
              f"{svg.get('text_count', 0)} <text> nodes (text must stay editable)")
        check("svg-no-raster", svg.get("image_count", 0) == 0,
              f"{svg.get('image_count', 0)} <image> nodes", severity="warning")
        check("svg-no-active-content", svg.get("script_count", 0) == 0 and svg.get("foreign_object_count", 0) == 0,
              "SVG contains <script> or <foreignObject>")
        svg_text = " ".join(svg.get("text_nodes", []))
        check("svg-encoding-clean", not any(ch in svg_text for ch in MOJIBAKE_MARKERS),
              "SVG text contains mis-decoded characters")

        png = png_info(out / f"{stem}.png")
        check("png-exists", png.get("exists", False) and png.get("bytes", 0) > 5000,
              f"{stem}.png missing or too small ({png.get('bytes', 0)} bytes)")
        if png.get("exists"):
            check("png-dpi", (png.get("dpi") or 0) >= 295,
                  f"PNG pHYs reports {png.get('dpi')} dpi (want >= 295)")
            if svg.get("width_mm") and png.get("width") and png.get("dpi"):
                png_w_mm = png["width"] / png["dpi"] * 25.4
                same = abs(png_w_mm - svg["width_mm"]) <= max(1.0, 0.03 * svg["width_mm"])
                check("svg-png-width-consistent", same,
                      f"svg {svg['width_mm']} mm vs png {png_w_mm:.2f} mm")

        pdf = pdf_info(out / f"{stem}.pdf")
        if pdf.get("exists"):
            check("pdf-magic", pdf.get("magic", False), f"{stem}.pdf is not a PDF")
            check("pdf-font-embedded", pdf.get("font_embedded", False),
                  "no /FontFile in PDF; fonts may not be embedded", severity="warning")
            check("pdf-no-raster", not pdf.get("raster_image", False),
                  "PDF embeds a raster image", severity="warning")
        else:
            check("pdf-exists", False, "figure.pdf missing (vector print copy)", severity="warning")

        check("panels-present", bool(panels), "chart_spec has no panels")
        if src_table is None:
            check("source-table", False, "no readable source table under the input directory", severity="warning")

        cap_paras = [p for p in re.split(r"\n\s*\n", caption) if p.strip()]
        n_panels = len(panels)
        for idx, panel in enumerate(panels):
            if not isinstance(panel, dict):
                continue
            pid = str(panel.get("panel") or chr(65 + idx))
            chart = str(panel.get("chart") or "").lower()
            mapping = panel.get("mapping") or {}
            pspec = panel.get("spec") or {}
            rows = [r for r in used_rows if r.get("panel") == pid]
            check(f"panel:{pid}:rows", isinstance(panel.get("n"), int) and panel["n"] == len(rows) > 0,
                  f"chart_spec n={panel.get('n')} vs data_used rows={len(rows)}")
            if chart == "stacked_bar":
                check(f"panel:{pid}:mapping", bool(mapping.get("x")) and bool(mapping.get("group")),
                      f"mapping={mapping}")
            else:
                check(f"panel:{pid}:mapping", bool(mapping.get("y")), f"mapping={mapping}")

            # exact source-row traceability
            ycol = mapping.get("y")
            if src_table is not None and ycol:
                if ycol in src_table.columns:
                    row_map = {}
                    for srow in src_table.rows:
                        parsed = C.parse_cell(srow.get(ycol))
                        if parsed["value"] is not None:
                            row_map[srow.get("__row__")] = float(parsed["value"])
                    bad = []
                    for r in rows:
                        if r.get("y") in (None, ""):
                            continue
                        try:
                            yv = float(r.get("y"))
                        except (TypeError, ValueError):
                            bad.append(f"non-numeric y {r.get('y')!r}")
                            continue
                        try:
                            sr = int(r.get("source_row"))
                        except (TypeError, ValueError):
                            sr = None
                        if sr is None or sr not in row_map:
                            bad.append(f"source_row {r.get('source_row')!r} not found")
                        elif not _close(row_map[sr], yv, 1e-9, 1e-9):
                            bad.append(f"row {sr}: plotted {yv} vs source {row_map[sr]}")
                    check(f"panel:{pid}:source-rows", not bad,
                          f"{len(bad)} data_used rows do not match source row/column {ycol}: {bad[:4]}")
                else:
                    check(f"panel:{pid}:source-column", False,
                          f"y column {ycol!r} not in source table {src_table.name}", severity="warning")

            for c in _recompute_panel(panel, rows, error=str(pspec.get("error") or "ci")):
                check(f"panel:{pid}:{c['check']}", c["ok"], c["detail"])

            # caption paragraph + SVG panel label
            if n_panels > 1:
                cap_hit = any(f"({pid})" in p for p in cap_paras)
                svg_hit = any(t == f"({pid})" or t.startswith(f"({pid}) ") for t in svg.get("text_nodes", []))
                check(f"panel:{pid}:caption-locator", cap_hit, f"no caption paragraph tagged ({pid})")
                check(f"panel:{pid}:svg-label", svg_hit, f"no SVG text node '({pid})'")
            else:
                check(f"panel:{pid}:caption-locator", bool(cap_paras), "caption has no paragraph")

            unit = pspec.get("unit")
            if unit and ycol:
                col_base, col_u = column_unit(ycol)
                if col_u and C.normalize_unit(col_u) != C.normalize_unit(unit):
                    check(f"panel:{pid}:unit-consistent", False,
                          f"column header unit {col_u!r} vs chart_spec unit {unit!r}")
                else:
                    check(f"panel:{pid}:unit-consistent", True,
                          f"unit={unit!r} ({'from column header' if col_u else 'declared, not in column header'})")
                check(f"panel:{pid}:svg-unit-label", any(unit in t for t in svg.get("text_nodes", [])),
                      f"unit {unit!r} not found in SVG axis text", severity="warning")
                check(f"panel:{pid}:caption-unit", unit in caption, f"unit {unit!r} not in caption", severity="warning")
            elif not unit and pspec:
                check(f"panel:{pid}:unit-declared", True, "unit unknown (labelled as such in caption/spec)")

            svg_nodes = svg.get("text_nodes", [])
            if chart in {"bar", "dot", "box", "violin", "line"}:
                check(f"panel:{pid}:svg-n-labels", any(re.search(r"\bn\s*=", t) for t in svg_nodes),
                      "no 'n=' sample-size label in SVG text", severity="warning")
            groups_seen: list[str] = []
            for r in rows:
                g = r.get("group")
                if g not in (None, "") and str(g) not in groups_seen:
                    groups_seen.append(str(g))
            if groups_seen and chart in {"bar", "dot", "box", "violin", "line", "scatter", "stacked_bar"}:
                missing_g = [g for g in groups_seen if not any(g in t for t in svg_nodes)]
                check(f"panel:{pid}:svg-group-labels", not missing_g,
                      f"groups not visible in SVG text: {missing_g[:5]}", severity="warning")

            enc = spec.get("statistical_encoding") or {}
            check(f"panel:{pid}:error-definition", bool((enc.get("error_bars") or {}).get(pid)),
                  "no error-bar definition in statistical_encoding")
            check(f"panel:{pid}:n-definition", pid in (enc.get("n") or {}), "no n record in statistical_encoding")
            if chart == "heatmap":
                colors = panel.get("color_scale") or {}
                check(f"panel:{pid}:colorbar-range",
                      colors.get("vmin") is not None and colors.get("vmax") is not None,
                      "heatmap colour-scale range not recorded", severity="warning")

            srows = []
            for r in rows:
                try:
                    srows.append(int(r.get("source_row")))
                except (TypeError, ValueError):
                    pass
            evidence.append({
                "panel": pid,
                "chart": chart,
                "mapping": mapping,
                "n": len(rows),
                "data_used": {"rows": len(rows),
                              "source_row_span": [min(srows), max(srows)] if srows else None,
                              "first_rows": srows[:5]},
                "caption_paragraph": (next((i + 1 for i, p in enumerate(cap_paras) if f"({pid})" in p), None)
                                      if n_panels > 1 else 1),
                "svg_label": next((t for t in svg.get("text_nodes", [])
                                   if t == f"({pid})" or t.startswith(f"({pid}) ")), None),
                "source": {"file": (spec.get("source") or {}).get("file"),
                           "table": src_table.name if src_table is not None else None,
                           "columns": {k: mapping.get(k) for k in ("x", "y", "group")}},
            })

        check("caption-has-n", bool(re.search(r"\bn\s*=", caption)), "caption does not state n")
        check("caption-has-encoding",
              any(k in caption for k in ["95% CI", "SD", "SE", "IQR", "median", "interval", "no error bars"]),
              "caption does not define the statistical encoding")
        check("caption-has-source", "Source:" in caption, "caption does not name the source")
        check("caption-encoding-clean", not any(ch in caption for ch in MOJIBAKE_MARKERS),
              "caption contains mis-decoded characters")
    elif status == "partial":
        check("degraded-documented",
              bool(degraded) or any(k in " ".join(str(u).lower() for u in (result.get("uncertainty") or []))
                                    for k in ("matplotlib", "render", "export")),
              "partial status without a degraded/uncertainty explanation", severity="warning")
        kept = (out / "chart_spec.json").exists() and bool(caption.strip())
        check("degraded-keeps-spec-and-caption", kept,
              "partial result must keep chart_spec.json and caption.md")

    pal = result.get("palette_check") or spec.get("palette_check") or {}
    if figure_expected:
        check("palette-checked", bool(pal), "palette_check missing")
    if pal:
        override = result.get("palette_override_reason")
        check("palette-pass-or-explained", pal.get("pass") is True or bool(override),
              "palette fails colour-vision/grayscale checks without an explanation")

    # anomalies / uncertainty / missing kept apart
    anomalies = result.get("anomalies")
    if not isinstance(anomalies, list):
        anomalies = spec.get("anomalies") if isinstance(spec.get("anomalies"), list) else []
    anomaly_outliers = [a for a in anomalies if isinstance(a, dict) and a.get("kind") == "outlier_candidate"]
    used_src = {(str(r.get("panel")), str(r.get("source_row"))) for r in used_rows}
    for o in anomaly_outliers:
        key = (str(o.get("panel")), str(o.get("source_row")))
        check(f"outlier-retained:{key[0]}:{key[1]}", key in used_src,
              f"flagged outlier row {key} is not in data_used.csv (must be shown, not dropped)")
    for a in anomalies:
        if isinstance(a, dict) and a.get("kind") == "excluded_rows":
            leaked = [x for x in (a.get("source_rows") or []) if (str(a.get("panel")), str(x)) in used_src]
            check(f"excluded-not-plotted:{a.get('panel')}", not leaked,
                  f"excluded rows present in data_used.csv: {leaked[:5]}")

    uncertain = [{"source": "result.uncertainty", "text": str(u)} for u in (result.get("uncertainty") or [])]
    if degraded:
        uncertain.append({"source": "result.degraded", "text": json.dumps(degraded, ensure_ascii=False)})
    if pal and pal.get("pass") is False:
        uncertain.append({"source": "palette_check", "text": "palette did not pass; see palette_check.json"})
    missing = [str(m) for m in (result.get("missing") or [])]
    if figure_expected and not pdf.get("exists"):
        missing.append(f"{stem}.pdf")

    report = {
        "challenge_id": CHALLENGE_ID,
        "audited_at": C.utc_now(),
        "input": str(input_path),
        "output_dir": str(out),
        "status": status,
        "ok": not errors,
        "errors": errors,
        "warnings": warnings,
        "contract": cc,
        "panels": evidence,
        "source": {"file": ((spec.get("source") or {}).get("file") if isinstance(spec.get("source"), dict) else None),
                   "table": src_table.name if src_table is not None else None},
        "exports": {
            "svg": {k: v for k, v in svg.items() if k != "text_nodes"},
            "png": png,
            "pdf": pdf,
        },
        "anomalies": {"outliers": anomaly_outliers, "all": anomalies,
                      "uncertainty": uncertain, "missing": missing},
        "checks": checks,
        "counts": {"checks": len(checks), "failed": sum(1 for c in checks if not c["ok"]),
                   "errors": len(errors), "warnings": len(warnings)},
    }
    return report


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Audit figure artifacts against source data and the output contract")
    ap.add_argument("--input", default="/input/case.json")
    ap.add_argument("--out", default="/app/output")
    ap.add_argument("--input-dir", default=None)
    ap.add_argument("--result", default=None)
    ap.add_argument("--report", default=None)
    args = ap.parse_args(argv)
    report = audit_run(args.input, args.out, input_dir=args.input_dir, result_path=args.result)
    target = Path(args.report) if args.report else Path(args.out) / "audit.json"
    C.write_json(target, report)
    print(json.dumps({"ok": report["ok"], "errors": report["errors"], "warnings": report["warnings"],
                      "checks": report["counts"]["checks"], "report": str(target)},
                     indent=2, ensure_ascii=False))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
