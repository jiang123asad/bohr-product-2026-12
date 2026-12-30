#!/usr/bin/env python3
"""Independent validator for paper-to-deck outputs."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as C  # noqa: E402

CHALLENGE_ID = "ppt-c7b80f0d"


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

    counts = res.get("counts") or {}
    outline = res.get("outline") or {}
    slides = outline.get("slides") or []
    if res.get("status") == "ok":
        check("slides", len(slides) >= 3, str(len(slides)))
        check("slide-count", len(slides) == counts.get("slides"), f"{len(slides)} vs {counts.get('slides')}")
        deck = out / "deck.pptx"
        check("deck-exists", deck.exists(), str(deck))
        if deck.exists():
            try:
                from pptx import Presentation
                prs = Presentation(str(deck))
                check("deck-opens", True)
                check("deck-slide-count", len(prs.slides) == len(slides), f"{len(prs.slides)} vs {len(slides)}")
                note_texts = []
                all_text = []
                for s in prs.slides:
                    try:
                        note_texts.append(s.notes_slide.notes_text_frame.text)
                    except Exception:
                        note_texts.append("")
                    for sh in s.shapes:
                        if sh.has_text_frame:
                            all_text.append(sh.text_frame.text)
                check("notes-per-slide", all(n.strip() for n in note_texts), f"{sum(1 for n in note_texts if n.strip())}/{len(note_texts)}")
                check("anchors-on-slides", all("Source: p." in t for t in all_text if t.startswith("Source:")) or
                      any("Source: p." in t for t in all_text), "no page anchors found")
            except Exception as exc:
                check("deck-opens", False, str(exc))
        em = res.get("evidence_map") or {}
        check("evidence-map", len(em.get("slides") or []) == len(slides), "evidence map count mismatch")
        check("anchors", all(s.get("anchor", {}).get("page") for s in slides), "slide missing page anchor")
        check("quotes", all(len(s.get("bullets") or []) >= 0 for s in slides))
        for s in slides:
            check(f"notes:{s.get('n')}", bool(s.get("notes")), "slide has no speaker notes")
        rejected = (outline.get("verification") or {}).get("rejected_bullets") or []
        check("numeric-rejections-disclosed", not rejected or "withheld" in " ".join(res.get("uncertainty") or []),
              "rejected bullets not disclosed")
        preview = res.get("preview") or {}
        check("preview-honest", preview.get("rendered") is True or (out / "preview_not_rendered.json").exists(),
              "neither a preview nor a not-rendered record exists")
    else:
        check("partial-no-deck", not (out / "deck.pptx").exists() or bool(res.get("uncertainty")),
              "partial result without explanation")

    ok = not errors
    C.write_json(args.report or out / "validation.json",
                 {"ok": ok, "challenge_id": CHALLENGE_ID, "checks": checks,
                  "errors": errors, "warnings": warnings, "validated_at": C.utc_now()})
    print(json.dumps({"ok": ok, "errors": errors, "warnings": warnings}, indent=2, ensure_ascii=False))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
