#!/usr/bin/env python3
"""Synthetic end-to-end self-test for export_artwork.py (challenge contract).

Run:
    python -X utf8 scripts/selftest_export.py

It uses only examples/ text inputs plus small figures written to a temporary
directory; no official cases are included or claimed.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
PKG = HERE.parent
EXPORT = PKG / "export_artwork.py"
SYNTHETIC = PKG / "examples" / "synthetic_challenge_figure.py"
EXAMPLES = PKG / "examples"


def run(cmd, cwd=None):
    env = dict(os.environ)
    env.setdefault("PYTHONIOENCODING", "utf-8")
    return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8",
                          errors="replace", cwd=str(cwd or PKG), env=env)


def load_json(p):
    return json.loads(Path(p).read_text(encoding="utf-8"))


def check_preflight(pf, req, target):
    assert pf.get("file") == req["file_name"], pf
    checks = pf.get("checks")
    assert isinstance(checks, dict) and checks, pf
    for name, c in checks.items():
        assert set(("required", "measured", "pass")).issubset(c.keys()), (name, c)
        assert isinstance(c["pass"], bool), (name, c)
    required = {"format", "width_mm", "height_mm", "file_size_mb"}
    fmt = str(req["format"]).upper()
    if fmt == "TIFF":
        required |= {"dpi", "color_mode"}
        if req.get("compression") == "LZW":
            required.add("compression")
    elif fmt in ("PDF", "EPS"):
        required |= {"fonts", "min_line_width_pt"}
    if req.get("transparency_allowed") is False:
        required.add("transparency")
    missing = required - set(checks)
    assert not missing, (req["file_name"], missing)
    assert pf["all_pass"] == all(c["pass"] for c in checks.values())
    assert pf["all_pass"] is True, (req["file_name"], {k: v for k, v in checks.items() if not v["pass"]})
    assert Path(target).is_file(), target


def check_result(res, req, out_dir):
    assert res["status"] == "ok", res["status"]
    assert res["challenge_id"] == "challenge-aa714625"
    assert res["output_contract"] == req, "output_contract not verbatim"
    sc = res["contract_selfcheck"]
    assert sc["all_fields_present"] and sc["file_name_matches"]
    assert sc["missing_required_checks"] == []
    assert sc["all_pass_matches_checks"] is True
    paths = {a["path"]: a for a in res["artifacts"]}
    assert req["file_name"] in paths and "preflight.json" in paths
    for name, a in paths.items():
        p = Path(out_dir) / name
        assert p.is_file(), p
        import hashlib
        h = hashlib.sha256(p.read_bytes()).hexdigest()
        assert h == a["sha256"], (name, h, a["sha256"])


def test_main_formats(tmp):
    names = ("tiff", "pdf_embed", "pdf_outline", "eps_embed", "eps_outline")
    outs = {}
    for name in names:
        req_path = EXAMPLES / f"requirements_{name}.json"
        req = load_json(req_path)
        out = tmp / f"out_{name}"
        p = run([sys.executable, "-X", "utf8", str(EXPORT), str(req_path), str(SYNTHETIC), str(out)])
        assert p.returncode == 0, p.stdout + p.stderr
        target = out / req["file_name"]
        pf = load_json(out / "preflight.json")
        res = load_json(out / "result.json")
        check_preflight(pf, req, target)
        check_result(res, req, out)
        outs[name] = (out, req, pf, res)

    # TIFF
    from PIL import Image
    out, req, pf, res = outs["tiff"]
    im = Image.open(out / req["file_name"])
    assert im.mode == "RGB", im.mode
    assert min(float(x) for x in im.info["dpi"]) == 300.0, im.info.get("dpi")
    assert im.tag_v2.get(259) == 5, im.tag_v2.get(259)
    assert im.size[0] == 1051, im.size
    assert abs(im.size[0] / 300.0 * 25.4 - 89.0) <= 0.5
    im.close()

    import pymupdf as fitz
    # PDF embed
    out, req, pf, res = outs["pdf_embed"]
    doc = fitz.open(out / req["file_name"])
    page = doc[0]
    assert doc.page_count == 1
    assert abs(page.rect.width / 72 * 25.4 - 89.0) <= 0.5
    assert page.rect.height / 72 * 25.4 <= req["max_height_mm"] + 0.05
    fonts = page.get_fonts(full=True)
    assert fonts and all(str(f[1]).lower() not in ("n/a", "") for f in fonts)
    assert not any("type3" in str(f[2]).lower() for f in fonts), fonts
    text = page.get_text()
    for token in ("Time (s)", "signal A", "signal B"):
        assert token in text, (token, text[:200])
    infos = page.get_image_info(xrefs=True)
    assert infos, "synthetic inset image missing from PDF"
    for im in infos:
        tr = im["transform"]
        wpt = (tr[0] ** 2 + tr[1] ** 2) ** 0.5
        hpt = (tr[2] ** 2 + tr[3] ** 2) ** 0.5
        assert im["width"] / (wpt / 72.0) >= 299.5
        assert im["height"] / (hpt / 72.0) >= 299.5
    ws = [d["width"] for d in page.get_drawings() if "s" in str(d.get("type")) and d.get("width") is not None]
    assert ws and min(ws) >= req["min_line_width_pt"] - 0.002, min(ws)
    for x in range(1, doc.xref_length()):
        obj = doc.xref_object(x, compressed=False) or ""
        for m in re.finditer(r"/(?:ca|CA)\s+([0-9.]+)", obj):
            assert float(m.group(1)) >= 0.999, (x, obj[:160])
        assert "/SMask" not in obj or "/SMask /None" in obj or "/SMask/None" in obj, obj[:160]
    doc.close()

    # PDF outline
    out, req, pf, res = outs["pdf_outline"]
    doc = fitz.open(out / req["file_name"])
    page = doc[0]
    assert page.get_fonts(full=True) == []
    assert page.get_text().strip() == ""
    assert len(page.get_drawings()) >= 20
    ws = [d["width"] for d in page.get_drawings() if "s" in str(d.get("type")) and d.get("width") is not None]
    assert ws and min(ws) >= req["min_line_width_pt"] - 0.002, min(ws)
    doc.close()

    # EPS embed / outline
    for name, embed in (("eps_embed", True), ("eps_outline", False)):
        out, req, pf, res = outs[name]
        raw = (out / req["file_name"]).read_bytes().decode("latin-1", "ignore")
        assert raw.startswith("%!PS-Adobe-3.0 EPSF-3.0")
        m = re.search(r"%%HiResBoundingBox:\s*([0-9.]+)\s+([0-9.]+)\s+([0-9.]+)\s+([0-9.]+)", raw)
        assert m
        x0, y0, x1, y1 = (float(v) for v in m.groups())
        assert abs((x1 - x0) * 25.4 / 72.0 - 89.0) <= 0.5
        fts = sorted(set(int(x) for x in re.findall(r"/FontType\s+(\d+)\s+def", raw)))
        lws = [float(x) for x in re.findall(r"([0-9.]+)\s+setlinewidth", raw)]
        assert lws and min(lws) >= req["min_line_width_pt"] - 0.002, min(lws)
        if embed:
            assert fts == [42], fts
            assert "glyphshow" in raw
        else:
            assert fts == [], fts
            assert "glyphshow" not in raw and not re.search(r"(?<![A-Za-z])show\b", raw)
    print("PASS main formats (TIFF/PDF embed/PDF outline/EPS embed/EPS outline)")


def test_transparency_blend(tmp):
    fig = tmp / "alpha_fig.py"
    fig.write_text(
        "import numpy as np\n"
        "def make_figure():\n"
        "    import matplotlib\n"
        "    matplotlib.use('Agg')\n"
        "    import matplotlib.pyplot as plt\n"
        "    fig, ax = plt.subplots(figsize=(4, 3), dpi=100)\n"
        "    ax.set_xlim(0, 1); ax.set_ylim(0, 1)\n"
        "    ax.add_patch(plt.Rectangle((0.15, 0.2), 0.5, 0.6, color=(1, 0, 0, 0.5), linewidth=0))\n"
        "    ax.plot([0.1, 0.9], [0.9, 0.9], color='#1f77b4', lw=10, alpha=0.55)\n"
        "    ax.scatter([0.3, 0.5, 0.7], [0.08, 0.08, 0.08], s=1500, color='#2ca02c', alpha=0.4, edgecolors='none')\n"
        "    ax.set_xticks([]); ax.set_yticks([])\n"
        "    for s in ax.spines.values(): s.set_visible(False)\n"
        "    fig.tight_layout(pad=0)\n"
        "    return fig\n", encoding="utf-8")
    base = {
        "journal": "Synthetic", "file_name": "alpha.pdf", "format": "PDF",
        "width_mm": 80, "max_height_mm": 200, "dpi": 300, "color_mode": None,
        "compression": None, "transparency_allowed": False, "fonts": "embed",
        "min_line_width_pt": 0.5, "max_file_size_mb": 5,
    }
    req = tmp / "req_alpha.json"
    req.write_text(json.dumps(base), encoding="utf-8")
    out = tmp / "out_alpha"
    p = run([sys.executable, "-X", "utf8", str(EXPORT), str(req), str(fig), str(out)])
    assert p.returncode == 0, p.stdout + p.stderr
    pf = load_json(out / "preflight.json")
    assert pf["all_pass"] is True
    import pymupdf as fitz
    import numpy as np
    d = fitz.open(out / "alpha.pdf")
    pix = d[0].get_pixmap(dpi=100, colorspace=fitz.csRGB)
    arr = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, pix.n)
    x = int(pix.width * 0.40)
    y = int(pix.height * 0.50)
    r, g, b = (int(v) for v in arr[y, x])
    assert 250 <= r <= 255 and 124 <= g <= 130 and 124 <= b <= 130, (r, g, b)
    # line alpha=0.55 over white: 0.55*#1f77b4 + 0.45*white
    xl = int(pix.width * 0.50)
    yl = int(pix.height * 0.10)   # data y=0.9 -> 10% from top
    rl, gl, bl = (int(v) for v in arr[yl, xl])
    assert 126 <= rl <= 137 and 174 <= gl <= 186 and 207 <= bl <= 219, (rl, gl, bl)
    # scatter alpha=0.4 over white: 0.4*#2ca02c + 0.6*white
    xs = int(pix.width * 0.50)
    ys = int(pix.height * 0.92)   # data y=0.08 -> 92% from top
    rs, gs, bs = (int(v) for v in arr[ys, xs])
    assert 165 <= rs <= 176 and 211 <= gs <= 223 and 165 <= bs <= 176, (rs, gs, bs)
    for xi in range(1, d.xref_length()):
        obj = d.xref_object(xi, compressed=False) or ""
        for m in re.finditer(r"/(?:ca|CA)\s+([0-9.]+)", obj):
            assert float(m.group(1)) >= 0.999, (xi, obj[:160])
    d.close()

    # transparency_allowed=true keeps the alpha in the PDF
    req_t = tmp / "req_alpha_true.json"
    base2 = dict(base, transparency_allowed=True, file_name="alpha_true.pdf")
    req_t.write_text(json.dumps(base2), encoding="utf-8")
    out2 = tmp / "out_alpha_true"
    p = run([sys.executable, "-X", "utf8", str(EXPORT), str(req_t), str(fig), str(out2)])
    assert p.returncode == 0, p.stdout + p.stderr
    d = fitz.open(out2 / "alpha_true.pdf")
    found = False
    for xi in range(1, d.xref_length()):
        obj = d.xref_object(xi, compressed=False) or ""
        if re.search(r"/(?:ca|CA)\s+0?\.5\b", obj):
            found = True
    d.close()
    assert found, "transparency_allowed=true did not preserve alpha"
    print("PASS transparency blending over white and allowed-alpha path")


def test_height_cap_and_linewidth(tmp):
    fig = tmp / "tall_fig.py"
    fig.write_text(
        "import numpy as np\n"
        "def make_figure():\n"
        "    import matplotlib\n"
        "    matplotlib.use('Agg')\n"
        "    import matplotlib.pyplot as plt\n"
        "    fig, ax = plt.subplots(figsize=(3, 8), dpi=100)\n"
        "    x = np.linspace(0, 10, 30)\n"
        "    ax.plot(x, np.sin(x), lw=0.1, alpha=0.4)\n"
        "    ax.errorbar(x[::3], np.sin(x[::3]), yerr=0.2, fmt='s', ms=2, elinewidth=0.1, capsize=2, capthick=0.1)\n"
        "    ax.set_xlabel('Time (s)'); ax.set_ylabel('Tall panel'); ax.set_title('Height cap')\n"
        "    ax.grid(True, lw=0.1)\n"
        "    fig.tight_layout(pad=0.2)\n"
        "    return fig\n", encoding="utf-8")
    req = {
        "journal": "Synthetic", "file_name": "tall.pdf", "format": "PDF",
        "width_mm": 90, "max_height_mm": 120, "dpi": 300, "color_mode": None,
        "compression": None, "transparency_allowed": False, "fonts": "outline",
        "min_line_width_pt": 0.8, "max_file_size_mb": 5,
    }
    rp = tmp / "req_tall.json"
    rp.write_text(json.dumps(req), encoding="utf-8")
    out = tmp / "out_tall"
    p = run([sys.executable, "-X", "utf8", str(EXPORT), str(rp), str(fig), str(out)])
    assert p.returncode == 0, p.stdout + p.stderr
    pf = load_json(out / "preflight.json")
    assert pf["all_pass"] is True, pf
    c = pf["checks"]
    assert abs(c["width_mm"]["measured"] - 90.0) <= 0.5
    assert 119.0 <= c["height_mm"]["measured"] <= 120.05
    assert c["min_line_width_pt"]["measured"] >= 0.8
    assert c["fonts"]["measured"] == "outline"
    print("PASS height cap, outline text and 0.8 pt stroke floor")


def test_tiff_color_modes(tmp):
    fig = tmp / "color_fig.py"
    fig.write_text(
        "import numpy as np\n"
        "def make_figure():\n"
        "    import matplotlib\n"
        "    matplotlib.use('Agg')\n"
        "    import matplotlib.pyplot as plt\n"
        "    fig, ax = plt.subplots(figsize=(4, 3), dpi=100)\n"
        "    x = np.linspace(0, 5, 30)\n"
        "    ax.plot(x, np.sin(x), color='red', lw=0.2, alpha=0.5)\n"
        "    ax.set_title('colour mode test')\n"
        "    fig.tight_layout()\n"
        "    return fig\n", encoding="utf-8")
    from PIL import Image
    cases = [
        ("gray.tif", "Grayscale", None, 600, "L", None),
        ("cmyk.tif", "CMYK", "LZW", 300, "CMYK", 5),
    ]
    for fname, cm, comp, dpi, mode, tag in cases:
        req = {
            "journal": "Synthetic", "file_name": fname, "format": "TIFF",
            "width_mm": 60, "max_height_mm": 200, "dpi": dpi,
            "color_mode": cm, "compression": comp, "transparency_allowed": True,
            "fonts": None, "min_line_width_pt": None, "max_file_size_mb": 5,
        }
        rp = tmp / f"req_{fname}.json"
        rp.write_text(json.dumps(req), encoding="utf-8")
        out = tmp / f"out_{fname[:-4]}"
        p = run([sys.executable, "-X", "utf8", str(EXPORT), str(rp), str(fig), str(out)])
        assert p.returncode == 0, p.stdout + p.stderr
        pf = load_json(out / "preflight.json")
        assert pf["all_pass"] is True, pf
        im = Image.open(out / fname)
        assert im.mode == mode, (fname, im.mode)
        assert min(float(x) for x in im.info["dpi"]) == float(dpi)
        if tag is not None:
            assert im.tag_v2.get(259) == tag
        im.close()
    print("PASS TIFF Grayscale/CMYK color modes and DPI")


def test_error_handling(tmp):
    bad = tmp / "bad_source.py"
    bad.write_text("VALUE = 1\n", encoding="utf-8")
    out = tmp / "out_bad"
    p = run([sys.executable, "-X", "utf8", str(EXPORT),
             str(EXAMPLES / "requirements_pdf_embed.json"), str(bad), str(out)])
    assert p.returncode == 1, (p.returncode, p.stdout, p.stderr)
    res = load_json(out / "result.json")
    pf = load_json(out / "preflight.json")
    assert res["status"] == "error" and "make_figure" in res["summary"]
    assert pf["all_pass"] is False and pf["checks"] == {}
    print("PASS honest failure when make_figure() is missing")


def main():
    tmp = Path(tempfile.mkdtemp(prefix="s06-export-selftest-"))
    try:
        test_main_formats(tmp)
        test_transparency_blend(tmp)
        test_height_cap_and_linewidth(tmp)
        test_tiff_color_modes(tmp)
        test_error_handling(tmp)
        print("SELF-TEST EXPORT PASS")
        return 0
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
