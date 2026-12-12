#!/usr/bin/env python3
"""Synthetic end-to-end self-test for the G03 package."""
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
    tmp = Path(tempfile.mkdtemp(prefix="g03-selftest-"))
    try:
        shutil.copy(PKG / "examples" / "case.json", tmp / "case.json")
        shutil.copy(PKG / "examples" / "figure_v0.svg", tmp / "figure_v0.svg")
        out = tmp / "out"
        p = run([sys.executable, str(HERE / "run.py"), "--input", str(tmp / "case.json"),
                 "--out", str(out)])
        assert p.returncode == 0, p.stdout + p.stderr
        result = json.loads((out / "result.json").read_text(encoding="utf-8"))
        assert result["status"] == "ok", result
        final = (out / "figure.svg").read_text(encoding="utf-8")
        assert ">Treated<" in final
        assert "fill: #cc3300" in final
        assert "stroke-width: 2.0" in final
        # non-target text untouched
        assert ">Object 2<" in final and 'id="bg"' in final

        import figurekit as fk
        base = (tmp / "figure_v0.svg").read_text(encoding="utf-8")
        sa = [fk.attr_span(base, "obj1"), fk.inner_span(base, "lbl1"), fk.attr_span(base, "obj2")]
        sb = [fk.attr_span(final, "obj1"), fk.inner_span(final, "lbl1"), fk.attr_span(final, "obj2")]

        def strip(t, spans):
            spans = sorted(spans)
            merged = []
            for a, b in spans:
                if merged and a <= merged[-1][1]:
                    merged[-1] = (merged[-1][0], max(merged[-1][1], b))
                else:
                    merged.append((a, b))
            for a, b in reversed(merged):
                t = t[:a] + t[b:]
            return t
        assert strip(base, sa) == strip(final, sb), "bytes outside targets changed"

        manifest = json.loads((out / "version_manifest.json").read_text(encoding="utf-8"))
        assert [v["id"] for v in manifest["versions"]] == ["v0", "r1", "r2"]
        assert manifest["rounds"][1]["base"] == "r1"
        assert "Treated" in (out / "diff.patch").read_text(encoding="utf-8")

        info = fk.png_info(out / "figure.png")
        assert info["width"] > 100 and info["nonwhite_fraction"] > 0.005

        v = run([sys.executable, str(HERE / "validate.py"), "--input", str(tmp / "case.json"),
                 "--result", str(out / "result.json"), "--report", str(out / "validation.json")])
        assert v.returncode == 0, v.stdout + v.stderr

        # failure mode: a round that names a non-existent base must not be applied
        bad = json.loads((tmp / "case.json").read_text(encoding="utf-8"))
        bad["rounds"][1]["base_version"] = "v9"
        (tmp / "bad_case.json").write_text(json.dumps(bad, ensure_ascii=False), encoding="utf-8")
        out_bad = tmp / "out_bad"
        p2 = run([sys.executable, str(HERE / "run.py"), "--input", str(tmp / "bad_case.json"),
                  "--out", str(out_bad)])
        assert p2.returncode == 0
        rb = json.loads((out_bad / "result.json").read_text(encoding="utf-8"))
        assert rb["status"] == "partial", rb["status"]
        assert rb["version_manifest"]["rounds"][-1]["status"] == "base_mismatch"
        fb = (out_bad / "figure.svg").read_text(encoding="utf-8")
        assert "stroke-width: 2.0" not in fb, "mismatched round was applied"
        assert ">Treated<" in fb
        print("SELF-TEST PASS")
        return 0
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
