#!/usr/bin/env python3
"""Paper-to-academic-presentation Skill.

Extracts the paper's question, design, key results, figures/tables and stated
limitations with page anchors, builds a one-message-per-slide narrative, writes
an editable PPTX with speaker notes, and verifies every number against the page
it cites. A render preview is produced only when a renderer exists.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as C  # noqa: E402
import deckcore as D  # noqa: E402

CHALLENGE_ID = "ppt-c7b80f0d"


def pages_from_text(path: Path) -> list[dict]:
    text = C.read_text(path)
    chunks = [text[i:i + 3500] for i in range(0, len(text), 3500)] or [""]
    return [{"page": i + 1, "text": chunk, "chars": len(chunk)} for i, chunk in enumerate(chunks)]


def find_pdf(input_dir: Path, case: dict) -> Path | None:
    pdfs = C.discover_files(input_dir, case, {".pdf"})
    if pdfs:
        return pdfs[0]
    texts = C.discover_files(input_dir, case, {".md", ".txt"})
    texts = [p for p in texts if p.name.lower() not in {"task.md", "readme.md", "skill.md"}]
    return texts[0] if texts else None


def find_template(input_dir: Path, case: dict) -> Path | None:
    refs = C.paths_from_case(case)
    for ref in refs:
        p = C.resolve_path(ref, input_dir)
        if p and p.suffix.lower() == ".pptx":
            return p
    pptx = C.discover_files(input_dir, case, {".pptx"})
    return pptx[0] if pptx else None


def apply_verification(outline: dict) -> dict:
    kept = []
    for s in outline.get("slides", []):
        vb = s.get("verified_bullets") or []
        if not s.get("anchor_valid"):
            continue
        if s.get("role") == "result" and not s.get("message_numbers_valid", True):
            continue
        s["bullets"] = [{k: v for k, v in b.items() if k in {"text", "quote", "page", "section"}} for b in vb]
        kept.append(s)
    for i, s in enumerate(kept, start=1):
        s["n"] = i
    outline["slides"] = kept
    outline["actual_slide_count"] = len(kept)
    return outline


def speaker_notes(outline: dict) -> str:
    lines = ["# Speaker notes", "",
             f"Paper: {outline.get('paper_title', '')}", ""]
    for s in outline.get("slides", []):
        lines += [f"## Slide {s['n']} — {s.get('message', '')}", "",
                  s.get("notes", ""), ""]
        if s.get("bullets"):
            pages = sorted({b.get("page") for b in s["bullets"] if b.get("page")})
            if pages:
                lines += [f"Evidence pages: {', '.join('p. ' + str(p) for p in pages)}.", ""]
    return "\n".join(lines)


def evidence_map(outline: dict) -> dict:
    out = []
    for s in outline.get("slides", []):
        out.append({
            "slide": s["n"], "role": s.get("role"), "message": s.get("message"),
            "anchor": s.get("anchor"),
            "quotes": [{"text": b.get("quote", b.get("text")), "page": b.get("page"),
                        "quote_verified": b.get("quote_verified"), "numeric_check": b.get("numeric_check")}
                       for b in s.get("bullets", [])],
            "message_numbers_valid": s.get("message_numbers_valid"),
            "notes_present": bool(s.get("notes")),
        })
    return {"paper_title": outline.get("paper_title"), "source": outline.get("source"),
            "slides": out, "verification": outline.get("verification")}


def deck_report(outline: dict, build: dict, preview: dict, source: str) -> str:
    lines = ["# Paper-to-deck report", "",
             f"- Source: `{source}`",
             f"- Paper title (extracted): {outline.get('paper_title') or 'not detected'}",
             f"- Slides built: **{len(outline.get('slides', []))}** (requested {outline.get('target_slide_count')})",
             f"- Bullets verified against their cited page: "
             f"**{sum(len(s.get('bullets', [])) for s in outline['slides'])}**",
             f"- Rejected bullets (quote or number not found on the anchor page): "
             f"**{len((outline.get('verification') or {}).get('rejected_bullets', []))}**",
             f"- Rendering: {'PDF/PNG preview created' if preview.get('rendered') else 'NOT rendered — ' + str(preview.get('reason'))}",
             "", "## Slide map", "",
             "| # | Role | Message | Page | Figure/Table | Bullets | Notes |",
             "|---:|---|---|---:|---|---:|---|"]
    for s in outline["slides"]:
        a = s.get("anchor", {})
        lines.append(f"| {s['n']} | {s.get('role')} | {s.get('message','')[:90]} | {a.get('page')} | "
                     f"{a.get('figure') or a.get('table') or '-'} | {len(s.get('bullets', []))} | "
                     f"{'yes' if s.get('notes') else 'no'} |")
    lines += ["", "## Verification policy", "",
              "- Every bullet quote must occur on its anchor page (whitespace-normalised).",
              "- Every number in a bullet or headline must occur on its anchor page.",
              "- A slide whose headline fails the numeric check is dropped; a bullet that fails is withheld.",
              "- Missing figures are reported, not replaced by a generated image.",
              "", "## Limits", ""]
    if not preview.get("rendered"):
        lines.append(f"- Preview not rendered: {preview.get('reason')}. The PPTX itself was reopened and inspected.")
    lines.append("- Source extraction depends on the PDF text layer; scanned pages yield no text and no deck content.")
    lines.append("- The Skill verifies quotes and numbers, not scientific interpretation or statistical validity.")
    return "\n".join(lines) + "\n"


def run(args) -> int:
    out_dir = C.ensure_dir(args.out)
    input_path = Path(args.input)
    input_dir = Path(args.input_dir) if args.input_dir else (input_path.parent if input_path.exists() else Path("/input"))
    case, err = C.load_case(args.input)
    rb = C.ResultBuilder(case, CHALLENGE_ID, out_dir, input_dir)
    if err:
        rb.data["uncertainty"].append(err)
        rb.finish("error", f"Cannot read input: {err}")
        rb.apply_contract({})
        rb.write()
        return 2
    task = C.load_task(args.task)
    rb.add_source(args.input)
    if args.task and Path(args.task).exists():
        rb.add_source(args.task)

    src = find_pdf(input_dir, case)
    if not src:
        rb.data["uncertainty"].append("No PDF or text paper found under the input directory.")
        rb.finish("empty", "No paper to convert.")
        rb.apply_contract({})
        rb.write()
        return 0
    rb.add_source(src)
    if src.suffix.lower() == ".pdf":
        pages, status = D.load_pages(src)
    else:
        pages = pages_from_text(src)
        status = "ok"
    if not pages or status != "ok" or not any((p.get("text") or "").strip() for p in pages):
        rb.data["uncertainty"].append("The PDF has no extractable text layer (possibly scanned). No slides were generated from guessed content.")
        C.write_json(out_dir / "outline.json", {"source": C.rel_to(src, input_dir), "slides": [], "reason": "no extractable text"})
        C.write_text(out_dir / "deck_report.md", "# Paper-to-deck report\n\nNo extractable text layer; no deck generated.\n")
        rb.data["counts"] = {"pages": len(pages), "extracted_chars": sum(len(p.get("text") or "") for p in pages), "slides": 0}
        rb.finish("partial", "PDF text extraction returned no usable text; no deck was fabricated.")
        rb.apply_contract({})
        rb.write()
        return 0

    doc = D.parse_document(pages)
    outline = D.build_outline(pages, case, task, C.rel_to(src, input_dir))
    template = find_template(input_dir, case)
    if template:
        rb.add_source(template)

    # prepare writes a baseline; finalize honours an agent-edited outline
    work_outline = Path(args.work) / "outline.json" if args.work else None
    if args.stage == "finalize" and work_outline and work_outline.exists():
        try:
            agent = C.read_json(work_outline)
            if isinstance(agent, dict) and isinstance(agent.get("slides"), list):
                outline = agent
                outline.setdefault("source", C.rel_to(src, input_dir))
                outline.setdefault("paper_title", D.guess_title(pages))
                rb.data["change_records"].append({"at": C.utc_now(), "action": "agent outline merged", "version": "1.0.0"})
        except Exception as exc:
            rb.data["uncertainty"].append(f"Agent outline unreadable ({exc}); baseline outline used.")

    outline = D.verify_outline(outline, pages)
    outline = apply_verification(outline)
    if len(outline["slides"]) < 3:
        rb.data["uncertainty"].append("Fewer than three slides survived quote/number verification; the source may be too short or the citations are wrong.")

    # figures
    figures = D.extract_figures(src, out_dir, doc["captions"]) if src.suffix.lower() == ".pdf" else {}
    image_map = {label: rec["path"] for label, rec in figures.items()}

    deck_path = out_dir / "deck.pptx"
    build = D.build_deck(outline, deck_path, template=str(template) if template else None,
                         design={"margin": 0.6, "title_size": 26, "body_size": 17}, images=image_map)
    if not build.get("ok"):
        rb.data["uncertainty"].append("Deck writing failed: " + str(build.get("reason")))
    preview = D.render_preview(deck_path, out_dir) if deck_path.exists() else {"rendered": False, "reason": "deck not written"}

    # artifacts
    C.write_json(out_dir / "outline.json", outline)
    C.write_json(out_dir / "outline_template.json", {
        "note": "Edit slides[].message / bullets[].text, keep bullets[].quote and anchor points. Save as /app/work/outline.json.",
        **outline})
    C.write_json(out_dir / "evidence_map.json", evidence_map(outline))
    C.write_text(out_dir / "speaker_notes.md", speaker_notes(outline))
    C.write_text(out_dir / "deck_report.md", deck_report(outline, build, preview, C.rel_to(src, input_dir)))
    if figures:
        C.write_json(out_dir / "extracted_figures.json", figures)

    counts = {"pages": len(pages), "extracted_chars": sum(len(p.get("text") or "") for p in pages),
              "captions": len(doc["captions"]), "figures_extracted": len(figures),
              "slides": len(outline.get("slides", [])),
              "bullets": sum(len(s.get("bullets", [])) for s in outline.get("slides", [])),
              "rejected_bullets": len((outline.get("verification") or {}).get("rejected_bullets", [])),
              "preview_rendered": bool(preview.get("rendered"))}
    rb.data["counts"] = counts
    rb.data["outline"] = outline
    rb.data["evidence_map"] = evidence_map(outline)
    rb.data["preview"] = preview
    rb.data["deck_build"] = build
    rb.data["figures"] = figures

    rb.add_evidence("Each slide carries a page-level source anchor.", "evidence_map.json",
                    f"{counts['slides']} slides mapped")
    rb.add_evidence("Every slide number was checked against its anchor page.", "outline.json",
                    "verification.numeric_policy")
    if (outline.get("verification") or {}).get("rejected_bullets"):
        rb.data["uncertainty"].append(f"{counts['rejected_bullets']} bullets were withheld because the quote or number was not found on the anchor page.")
    if not figures and doc["captions"]:
        rb.data["uncertainty"].append("Figure captions were found but no embedded figure image could be extracted; the deck cites the figure by label and page only.")
    if not preview.get("rendered"):
        rb.data["uncertainty"].append("Preview not rendered: " + str(preview.get("reason")) + ". The PPTX was reopened and inspected with python-pptx.")
    if template:
        rb.data["uncertainty"].append("A user template was used; layout names are recorded in deck_build.slides.")
    else:
        rb.data["uncertainty"].append("No template was supplied; a default 16:9 deck was generated.")

    status = "ok"
    if not build.get("ok") or counts["slides"] < 3 or not outline.get("slides"):
        status = "partial"
    rb.finish(status, f"Built {counts['slides']} slides from {counts['pages']} PDF pages; "
                      f"{counts['bullets']} bullets verified; preview {'rendered' if preview.get('rendered') else 'not rendered'}.")
    rb.apply_contract({"outline": "outline", "evidence_map": "evidence_map", "counts": "counts",
                       "preview": "preview", "speaker_notes": "summary"})
    for p, kind in [(deck_path, "presentation"), (out_dir / "outline.json", "outline"),
                    (out_dir / "evidence_map.json", "evidence"), (out_dir / "speaker_notes.md", "notes"),
                    (out_dir / "deck_report.md", "report"), (out_dir / "preview.pdf", "preview"),
                    (out_dir / "preview.png", "preview"), (out_dir / "preview_not_rendered.json", "preview")]:
        if p.exists():
            rb.add_artifact(p, kind)
    rb.write()
    return 0


def parse_args(argv=None):
    ap = argparse.ArgumentParser(description="Paper to academic presentation")
    ap.add_argument("--input", default="/input/case.json")
    ap.add_argument("--task", default="/input/task.md")
    ap.add_argument("--out", default="/app/output")
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--input-dir", default=None)
    ap.add_argument("--stage", default="prepare", choices=["prepare", "finalize"])
    return ap.parse_args(argv)


if __name__ == "__main__":
    sys.exit(run(parse_args()))
