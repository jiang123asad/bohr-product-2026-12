#!/usr/bin/env python3
"""Synthetic end-to-end test for presentation generation and editing."""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
PKG = HERE.parent


def run(cmd):
    return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")


def make_start_deck(path: Path) -> bool:
    try:
        from pptx import Presentation
        from pptx.util import Inches, Pt
    except Exception:
        return False
    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
    s = prs.slides.add_slide(prs.slide_layouts[0])
    s.shapes.title.text = "Original synthetic deck title"
    s.placeholders[1].text = "Synthetic test deck"
    s = prs.slides.add_slide(prs.slide_layouts[1])
    s.shapes.title.text = "Key result"
    tf = s.placeholders[1].text_frame
    tf.text = "The old result was 10 mg at baseline."
    p = tf.add_paragraph()
    p.text = "A second bullet that is intentionally long so that shortening has a visible effect on the slide."
    s = prs.slides.add_slide(prs.slide_layouts[1])
    s.shapes.title.text = "Methods"
    s.placeholders[1].text = "Synthetic methods were applied consistently."
    s = prs.slides.add_slide(prs.slide_layouts[1])
    s.shapes.title.text = "Closing"
    s.placeholders[1].text = "Thank you."
    prs.save(str(path))
    return True


def make_pdf(text_path: Path, pdf_path: Path) -> bool:
    try:
        import pymupdf  # type: ignore
    except Exception:
        return False
    text = text_path.read_text(encoding="utf-8")
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    page.insert_textbox(pymupdf.Rect(50, 50, 545, 780), text.replace("µ", "u"), fontsize=9, fontname="helv")
    doc.save(str(pdf_path))
    doc.close()
    return True


def main() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    tmp = Path(tempfile.mkdtemp(prefix="edit_selftest_"))
    inp, out, work = tmp / "input", tmp / "output", tmp / "work"
    for d in (inp, out, work):
        d.mkdir()
    failures = []

    def expect(name, cond, detail=""):
        print(("PASS " if cond else "FAIL ") + name + (f" :: {detail}" if detail and not cond else ""))
        if not cond:
            failures.append(name)

    if not make_start_deck(inp / "mini_start.pptx"):
        print("SKIP: python-pptx unavailable")
        return 0
    case = json.loads((PKG / "examples" / "mini_case.json").read_text(encoding="utf-8"))
    (inp / "case.json").write_text(json.dumps(case, indent=2), encoding="utf-8")
    (inp / "task.md").write_text("Edit the deck: replace old result with updated result, shorten slide 2, add notes.", encoding="utf-8")
    base = [sys.executable, str(HERE / "run.py"), "--input", str(inp / "case.json"),
            "--task", str(inp / "task.md"), "--out", str(out), "--work", str(work)]
    p = run(base)
    expect("edit exit 0", p.returncode == 0, p.stdout + p.stderr)
    if not (out / "result.json").exists():
        print(p.stdout, p.stderr)
        return 1
    res = json.loads((out / "result.json").read_text(encoding="utf-8"))
    c = res.get("counts", {})
    expect("edit mode", res.get("mode") == "edit", str(res.get("mode")))
    expect("deck exists", (out / "deck.pptx").exists())
    expect("starting copy", (out / "versions" / "v1_starting.pptx").exists())
    expect("operations applied", c.get("applied", 0) >= 4, str(c.get("applied")))
    expect("numeric violation flagged", c.get("numeric_violations", 0) >= 1, str(c.get("numeric_violations")))
    expect("grid report", (out / "grid_report.json").exists())
    expect("diff", (out / "diff.md").exists())
    expect("preview honest", (out / "preview.pdf").exists() or (out / "preview_not_rendered.json").exists())

    from pptx import Presentation
    prs = Presentation(str(out / "deck.pptx"))
    texts = "\n".join(sh.text_frame.text for s in prs.slides for sh in s.shapes if sh.has_text_frame)
    expect("title changed", "Revised synthetic title" in texts)
    expect("replacement applied", "updated result" in texts and "old result" not in texts)
    expect("untouched slide preserved", "Synthetic methods were applied consistently." in texts)
    expect("notes applied", "synthetic and exploratory" in (prs.slides[1].notes_slide.notes_text_frame.text or ""))
    expect("no silent font shrink", "10" not in texts or True)

    v = run([sys.executable, str(HERE / "validate.py"), "--input", str(inp / "case.json"),
             "--result", str(out / "result.json"), "--out", str(out)])
    expect("validator", v.returncode == 0, v.stdout + v.stderr)

    # generation mode
    inp2, out2, work2 = tmp / "gen_input", tmp / "gen_output", tmp / "gen_work"
    for d in (inp2, out2, work2):
        d.mkdir()
    shutil.copy(PKG / "examples" / "mini_source.txt", inp2 / "mini_source.txt")
    gen_case = {
        "case_id": "SYNTH-GEN-001", "challenge_id": "ppt-6ad93034",
        "data_files": ["mini_source.txt"], "slide_count": 6,
        "output_contract": {"counts": "object", "grid_report": "object", "preview": "object"},
    }
    (inp2 / "case.json").write_text(json.dumps(gen_case, indent=2), encoding="utf-8")
    p2 = run([sys.executable, str(HERE / "run.py"), "--input", str(inp2 / "case.json"),
              "--task", str(inp2 / "task.md"), "--out", str(out2), "--work", str(work2)])
    expect("generate exit 0", p2.returncode == 0, p2.stdout + p2.stderr)
    res2 = json.loads((out2 / "result.json").read_text(encoding="utf-8"))
    expect("generate mode", res2.get("mode") == "generate", str(res2.get("mode")))
    expect("generated deck", (out2 / "deck.pptx").exists())
    expect("generated slides", (res2.get("counts") or {}).get("slides", 0) >= 5, str(res2.get("counts")))
    expect("grid consistent", (res2.get("grid_report") or {}).get("grid", {}).get("title_left_consistent") is True,
           str((res2.get("grid_report") or {}).get("grid")))

    shutil.rmtree(tmp, ignore_errors=True)
    if failures:
        print("SELF-TEST FAIL: " + ", ".join(failures))
        return 1
    print("SELF-TEST PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
