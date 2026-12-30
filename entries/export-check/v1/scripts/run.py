#!/usr/bin/env python3
"""S06 - export a figure to SVG/PDF/TIFF/EPS/PNG and run real preflight checks.

The exporter always starts from the same figure object (``make_figure()`` or a
user-provided SVG), sets embedded fonts, RGB colour, 300+ dpi and metadata, then
opens every produced file again with an independent reader (ElementTree,
PyMuPDF, Pillow) to verify what is actually on disk.  Nothing is reported as
"valid" merely because the writer returned without an exception.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import math
import os
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import figurekit as fk  # noqa: E402

CHALLENGE_ID = "challenge-aa714625"
EXPECTED = ("svg", "pdf", "tiff", "eps", "png")


def load_source(path):
    spec = importlib.util.spec_from_file_location("bohrium_figure_source", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    if not hasattr(mod, "make_figure"):
        raise AttributeError(f"{path} does not define make_figure()")
    return mod.make_figure()


def find_source(case, input_dir):
    for key in ("figure_source", "source", "script", "entrypoint", "python"):
        p = fk.resolve_path(fk.case_get(case, key), input_dir)
        if p and os.path.isfile(p) and p.lower().endswith(".py"):
            return p
    return None


def find_svg(case, input_dir):
    for key in ("figure_svg", "svg", "figure", "input_svg"):
        p = fk.resolve_path(fk.case_get(case, key), input_dir)
        if p and os.path.isfile(p) and p.lower().endswith(".svg"):
            return p
    return None


def image_compare(a, b):
    from PIL import Image, ImageChops
    import numpy as np
    ia = Image.open(a).convert("RGB")
    ib = Image.open(b).convert("RGB")
    if ia.size != ib.size:
        ib = ib.resize(ia.size)
    aa = np.asarray(ia, dtype=np.float32)
    bb = np.asarray(ib, dtype=np.float32)
    diff = np.abs(aa - bb)
    return {"mean_abs_diff": float(diff.mean()), "p99_abs_diff": float(np.percentile(diff, 99)),
            "width": ia.size[0], "height": ia.size[1]}


def preflight(out_dir, meta, expected_mm, dpi=300):
    checks = []

    def add(cid, ok, detail, artifact=None, severity="fail"):
        checks.append({"id": cid, "status": "pass" if ok else ("warn" if severity == "warn" else "fail"),
                       "detail": detail, "artifact": artifact})

    paths = {ext: os.path.join(out_dir, f"figure.{ext}") for ext in EXPECTED}
    for ext, p in paths.items():
        add(f"exists:{ext}", os.path.isfile(p), "present" if os.path.isfile(p) else "missing", p)
    # --- SVG ---
    svg_ok = False
    if os.path.isfile(paths["svg"]):
        try:
            import xml.etree.ElementTree as ET
            tree = ET.parse(paths["svg"])
            root = tree.getroot()
            svg_ok = fk.local_name(root.tag) == "svg"
            add("svg-wellformed", svg_ok, f"root={fk.local_name(root.tag)}", "figure.svg")
            text_els = [e for e in root.iter() if fk.local_name(e.tag) == "text"]
            add("svg-text-editable", len(text_els) >= 5, f"{len(text_els)} text elements", "figure.svg")
            hrefs = [e.get("href") or e.get("{http://www.w3.org/1999/xlink}href")
                     for e in root.iter() if e.get("href") or e.get("{http://www.w3.org/1999/xlink}href")]
            external = [h for h in hrefs if h and not h.startswith("data:") and not h.startswith("#")]
            add("svg-no-external-refs", not external, f"{len(external)} external reference(s)", "figure.svg")
            fonts = set()
            for e in root.iter():
                style = e.get("style") or ""
                m = re.search(r"font-family\s*:\s*([^;]+)", style)
                if m:
                    fonts.add(m.group(1).strip())
                m2 = re.search(r"font\s*:[^;]*?['\"]([^'\"]+)['\"]", style)
                if m2:
                    fonts.add(m2.group(1).strip())
                if e.get("font-family"):
                    fonts.add(e.get("font-family"))
            add("svg-font-declared", bool(fonts) or "DejaVu Sans" in (root.text or ""),
                ", ".join(sorted(fonts)) or "no font-family", "figure.svg")
            vb = root.get("viewBox")
            add("svg-viewbox", bool(vb), vb or "missing", "figure.svg")
            # physical size in mm
            mm_w = None
            try:
                mm_w = fk.SVGDocument(paths["svg"]).size["mm_w"]
            except Exception:  # noqa: BLE001
                pass
            add("svg-physical-size", mm_w is not None and abs(mm_w - expected_mm) < 1.0,
                f"{mm_w} mm vs {expected_mm} mm", "figure.svg")
        except Exception as exc:  # noqa: BLE001
            add("svg-wellformed", False, str(exc), "figure.svg")
    # --- PDF ---
    pdf_ok = False
    if os.path.isfile(paths["pdf"]):
        try:
            import pymupdf as fitz
            doc = fitz.open(paths["pdf"])
            pdf_ok = doc.page_count == 1
            add("pdf-page-count", pdf_ok, str(doc.page_count), "figure.pdf")
            page = doc[0]
            w_mm = page.rect.width / 72 * 25.4
            h_mm = page.rect.height / 72 * 25.4
            add("pdf-page-size", abs(w_mm - expected_mm) < 1.0 and h_mm > 20,
                f"{w_mm:.2f} x {h_mm:.2f} mm", "figure.pdf")
            fonts = doc.get_page_fonts(0)
            not_embedded = [f for f in fonts if len(f) > 1 and str(f[1]).lower() in ("n/a", "")]
            add("pdf-fonts-embedded", bool(fonts) and not not_embedded,
                f"{len(fonts)} font(s), {len(not_embedded)} not embedded", "figure.pdf")
            txt = page.get_text()
            add("pdf-text-present", len(txt.strip()) >= 10, f"{len(txt.strip())} chars", "figure.pdf")
            imgs = page.get_image_info(xrefs=True)
            low_dpi = []
            for im in imgs:
                bb = im.get("bbox")
                if bb and im.get("width"):
                    w_pt = max(1e-6, bb[2] - bb[0])
                    d = im["width"] / (w_pt / 72)
                    if d < 250:
                        low_dpi.append(round(d))
            add("pdf-image-dpi", not low_dpi, f"{len(imgs)} image(s); low={low_dpi}", "figure.pdf")
            pix = page.get_pixmap(dpi=72, colorspace=fitz.csRGB)
            add("pdf-colorspace", pix.n == 3, f"{pix.n} components", "figure.pdf")
            md = doc.metadata or {}
            add("pdf-metadata-title", str(md.get("title") or "").strip() == meta["title"],
                f"title={md.get('title')!r}", "figure.pdf")
            doc.close()
        except Exception as exc:  # noqa: BLE001
            add("pdf-readable", False, str(exc), "figure.pdf")
    # --- TIFF ---
    if os.path.isfile(paths["tiff"]):
        try:
            from PIL import Image
            im = Image.open(paths["tiff"])
            add("tiff-readable", True, f"{im.size} {im.mode}", "figure.tiff")
            add("tiff-rgb", im.mode in ("RGB", "RGBA"), im.mode, "figure.tiff")
            dpi_tag = im.info.get("dpi")
            ok_dpi = bool(dpi_tag) and min(float(dpi_tag[0]), float(dpi_tag[1])) >= 299
            add("tiff-dpi", ok_dpi, str(dpi_tag), "figure.tiff")
            exp_w = expected_mm / 25.4 * dpi
            add("tiff-pixel-width", abs(im.size[0] - exp_w) <= 2,
                f"{im.size[0]} vs {exp_w:.1f}", "figure.tiff")
            comp = im.info.get("compression") or im.tag_v2.get(259)
            add("tiff-compression", str(comp).lower() not in ("", "raw", "1", "none"),
                str(comp), "figure.tiff")
            if im.mode == "RGBA":
                add("tiff-alpha", False, "alpha channel present; journals usually require RGB",
                    "figure.tiff", severity="warn")
        except Exception as exc:  # noqa: BLE001
            add("tiff-readable", False, str(exc), "figure.tiff")
    # --- EPS ---
    if os.path.isfile(paths["eps"]):
        try:
            raw = open(paths["eps"], "rb").read(200000).decode("latin-1", "ignore")
            add("eps-header", raw.startswith("%!PS-Adobe"), raw.splitlines()[0][:40] if raw else "", "figure.eps")
            bbox = re.search(r"%%BoundingBox:\s*(-?\d+)\s+(-?\d+)\s+(-?\d+)\s+(-?\d+)", raw)
            add("eps-boundingbox", bool(bbox), bbox.group(0) if bbox else "missing", "figure.eps")
            add("eps-rgb-operators", "setrgbcolor" in raw or "setcolor" in raw,
                "RGB colour operators found" if "setrgbcolor" in raw else "no setrgbcolor", "figure.eps")
            fonts = re.findall(r"%%DocumentNeededResources:.*|%%DocumentSuppliedResources:.*", raw)
            embedded = "/FontType" in raw or "Resource-Font" in raw
            add("eps-font-resources", bool(fonts) or embedded,
                (fonts[0][:80] if fonts else "embedded Type 3 font resource"),
                "figure.eps", severity="warn")
        except Exception as exc:  # noqa: BLE001
            add("eps-readable", False, str(exc), "figure.eps")
    else:
        add("exists:eps", False, "EPS export unavailable (matplotlib PS backend/Ghostscript)",
            "figure.eps", severity="warn")
    # --- PNG ---
    png_info = {}
    if os.path.isfile(paths["png"]):
        try:
            png_info = fk.png_info(paths["png"])
            add("png-readable", "error" not in png_info, str(png_info.get("error", "ok")), "figure.png")
            add("png-nonblank", png_info.get("nonwhite_fraction", 0) > 0.005,
                str(png_info.get("nonwhite_fraction")), "figure.png")
            exp_w = expected_mm / 25.4 * dpi
            add("png-pixel-width", abs(png_info.get("width", 0) - exp_w) <= 2,
                f"{png_info.get('width')} vs {exp_w:.1f}", "figure.png")
        except Exception as exc:  # noqa: BLE001
            add("png-readable", False, str(exc), "figure.png")
    # --- cross-format consistency ---
    if os.path.isfile(paths["svg"]) and os.path.isfile(paths["png"]):
        try:
            rendered = os.path.join(out_dir, "_svg_render.png")
            fk.render_svg_to_png(paths["svg"], rendered, dpi=dpi, width_mm=expected_mm)
            cmp = image_compare(paths["png"], rendered)
            # text antialiasing differs between Agg and the SVG renderer; allow a small mean error
            add("svg-png-consistency", cmp["mean_abs_diff"] < 6.0,
                f"mean|Δ|={cmp['mean_abs_diff']:.2f}/255, p99={cmp['p99_abs_diff']:.1f}",
                "figure.svg/figure.png")
            os.remove(rendered)
        except Exception as exc:  # noqa: BLE001
            add("svg-png-consistency", False, str(exc), "figure.svg/figure.png", severity="warn")
    # --- naming / metadata ---
    add("naming", all(os.path.isfile(paths[e]) for e in ("svg", "pdf", "tiff", "png")),
        "canonical figure.<ext> names", None)
    return checks


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--input", default="/input/case.json")
    ap.add_argument("--task", default="/input/task.md")
    ap.add_argument("--out", default="/app/output")
    ap.add_argument("positional", nargs="*")
    args = ap.parse_args(argv)
    if len(args.positional) >= 2:
        source_arg, args.out = args.positional[0], args.positional[1]
        case = {"case_id": Path(source_arg).stem, "figure_source": source_arg}
        input_dir = os.path.dirname(os.path.abspath(source_arg))
        case_path = None
    else:
        if args.positional:
            args.input = args.positional[0]
        if len(args.positional) >= 2:
            args.out = args.positional[1]
        case_path = os.path.abspath(args.input)
        input_dir = os.path.dirname(case_path)
        case = fk.load_case(case_path)
        source_arg = None
    out_dir = os.path.abspath(args.out)
    fk.ensure_dir(out_dir)
    result = fk.base_result(case, CHALLENGE_ID, status="error", summary="No figure exported.")
    val = fk.Validation()
    source = None
    if source_arg:
        source = source_arg if os.path.isfile(source_arg) else None
    if source is None:
        source = find_source(case, input_dir)
    svg_in = find_svg(case, input_dir)
    if source is None and svg_in is None:
        source = os.path.join(HERE, "figure_source.py")
        if not os.path.isfile(source):
            source = None
    if case_path:
        result["sources"].append(fk.source_entry(case_path, "case"))
    result["sources"].append(fk.source_entry(source, "figure_source"))
    if svg_in:
        result["sources"].append(fk.source_entry(svg_in, "input_svg"))
    meta = {
        "title": str(fk.case_get(case, "title") or "Bohrium scientific figure"),
        "author": str(fk.case_get(case, "author") or "Bohrium graphics skill"),
        "subject": str(fk.case_get(case, "subject") or "Scientific figure"),
        "keywords": str(fk.case_get(case, "keywords") or "scientific figure; publication"),
        "creator": "Bohrium graphics skill 1.0.0",
    }
    dpi = int(fk.to_float(fk.case_get(case, "dpi", "export_dpi"), 300) or 300)
    width_mm = fk.to_float(fk.case_get(case, "figure_width_mm", "width_mm"), 160) or 160
    # export
    paths = {ext: os.path.join(out_dir, f"figure.{ext}") for ext in EXPECTED}
    try:
        import matplotlib
        matplotlib.use("Agg")
        matplotlib.rcParams["svg.fonttype"] = "none"
        matplotlib.rcParams["pdf.fonttype"] = 42
        matplotlib.rcParams["ps.fonttype"] = 3
        matplotlib.rcParams["font.family"] = "DejaVu Sans"
        import matplotlib.pyplot as plt
        if source:
            fig = load_source(source)
        elif svg_in:
            # raster/PDF route for a supplied vector figure
            fk.svg_to_pdf(svg_in, paths["pdf"])
            fk.render_svg_to_png(svg_in, paths["png"], dpi=dpi, width_mm=width_mm)
            from PIL import Image
            im = Image.open(paths["png"]).convert("RGB")
            im.save(paths["tiff"], dpi=(dpi, dpi), compression="tiff_lzw")
            import shutil
            shutil.copyfile(svg_in, paths["svg"])
            fig = None
        else:
            result["status"] = "empty"
            result["summary"] = "No make_figure() source or input SVG."
            fk.finalize(result, out_dir, val, [])
            print("EMPTY: no figure source")
            return 0
        if fig is not None:
            # size from the actual figure
            width_mm = fig.get_size_inches()[0] * 25.4
            fig.savefig(paths["svg"], format="svg", metadata={"Title": meta["title"],
                                                               "Creator": meta["creator"]})
            fig.savefig(paths["pdf"], format="pdf", dpi=dpi, metadata={
                "Title": meta["title"], "Author": meta["author"], "Subject": meta["subject"],
                "Keywords": meta["keywords"], "Creator": meta["creator"]})
            fig.savefig(paths["png"], format="png", dpi=dpi, metadata={"Title": meta["title"]})
            fig.savefig(paths["tiff"], format="tiff", dpi=dpi,
                        pil_kwargs={"compression": "tiff_lzw"})
            # journals require RGB, not RGBA; flatten the alpha channel explicitly
            from PIL import Image as _Image
            _im = _Image.open(paths["tiff"])
            if _im.mode != "RGB":
                _im.convert("RGB").save(paths["tiff"], dpi=(dpi, dpi), compression="tiff_lzw")
            unsupported = None
            try:
                fig.savefig(paths["eps"], format="eps", dpi=dpi)
            except Exception as exc:  # noqa: BLE001
                unsupported = str(exc)
                if os.path.isfile(paths["eps"]):
                    os.remove(paths["eps"])
            plt.close(fig)
            if unsupported:
                result["uncertainty"].append(f"EPS export failed: {unsupported}")
        val.check("exports", all(os.path.isfile(paths[e]) for e in ("svg", "pdf", "tiff", "png")),
                  "one or more core formats missing")
    except Exception as exc:  # noqa: BLE001
        result["status"] = "error"
        result["summary"] = f"Export failed: {exc}"
        fk.finalize(result, out_dir, val, [])
        print("ERROR: export failed")
        return 1
    checks = preflight(out_dir, meta, width_mm, dpi)
    fails = [c for c in checks if c["status"] == "fail"]
    warns = [c for c in checks if c["status"] == "warn"]
    pf = {"schema": "bohrium-graphics/preflight@1", "case_id": fk.case_id_of(case),
          "required_formats": list(EXPECTED), "dpi": dpi, "figure_width_mm": width_mm,
          "metadata": meta, "checks": checks,
          "summary": {"checks": len(checks), "pass": sum(c["status"] == "pass" for c in checks),
                      "warn": len(warns), "fail": len(fails)}}
    fk.write_json(os.path.join(out_dir, "preflight.json"), pf)
    result["status"] = "ok" if not fails and not warns else ("partial" if not fails else "partial")
    result["summary"] = (f"Exported SVG/PDF/TIFF/PNG{'/EPS' if os.path.isfile(paths['eps']) else ''} "
                         f"at {dpi} dpi; preflight {len(checks) - len(fails) - len(warns)} pass, "
                         f"{len(warns)} warn, {len(fails)} fail.")
    result["preflight_summary"] = pf["summary"]
    result["preflight_checks"] = checks
    result["uncertainty"].extend(c["detail"] for c in fails)
    if not os.path.isfile(paths["eps"]):
        result["uncertainty"].append("EPS export unavailable: no vector-to-EPS converter for an SVG input")
    result["change_records"] = [{"at": fk.timestamp(), "action": "export_standards",
                                 "version": "1.0.0", "dpi": dpi}]
    artifacts = []
    for ext in EXPECTED:
        if os.path.isfile(paths[ext]):
            kind = {"svg": "editable vector", "pdf": "print vector", "tiff": "raster",
                    "eps": "print vector", "png": "preview"}[ext]
            artifacts.append(fk.artifact_entry(paths[ext], ext, kind))
    artifacts.append(fk.artifact_entry(os.path.join(out_dir, "preflight.json"), "json",
                                       "independent format checks"))
    fk.finalize(result, out_dir, val, artifacts)
    print(json.dumps({"status": result["status"], "checks": len(checks), "fail": len(fails),
                      "warn": len(warns), "eps": os.path.isfile(paths["eps"]),
                      "validation_ok": val.ok}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
