#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Synthetic end-to-end self-test for the research PDF parser.

Generates a 3-page, two-column PDF at runtime (no binary fixture is submitted),
runs run.py and validate.py, and checks structure, anchors, table/caption/
equation coverage, fallback honesty and determinism.  All content is synthetic.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RUN = ROOT / "scripts" / "run.py"
VALIDATE = ROOT / "scripts" / "validate.py"

TITLE = "A Synthetic Two Column Study of Widget Relaxation"
AUTHORS = "Ada Example, Ben Sample"
ABSTRACT = ("We study synthetic widget relaxation under controlled conditions. "
            "Widgets were measured at 25 degrees Celsius with a nominal load of 10 N. "
            "Relaxation time decreased from 12.4 s to 8.1 s after treatment (p = 0.03).")
INTRO = ("Synthetic widgets are widely used as placeholder materials. Previous work "
         "reported variable relaxation behaviour, but sample sizes were small. Here we "
         "test whether a controlled annealing step changes the relaxation time. This "
         "paragraph is long enough to wrap across several lines in a narrow column.")
METHODS = ("Each widget was annealed at 120 C for 30 min and then loaded in a tensile "
           "rig. Relaxation time was recorded three times per specimen. The synthetic "
           "cohort contained 24 specimens. Measurements used a 10 N load and a 1 Hz "
           "sampling rate; the apparatus was calibrated before each session.")
RESULTS = ("The treated group relaxed faster than the control group. Mean relaxation "
           "time fell from 12.4 s to 8.1 s, a reduction of 4.3 s. The effect was "
           "consistent across three replicate runs. Table 1 lists the parameters and "
           "Figure 1 shows a representative response curve.")
DISCUSSION = ("The direction of the effect agrees with the synthetic hypothesis. The "
              "magnitude is small and the study is not a formal validation. We cannot "
              "exclude a calibration drift, because the apparatus log was incomplete. "
              "Further synthetic replicates would be needed before generalisation.")
REFS = [
    "[1] Example A, Sample B. Synthetic widget relaxation. J. Placeholder 2024;12:1-9. doi:10.1000/synth.2024.001",
    "[2] Placeholder C. A review of widget metrology. J. Fixture Stud. 2022;3:44-52.",
    "[3] Fixture D, et al. Annealing of model materials. Synth. Rep. 2023;7:101-110.",
]


