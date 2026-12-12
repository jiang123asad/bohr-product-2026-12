#!/usr/bin/env python3
"""Synthetic end-to-end self-test for the S02 battery package."""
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
    tmp = Path(tempfile.mkdtemp(prefix="s02-selftest-"))
    try:
        for name in ("case.json", "config.json", "test.csv"):
            shutil.copy(PKG / "examples" / name, tmp / name)
        out = tmp / "out"
        p = run([sys.executable, str(HERE / "run.py"), "--input", str(tmp / "case.json"),
                 "--out", str(out)])
        assert p.returncode == 0, p.stdout + p.stderr
        result = json.loads((out / "result.json").read_text(encoding="utf-8"))
        info = json.loads((out / "figure_info.json").read_text(encoding="utf-8"))
        assert result["status"] == "ok", result
        assert info["metrics"]["cycles_present"] == 39
        assert 21 in info["metrics"]["missing_cycles"]
        assert info["specific_capacity"] is True
        assert abs(info["per_cycle"][0]["discharge"] - 1425.0) < 1e-6
        t40 = [t for t in info["metrics"]["retention"]["targets"] if t["cycle"] == 40][0]
        assert abs(t40["retention_percent"] - 92.2) < 0.01, t40
        assert info["active_mass_mg"] == 2.0
        text = " ".join(t["text"] for t in __import__("figurekit").SVGDocument(out / "figure.svg").texts())
        for s in ("(a)", "(b)", "Specific capacity", "Coulombic efficiency"):
            assert s in text, s
        pi = __import__("figurekit").png_info(out / "figure.png")
        assert abs(pi["width"] - 170 / 25.4 * 300) <= 2, pi

        v = run([sys.executable, str(HERE / "validate.py"), "--input", str(tmp / "case.json"),
                 "--result", str(out / "result.json"), "--report", str(out / "validation.json")])
        assert v.returncode == 0, v.stdout + v.stderr

        # CLI contract: plot_cycles.py <csv> <config> <out>
        out2 = tmp / "out_cli"
        p2 = run([sys.executable, str(HERE / "plot_cycles.py"), str(tmp / "test.csv"),
                  str(tmp / "config.json"), str(out2)])
        assert p2.returncode == 0, p2.stdout + p2.stderr
        assert (out2 / "figure.svg").is_file() and (out2 / "figure.png").is_file()

        # no active mass: must fall back to mAh and say so, never invent mAh/g
        cfg = json.loads((tmp / "config.json").read_text(encoding="utf-8"))
        cfg.pop("active_mass_mg", None)
        (tmp / "nomass.json").write_text(json.dumps(cfg), encoding="utf-8")
        out3 = tmp / "out_nomass"
        p3 = run([sys.executable, str(HERE / "run.py"), str(tmp / "test.csv"),
                  str(tmp / "nomass.json"), str(out3)])
        assert p3.returncode == 0, p3.stdout + p3.stderr
        info3 = json.loads((out3 / "figure_info.json").read_text(encoding="utf-8"))
        assert info3["specific_capacity"] is False
        assert "mAh" in info3["capacity_unit"] and "g" not in info3["capacity_unit"]
        assert any("active mass" in u for u in info3["uncertainty"])

        # missing capacity column: empty/error, no fabricated plot
        (tmp / "bad.csv").write_text("Cycle,Step,Voltage(V)\n1,charge,3.5\n", encoding="utf-8")
        out4 = tmp / "out_bad"
        p4 = run([sys.executable, str(HERE / "run.py"), str(tmp / "bad.csv"),
                  str(tmp / "config.json"), str(out4)])
        assert p4.returncode == 0, p4.stdout + p4.stderr
        r4 = json.loads((out4 / "result.json").read_text(encoding="utf-8"))
        assert r4["status"] in ("empty", "error"), r4["status"]
        print("SELF-TEST PASS")
        return 0
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())

