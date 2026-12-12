#!/usr/bin/env python3
"""Independent validator for template/layout adaptation outputs."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as C  # noqa: E402

CHALLENGE_ID = "ppt-710fbc72"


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
    rep = res.get("layout_report") or {}
    deck = out / "deck.pptx"
    if res.get("status") == "ok":
        check("deck-exists", deck.exists(), str(deck))
        check("template-inventory", (out / "template_inventory.json").exists(), "template_inventory.json missing")
        check("layout-report", (out / "layout_report.json").exists(), "layout_report.json missing")
        check("content-model", (out / "content_model.json").exists(), "content_model.json missing")
        checks_ = rep.get("checks") or {}
        check("template-layouts", checks_.get("all_layouts_from_template") is True, str(checks_))
        check("theme-fonts", bool(rep.get("theme", {}).get("major_font")), "major theme font not read")
        check("contrast-per-slide", all(s.get("contrast_ratio") is not None for s in rep.get("slides") or []),
              "missing contrast ratio")
        check("overflow-per-slide", all("overflow_after" in s for s in rep.get("slides") or []),
              "missing overflow result")
        check("placeholder-decisions", all("placeholder_fallback" in s for s in rep.get("slides") or []),
              "missing placeholder decision")
        if deck.exists():
            try:
                from pptx import Presentation
                prs = Presentation(str(deck))
                check("deck-opens", True)
                check("slide-count", len(prs.slides) == counts.get("slides"), f"{len(prs.slides)} vs {counts.get('slides')}")
                layout_names = {l.name for l in prs.slide_layouts}
                used = {s.slide_layout.name for s in prs.slides}
                check("layouts-from-template", used <= layout_names, str(used - layout_names))
                text_shapes = sum(1 for s in prs.slides for sh in s.shapes if sh.has_text_frame)
                check("editable-text", text_shapes > 0, "no text shapes")
                fonts = {r.font.name for s in prs.slides for sh in s.shapes if sh.has_text_frame
                         for p in sh.text_frame.paragraphs for r in p.runs if r.font.name}
                allowed = {rep.get("theme", {}).get("major_font"), rep.get("theme", {}).get("minor_font")}
                check("brand-fonts-only", fonts <= allowed or not fonts, f"{fonts} vs {allowed}", warning_only=True)
            except Exception as exc:
                check("deck-opens", False, str(exc))
        check("contrast-disclosed", not checks_.get("contrast_failures") or bool(res.get("uncertainty")),
              "contrast failures without disclosure")
        check("overflow-disclosed", not checks_.get("overflow_after_high") or bool(res.get("uncertainty")),
              "overflow without disclosure")
        check("fallback-disclosed", not checks_.get("placeholder_fallbacks") or bool(res.get("uncertainty")),
              "placeholder fallbacks without disclosure")
        preview = res.get("preview") or {}
        check("preview-honest", preview.get("rendered") is True or (out / "preview_not_rendered.json").exists(),
              "no preview and no not-rendered record")
        check("report", (out / "deck_report.md").exists(), "deck_report.md missing", warning_only=True)

    ok = not errors
    C.write_json(args.report or out / "validation.json",
                 {"ok": ok, "challenge_id": CHALLENGE_ID, "checks": checks,
                  "errors": errors, "warnings": warnings, "validated_at": C.utc_now()})
    print(json.dumps({"ok": ok, "errors": errors, "warnings": warnings}, indent=2, ensure_ascii=False))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