def make_pdf(path):
    try:
        import pymupdf as mod
    except Exception:
        try:
            import fitz as mod
        except Exception:
            return False
    doc = mod.open()
    doc.set_metadata({"title": TITLE, "author": AUTHORS, "subject": "synthetic self-test",
                      "creator": "reading-skill-selftest"})

    def add_page():
        return doc.new_page(width=595, height=842)

    def tb(page, rect, text, size=9.5, font="helv", align=0):
        left, top, right, bottom = rect
        rc_ = page.insert_textbox(mod.Rect(*rect), text, fontsize=size, fontname=font, align=align,
                                  color=(0, 0, 0))
        if rc_ < 0 and "\n" not in text and len(text) < 110 and (bottom - top) <= 30:
            # PyMuPDF's textbox needs generous leading; draw a single line instead.
            width = mod.get_text_length(text, fontname=font, fontsize=size)
            x = left if align == 0 else (left + right - width) / 2
            page.insert_text((x, bottom - 3), text, fontsize=size, fontname=font, color=(0, 0, 0))

    # page 1
    p = add_page()
    tb(p, (40, 12, 555, 28), "Synthetic Journal of Testing - fixture header", 8)
    tb(p, (40, 42, 555, 78), TITLE, 17, "hebo", 1)
    tb(p, (40, 82, 555, 98), AUTHORS, 10, "helv", 1)
    tb(p, (40, 112, 555, 128), "Abstract", 12, "hebo")
    tb(p, (40, 130, 555, 200), ABSTRACT, 9)
    tb(p, (40, 218, 288, 234), "1 Introduction", 12, "hebo")
    tb(p, (40, 236, 288, 380), INTRO, 9)
    tb(p, (307, 218, 555, 234), "2 Methods", 12, "hebo")
    tb(p, (307, 236, 555, 400), METHODS, 9)
    tb(p, (275, 820, 320, 834), "1", 8, "helv", 1)

    # page 2
    p = add_page()
    tb(p, (40, 12, 555, 28), "Synthetic Journal of Testing - fixture header", 8)
    tb(p, (40, 40, 288, 56), "3 Results", 12, "hebo")
    tb(p, (40, 58, 288, 190), RESULTS, 9)
    tb(p, (307, 40, 555, 56), "4 Discussion", 12, "hebo")
    tb(p, (307, 58, 555, 200), DISCUSSION, 9)
    tb(p, (40, 215, 555, 240), "E = m c^2        (1)", 11, "helv", 1)
    # vector figure
    p.draw_rect(mod.Rect(90, 300, 505, 420), color=(0, 0, 0), width=1)
    p.draw_line(mod.Point(120, 330), mod.Point(120, 395))
    p.draw_line(mod.Point(120, 395), mod.Point(470, 395))
    p.draw_line(mod.Point(120, 385), mod.Point(220, 370), color=(0.2, 0.2, 0.8), width=1.5)
    p.draw_line(mod.Point(220, 370), mod.Point(330, 350), color=(0.2, 0.2, 0.8), width=1.5)
    p.draw_line(mod.Point(330, 350), mod.Point(470, 335), color=(0.2, 0.2, 0.8), width=1.5)
    tb(p, (90, 426, 505, 458), "Figure 1. Synthetic relaxation response. Axes are schematic; "
       "the curve is illustrative, not measured data.", 8.5)
    tb(p, (40, 470, 555, 486), "Table 1. Synthetic parameters.", 9, "hebo")
    x0, y0, w, h = 120, 495, 330, 72
    p.draw_rect(mod.Rect(x0, y0, x0 + w, y0 + h), color=(0, 0, 0), width=0.8)
    for i in range(1, 3):
        p.draw_line(mod.Point(x0, y0 + i * 24), mod.Point(x0 + w, y0 + i * 24))
        p.draw_line(mod.Point(x0 + i * 110, y0), mod.Point(x0 + i * 110, y0 + h))
    cells = [["Parameter", "Value", "Unit"], ["Load", "10", "N"], ["Temperature", "25", "C"]]
    for r in range(3):
        for c in range(3):
            tb(p, (x0 + c * 110 + 3, y0 + r * 24 + 4, x0 + (c + 1) * 110 - 3, y0 + r * 24 + 22),
               cells[r][c], 8)
    tb(p, (275, 820, 320, 834), "2", 8, "helv", 1)

    # page 3
    p = add_page()
    tb(p, (40, 12, 555, 28), "Synthetic Journal of Testing - fixture header", 8)
    tb(p, (40, 40, 555, 56), "References", 12, "hebo")
    y = 62
    for ref in REFS:
        tb(p, (40, y, 555, y + 34), ref, 8.5)
        y += 40
    tb(p, (275, 820, 320, 834), "3", 8, "helv", 1)

    doc.save(str(path))
    doc.close()
    return True


def run(cmd):
    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"
    proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", env=env)
    return proc.returncode, (proc.stdout or "").strip(), (proc.stderr or "").strip()


