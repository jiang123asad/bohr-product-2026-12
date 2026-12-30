#!/usr/bin/env python3
"""Synthetic end-to-end test for paper-to-academic-presentation."""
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


def make_pdf(text_path: Path, pdf_path: Path) -> bool:
    try:
        import pymupdf  # type: ignore
    except Exception:
        try:
            import fitz as pymupdf  # type: ignore
        except Exception:
            return False
    text = text_path.read_text(encoding="utf-8")
    marks = ["1. Introduction", "3. Results", "4. Discussion"]
    pages = []
    rest = text
    for m in marks:
        head, rest = rest.split(m, 1)
        pages.append(head.strip())
        rest = m + rest
    pages.append(rest.strip())
    doc = pymupdf.open()
    for i, content in enumerate(pages):
        page = doc.new_page(width=595, height=842)
        page.insert_textbox(pymupdf.Rect(50, 50, 545, 780), content.replace("µ", "u"), fontsize=9, fontname="helv")
    doc.save(str(pdf_path))
    doc.close()
    return True


def main() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    tmp = Path(tempfile.mkdtemp(prefix="deck_selftest_"))
    inp, out, work = tmp / "input", tmp / "output", tmp / "work"
    for d in (inp, out, work):
        d.mkdir()
    shutil.copy(PKG / "examples" / "mini_paper.txt", inp / "mini_paper.txt")
    made_pdf = make_pdf(inp / "mini_paper.txt", inp / "mini_paper.pdf")
    case = json.loads((PKG / "examples" / "mini_case.json").read_text(encoding="utf-8"))
    if not made_pdf:
        case["data_files"] = ["mini_paper.txt"]
    (inp / "case.json").write_text(json.dumps(case, indent=2), encoding="utf-8")
    (inp / "task.md").write_text("Build an 8-slide academic deck for peers. One message per slide; every number must have a page anchor.", encoding="utf-8")
    failures = []

    def expect(name, cond, detail=""):
        print(("PASS " if cond else "FAIL ") + name + (f" :: {detail}" if detail and not cond else ""))
        if not cond:
            failures.append(name)

    base = [sys.executable, str(HERE / "run.py"), "--input", str(inp / "case.json"),
            "--task", str(inp / "task.md"), "--out", str(out), "--work", str(work)]
    p = run(base)
    expect("prepare exit 0", p.returncode == 0, p.stdout + p.stderr)
    if not (out / "result.json").exists():
        print(p.stdout, p.stderr)
        return 1
    res = json.loads((out / "result.json").read_text(encoding="utf-8"))
    c = res.get("counts", {})
    expect("status ok", res.get("status") == "ok", str(res.get("status")))
    expect("slides >= 6", c.get("slides", 0) >= 6, str(c.get("slides")))
    expect("deck exists", (out / "deck.pptx").exists())
    expect("evidence map", (out / "evidence_map.json").exists())
    expect("speaker notes", (out / "speaker_notes.md").exists())
    expect("report", (out / "deck_report.md").exists())
    expect("preview honest", (out / "preview.pdf").exists() or (out / "preview_not_rendered.json").exists())
    expect("contract mapped", all(k in res for k in case["output_contract"]), str(res.get("contract_compliance")))
    expect("no fabricated title", "Synthetic Paper" in str(res.get("outline", {}).get("paper_title", "")),
           str(res.get("outline", {}).get("paper_title")))

    try:
        from pptx import Presentation
        prs = Presentation(str(out / "deck.pptx"))
        expect("deck reopens", len(prs.slides) == c.get("slides"), f"{len(prs.slides)} vs {c.get('slides')}")
        notes = []
        for s in prs.slides:
            try:
                notes.append(s.notes_slide.notes_text_frame.text)
            except Exception:
                notes.append("")
        expect("notes present", all(n.strip() for n in notes))
        texts = []
        for s in prs.slides:
            for sh in s.shapes:
                if sh.has_text_frame:
                    texts.append(sh.text_frame.text)
        joined = "\n".join(texts)
        expect("page anchors on slides", "Source: p." in joined)
        expect("result number present", "23%" in joined)
    except Exception as exc:
        expect("deck reopens", False, str(exc))

    v = run([sys.executable, str(HERE / "validate.py"), "--input", str(inp / "case.json"),
             "--result", str(out / "result.json"), "--out", str(out)])
    expect("validator", v.returncode == 0, v.stdout + v.stderr)

    # finalize with an edited outline
    outline = json.loads((out / "outline.json").read_text(encoding="utf-8"))
    outline["slides"][1]["message"] = "Edited question headline"
    (work / "outline.json").write_text(json.dumps(outline, indent=2), encoding="utf-8")
    p2 = run(base + ["--stage", "finalize"])
    expect("finalize exit 0", p2.returncode == 0, p2.stdout + p2.stderr)
    try:
        from pptx import Presentation
        prs2 = Presentation(str(out / "deck.pptx"))
        joined2 = "\n".join(sh.text_frame.text for s in prs2.slides for sh in s.shapes if sh.has_text_frame)
        expect("edited headline applied", "Edited question headline" in joined2)
    except Exception as exc:
        expect("edited headline applied", False, str(exc))

    # no-text PDF must not invent a deck
    if made_pdf:
        import pymupdf  # type: ignore
        blank = tmp / "blank"
        blank.mkdir()
        doc = pymupdf.open()
        doc.new_page()
        doc.save(str(blank / "blank.pdf"))
        doc.close()
        case2 = dict(case)
        case2["case_id"] = "SYNTH-DECK-BLANK"
        case2["data_files"] = ["blank.pdf"]
        (blank / "case.json").write_text(json.dumps(case2, indent=2), encoding="utf-8")
        p3 = run([sys.executable, str(HERE / "run.py"), "--input", str(blank / "case.json"),
                  "--task", str(blank / "task.md"), "--out", str(blank / "output"), "--work", str(blank / "work")])
        expect("blank exit 0", p3.returncode == 0, p3.stdout + p3.stderr)
        res3 = json.loads((blank / "output" / "result.json").read_text(encoding="utf-8"))
        expect("blank partial", res3.get("status") == "partial", str(res3.get("status")))
        expect("blank no deck", not (blank / "output" / "deck.pptx").exists())

    shutil.rmtree(tmp, ignore_errors=True)
    if failures:
        print("SELF-TEST FAIL: " + ", ".join(failures))
        return 1
    print("SELF-TEST PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
