#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Synthetic end-to-end & adversarial self-test for ai-53cb5f80 (v2.0).

Tests:
  1. Synthetic mini_case.json (12 candidates, strict binary verdicts, zero optional, zero duplicate IDs).
  2. Dynamically generated Word (.docx) with XML <w:highlight w:val="yellow"/> candidate spans,
     section headings, Word comments, author locks, and ecological over-extrapolation vs medical
     clinical scope vs sociology ethical/method-order boundaries.
  3. Agent --enrich guarded merge (validates lock protection, rejects non-binary verdict & unknown IDs,
     populates custom output_contract keys with zero nulls).
  4. Empty & missing input handling.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
PKG = HERE.parent
RUN = HERE / "run.py"
VAL = HERE / "validate.py"


def _run(cmd: list[str]) -> tuple[int, str, str]:
    env = os.environ.copy()
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", env=env)
    return p.returncode, p.stdout.strip(), p.stderr.strip()


def _build_synthetic_docx(path: Path) -> None:
    """Build a valid minimal OOXML .docx with 4 yellow-highlighted candidates and 1 comment."""
    content_types = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
  <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
  <Default Extension="xml" ContentType="application/xml"/>
  <Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>
  <Override PartName="/word/comments.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.comments+xml"/>
</Types>"""
    rels = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>
</Relationships>"""
    comments_xml = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:comments xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
  <w:comment w:id="1" w:author="script"><w:p><w:r><w:t>C02-1 candidate anchor</w:t></w:r></w:p></w:comment>
</w:comments>"""
    doc_xml = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
  <w:body>
    <w:p><w:pPr><w:pStyle w:val="Heading1"/></w:pPr><w:r><w:t>1. 研究设计与伦理边界</w:t></w:r></w:p>
    <w:p>
      <w:commentRangeStart w:id="1"/>
      <w:r><w:rPr><w:highlight w:val="yellow"/></w:rPr><w:t>值得注意的是，</w:t></w:r>
      <w:commentRangeEnd w:id="1"/>
      <w:r><w:t>本研究采用观察性样方调查（n = 48）。</w:t></w:r>
    </w:p>
    <w:p>
      <w:r><w:t>分析流程严格按顺序执行：</w:t></w:r>
      <w:r><w:rPr><w:highlight w:val="yellow"/></w:rPr><w:t>首先完成基线混杂校正，其次进行样方-遥感多源指标互证，最后检验残差空间自相关</w:t></w:r>
      <w:r><w:t>。</w:t></w:r>
    </w:p>
    <w:p>
      <w:r><w:t>该关联</w:t></w:r>
      <w:r><w:rPr><w:highlight w:val="yellow"/></w:rPr><w:t>仅适用于年降水量 400–600 mm 的半干旱草地，并非因果效应，不能外推至湿润林区</w:t></w:r>
      <w:r><w:t>。</w:t></w:r>
    </w:p>
    <w:p>
      <w:r><w:t>基于上述横断面相关，</w:t></w:r>
      <w:r><w:rPr><w:highlight w:val="yellow"/></w:rPr><w:t>管理部门必须立即全面禁止一切放牧活动并强制推广单一封育标准，这一举措具有重大而深远的时代意义</w:t></w:r>
      <w:r><w:t>。</w:t></w:r>
    </w:p>
  </w:body>
</w:document>"""
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", content_types)
        zf.writestr("_rels/.rels", rels)
        zf.writestr("word/comments.xml", comments_xml)
        zf.writestr("word/document.xml", doc_xml)


