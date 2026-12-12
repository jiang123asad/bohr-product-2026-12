#!/usr/bin/env python3
"""Independent validator for presentation generation/editing outputs."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as C  # noqa: E402

CHALLENGE_ID = "ppt-6ad93034"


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
    deck = out / "deck.pptx"
    check("deck-exists", deck.exists(), str(deck))
    if deck.exists():
        try:
            from pptx import Presentation
            prs = Presentation(str(deck))
            check("deck-opens", True)
            check("slide-count", len(prs.slides) == counts.get("slides"), f"{len(prs.slides)} vs {counts.get('slides')}")
            text_shapes = 0
            picture_only = 0
            for s in prs.slides:
                has_text = False
                for sh in s.shapes:
                    if sh.has_text_frame:
                        has_text = True
                        text_shapes += 1
                if not has_text:
                    picture_only += 1
            check("editable-text", text_shapes > 0, "no text shapes")
            check("no_text_only_slides", picture_only == 0 or len(prs.slides) == 0, f"{picture_only} slides have no editable text")
            check("notes-coverage", all((s.notes_slide.notes_text_frame.text if s.notes_slide else "") for s in prs.slides) or
                  counts.get("slides", 0) == 0, "not every slide has notes", warning_only=True)
        except Exception as exc:
            check("deck-opens", False, str(exc))

    log = res.get("edit_log") or []
    check("edit-log", bool(log) or res.get("mode") == "edit", "no edit log")
    check("applied-count", sum(1 for e in log if e.get("status") == "applied") == counts.get("applied"),
          f"{sum(1 for e in log if e.get('status') == 'applied')} vs {counts.get('applied')}")
    check("grid-report", (out / "grid_report.json").exists(), "grid_report.json missing")
    check("diff", (out / "diff.md").exists(), "diff.md missing")
    preview = res.get("preview") or {}
    check("preview-honest", preview.get("rendered") is True or (out / "preview_not_rendered.json").exists(),
          "no preview and no not-rendered record")
    if res.get("mode") == "edit":
        check("starting-deck-preserved", (out / "versions" / "v1_starting.pptx").exists(),
              "versions/v1_starting.pptx missing")
        content = res.get("content_preservation") or {}
        check("content-accounted", content.get("unexplained_removed_chars", 0) <= 20,
              f"unexplained removed chars={content.get('unexplained_removed_chars')}")
    grid = res.get("grid_report") or {}
    check("overflow-disclosed", not grid.get("overflow_flags") or bool(res.get("uncertainty")),
          "overflow flags without disclosure")
    check("numeric-disclosed", not (res.get("numeric_check") or {}).get("violations") or bool(res.get("uncertainty")),
          "numeric violations without disclosure")
    check("report", (out / "deck_report.md").exists(), "deck_report.md missing", warning_only=True)

    ok = not errors
    C.write_json(args.report or out / "validation.json",
                 {"ok": ok, "challenge_id": CHALLENGE_ID, "checks": checks,
                  "errors": errors, "warnings": warnings, "validated_at": C.utc_now()})
    print(json.dumps({"ok": ok, "errors": errors, "warnings": warnings}, indent=2, ensure_ascii=False))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
