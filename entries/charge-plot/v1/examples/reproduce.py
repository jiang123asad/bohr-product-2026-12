#!/usr/bin/env python3
"""One-command reproduction for the synthetic challenge-contract example.

Run from anywhere:
    python -X utf8 examples/reproduce.py

It copies examples/synthetic_official.csv + config_official.json to a temp
directory, runs both the platform CLI (plot_cycles.py CSV JSON OUT) and the
legacy case.json path + validator, then checks the expected numbers and gids.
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
SCRIPTS = PKG / "scripts"


def run(cmd):
    return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8")


def close(a, b, tol=1e-5):
    return isinstance(a, (int, float)) and abs(a - b) <= tol * max(1.0, abs(b))


def main():
    tmp = Path(tempfile.mkdtemp(prefix="charge-plot-reproduce-"))
    try:
        names = ("synthetic_official.csv", "config_official.json", "case_official.json")
        for name in names:
            shutil.copy(HERE / name, tmp / name)
        expected = json.loads((HERE / "expected_official.json").read_text(encoding="utf-8"))

        # 1) Platform contract: plot_cycles.py <csv> <config> <out>
        out_cli = tmp / "out_cli"
        cli = run([sys.executable, "-X", "utf8", str(SCRIPTS / "plot_cycles.py"),
                   str(tmp / "synthetic_official.csv"),
                   str(tmp / "config_official.json"), str(out_cli)])
        assert cli.returncode == 0, cli.stdout + cli.stderr
        for name in ("figure.svg", "figure.png", "figure_info.json", "result.json",
                     "issues.json", "anomalies.csv", "output_contract_check.json"):
            assert (out_cli / name).is_file(), name

        # 2) Legacy case.json path + independent validator.
        out_case = tmp / "out_case"
        legacy = run([sys.executable, "-X", "utf8", str(SCRIPTS / "run.py"),
                      "--input", str(tmp / "case_official.json"), "--out", str(out_case)])
        assert legacy.returncode == 0, legacy.stdout + legacy.stderr
        result = json.loads((out_case / "result.json").read_text(encoding="utf-8"))
        info = json.loads((out_case / "figure_info.json").read_text(encoding="utf-8"))
        assert result["status"] == "ok", result["validation"]
        assert result["output_contract_check"]["ok"] is True
        assert result["output_contract_check"]["present"] is True
        val = run([sys.executable, "-X", "utf8", str(SCRIPTS / "validate.py"),
                   "--input", str(tmp / "case_official.json"),
                   "--result", str(out_case / "result.json"),
                   "--report", str(out_case / "validation.json")])
        assert val.returncode == 0, val.stdout + val.stderr

        # 3) Expected numbers.
        metrics = info["metrics"]
        assert metrics["cycles_present"] == expected["cycles_present"]
        assert metrics["missing_cycles"] == expected["missing_cycles"]
        assert metrics["missing_half_cycles"] == expected["missing_half_cycles"]
        assert metrics["complete_cycles"] == expected["complete_cycles"]
        assert abs(info["figure_width_mm"] - expected["figure_width_mm"]) < 1e-6
        assert info["capacity_unit"] == expected["capacity_unit"]
        ret = metrics["retention"]
        assert ret["base_cycle"] == expected["retention_base_cycle"]
        assert close(ret["base_capacity"], expected["retention_base_capacity"])
        for t in ret["targets"]:
            exp = expected["retention_targets"][str(t["cycle"])]
            if exp is None:
                assert t["retention_percent"] is None, t
            else:
                assert close(t["retention_percent"], exp), t
        ce = metrics["coulombic_efficiency"]
        assert ce["definition"] == expected["coulombic_efficiency"]["definition"]
        assert ce["n"] == expected["coulombic_efficiency"]["n"]
        assert close(ce["mean"], expected["coulombic_efficiency"]["mean"])
        assert close(ce["min"], expected["coulombic_efficiency"]["min"])
        assert close(ce["max"], expected["coulombic_efficiency"]["max"])

        # 4) Gids and anomaly ledger.
        sys.path.insert(0, str(SCRIPTS))
        import figurekit as fk
        doc = fk.SVGDocument(out_case / "figure.svg")
        ids = {el.get("id") for el in doc.root.iter() if el.get("id")}
        missing = [g for g in expected["required_gids"] if g not in ids]
        assert not missing, missing
        stale = [g for g in expected["forbidden_gids"] if g in ids]
        assert not stale, stale
        anomalies = (out_case / "anomalies.csv").read_text(encoding="utf-8")
        assert "missing_cycles" in anomalies and "half_cycle_missing" in anomalies
        print("OFFICIAL SYNTHETIC REPRODUCE PASS")
        return 0
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
