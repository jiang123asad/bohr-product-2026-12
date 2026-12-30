#!/usr/bin/env python3
"""Synthetic end-to-end self-test for the S04 statistics package."""
from __future__ import annotations

import csv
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
    tmp = Path(tempfile.mkdtemp(prefix="s04-selftest-"))
    try:
        for name in ("case.json", "config.json", "raw.csv"):
            shutil.copy(PKG / "examples" / name, tmp / name)
        out = tmp / "out"
        p = run([sys.executable, str(HERE / "run.py"), "--input", str(tmp / "case.json"),
                 "--out", str(out)])
        assert p.returncode == 0, p.stdout + p.stderr
        result = json.loads((out / "result.json").read_text(encoding="utf-8"))
        stats = json.loads((out / "stats.json").read_text(encoding="utf-8"))
        assert result["status"] == "ok", result
        by = {g["group"]: g for g in stats["groups"]}
        assert [by[k]["n"] for k in ("Control", "Drug A", "Drug B", "Drug C")] == [8, 12, 10, 9]
        assert abs(by["Control"]["mean"] - 9.94975) < 1e-6
        assert abs(by["Drug A"]["sem"] - by["Drug A"]["sd"] / (12 ** 0.5)) < 1e-9
        assert len(stats["tests"]) == 3 and all(0 <= t["p"] <= 1 for t in stats["tests"])
        import figurekit as fk
        text = " ".join(t["text"] for t in fk.SVGDocument(out / "figure.svg").texts())
        for s in ("Control", "n=8", "n=12", "n=10", "n=9"):
            assert s in text, (s, text)
        pi = fk.png_info(out / "figure.png")
        assert abs(pi["width"] - 120 / 25.4 * 300) <= 2
        v = run([sys.executable, str(HERE / "validate.py"), "--input", str(tmp / "case.json"),
                 "--result", str(out / "result.json"), "--report", str(out / "validation.json")])
        assert v.returncode == 0, v.stdout + v.stderr

        # declared summary columns contradict raw observations: flag, recompute from raw
        rows = list(csv.reader((tmp / "raw.csv").open(encoding="utf-8")))
        head = rows[0] + ["N", "Mean"]
        bad = [head]
        for r in rows[1:]:
            bad.append(r + (["7", "14.234"] if r[0] == "Drug A" else ["", ""]))
        with (tmp / "declared.csv").open("w", newline="", encoding="utf-8") as fh:
            csv.writer(fh).writerows(bad)
        out2 = tmp / "out2"
        p2 = run([sys.executable, str(HERE / "run.py"), str(tmp / "declared.csv"),
                  str(tmp / "config.json"), str(out2)])
        assert p2.returncode == 0, p2.stdout + p2.stderr
        r2 = json.loads((out2 / "result.json").read_text(encoding="utf-8"))
        st2 = json.loads((out2 / "stats.json").read_text(encoding="utf-8"))
        assert r2["status"] == "partial"
        assert any(i["issue_type"] == "declared_n_mismatch" and i["group"] == "Drug A"
                   for i in st2["issues"]), st2["issues"]
        assert {g["group"]: g["n"] for g in st2["groups"]}["Drug A"] == 12

        # summary-only input: declared stats are plotted but marked unverified
        summary = [["Group", "Mean", "SD", "N"],
                   ["Control", "10.0", "2.2", "8"], ["Drug A", "14.0", "2.4", "12"],
                   ["Drug B", "9.2", "1.8", "10"], ["Drug C", "12.1", "2.0", "9"]]
        with (tmp / "summary.csv").open("w", newline="", encoding="utf-8") as fh:
            csv.writer(fh).writerows(summary)
        out3 = tmp / "out3"
        p3 = run([sys.executable, str(HERE / "run.py"), str(tmp / "summary.csv"),
                  str(tmp / "config.json"), str(out3)])
        assert p3.returncode == 0, p3.stdout + p3.stderr
        r3 = json.loads((out3 / "result.json").read_text(encoding="utf-8"))
        st3 = json.loads((out3 / "stats.json").read_text(encoding="utf-8"))
        assert r3["status"] == "partial" and st3["mode"] == "summary"
        assert abs(st3["groups"][0]["sem"] - 2.2 / (8 ** 0.5)) < 1e-9

        # summary without n: no n may be shown or invented
        with (tmp / "summary_non.csv").open("w", newline="", encoding="utf-8") as fh:
            csv.writer(fh).writerows([["Group", "Mean", "SD"], ["Control", "10", "2.2"]])
        out4 = tmp / "out4"
        p4 = run([sys.executable, str(HERE / "run.py"), str(tmp / "summary_non.csv"),
                  str(tmp / "config.json"), str(out4)])
        assert p4.returncode == 0, p4.stdout + p4.stderr
        st4 = json.loads((out4 / "stats.json").read_text(encoding="utf-8"))
        assert any(i["issue_type"] == "sample_size_missing" for i in st4["issues"])
        text4 = " ".join(t["text"] for t in
                         __import__("figurekit").SVGDocument(out4 / "figure.svg").texts())
        assert "n=" not in text4
        print("SELF-TEST PASS")
        return 0
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
