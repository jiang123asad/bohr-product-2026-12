#!/usr/bin/env python3
"""Synthetic end-to-end test for template/layout adaptation."""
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


def make_template(path: Path) -> bool:
    try:
        from pptx import Presentation
        from pptx.util import Inches, Pt
        from pptx.dml.color import RGBColor
        from lxml import etree
    except Exception:
        return False
    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
    # brand background on the master
    prs.slide_masters[0].background.fill.solid()
    prs.slide_masters[0].background.fill.fore_color.rgb = RGBColor(0xEA, 0xF4, 0xEA)
    for layout in prs.slide_layouts:
        try:
            layout.shapes.add_textbox(Inches(10.2), Inches(7.0), Inches(2.6), Inches(0.3)).text = "SYNTH BRAND"
        except Exception:
            pass
    # reposition title/body placeholders to the wide canvas
    for layout in prs.slide_layouts:
        for ph in layout.placeholders:
            try:
                name = str(ph.placeholder_format.type)
            except Exception:
                continue
            if "TITLE" in name:
                ph.left, ph.width = Inches(0.6), Inches(12.1)
                ph.top, ph.height = Inches(0.45), Inches(0.9)
            elif "BODY" in name or "OBJECT" in name:
                ph.left, ph.width = Inches(0.6), Inches(12.1)
                ph.top, ph.height = Inches(1.6), Inches(5.2)
    # theme fonts and accent colour
    try:
        master = prs.slide_masters[0]
        theme_part = None
        for rel in master.part.rels.values():
            if "theme" in rel.reltype:
                theme_part = rel.target_part
                break
        if theme_part is not None:
            root = etree.fromstring(theme_part.blob)
            ns = {"a": "http://schemas.openxmlformats.org/drawingml/2006/main"}
            major = root.find(".//a:majorFont/a:latin", ns)
            minor = root.find(".//a:minorFont/a:latin", ns)
            if major is not None:
                major.set("typeface", "Georgia")
            if minor is not None:
                minor.set("typeface", "Verdana")
            accent = root.find(".//a:clrScheme/a:accent1/a:srgbClr", ns)
            if accent is not None:
                accent.set("val", "C00000")
            theme_part._blob = etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)
    except Exception:
        pass
    prs.save(str(path))
    return True


def main() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    tmp = Path(tempfile.mkdtemp(prefix="template_selftest_"))
    inp, out, work = tmp / "input", tmp / "output", tmp / "work"
    for d in (inp, out, work):
        d.mkdir()
    if not make_template(inp / "mini_template.pptx"):
        print("SKIP: python-pptx/lxml unavailable")
        return 0
    shutil.copy(PKG / "examples" / "mini_content.json", inp / "mini_content.json")
    case = json.loads((PKG / "examples" / "mini_case.json").read_text(encoding="utf-8"))
    (inp / "case.json").write_text(json.dumps(case, indent=2), encoding="utf-8")
    (inp / "task.md").write_text("Apply the supplied template/master to the content. Preserve brand fonts and colours; check overflow and contrast.", encoding="utf-8")
    failures = []

    def expect(name, cond, detail=""):
        print(("PASS " if cond else "FAIL ") + name + (f" :: {detail}" if detail and not cond else ""))
        if not cond:
            failures.append(name)

    base = [sys.executable, str(HERE / "run.py"), "--input", str(inp / "case.json"),
            "--task", str(inp / "task.md"), "--out", str(out), "--work", str(work)]
    p = run(base)
    expect("run exit 0", p.returncode == 0, p.stdout + p.stderr)
    if not (out / "result.json").exists():
        print(p.stdout, p.stderr)
        return 1
    res = json.loads((out / "result.json").read_text(encoding="utf-8"))
    c = res.get("counts", {})
    rep = res.get("layout_report") or {}
    expect("status ok", res.get("status") == "ok", str(res.get("status")))
    expect("deck exists", (out / "deck.pptx").exists())
    expect("template inventory", (out / "template_inventory.json").exists())
    expect("layout report", (out / "layout_report.json").exists())
    expect("content model", (out / "content_model.json").exists())
    expect("slides >= 6", c.get("slides", 0) >= 6, str(c.get("slides")))
    expect("all layouts from template", rep.get("checks", {}).get("all_layouts_from_template") is True,
           str(rep.get("checks")))
    expect("theme major font", rep.get("theme", {}).get("major_font") == "Georgia", str(rep.get("theme")))
    expect("theme minor font", rep.get("theme", {}).get("minor_font") == "Verdana", str(rep.get("theme")))
    expect("theme colors parsed", len(rep.get("theme", {}).get("colors") or {}) >= 8,
           str(len(rep.get("theme", {}).get("colors") or {})))
    expect("contrast computed", all(s.get("contrast_ratio") for s in rep.get("slides") or []))
    expect("no contrast failure", not rep.get("checks", {}).get("contrast_failures"),
           str(rep.get("checks", {}).get("contrast_failures")))
    expect("preview honest", (out / "preview.pdf").exists() or (out / "preview_not_rendered.json").exists())
    expect("contract mapped", all(k in res for k in case["output_contract"]), str(res.get("contract_compliance")))

    from pptx import Presentation
    prs = Presentation(str(out / "deck.pptx"))
    expect("deck reopens", len(prs.slides) == c.get("slides"), f"{len(prs.slides)} vs {c.get('slides')}")
    layout_names = [l.name for l in prs.slide_layouts]
    used = [s.slide_layout.name for s in prs.slides]
    expect("used template layouts", all(n in layout_names for n in used), str(set(used) - set(layout_names)))
    fonts = {r.font.name for s in prs.slides for sh in s.shapes if sh.has_text_frame
             for p in sh.text_frame.paragraphs for r in p.runs if r.font.name}
    expect("brand fonts used", "Georgia" in fonts or "Verdana" in fonts, str(fonts))
    texts = "\n".join(sh.text_frame.text for s in prs.slides for sh in s.shapes if sh.has_text_frame)
    expect("numbers present", "18%" in texts)

    v = run([sys.executable, str(HERE / "validate.py"), "--input", str(inp / "case.json"),
             "--result", str(out / "result.json"), "--out", str(out)])
    expect("validator", v.returncode == 0, v.stdout + v.stderr)

    # missing template
    inp2 = tmp / "no_template"
    inp2.mkdir()
    case2 = dict(case)
    case2["case_id"] = "SYNTH-TEMPLATE-MISSING"
    case2["template"] = ""
    case2["data_files"] = ["mini_content.json"]
    shutil.copy(PKG / "examples" / "mini_content.json", inp2 / "mini_content.json")
    (inp2 / "case.json").write_text(json.dumps(case2, indent=2), encoding="utf-8")
    p2 = run([sys.executable, str(HERE / "run.py"), "--input", str(inp2 / "case.json"),
              "--task", str(inp2 / "task.md"), "--out", str(inp2 / "output"), "--work", str(inp2 / "work")])
    expect("missing template exit 0", p2.returncode == 0, p2.stdout + p2.stderr)
    res2 = json.loads((inp2 / "output" / "result.json").read_text(encoding="utf-8"))
    expect("missing template partial", res2.get("status") == "partial", str(res2.get("status")))

    shutil.rmtree(tmp, ignore_errors=True)
    if failures:
        print("SELF-TEST FAIL: " + ", ".join(failures))
        return 1
    print("SELF-TEST PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