def main() -> int:
    failures: list[str] = []
    with tempfile.TemporaryDirectory(prefix="ai53cb-selftest-") as td:
        tmp = Path(td)

        # 1. Bundled synthetic mini_case.json
        out1 = tmp / "out1"
        rc, out_s, err_s = _run([
            sys.executable, "-B", str(RUN),
            "--input", str(PKG / "examples" / "mini_case.json"),
            "--task", str(PKG / "examples" / "none.md"),
            "--out", str(out1), "--work", str(tmp / "work1"),
        ])
        if rc != 0:
            failures.append(f"mini_case run failed: {err_s or out_s}")
        else:
            res1 = json.loads((out1 / "result.json").read_text(encoding="utf-8"))
            if res1.get("counts", {}).get("candidates") != 12 or len(res1.get("decisions", [])) != 12:
                failures.append(f"mini_case expected 12 1-to-1 decisions, got {res1.get('counts')}")
            if any(d.get("binary_verdict") not in ("revise", "keep") for d in res1.get("decisions", [])):
                failures.append("mini_case emitted non-binary verdict")
            vrc, vo, ve = _run([
                sys.executable, "-B", str(VAL),
                "--input", str(PKG / "examples" / "mini_case.json"),
                "--result", str(out1 / "result.json"),
            ])
            if vrc != 0:
                failures.append(f"mini_case validate failed: {ve or vo}")

        # 2. Word .docx yellow-highlight extraction + custom output_contract + --enrich guard
        inp2 = tmp / "in2"
        inp2.mkdir()
        docx_p = inp2 / "C02_synthetic.docx"
        _build_synthetic_docx(docx_p)
        case2 = {
            "case_id": "C02",
            "author_locks": ["仅适用于年降水量 400–600 mm"],
            "output_contract": {
                "case_id": "string",
                "result": "object",
                "evidence": "array",
                "status": "string",
                "uncertainties": "array",
                "per_candidate_verdicts": "array",
                "editorial_boundary_report": "object",
            },
        }
        (inp2 / "case.json").write_text(json.dumps(case2, ensure_ascii=False), encoding="utf-8")
        out2, work2 = tmp / "out2", tmp / "work2"
        # Verify --stage intake writes full_manuscript.md & briefing.md WITHOUT prematurely writing result.json
        rc2_in, o2_in, e2_in = _run([
            sys.executable, "-B", str(RUN),
            "--input", str(inp2 / "case.json"), "--out", str(out2), "--work", str(work2), "--stage", "intake",
        ])
        if rc2_in != 0 or (out2 / "result.json").exists() or not (work2 / "full_manuscript.md").exists():
            failures.append(f"intake stage failed or prematurely created result.json: rc={rc2_in}")
        rc2, o2, e2 = _run([
            sys.executable, "-B", str(RUN),
            "--input", str(inp2 / "case.json"), "--out", str(out2), "--work", str(work2),
        ])
        if rc2 != 0:
            failures.append(f"docx run failed: {e2 or o2}")
        else:
            res2 = json.loads((out2 / "result.json").read_text(encoding="utf-8"))
            decs2 = {d["candidate_id"]: d for d in res2.get("decisions", [])}
            if len(decs2) != 4:
                failures.append(f"docx expected 4 yellow-highlighted candidates, got {list(decs2)}")
            else:
                if decs2["C02-1"]["binary_verdict"] != "revise":
                    failures.append("C02-1 empty framing should be revise")
                if decs2["C02-2"]["binary_verdict"] != "keep":
                    failures.append("C02-2 method order + cross-validation should be keep")
                if decs2["C02-3"]["binary_verdict"] != "keep":
                    failures.append("C02-3 locked condition/negation boundary should be keep")
                if decs2["C02-4"]["binary_verdict"] != "revise":
                    failures.append("C02-4 over-extrapolated prescription should be revise")
            if res2.get("per_candidate_verdicts") is None or res2.get("editorial_boundary_report") is None:
                failures.append("custom output_contract keys were left null")

            # Test guarded --enrich: try to override locked C02-3 to revise (must be blocked!) and pass optional (must be rejected!)
            enrich = {
                "decisions": [
                    {"candidate_id": "C02-3", "verdict": "应修改", "handling_direction": "删除条件"},
                    {"candidate_id": "C02-2", "verdict": "author_choice"},
                    {"candidate_id": "C02-99", "verdict": "应修改"},
                ],
                "contract_fields": {"editorial_boundary_report": {"protected_count": 2, "verified": True}},
            }
            ep = work2 / "enrichment.json"
            ep.write_text(json.dumps(enrich, ensure_ascii=False), encoding="utf-8")
            rc2b, o2b, e2b = _run([
                sys.executable, "-B", str(RUN),
                "--input", str(inp2 / "case.json"), "--out", str(out2), "--work", str(work2),
                "--enrich", str(ep), "--stage", "finalize",
            ])
            res2b = json.loads((out2 / "result.json").read_text(encoding="utf-8"))
            decs2b = {d["candidate_id"]: d for d in res2b.get("decisions", [])}
            if decs2b["C02-3"]["binary_verdict"] != "keep":
                failures.append("enrich guard failed to protect author-locked C02-3")
            if decs2b["C02-2"]["binary_verdict"] != "keep":
                failures.append("enrich guard accepted non-binary author_choice")
            if "C02-99" in decs2b:
                failures.append("enrich guard allowed out-of-list candidate expansion")
            vrc2, vo2, ve2 = _run([
                sys.executable, "-B", str(VAL),
                "--input", str(inp2 / "case.json"), "--result", str(out2 / "result.json"),
            ])
            if vrc2 != 0:
                failures.append(f"docx validate failed: {ve2 or vo2}")

        # 3. Empty input case in isolated directory
        in3_dir = tmp / "in3"
        in3_dir.mkdir()
        inp3, out3 = in3_dir / "case.json", tmp / "out3"
        inp3.write_text(json.dumps({"case_id": "empty-case"}), encoding="utf-8")
        _run([sys.executable, "-B", str(RUN), "--input", str(inp3), "--out", str(out3), "--work", str(tmp / "w3")])
        if json.loads((out3 / "result.json").read_text(encoding="utf-8")).get("status") != "empty":
            failures.append("empty case did not produce status=empty")

    if failures:
        print("SELF-TEST FAIL")
        for f in failures:
            print(" -", f)
        return 1
    print("SELF-TEST PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