def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def main():
    failures = []
    tmp = Path(tempfile.mkdtemp(prefix="pdf-parser-selftest-"))
    inp, out, work = tmp / "input", tmp / "output", tmp / "work"
    inp.mkdir(); work.mkdir()
    case = {"case_id": "synthetic-pdf-001", "task": "Parse the synthetic paper.",
            "pdf": "paper.pdf",
            "output_contract": {"sections": "list", "paragraphs": "list", "tables": "list",
                                "equations": "list", "references": "list", "parse_confidence": "object"}}
    rc_ok = make_pdf(inp / "paper.pdf")
    (inp / "case.json").write_text(json.dumps(case, ensure_ascii=False, indent=2), encoding="utf-8")
    (inp / "task.md").write_text("SYNTHETIC EXAMPLE - NOT A FORMAL CASE ANSWER\nParse sections, tables, equations and references with page anchors.\n", encoding="utf-8")

    code, stdout, stderr = run([sys.executable, str(RUN), "--input", str(inp), "--out", str(out),
                                "--work", str(work)])
    if code != 0:
        failures.append(f"run.py failed: {stderr or stdout}")
        print("SELF-TEST FAIL")
        for f in failures:
            print(" -", f)
        return 1
    result = load(out / "result.json")
    if result.get("status") not in ("ok", "partial"):
        failures.append(f"unexpected status {result.get('status')}: {result.get('summary')}")
    if result.get("status") != "ok" and rc_ok:
        failures.append(f"expected ok on generated PDF, got {result.get('status')}")

    counts = result.get("counts") or {}
    min_expected = {"sections": 3, "paragraphs": 6, "captions": 2, "equations": 1, "references": 3}
    for key, minimum in min_expected.items():
        if (counts.get(key) or 0) < minimum:
            failures.append(f"{key}={counts.get(key)} < {minimum}")
    if rc_ok and (counts.get("tables") or 0) < 1:
        failures.append(f"no table detected (counts={counts})")

    doc = (result.get("documents") or [{}])[0]
    for p in doc.get("paragraphs") or []:
        if not p.get("page") or not p.get("char_span"):
            failures.append(f"paragraph {p.get('id')} lacks page/char_span")
            break
        if rc_ok and not p.get("bbox"):
            failures.append(f"paragraph {p.get('id')} lacks bbox")
            break
    if rc_ok:
        for cap in doc.get("captions") or []:
            if not cap.get("bbox") or not cap.get("page"):
                failures.append(f"caption {cap.get('id')} lacks anchor")
                break
    if not (result.get("parse_confidence") or {}).get("score"):
        failures.append("aggregate parse confidence missing")
    if result.get("output_contract") != case["output_contract"]:
        failures.append("output_contract not preserved")
    if "fixture header" in " ".join(p.get("text", "") for p in doc.get("paragraphs") or []):
        failures.append("page header leaked into body paragraphs")
    if any(p.get("text") == "1" or p.get("text") == "2" for p in doc.get("paragraphs") or []):
        failures.append("page number leaked into body paragraphs")

    code, stdout, stderr = run([sys.executable, str(VALIDATE), "--input", str(inp),
                                "--result", str(out / "result.json")])
    if code != 0:
        failures.append(f"validate.py failed: {stdout or stderr}")

    # determinism
    out2 = tmp / "output2"
    code, stdout, stderr = run([sys.executable, str(RUN), "--input", str(inp), "--out", str(out2),
                                "--work", str(work)])
    if code != 0:
        failures.append(f"second run failed: {stderr or stdout}")
    else:
        r2 = load(out2 / "result.json")
        sig1 = [(p["id"], p["page"], p["text"][:40]) for p in result.get("documents", [{}])[0].get("paragraphs", [])]
        sig2 = [(p["id"], p["page"], p["text"][:40]) for p in r2.get("documents", [{}])[0].get("paragraphs", [])]
        if sig1 != sig2:
            failures.append("paragraph order is not deterministic")

    # no-text PDF branch: must be explicit, not fabricated
    inp2 = tmp / "input_empty"; out3 = tmp / "output_empty"
    inp2.mkdir()
    if rc_ok:
        import pymupdf as mod
        d = mod.open(); d.new_page(); d.save(str(inp2 / "blank.pdf")); d.close()
    else:
        (inp2 / "blank.pdf").write_bytes(b"%PDF-1.4\n%%EOF\n")
    (inp2 / "case.json").write_text(json.dumps({"case_id": "synthetic-blank", "pdf": "blank.pdf"}), encoding="utf-8")
    code, stdout, stderr = run([sys.executable, str(RUN), "--input", str(inp2), "--out", str(out3),
                                "--work", str(work)])
    if code != 0:
        failures.append(f"blank run failed: {stderr or stdout}")
    else:
        blank = load(out3 / "result.json")
        if blank.get("status") != "partial":
            failures.append(f"blank PDF status {blank.get('status')} != partial")
        if (blank.get("counts") or {}).get("paragraphs", 0) != 0:
            failures.append("blank PDF produced invented paragraphs")

    # provided-text fallback branch
    inp3 = tmp / "input_fallback"; out4 = tmp / "output_fallback"
    inp3.mkdir()
    (inp3 / "case.json").write_text(json.dumps({
        "case_id": "synthetic-fallback", "pdf": "scan.pdf",
        "extracted_text": "Abstract\nThis synthetic fallback text exists only because the PDF has no text layer.\n\n1 Introduction\nFallback paragraph with page marker [page 2]."
    }), encoding="utf-8")
    if rc_ok:
        d = mod.open(); d.new_page(); d.save(str(inp3 / "scan.pdf")); d.close()
    else:
        (inp3 / "scan.pdf").write_bytes(b"%PDF-1.4\n%%EOF\n")
    code, stdout, stderr = run([sys.executable, str(RUN), "--input", str(inp3), "--out", str(out4),
                                "--work", str(work)])
    if code != 0:
        failures.append(f"fallback run failed: {stderr or stdout}")
    else:
        fb = load(out4 / "result.json")
        if (fb.get("counts") or {}).get("paragraphs", 0) < 1:
            failures.append("provided-text fallback produced no paragraphs")
        if not any("provided extraction" in u for u in fb.get("uncertainty") or []):
            failures.append("fallback use was not disclosed in uncertainty")

    print("SELF-TEST", "PASS" if not failures else "FAIL")
    for item in failures:
        print(" -", item)
    print("artifacts:", tmp)
    return 0 if not failures else 1


if __name__ == "__main__":
    sys.exit(main())
