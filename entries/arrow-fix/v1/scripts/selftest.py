#!/usr/bin/env python3
"""Synthetic end-to-end self-test for the G02 package.

Runs two bundled synthetic cases (horizontal->vertical and vertical->horizontal
with CJK labels), a contract self-check negative test and an analysis-only
(missing relations) case.  All inputs are synthetic and are not official case
answers.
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
sys.dont_write_bytecode = True
sys.path.insert(0, str(HERE))


def run(cmd):
    cmd = list(cmd)
    if len(cmd) >= 2 and cmd[1] != "-B":
        cmd = [cmd[0], "-B"] + cmd[1:]
    return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8")


def run_case(tmp, case_name, diagram_name, label):
    work = tmp / label
    work.mkdir(parents=True, exist_ok=True)
    shutil.copy(PKG / "examples" / case_name, work / "case.json")
    shutil.copy(PKG / "examples" / diagram_name, work)
    out = work / "out"
    p = run([sys.executable, str(HERE / "run.py"), "--input", str(work / "case.json"),
             "--out", str(out)])
    assert p.returncode == 0, p.stdout + p.stderr
    result = json.loads((out / "result.json").read_text(encoding="utf-8"))
    assert result["status"] == "ok", result
    assert result["contract_compliance"]["all_filled"], result["contract_compliance"]
    change = json.loads((out / "change_list.json").read_text(encoding="utf-8"))
    check = json.loads((out / "relations_check.json").read_text(encoding="utf-8"))
    layout = json.loads((out / "layout_check.json").read_text(encoding="utf-8"))
    assert check["topology_preserved"], check
    assert check["node_labels_output"] == check["node_labels_expected"]
    assert check["edges_all_pass"], check["per_edge"]
    assert len(check["per_edge"]) == check["edges_passing"]
    assert layout["ok"], layout["counts"]
    assert layout["crossing_free"], layout["counts"]
    rows = change["layout_before_after"]["nodes"]
    assert len(rows) == len(check["per_node"])
    assert all(r["after_box"] and r["after_center"] for r in rows)
    return work, out, result, change, check, layout


def main():
    tmp = Path(tempfile.mkdtemp(prefix="g02-selftest-"))
    try:
        import figurekit as fk

        # 1) horizontal input -> vertical target: 4 fault classes on 3 nodes / 3 edges
        work1, out1, res1, ch1, ck1, ly1 = run_case(tmp, "case.json", "diagram.xml", "case1")
        types1 = {i["type"] for i in ch1["issues"]}
        for required in ("endpoint_miss", "reversed_arrow", "inconsistent_arrowhead",
                         "edge_overlaps_node"):
            assert required in types1, (required, types1)
        assert ch1["summary"]["detected_issues"] == len(ch1["issues"])
        assert len(ck1["edge_topology_output"]) == 3
        assert ch1["layout_before_after"]["layout_applied"] is True
        assert ch1["layout_before_after"]["nodes_moved"] == 3
        doc = fk.SVGDocument(out1 / "figure.svg")
        assert len(doc.texts()) >= 3
        for el in doc.root.iter():
            if fk.local_name(el.tag) == "path" and el.get("marker-end"):
                assert "arrowhead" in el.get("marker-end"), el.get("marker-end")
        info = fk.png_info(out1 / "figure.png")
        assert info["width"] > 500 and info["nonwhite_fraction"] > 0.005, info
        v = run([sys.executable, str(HERE / "validate.py"), "--input", str(work1 / "case.json"),
                 "--result", str(out1 / "result.json"), "--report", str(out1 / "validation.json")])
        assert v.returncode == 0, v.stdout + v.stderr

        # 2) vertical input with CJK labels -> horizontal target; arrow on wrong end, reversed,
        #    endpoint miss, node overlap; long label must still fit its box
        work2, out2, res2, ch2, ck2, ly2 = run_case(
            tmp, "case_horizontal.json", "diagram_vertical.xml", "case2")
        types2 = {i["type"] for i in ch2["issues"]}
        for required in ("arrow_at_wrong_end", "reversed_arrow", "endpoint_miss",
                         "edge_overlaps_node", "inconsistent_arrowhead"):
            assert required in types2, (required, types2)
        assert len(ck2["per_edge"]) == 4 and len(ck2["per_node"]) == 4
        assert all(r["text_fits"] for r in ck2["per_node"]), ck2["per_node"]
        assert {r["label"] for r in ck2["per_node"]} >= {"核酸提取与质控", "样本采集"}
        assert ch2["layout_before_after"]["layout_applied"] is True
        assert ch2["layout_before_after"]["before_orientation"] == "vertical"
        assert ch2["layout_before_after"]["after_orientation"] == "horizontal"
        assert all(r["moved"] for r in ch2["layout_before_after"]["nodes"])
        assert all(r["output"]["arrow_at_to"] for r in ck2["per_edge"]), ck2["per_edge"]
        doc2 = fk.SVGDocument(out2 / "figure.svg")
        shapes = [el for el in doc2.root.iter()
                  if fk.local_name(el.tag) == "polygon" and el.get("class") == "arrowhead"]
        assert len(shapes) == 4, len(shapes)
        for g in doc2.root.iter():
            if fk.local_name(g.tag) == "g" and g.get("class") == "edge":
                assert any(fk.local_name(c.tag) == "polygon" and c.get("class") == "arrowhead"
                           for c in g), g.get("id")
        assert res2["render"]["source_of_png"] == "figure.svg"
        assert res2["render"]["svg_sha256"] == fk.sha256(out2 / "figure.svg")
        v = run([sys.executable, str(HERE / "validate.py"), "--input", str(work2 / "case.json"),
                 "--result", str(out2 / "result.json"), "--report", str(out2 / "validation.json")])
        assert v.returncode == 0, v.stdout + v.stderr

        # 2b) same case with agent-written observations.json (visual inspection path)
        out2b = work2 / "out_b"
        p = run([sys.executable, str(HERE / "run.py"), "--input", str(work2 / "case.json"),
                 "--out", str(out2b), "--observations",
                 str(PKG / "examples" / "observations.example.json")])
        assert p.returncode == 0, p.stdout + p.stderr
        res2b = json.loads((out2b / "result.json").read_text(encoding="utf-8"))
        ch2b = json.loads((out2b / "change_list.json").read_text(encoding="utf-8"))
        types2b = {i["type"] for i in ch2b["issues"]}
        assert {"observed_reversed_arrow", "observed_arrow_at_wrong_end",
                "observed_edge_overlaps_node"} <= types2b, types2b
        assert res2b["status"] == "ok" and res2b["visual_observations"]["derived_issues"] >= 3, res2b
        v = run([sys.executable, str(HERE / "validate.py"), "--input", str(work2 / "case.json"),
                 "--result", str(out2b / "result.json"), "--report", str(out2b / "validation.json")])
        assert v.returncode == 0, v.stdout + v.stderr

        # 3) negative test: a contract field pointing at a missing file must fail validate
        bad = tmp / "bad"
        shutil.copytree(out2, bad)
        bad_res = json.loads((bad / "result.json").read_text(encoding="utf-8"))
        bad_res["figure_svg"] = "missing.svg"
        (bad / "result.json").write_text(json.dumps(bad_res, ensure_ascii=False), encoding="utf-8")
        v = run([sys.executable, str(HERE / "validate.py"), "--input", str(work2 / "case.json"),
                 "--result", str(bad / "result.json"), "--report", str(bad / "validation.json")])
        assert v.returncode == 1, v.stdout + v.stderr

        # 4) raster image input + observations.json (the platform image scenario)
        work5 = tmp / "raster"
        work5.mkdir()
        fk.render_svg_to_png(str(PKG / "examples" / "diagram_vertical.xml"),
                             str(work5 / "diagram.png"), dpi=110)
        case5 = json.loads((PKG / "examples" / "case_horizontal.json").read_text(encoding="utf-8"))
        case5["case_id"] = "SYNTHETIC-G02-RASTER"
        case5["figure"] = "diagram.png"
        (work5 / "case.json").write_text(json.dumps(case5, ensure_ascii=False), encoding="utf-8")
        p = run([sys.executable, str(HERE / "run.py"), "--input", str(work5 / "case.json"),
                 "--out", str(work5 / "out"), "--observations",
                 str(PKG / "examples" / "observations.example.json")])
        assert p.returncode == 0, p.stdout + p.stderr
        res5 = json.loads((work5 / "out" / "result.json").read_text(encoding="utf-8"))
        assert res5["status"] == "ok", res5
        assert any("raster image" in u for u in res5["uncertainty"]), res5["uncertainty"]
        v = run([sys.executable, str(HERE / "validate.py"), "--input", str(work5 / "case.json"),
                 "--result", str(work5 / "out" / "result.json"), "--report", str(work5 / "out" / "validation.json")])
        assert v.returncode == 0, v.stdout + v.stderr

        # 5) analysis-only mode: no relations -> partial, no fabricated repair
        work4 = tmp / "case4"
        work4.mkdir()
        shutil.copy(PKG / "examples" / "diagram.xml", work4 / "diagram.xml")
        (work4 / "case.json").write_text(json.dumps(
            {"case_id": "SYNTHETIC-G02-NOREL", "figure": "diagram.xml"},
            ensure_ascii=False), encoding="utf-8")
        p = run([sys.executable, str(HERE / "run.py"), "--input", str(work4 / "case.json"),
                 "--out", str(work4 / "out")])
        assert p.returncode == 0, p.stdout + p.stderr
        res4 = json.loads((work4 / "out" / "result.json").read_text(encoding="utf-8"))
        assert res4["status"] == "partial", res4
        assert not (work4 / "out" / "figure.svg").exists()

        print("SELF-TEST PASS (2 synthetic SVG cases + observations merge + raster input "
              "+ negative contract + analysis-only)")
        return 0
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
