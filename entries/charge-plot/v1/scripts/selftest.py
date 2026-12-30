#!/usr/bin/env python3
"""Synthetic end-to-end self-test for the S02 battery package.

Covers the legacy case.json example, the challenge-contract example,
single-column CC+CV stitching, step-less current-sign inference, CJK headers
with Ah/g + mV, unit fallback, malformed input and the independent validator.
"""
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


def _close(a, b, tol=1e-5):
    return isinstance(a, (int, float)) and abs(a - b) <= tol * max(1.0, abs(b))


def _run_cli(tmp, tag, csv_text, cfg):
    folder = tmp / tag
    folder.mkdir(parents=True, exist_ok=True)
    csv_path = folder / "data.csv"
    cfg_path = folder / "config.json"
    out = folder / "out"
    csv_path.write_text(csv_text, encoding="utf-8")
    cfg_path.write_text(json.dumps(cfg, ensure_ascii=False), encoding="utf-8")
    p = run([sys.executable, "-X", "utf8", str(HERE / "plot_cycles.py"),
             str(csv_path), str(cfg_path), str(out)])
    assert p.returncode == 0, p.stdout + p.stderr
    result = json.loads((out / "result.json").read_text(encoding="utf-8"))
    info = json.loads((out / "figure_info.json").read_text(encoding="utf-8"))
    assert result["status"] == "ok", result["validation"]
    assert result["validation"]["ok"] is True
    return out, info, result


def main():
    tmp = Path(tempfile.mkdtemp(prefix="s02-selftest-"))
    try:
        # ------------------------------------------------------------------
        # 1) Legacy case.json example (kept for regression)
        # ------------------------------------------------------------------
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
        val = run([sys.executable, str(HERE / "validate.py"), "--input", str(tmp / "case.json"),
                   "--result", str(out / "result.json"), "--report", str(out / "validation.json")])
        assert val.returncode == 0, val.stdout + val.stderr

        # CLI contract: plot_cycles.py <csv> <config> <out>
        out2 = tmp / "out_cli"
        p2 = run([sys.executable, str(HERE / "plot_cycles.py"), str(tmp / "test.csv"),
                  str(tmp / "config.json"), str(out2)])
        assert p2.returncode == 0, p2.stdout + p2.stderr
        assert (out2 / "figure.svg").is_file() and (out2 / "figure.png").is_file()

        # no active mass: fall back to mAh and say so, never invent mAh/g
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

        # ------------------------------------------------------------------
        # 2) Challenge-contract synthetic example (dual columns + gaps)
        # ------------------------------------------------------------------
        rep = run([sys.executable, "-X", "utf8", str(PKG / "examples" / "reproduce.py")])
        assert rep.returncode == 0, rep.stdout + rep.stderr
        assert "PASS" in rep.stdout, rep.stdout

        # ------------------------------------------------------------------
        # 3) Single capacity column, CC+CV per-step reset, retention_of charge,
        #    CE charge/discharge, width_cm 17.1
        # ------------------------------------------------------------------
        single = (
            "Cycle,Step Type,Capacity(mAh),Voltage(V),Current(A)\n"
            "1,CC_Chg,0.0,3.0,0.001\n"
            "1,CC_Chg,0.8,4.0,0.001\n"
            "1,CV_Chg,0.0,4.2,0.0005\n"
            "1,CV_Chg,0.2,4.2,0.0002\n"
            "1,CC_DChg,0.0,4.0,-0.001\n"
            "1,CC_DChg,0.9,3.0,-0.001\n"
        )
        out_s, info_s, _ = _run_cli(tmp, "single_stitch", single, {
            "active_mass": 1.0, "active_mass_unit": "mg", "cycles": [1],
            "retention_base_cycle": 1, "retention_of": "charge",
            "coulombic_efficiency": "charge/discharge", "width_cm": 17.1,
        })
        assert _close(info_s["per_cycle"][0]["charge"], 1000.0), info_s["per_cycle"]
        assert _close(info_s["per_cycle"][0]["discharge"], 900.0), info_s["per_cycle"]
        assert _close(info_s["metrics"]["retention"]["base_capacity"], 1000.0)
        assert _close(info_s["metrics"]["coulombic_efficiency"]["series"][0]["coulombic_efficiency"],
                      111.1111111111)
        assert abs(info_s["figure_width_mm"] - 171.0) < 1e-6
        assert "chg-1" in info_s["gids"]["present"] and "dchg-1" in info_s["gids"]["present"]
        assert (out_s / "anomalies.csv").is_file()

        # ------------------------------------------------------------------
        # 4) No step column: current sign inference, current==0 is rest
        # ------------------------------------------------------------------
        nostep = (
            "Cycle_Index,Capacity/mA.h,Voltage(mV),Current(A)\n"
            "1,0.0,3000,0.001\n"
            "1,0.5,3400,0.001\n"
            "1,0.4,4000,-0.001\n"
            "1,0.4,3400,-0.001\n"
            "1,0.3,3100,0\n"
        )
        _, info_n, _ = _run_cli(tmp, "nostep", nostep, {
            "active_mass": 2.0, "active_mass_unit": "mg", "cycles": [1],
            "retention_base_cycle": 1, "retention_of": "discharge",
            "coulombic_efficiency": "discharge/charge", "width_cm": 8.3,
        })
        assert _close(info_n["per_cycle"][0]["charge"], 250.0), info_n["per_cycle"]
        assert _close(info_n["per_cycle"][0]["discharge"], 200.0), info_n["per_cycle"]
        assert _close(info_n["metrics"]["coulombic_efficiency"]["series"][0]["coulombic_efficiency"],
                      80.0)
        assert "step_inferred_from_current" in info_n["anomaly_categories"]
        assert "rest_rows_excluded" in info_n["anomaly_categories"]

        # ------------------------------------------------------------------
        # 5) CJK headers, Ah + mV, mass in g, absent target cycle
        # ------------------------------------------------------------------
        cjk = (
            "循环号,工步状态,容量[Ah],电压[mV],电流[mA]\n"
            "1,恒流充电,0.000,3000,1\n"
            "1,恒流充电,0.001,4200,1\n"
            "1,恒流放电,0.000,4100,-1\n"
            "1,恒流放电,0.0009,3000,-1\n"
        )
        _, info_c, _ = _run_cli(tmp, "cjk_ah_mv", cjk, {
            "active_mass": 1.0, "active_mass_unit": "g", "cycles": [1, 2],
            "retention_base_cycle": 1, "retention_of": "discharge",
            "coulombic_efficiency": "discharge/charge", "width_cm": 17.1,
        })
        assert _close(info_c["per_cycle"][0]["charge"], 1.0)
        assert _close(info_c["per_cycle"][0]["discharge"], 0.9)
        assert _close(info_c["metrics"]["coulombic_efficiency"]["series"][0]["coulombic_efficiency"],
                      90.0)
        t2 = [t for t in info_c["metrics"]["retention"]["targets"] if t["cycle"] == 2][0]
        assert t2["retention_percent"] is None
        assert "chg-2" not in info_c["gids"]["present"]

        print("SELF-TEST PASS")
        return 0
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
