#!/usr/bin/env python3
"""Synthetic end-to-end self-test for the G02 package."""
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
    tmp = Path(tempfile.mkdtemp(prefix="g02-selftest-"))
    try:
        for name in ("case.json", "diagram.svg"):
            shutil.copy(PKG / "examples" / name, tmp / name)
        out = tmp / "out"
        p = run([sys.executable, str(HERE / "run.py"), "--input", str(tmp / "case.json"),
                 "--out", str(out)])
        assert p.returncode == 0, p.stdout + p.stderr
        result = json.loads((out / "result.json").read_text(encoding="utf-8"))
        assert result["status"] == "ok", result
        change = json.loads((out / "change_list.json").read_text(encoding="utf-8"))
        types = {i["type"] for i in change["issues"]}
        for required in ("endpoint_miss", "reversed_arrow", "inconsistent_arrowhead",
                         "edge_overlaps_node"):
            assert required in types, (required, types)
        assert change["summary"]["detected_issues"] == len(change["issues"])

        # topology and node text preserved
        check = json.loads((out / "relations_check.json").read_text(encoding="utf-8"))
        assert check["topology_preserved"], check
        assert check["node_labels_output"] == check["node_labels_expected"]
        assert len(check["edge_topology_output"]) == 3

        import figurekit as fk
        doc = fk.SVGDocument(out / "figure.svg")
        assert len(doc.texts()) >= 3
        # every edge has the single arrowhead marker
        for el in doc.root.iter():
            if fk.local_name(el.tag) == "path" and el.get("marker-end"):
                assert "arrowhead" in el.get("marker-end"), el.get("marker-end")
        info = fk.png_info(out / "figure.png")
        assert info["width"] > 500 and info["nonwhite_fraction"] > 0.005, info

        v = run([sys.executable, str(HERE / "validate.py"), "--input", str(tmp / "case.json"),
                 "--result", str(out / "result.json"), "--report", str(out / "validation.json")])
        assert v.returncode == 0, v.stdout + v.stderr
        print("SELF-TEST PASS")
        return 0
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
