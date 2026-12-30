#!/usr/bin/env python3
"""Synthetic end-to-end self-test for the S01 XRD package."""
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
    return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8")


def main():
    tmp = Path(tempfile.mkdtemp(prefix="s01-selftest-"))
    try:
        for name in ("case.json", "figure.svg", "data.json"):
            shutil.copy(PKG / "examples" / name, tmp / name)
        out = tmp / "out"
        p = run([sys.executable, str(HERE / "run.py"), "--input", str(tmp / "case.json"),
                 "--out", str(out)])
        assert p.returncode == 0, p.stdout + p.stderr
        result = json.loads((out / "result.json").read_text(encoding="utf-8"))
        assert result["status"] == "ok", result["status"]
        issues = json.loads((out / "issues.json").read_text(encoding="utf-8"))
        types = {i["issue_type"] for i in issues["issues"]}
        for req in ("sample_name_typo", "peak_value_mismatch", "peak_label_misplaced",
                    "standard_card_mismatch", "legend_color_mismatch", "axis_tick_mismatch"):
            assert req in types, (req, types)
        assert issues["summary"]["issues"] == len(issues["issues"])
        assert issues["checks"]["curve_geometry_preserved"] is True

        import figurekit as fk
        src = fk.SVGDocument(tmp / "figure.svg")
        dst = fk.SVGDocument(out / "figure.svg")
        def curves(d):
            return sorted(el.get("points") or el.get("d") for el in d.root.iter()
                          if fk.local_name(el.tag) in ("polyline", "path")
                          and (el.get("points") or (el.get("d") or "").count("L") > 3))
        assert curves(src) == curves(dst), "experimental curve geometry changed"

        text = " ".join(t["text"] for t in dst.texts())
        assert "Sample A" in text and "Sample B" in text
        assert "PDF#01-089-0597" in text and "PDF#01-081-1667" in text
        assert "44.5" in text and "43.0" not in text
        info = fk.png_info(out / "figure.png")
        assert abs(info["width"] - 180 / 25.4 * 200) <= 2, info
        assert info["nonwhite_fraction"] > 0.005

        v = run([sys.executable, str(HERE / "validate.py"), "--input", str(tmp / "case.json"),
                 "--result", str(out / "result.json"), "--report", str(out / "validation.json")])
        assert v.returncode == 0, v.stdout + v.stderr

        # missing data.json: must degrade to partial, keep the figure, never invent peaks
        tmp2 = tmp / "nodata"
        tmp2.mkdir()
        shutil.copy(tmp / "figure.svg", tmp2 / "figure.svg")
        shutil.copy(tmp / "case.json", tmp2 / "case.json")
        out2 = tmp / "out_nodata"
        p2 = run([sys.executable, str(HERE / "run.py"), "--input", str(tmp2 / "case.json"),
                  "--out", str(out2)])
        assert p2.returncode == 0, p2.stdout + p2.stderr
        r2 = json.loads((out2 / "result.json").read_text(encoding="utf-8"))
        assert r2["status"] == "partial", r2["status"]
        assert (out2 / "figure.svg").is_file()
        print("SELF-TEST PASS")
        return 0
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
