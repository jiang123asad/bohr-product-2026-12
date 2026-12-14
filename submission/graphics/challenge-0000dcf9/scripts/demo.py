#!/usr/bin/env python3
"""60-second roadshow: deterministic local SVG edits, never image generation."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
PKG = HERE.parent
sys.path.insert(0, str(HERE))
import figurekit as fk  # noqa: E402


def invoke(cmd):
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", PYTHONIOENCODING="utf-8")
    return subprocess.run([sys.executable, "-B", *cmd], text=True, encoding="utf-8",
                          errors="replace", capture_output=True, env=env)


def real_file(path):
    p = Path(path).resolve()
    if not p.is_file():
        raise RuntimeError(f"expected output does not exist: {p}")
    return p


def main(argv=None):
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", default="",
                    help="persistent demo directory (default: fresh system temp dir)")
    args = ap.parse_args(argv)
    started = time.monotonic()
    root = (Path(args.out).resolve() if args.out else
            Path(tempfile.mkdtemp(prefix="g03-roadshow-")))
    input_dir = root / "input"
    output = root / "output"
    input_dir.mkdir(parents=True, exist_ok=True)
    output.mkdir(parents=True, exist_ok=True)
    case_path = input_dir / "case.json"
    svg_path = input_dir / "figure_v0.svg"
    shutil.copyfile(PKG / "examples" / "case.json", case_path)
    shutil.copyfile(PKG / "examples" / "figure_v0.svg", svg_path)

    print("=== G03 60 秒 ROADSHOW：两轮确定性 SVG 局部编辑 ===")
    print("这是本地规则驱动的 SVG 文本/属性编辑，不是生图模型；不会生成新材质、形状或语义内容。")
    print(f"合成输入: {case_path}")
    p = invoke([str(HERE / "run.py"), "--input", str(case_path), "--out", str(output)])
    if p.stdout.strip():
        print(p.stdout.strip())
    if p.returncode != 0:
        print(p.stderr, file=sys.stderr)
        return p.returncode or 1
    result = json.loads(real_file(output / "result.json").read_text(encoding="utf-8"))
    manifest = json.loads(real_file(output / "version_manifest.json").read_text(encoding="utf-8"))
    if result.get("status") != "ok":
        print(json.dumps(result, ensure_ascii=False, indent=2), file=sys.stderr)
        raise RuntimeError("demo did not reach status=ok")

    print("\n--- 版本链（每个路径均为本次真实输出） ---")
    for version in manifest["versions"]:
        path = real_file(version["path"])
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        if digest != version["sha256"]:
            raise RuntimeError(f"version hash mismatch: {path}")
        print(f"{version['id']}: parent={version['parent']!r}, sha256={digest[:12]}..., path={path}")
    for rnd in manifest["rounds"]:
        print(f"round {rnd['id']}: base={rnd.get('base')} -> version={rnd.get('version')}, "
              f"status={rnd['status']}, edits={rnd.get('edits_applied')}")

    print("\n--- 保护检查（保护子树包含全部后代） ---")
    final_svg = real_file(output / "figure.svg")
    final_doc = fk.SVGDocument(final_svg)
    base_hashes = manifest["versions"][0].get("protected_hashes") or {}
    for eid, before in base_hashes.items():
        el = final_doc.get_element_by_id(eid)
        after = fk.stable_hash_subtree(el) if el is not None else None
        ok = before == after
        print(f"#{eid}: before={before[:12]}..., after={str(after)[:12]}..., "
              f"{'PASS' if ok else 'FAIL'}")
        if not ok:
            raise RuntimeError(f"protected subtree changed: #{eid}")
    print("事务规则：目标为保护元素/其后代，或保护复验失败时，候选版本不会进入上述版本链。")

    comparison = json.loads(real_file(output / "comparison.json").read_text(encoding="utf-8"))
    pixel = comparison.get("pixel_diff") or {}
    print("\n--- 真实前后对照（由本次 base/final 渲染） ---")
    print(f"comparison.png: BEFORE | AFTER | EXACT RGBA DIFF; "
          f"changed_pixels={pixel.get('pixels_changed')}, changed_bbox={pixel.get('changed_bbox')}")

    print("\n--- 可打开的产物 ---")
    for name in ("figure.svg", "figure.png", "before.png", "comparison.png", "pixel_diff.png",
                 "comparison.json", "diff.patch", "changes.json", "version_manifest.json", "result.json"):
        print(real_file(output / name))
    preview = fk.png_info(output / "figure.png")
    if preview.get("format") != "PNG" or preview.get("width", 0) <= 0:
        raise RuntimeError(f"invalid rendered preview: {preview}")

    validation_path = output / "validation.json"
    v = invoke([str(HERE / "validate.py"), "--input", str(case_path),
                "--result", str(output / "result.json"), "--report", str(validation_path)])
    if v.stdout.strip():
        print("\n独立校验: " + v.stdout.strip())
    if v.returncode != 0:
        print(v.stderr, file=sys.stderr)
        return v.returncode
    real_file(validation_path)
    elapsed = time.monotonic() - started
    print(f"ROADSHOW PASS: status={result['status']}, elapsed={elapsed:.2f}s")
    if elapsed > 60:
        print("ERROR: demo exceeded 60 seconds", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
