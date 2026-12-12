#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Independent validator for the figure-interpretation result.

Checks image/panel coverage, bbox containment, caption-statistic spans,
visible/reported/inferred tagging, locator presence, data-extraction honesty,
table shape, contract preservation and artifact hashes.
Exit 0 = no structural errors; 1 = at least one error.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import reading_common as rc  # noqa: E402

CHALLENGE_ID = "challenge-f35e4ca5"
EVIDENCE_TYPES = {"visible", "reported", "reported_in_caption", "inferred"}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", default="/input")
    ap.add_argument("--result", default="/app/output/result.json")
    ap.add_argument("--report", default="")
    args = ap.parse_args(argv)

    errors, warnings = [], []
    rp = Path(args.result)
    if not rp.exists():
        print(json.dumps({"ok": False, "errors": ["result.json missing"]}, ensure_ascii=False))
        return 1
    result = rc.load_json(rp, {})
    inp = Path(args.input)
    if inp.is_file() and inp.suffix.lower() == ".json":
        case = rc.load_json(inp, {}) or {}
    else:
        case, _ = rc.find_case(args.input)
    ce, cw = rc.check_core(result, case, rp.parent, CHALLENGE_ID)
    errors.extend(ce); warnings.extend(cw)

    figures = result.get("figures") or []
    if not figures and result.get("status") not in ("empty", "error"):
        errors.append("no figures but status is not empty/error")

    for f in figures:
        fid = f.get("figure_id")
        if not fid:
            errors.append("figure without figure_id")
        W, H = f.get("width"), f.get("height")
        if f.get("readable"):
            if not (isinstance(W, int) and isinstance(H, int) and W > 0 and H > 0):
                errors.append(f"{fid}: invalid image dimensions {W}x{H}")
            panels = f.get("panels") or []
            if not panels:
                errors.append(f"{fid}: readable image has no panels")
            if f.get("panel_count") != len(panels):
                errors.append(f"{fid}: panel_count != len(panels)")
            for p in panels:
                box = p.get("bbox_pixels")
                if not (isinstance(box, list) and len(box) == 4):
                    errors.append(f"{fid}/panel{p.get('index')}: invalid bbox")
                elif W and H and not (0 <= box[0] < box[2] <= W + 1 and 0 <= box[1] < box[3] <= H + 1):
                    errors.append(f"{fid}/panel{p.get('index')}: bbox outside image")
                frame = p.get("plot_frame_pixels")
                if frame and box:
                    if not (frame[0] >= box[0] - 2 and frame[2] <= box[2] + 2 and
                            frame[1] >= box[1] - 2 and frame[3] <= box[3] + 2):
                        warnings.append(f"{fid}/panel{p.get('index')}: plot frame extends outside panel")
                if p.get("tick_labels", {}).get("status") == "not_read":
                    warnings.append(f"{fid}/panel{p.get('index')}: tick labels unread (expected without OCR)")
        else:
            if not f.get("error"):
                errors.append(f"{fid}: unreadable image without error reason")

        caption = f.get("caption")
        if result.get("status") == "ok" and not caption:
            errors.append(f"{fid}: status ok but no caption")
        if caption:
            text = caption.get("text") or ""
            if not text:
                errors.append(f"{fid}: empty caption")
            for fact in f.get("caption_facts") or []:
                s, e = fact.get("start"), fact.get("end")
                if not (isinstance(s, int) and isinstance(e, int) and 0 <= s < e <= len(text)):
                    errors.append(f"{fid}: caption fact span {s}..{e} outside caption")
                elif text[s:e] != fact.get("text"):
                    errors.append(f"{fid}: caption fact quote does not match span: {fact.get('text')!r}")
        de = f.get("data_extraction") or {}
        if not de:
            errors.append(f"{fid}: data_extraction missing")
        status = de.get("status")
        if status == "not_extracted":
            if any(s.get("points") for s in de.get("series") or []):
                errors.append(f"{fid}: points present while status=not_extracted")
            if not de.get("reason"):
                errors.append(f"{fid}: not_extracted without reason")
        elif status == "ok":
            if not f.get("calibration"):
                errors.append(f"{fid}: traced points without calibration")
            for s in de.get("series") or []:
                if s.get("n_points") != len(s.get("points") or []):
                    errors.append(f"{fid}: n_points mismatch for {s.get('color')}")
        for note in f.get("agent_notes") or []:
            if not (note.get("locator") or note.get("bbox") or note.get("page")):
                errors.append(f"{fid}: agent note without locator")

    seen = set()
    for o in result.get("observations") or []:
        et = o.get("evidence_type")
        if et not in EVIDENCE_TYPES:
            errors.append(f"observation has invalid evidence_type: {et}")
        loc = o.get("locator")
        if not isinstance(loc, dict) or not any(loc.get(k) for k in ("image", "source", "page", "bbox", "char_span", "region")):
            errors.append(f"observation without locator: {str(o.get('statement'))[:60]}")
        if o.get("kind") == "data_point" and et != "reported_in_caption":
            errors.append("data_point observation must come from a data file or calibration")

    for u in result.get("unreadable") or []:
        if u.get("status") != "unreadable":
            errors.append("unreadable entry without status=unreadable")
        if not u.get("bbox_pixels"):
            errors.append("unreadable region without bbox")
        if not u.get("reason"):
            errors.append("unreadable region without reason")

    for t in result.get("tables") or []:
        rows = t.get("rows") or []
        if t.get("n_rows") != len(rows):
            errors.append(f"table {t.get('id')}: n_rows mismatch")
        if rows and len({len(r) for r in rows}) > 1:
            errors.append(f"table {t.get('id')}: ragged rows")
        if t.get("n_cols") not in ({len(r) for r in rows} or {0}):
            errors.append(f"table {t.get('id')}: n_cols mismatch")

    counts = result.get("counts") or {}
    expected = {
        "figures": len(figures),
        "panels": sum(f.get("panel_count") or 0 for f in figures if f.get("readable")),
        "series": sum(len(f.get("series") or []) for f in figures if f.get("readable")),
        "caption_facts": sum(len(f.get("caption_facts") or []) for f in figures),
        "tables": len(result.get("tables") or []),
        "observations": len(result.get("observations") or []),
        "accepted_notes": len(result.get("agent_notes") or []),
        "rejected_notes": len(result.get("rejected_notes") or []),
    }
    for key, value in expected.items():
        if counts.get(key) != value:
            errors.append(f"counts.{key}={counts.get(key)} but found {value}")

    if result.get("status") == "ok":
        if not any(f.get("readable") for f in figures):
            errors.append("status ok but no readable figure")
        if not result.get("caption_text"):
            errors.append("status ok but caption_text empty")
        if not result.get("observations"):
            errors.append("status ok but no observations")

    if result.get("labels", {}).get("ocr_available"):
        warnings.append("labels.ocr_available is true but this package does not bundle OCR")

    report = {
        "ok": not errors,
        "errors": errors,
        "warnings": warnings,
        "checked": {
            "figures": len(figures),
            "panels": expected["panels"],
            "series": expected["series"],
            "tables": expected["tables"],
            "observations": expected["observations"],
            "status": result.get("status"),
            "contract_preserved": (result.get("output_contract") == case.get("output_contract")) if isinstance(case, dict) else None,
        },
    }
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if args.report:
        rc.dump_json(report, args.report)
    return 0 if not errors else 1


if __name__ == "__main__":
    sys.exit(main())
