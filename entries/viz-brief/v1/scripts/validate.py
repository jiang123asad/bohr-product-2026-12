#!/usr/bin/env python3
"""Independent validator for research-data-visualisation outputs."""
from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as C  # noqa: E402
import audit as A  # noqa: E402

CHALLENGE_ID = "challenge-9562cc8d"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", default="/input/case.json")
    ap.add_argument("--result", default="/app/output/result.json")
    ap.add_argument("--out", default="/app/output")
    ap.add_argument("--report", default=None)
    args = ap.parse_args(argv)
    errors, warnings, checks = [], [], []

    def check(name, ok, detail="", warning_only=False):
        checks.append({"check": name, "ok": bool(ok), "detail": detail})
        if not ok:
            (warnings if warning_only else errors).append(f"{name}: {detail}")

    case, err = C.load_case(args.input)
    check("case-readable", not err, err)
    rp = Path(args.result)
    check("result-exists", rp.exists(), str(rp))
    if not rp.exists():
        C.write_json(args.report or Path(args.out) / "validation.json",
                     {"ok": False, "errors": errors, "warnings": warnings, "checks": checks})
        print(json.dumps({"ok": False, "errors": errors}, indent=2))
        return 1
    res = C.read_json(rp)
    out = Path(args.out)
    check("case-id", str(res.get("case_id")) == str(case.get("case_id") or case.get("id") or "unknown"),
          f"{res.get('case_id')} vs {case.get('case_id')}")
    check("challenge-id", res.get("challenge_id") == CHALLENGE_ID, str(res.get("challenge_id")))
    check("status", res.get("status") in {"ok", "partial", "empty", "error"}, str(res.get("status")))
    if "output_contract" in case:
        check("contract", res.get("output_contract") == case.get("output_contract"), "contract changed")
    else:
        check("contract", res.get("output_contract") is None)

    for art in res.get("artifacts") or []:
        p = out / art["path"]
        check(f"artifact:{art['path']}", p.exists(), str(p))
        if p.exists() and art.get("sha256"):
            check(f"artifact-hash:{art['path']}", C.sha256_file(p) == art["sha256"], "hash mismatch")

    if res.get("status") == "partial" and not (out / "figure.svg").exists():
        check("degraded-honestly", (out / "chart_spec.json").exists() and (out / "caption.md").exists(),
              "partial result must still contain spec and caption")
        check("degraded-explained", bool(res.get("degraded")) or any(
            k in " ".join(res.get("uncertainty") or []).lower() for k in ("matplotlib", "render", "export")),
            "partial result must state why the figure was not rendered")
    else:
        svg = out / "figure.svg"
        png = out / "figure.png"
        check("svg-exists", svg.exists(), str(svg))
        check("png-exists", png.exists(), str(png))
        svg_nodes = []
        if svg.exists():
            text = svg.read_text(encoding="utf-8", errors="replace")
            info = A.svg_info(svg)
            svg_nodes = info.get("text_nodes", [])
            check("svg-editable-text", "<text" in text, "SVG has no <text> elements (text may be rasterised)")
            check("svg-not-raster", "<image" not in text, "SVG embeds a raster image", warning_only=True)
            check("svg-no-mojibake", not any(ch in " ".join(svg_nodes) for ch in A.MOJIBAKE_MARKERS),
                  "SVG text contains mis-decoded characters")
        if png.exists():
            check("png-size", png.stat().st_size > 5000, f"{png.stat().st_size} bytes")
            pinfo = A.png_info(png)
            check("png-dpi", (pinfo.get("dpi") or 0) >= 295,
                  f"PNG pHYs reports {pinfo.get('dpi')} dpi, expected >= 295")
        pdf = out / "figure.pdf"
        if pdf.exists():
            check("pdf-magic", A.pdf_info(pdf).get("magic", False), "figure.pdf is not a PDF", warning_only=True)

        spec = res.get("chart_spec") or {}
        panels = spec.get("panels") or []
        check("spec-panels", bool(panels), "no panels in chart_spec")
        check("spec-count", len(panels) == (res.get("counts") or {}).get("panels"),
              f"{len(panels)} vs {res.get('counts', {}).get('panels')}")
        for p in panels:
            pid = p.get("panel")
            check(f"mapping:{pid}", bool(p.get("mapping")), "missing mapping")
            check(f"n:{pid}", isinstance(p.get("n"), int) and p["n"] > 0, str(p.get("n")))
            if len(panels) > 1 and svg_nodes:
                check(f"panel-label:{pid}", any(t == f"({pid})" or t.startswith(f"({pid}) ")
                                                for t in svg_nodes),
                      f"no SVG text node '({pid})' for a multi-panel figure")
            unit = (p.get("spec") or {}).get("unit")
            if unit and svg_nodes:
                check(f"unit-label:{pid}", any(unit in t for t in svg_nodes),
                      f"unit {unit!r} not visible in SVG axis text", warning_only=True)
        enc = spec.get("statistical_encoding") or {}
        check("error-encoding", bool(enc.get("error_bars")), "no error-bar definition")
        check("n-encoding", bool(enc.get("n")), "no n encoding")
        pal = res.get("palette_check") or {}
        check("palette-checked", bool(pal), "palette_check missing")
        check("palette-pass-or-explained", pal.get("pass") is True or bool(res.get("palette_override_reason")),
              "palette fails colourblind/grayscale checks without an explanation")

        cap = (out / "caption.md").read_text(encoding="utf-8") if (out / "caption.md").exists() else ""
        check("caption-exists", bool(cap), "caption.md missing")
        check("caption-has-n", bool(re.search(r"n\s*=", cap)), "caption does not state n")
        check("caption-has-encoding",
              any(k in cap for k in ["95% CI", "SD", "SE", "IQR", "median", "interval", "no error bars"]),
              "caption does not define the statistical encoding")
        check("caption-has-source", "Source:" in cap, "caption does not name the source")
        check("caption-no-mojibake", not any(ch in cap for ch in A.MOJIBAKE_MARKERS),
              "caption contains mis-decoded characters")

        used = out / "data_used.csv"
        check("data-used", used.exists(), str(used))
        if used.exists():
            with open(used, encoding="utf-8", newline="") as fh:
                rows = list(csv.DictReader(fh))
            check("data-used-count", len(rows) == (res.get("counts") or {}).get("rows_used"),
                  f"{len(rows)} vs {res.get('counts', {}).get('rows_used')}")
            for panel in panels:
                pid = panel.get("panel")
                sub = [r for r in rows if r.get("panel") == pid]
                check(f"data-used-n:{pid}", len(sub) == panel.get("n"),
                      f"{len(sub)} plotted rows vs n={panel.get('n')}")
            # values must exist in the source column named by each panel, and
            # each plotted row must point to the exact source row it came from
            tables = []
            for f in C.discover_files(Path(args.input).parent, case, C.DATA_SUFFIXES):
                tables.extend(C.read_tables(f))
            if tables:
                table = max(tables, key=len)
                for panel in panels:
                    pid = panel.get("panel")
                    ycol = (panel.get("mapping") or {}).get("y")
                    if not ycol or ycol not in table.columns:
                        continue
                    src = {f"{float(p['value']):.10g}" for p in (C.parse_cell(v) for v in table.texts(ycol)) if p["value"] is not None}
                    by_row = {}
                    for trow in table.rows:
                        parsed = C.parse_cell(trow.get(ycol))
                        if parsed["value"] is not None:
                            by_row[trow.get("__row__")] = float(parsed["value"])
                    bad, bad_row = [], []
                    for r in rows:
                        if r.get("panel") == pid and r.get("y"):
                            if f"{float(r['y']):.10g}" not in src:
                                bad.append(r["y"])
                            try:
                                sr = int(r.get("source_row"))
                            except (TypeError, ValueError):
                                sr = None
                            if sr not in by_row or abs(by_row[sr] - float(r["y"])) > 1e-9 * max(1.0, abs(by_row[sr])):
                                bad_row.append(f"{r.get('source_row')}:{r['y']}")
                    check(f"values-traceable:{pid}", not bad,
                          f"{len(bad)} plotted y values not in source column {ycol}")
                    check(f"rows-traceable:{pid}", not bad_row,
                          f"{len(bad_row)} plotted rows do not match their source_row: {bad_row[:5]}")

    ok = not errors
    C.write_json(args.report or out / "validation.json",
                 {"ok": ok, "challenge_id": CHALLENGE_ID, "checks": checks,
                  "errors": errors, "warnings": warnings, "validated_at": C.utc_now()})
    print(json.dumps({"ok": ok, "errors": errors, "warnings": warnings}, indent=2, ensure_ascii=False))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
