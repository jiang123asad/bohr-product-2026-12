#!/usr/bin/env python3
"""Independent validator for the panel-scale package.

Two modes are supported:

1. Platform contract mode (figure.json + make_figure.py outputs):

       python -X utf8 scripts/validate.py --input <input_dir> --out <out_dir>
       python -X utf8 scripts/validate.py --input <input_dir>/figure.json --out <out_dir>

   Re-reads the source TIFFs/metadata and independently verifies:
   figure_info.json schema and shared display ranges, gid completeness, channel
   order and colours, panel aspect/alignment/gaps, text size, scale-bar length
   conversion (<1% visible error, 8%-40% width, 1/2/5 x 10^n label, um/nm),
   embedded raster resolution, PNG/PDF properties, output_contract field
   self-check, and the separation of issues / uncertainty / missing.

2. Legacy generic report mode:

       python -X utf8 scripts/validate.py --input case.json --result result.json \
           --report validation.json

Exit code 0 when every structural check passes, 1 otherwise.
"""
from __future__ import annotations

import argparse
import base64
import io
import json
import math
import os
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import figurekit as fk  # noqa: E402
import panelmeta as pm  # noqa: E402

CHALLENGE_ID = "challenge-b4718418"
PT_TO_MM = 25.4 / 72.0
ALLOWED_BANDS = {(0.0, 0.0, 1.0): "blue", (0.0, 1.0, 0.0): "green",
                 (1.0, 0.0, 1.0): "magenta", (1.0, 1.0, 1.0): "gray-white"}
BAR_RE = re.compile(r"^\s*([0-9]+(?:\.[0-9]+)?)\s*(µm|μm|nm)\s*$")


# --------------------------------------------------------------------------- #
# independent helpers
# --------------------------------------------------------------------------- #
def expected_band(wl):
    """Independent implementation of the wavelength -> merge colour table."""
    if wl is None:
        return (1.0, 1.0, 1.0), "unknown"
    w = float(wl)
    if w < 490.0:
        return (0.0, 0.0, 1.0), "blue"
    if w < 560.0:
        return (0.0, 1.0, 0.0), "green"
    if w < 640.0:
        return (1.0, 0.0, 1.0), "magenta"
    return (1.0, 1.0, 1.0), "gray-white"


def nice_length_ok(value):
    v = pm.to_float(value)
    if v is None or v <= 0:
        return False
    exp = math.floor(math.log10(v))
    mant = v / (10.0 ** exp)
    return any(abs(mant - m) <= 1e-6 * max(1.0, mant) for m in (1.0, 2.0, 5.0, 10.0))


def parse_bar_text(text):
    if text is None:
        return None
    m = BAR_RE.match(str(text))
    if not m:
        return None
    val = float(m.group(1))
    unit = m.group(2)
    if unit in ("µm", "μm"):
        return {"value": val, "unit": "µm", "value_um": val}
    return {"value": val, "unit": "nm", "value_um": val / 1000.0}


def has_bare_um(text):
    s = str(text or "").replace("µm", "").replace("μm", "")
    return bool(re.search(r"(?<![A-Za-z])um(?![A-Za-z])", s, flags=re.I))


def resolve_path(value, input_dir):
    p = Path(str(value)).expanduser()
    if p.is_absolute():
        return str(p)
    cand = Path(input_dir) / p
    if cand.exists():
        return str(cand.resolve())
    base = p.name.casefold()
    hits = []
    for root, _dirs, files in os.walk(input_dir):
        for fn in files:
            if fn.casefold() == base:
                hits.append(os.path.join(root, fn))
    hits.sort()
    return hits[0] if hits else str(cand.resolve())


def find_figure_json(input_dir):
    root = Path(input_dir)
    if not root.is_dir():
        return None
    for f in sorted(root.iterdir()):
        if f.is_file() and f.name.lower() == "figure.json":
            return str(f.resolve())
    for f in sorted(root.iterdir()):
        if f.is_file() and f.suffix.lower() == ".json" and f.name.lower() != "case.json":
            obj = fk.read_json(str(f), None)
            if isinstance(obj, dict) and pm.ci_get(obj, "samples") is not None:
                return str(f.resolve())
    return None


def find_case_json(input_dir):
    root = Path(input_dir)
    if root.is_dir():
        for f in sorted(root.iterdir()):
            if f.is_file() and f.name.lower() == "case.json":
                return str(f.resolve())
    return None


def load_contract_context(input_dir):
    ctx = {"input_dir": os.path.abspath(input_dir), "errors": []}
    fig_path = find_figure_json(input_dir)
    ctx["figure_path"] = fig_path
    fig_cfg = fk.read_json(fig_path, {}) if fig_path else {}
    if not isinstance(fig_cfg, dict):
        fig_cfg = {}
    ctx["fig_cfg"] = fig_cfg
    case_path = find_case_json(input_dir)
    ctx["case_path"] = case_path
    case_obj = fk.read_json(case_path, {}) if case_path else {}
    ctx["case_obj"] = case_obj if isinstance(case_obj, dict) else {}

    width_cm = pm.to_float(pm.ci_get(fig_cfg, "width_cm", "widthCm", "width"), 17.1) or 17.1
    ctx["width_cm"] = width_cm
    items = pm.ci_get(fig_cfg, "samples", "sample_list", "rows") or []
    if not isinstance(items, list):
        items = []
    samples = []
    for idx, item in enumerate(items):
        if isinstance(item, str):
            item = {"name": Path(item).stem, "file": item}
        if not isinstance(item, dict):
            item = {}
        name = str(pm.ci_get(item, "name", "label", "sample", "id") or f"Sample {idx + 1}")
        file_val = pm.ci_get(item, "file", "path", "image", "filename", "src")
        path = resolve_path(file_val, input_dir) if file_val else None
        sample = pm.load_sample(path, display_name=name)
        sample["name"] = name
        samples.append(sample)
    ctx["samples"] = samples

    canon = []
    by_key = {}
    for si, sample in enumerate(samples):
        for ch in sample.get("channels") or []:
            key = pm.norm_name(ch["name"])
            if key not in by_key:
                rec = {"key": key, "name": ch["name"],
                       "emission_nm": ch.get("emission_nm"),
                       "first_seen": (si, ch.get("index", 0)), "by_sample": {}}
                by_key[key] = rec
                canon.append(rec)
            rec = by_key[key]
            if ch.get("emission_nm") is not None and rec["emission_nm"] is None:
                rec["emission_nm"] = ch["emission_nm"]
            rec["by_sample"][si] = ch

    def sort_key(rec):
        if rec["emission_nm"] is not None:
            return (0, float(rec["emission_nm"]), rec["first_seen"][0],
                    rec["first_seen"][1], rec["name"].lower())
        return (1, 0.0, rec["first_seen"][0], rec["first_seen"][1], rec["name"].lower())

    canon.sort(key=sort_key)
    ctx["canon"] = canon
    ctx["has_merge"] = len(canon) >= 2

    arrays = []
    fallback_shape = None
    for s in samples:
        if s.get("pages"):
            fallback_shape = s["pages"][0].shape[:2]
            break
    ctx["fallback_shape"] = fallback_shape
    for si, sample in enumerate(samples):
        row = []
        for rec in canon:
            ch = rec["by_sample"].get(si)
            arr = None
            if ch is not None and ch.get("page_index") is not None:
                pi = int(ch["page_index"])
                if 0 <= pi < len(sample.get("pages") or []):
                    arr = sample["pages"][pi]
            row.append(arr)
        arrays.append(row)
    ctx["arrays"] = arrays
    return ctx


def expected_contract(ctx):
    case_obj = ctx.get("case_obj") or {}
    for key in ("output_contract", "outputContract", "contract"):
        if key in case_obj:
            return json.loads(json.dumps(case_obj[key]))
    fig_cfg = ctx.get("fig_cfg") or {}
    for key in ("output_contract", "outputContract", "contract"):
        if key in fig_cfg:
            return json.loads(json.dumps(fig_cfg[key]))
    return None


def gid_text(doc, gid):
    for el in doc.root.iter():
        if el.get("id") == gid:
            return re.sub(r"\s+", " ", "".join(el.itertext())).strip()
    return None


def gid_elements(doc, gid):
    return [el for el in doc.root.iter() if el.get("id") == gid]


def embedded_image(el):
    href = el.get("{http://www.w3.org/1999/xlink}href") or el.get("href") or ""
    if "data:" not in href or "," not in href:
        return None
    raw = base64.b64decode(href.split(",", 1)[1])
    from PIL import Image
    img = Image.open(io.BytesIO(raw))
    img.load()
    return img


def displayed_array(doc, el, img, mode="RGB"):
    import numpy as np
    arr = np.asarray(img.convert(mode), dtype=np.float32)
    m = doc.ctm(el)
    if m[3] < 0:
        arr = arr[::-1]
    if m[0] < 0:
        arr = arr[:, ::-1]
    return arr


# --------------------------------------------------------------------------- #
# contract-mode checks
# --------------------------------------------------------------------------- #
def check_result(out_dir, ctx, val):
    result = fk.read_json(out_dir / "result.json", None)
    val.check("result-present", isinstance(result, dict) and bool(result),
              "result.json missing or invalid")
    if not isinstance(result, dict):
        return None
    val.check("result-case-id", bool(str(result.get("case_id") or "").strip()),
              "case_id empty")
    val.check("result-challenge-id", result.get("challenge_id") == CHALLENGE_ID,
              str(result.get("challenge_id")))
    val.check("result-skill-version", bool(result.get("skill_version")),
              "skill_version missing")
    val.check("result-status", result.get("status") in ("ok", "partial", "empty", "error"),
              str(result.get("status")))
    for field in ("issues", "uncertainty", "missing"):
        val.check(f"result-{field}-list", isinstance(result.get(field), list),
                  f"{field} is not a list")
    issues = result.get("issues") if isinstance(result.get("issues"), list) else []
    missing = result.get("missing") if isinstance(result.get("missing"), list) else []
    if result.get("status") == "ok":
        val.check("status-ok-implies-no-issues", not issues and not missing,
                  f"status=ok but issues={len(issues)}, missing={len(missing)}")

    arts = result.get("artifacts") or []
    val.check("artifacts-list", isinstance(arts, list) and len(arts) >= 5,
              f"{len(arts) if isinstance(arts, list) else 'invalid'} artifacts")
    declared = set()
    for a in arts if isinstance(arts, list) else []:
        if not isinstance(a, dict):
            continue
        rel = str(a.get("path") or "")
        p = out_dir / rel
        val.check(f"artifact-exists:{rel}", p.is_file(), "missing")
        if p.is_file():
            val.check(f"artifact-sha:{rel}", fk.sha256(str(p)) == a.get("sha256"),
                      "sha256 mismatch")
            val.check(f"artifact-bytes:{rel}", p.stat().st_size == a.get("bytes", p.stat().st_size),
                      "byte count mismatch")
            declared.add(Path(rel).name.lower())
    for req in ("figure.svg", "figure.pdf", "figure.png",
                "figure_info.json", "figure_report.json"):
        val.check(f"artifact-declared:{req}", req in declared, "not in artifacts")

    exp_contract = expected_contract(ctx)
    val.check("contract-preserved", result.get("output_contract") == exp_contract,
              "output_contract not verbatim")
    selfcheck = result.get("contract_selfcheck")
    comp = result.get("contract_compliance")
    if exp_contract is None:
        val.check("contract-absent-is-null", result.get("output_contract") is None,
                  "unexpected output_contract")
        val.check("contract-selfcheck-absent",
                  isinstance(selfcheck, dict) and selfcheck.get("present") is False,
                  "contract_selfcheck missing/invalid")
    else:
        val.check("contract-compliance-dict", isinstance(comp, dict),
                  "contract_compliance missing")
        val.check("contract-selfcheck-dict",
                  isinstance(selfcheck, dict) and selfcheck.get("present") is True,
                  "contract_selfcheck missing")
        if isinstance(comp, dict) and isinstance(selfcheck, dict):
            keys = []
            if isinstance(exp_contract, dict):
                keys.extend(str(k) for k in exp_contract.keys())
                for sub in ("required_fields", "fields", "properties", "required"):
                    v = exp_contract.get(sub)
                    if isinstance(v, list):
                        keys.extend(str(x) for x in v)
                    elif isinstance(v, dict):
                        keys.extend(str(x) for x in v.keys())
            keys = list(dict.fromkeys(keys))
            unmapped = set(str(x) for x in (comp.get("unmapped") or []))
            unresolved = []
            for k in keys:
                if k in result and result.get(k) is not None:
                    continue
                if k in unmapped and result.get(k) is None:
                    continue
                unresolved.append(k)
            val.check("contract-keys-resolved", not unresolved,
                      f"unresolved contract keys: {unresolved}")
            val.check("contract-selfcheck-all-resolved",
                      selfcheck.get("all_resolved") is True and
                      not (selfcheck.get("unresolved") or []),
                      f"selfcheck unresolved: {selfcheck.get('unresolved')}")
            # artifact paths filled by contract_compliance must exist
            for k in keys:
                v = result.get(k)
                if isinstance(v, str) and re.search(r"\.(svg|png|pdf|json|csv)$", v, re.I):
                    val.check(f"contract-artifact:{k}", (out_dir / v).is_file(),
                              f"{v} missing")
    val.check("result-validation-ok",
              bool((result.get("validation") or {}).get("ok")),
              "result.validation.ok false")
    return result


def check_figure_info(out_dir, ctx, val):
    import numpy as np
    info = fk.read_json(out_dir / "figure_info.json", None)
    val.check("figure-info-present", isinstance(info, dict), "figure_info.json missing")
    if not isinstance(info, dict):
        return None
    val.check("figure-info-top-keys", set(info.keys()) == {"samples"},
              f"keys={sorted(info.keys())}")
    s_list = info.get("samples")
    canon = ctx["canon"]
    val.check("figure-info-samples-list",
              isinstance(s_list, list) and len(s_list) == len(ctx["samples"]),
              f"{len(s_list) if isinstance(s_list, list) else 'invalid'} vs {len(ctx['samples'])}")
    if not isinstance(s_list, list):
        return info
    expected_names = [rec["name"] for rec in canon]
    for si, sample in enumerate(ctx["samples"]):
        if si >= len(s_list):
            break
        s_info = s_list[si]
        val.check(f"info-sample-keys:{si + 1}",
                  isinstance(s_info, dict) and
                  set(s_info.keys()) == {"name", "pixel_size_um", "bit_depth", "channels"},
                  f"keys={sorted(s_info.keys()) if isinstance(s_info, dict) else 'invalid'}")
        if not isinstance(s_info, dict):
            continue
        val.check(f"info-sample-name:{si + 1}", s_info.get("name") == sample["name"],
                  f"{s_info.get('name')!r} vs {sample['name']!r}")
        exp_px = sample.get("pixel_size_um")
        got_px = s_info.get("pixel_size_um")
        if exp_px is None:
            val.check(f"info-pixel-size-null:{si + 1}", got_px is None,
                      f"{got_px} but metadata pixel size missing")
        else:
            ok = isinstance(got_px, (int, float)) and abs(float(got_px) - float(exp_px)) <= max(
                1e-9, 1e-6 * abs(float(exp_px)))
            val.check(f"info-pixel-size:{si + 1}", ok, f"{got_px} vs {exp_px}")
        val.check(f"info-bit-depth:{si + 1}",
                  s_info.get("bit_depth") == int(sample.get("bit_depth", 16)),
                  f"{s_info.get('bit_depth')} vs {sample.get('bit_depth')}")
        chs = s_info.get("channels")
        val.check(f"info-channels-list:{si + 1}",
                  isinstance(chs, list) and len(chs) == len(canon),
                  f"{len(chs) if isinstance(chs, list) else 'invalid'} vs {len(canon)}")
        if isinstance(chs, list):
            names = [c.get("name") if isinstance(c, dict) else None for c in chs]
            val.check(f"info-channel-order:{si + 1}", names == expected_names,
                      f"{names} vs {expected_names}")
            for k, c in enumerate(chs):
                if not isinstance(c, dict):
                    continue
                val.check(f"info-channel-keys:{si + 1}-{k + 1}",
                          set(c.keys()) == {"name", "display_min", "display_max"},
                          f"keys={sorted(c.keys())}")
                lo, hi = c.get("display_min"), c.get("display_max")
                val.check(f"info-range-order:{si + 1}-{k + 1}",
                          isinstance(lo, (int, float)) and isinstance(hi, (int, float))
                          and hi > lo, f"{lo}-{hi}")

    # shared ranges across samples + recomputed statistics from source pixels
    for k, rec in enumerate(canon):
        los, his = [], []
        for si in range(len(ctx["samples"])):
            if si >= len(s_list) or not isinstance(s_list[si], dict):
                continue
            chs = s_list[si].get("channels") or []
            if isinstance(chs, list) and k < len(chs) and isinstance(chs[k], dict):
                los.append(chs[k].get("display_min"))
                his.append(chs[k].get("display_max"))
        val.check(f"info-range-shared-min:{k + 1}", len(set(los)) == 1,
                  f"mins={los}")
        val.check(f"info-range-shared-max:{k + 1}", len(set(his)) == 1,
                  f"maxs={his}")
        if not los or los[0] is None or his[0] is None:
            continue
        lo, hi = float(los[0]), float(his[0])
        arrs = [ctx["arrays"][si][k] for si in range(len(ctx["samples"]))
                if ctx["arrays"][si][k] is not None]
        if not arrs:
            continue
        combined = np.concatenate([np.asarray(a).ravel() for a in arrs]).astype(
            np.float64, copy=False)
        p05, median, p99, p995 = np.percentile(combined, [0.5, 50.0, 99.0, 99.5])
        val.check(f"info-range-min-le-median:{k + 1}", lo <= median + 1e-9,
                  f"min {lo} > median {median}")
        val.check(f"info-range-max-ge-p99:{k + 1}", hi >= p99 - 1e-9,
                  f"max {hi} < p99 {p99}")
        val.check(f"info-range-integer:{k + 1}",
                  float(lo).is_integer() and float(hi).is_integer(),
                  f"{lo}, {hi}")
    return info


def _panel_source_shape(ctx, si, k, is_merge=False):
    row = ctx["arrays"][si]
    if is_merge:
        shapes = [a.shape[:2] for a in row if a is not None]
        if shapes:
            return max(s[0] for s in shapes), max(s[1] for s in shapes)
        return ctx["fallback_shape"]
    if row[k] is not None:
        return row[k].shape[:2]
    for a in row:
        if a is not None:
            return a.shape[:2]
    return ctx["fallback_shape"]


def _expected_merge(ctx, si, ranges, bands):
    import numpy as np
    arrays = ctx["arrays"][si]
    shapes = [a.shape[:2] for a in arrays if a is not None]
    if not shapes:
        shapes = [ctx["fallback_shape"]]
    h = max(s[0] for s in shapes)
    w = max(s[1] for s in shapes)
    out = np.zeros((h, w, 3), dtype=np.float32)
    for k in range(len(ctx["canon"])):
        arr = arrays[k]
        if arr is None:
            continue
        lo, hi = ranges[k]
        if hi <= lo:
            continue
        norm = np.clip((np.asarray(arr, dtype=np.float32) - lo) / (hi - lo), 0.0, 1.0)
        rgb = np.asarray(bands[k], dtype=np.float32)
        out[:arr.shape[0], :arr.shape[1], :] += norm[..., None] * rgb[None, None, :]
    return np.clip(out, 0.0, 1.0)


def check_svg(out_dir, ctx, finfo, val):
    import numpy as np
    from PIL import Image

    svg_path = out_dir / "figure.svg"
    val.check("svg-present", svg_path.is_file(), "figure.svg missing")
    if not svg_path.is_file():
        return {}
    try:
        doc = fk.SVGDocument(str(svg_path))
    except Exception as exc:  # noqa: BLE001
        val.check("svg-parse", False, str(exc))
        return {}
    val.check("svg-parse", True)

    samples = ctx["samples"]
    canon = ctx["canon"]
    n_samples, n_ch = len(samples), len(canon)
    has_merge = ctx["has_merge"]
    n_cols = n_ch + (1 if has_merge else 0)
    val.check("svg-width-mm",
              abs(doc.size["mm_w"] - ctx["width_cm"] * 10.0) <= 0.2,
              f"{doc.size['mm_w']:.2f} vs {ctx['width_cm'] * 10:.2f}")

    # ---- gids -------------------------------------------------------------
    id_counts = {}
    for el in doc.root.iter():
        eid = el.get("id")
        if eid:
            id_counts[eid] = id_counts.get(eid, 0) + 1
    expected = []
    for si, sample in enumerate(samples):
        has_bar = sample.get("pixel_size_um") is not None and (
            sample.get("width_px") or any(a is not None for a in ctx["arrays"][si]))
        for k in range(n_ch):
            expected.append(f"img-{si + 1}-{k + 1}")
        if has_merge:
            expected.append(f"merge-{si + 1}")
        expected.append(f"name-{si + 1}")
        if has_bar:
            expected.extend([f"scalebar-{si + 1}", f"scalelabel-{si + 1}"])
    for k in range(n_ch):
        expected.append(f"chlabel-{k + 1}")
    if has_merge:
        expected.append("chlabel-merge")
    bad_gids = [g for g in expected if id_counts.get(g, 0) != 1]
    val.check("svg-gids-complete", not bad_gids, f"missing/duplicate: {bad_gids}")
    if not has_merge:
        val.check("svg-no-merge-single-channel",
                  id_counts.get("chlabel-merge", 0) == 0 and
                  not any(g.startswith("merge-") for g in id_counts),
                  "merge elements present for single-channel case")
    # exact set of panel images
    image_ids = [el.get("id") for el in doc.root.iter()
                 if fk.local_name(el.tag) == "image" and el.get("id")]
    val.check("svg-panel-count", len(image_ids) == n_samples * n_cols,
              f"{len(image_ids)} images vs {n_samples * n_cols}")
    val.check("svg-panel-ids", sorted(image_ids) == sorted(
        [f"img-{i + 1}-{k + 1}" for i in range(n_samples) for k in range(n_ch)] +
        ([f"merge-{i + 1}" for i in range(n_samples)] if has_merge else [])),
        f"unexpected image ids: {sorted(set(image_ids) - set(expected))}")

    # ---- text size and labels --------------------------------------------
    texts = doc.texts()
    bad_sizes = [(t["text"], round(t["size_pt"], 2)) for t in texts
                 if not (6.0 - 0.05 <= t["size_pt"] <= 8.0 + 0.05)]
    val.check("svg-text-6-8pt", not bad_sizes, f"out of range: {bad_sizes}")
    for si, sample in enumerate(samples):
        txt = gid_text(doc, f"name-{si + 1}")
        val.check(f"svg-name-label:{si + 1}", txt == sample["name"],
                  f"{txt!r} vs {sample['name']!r}")
    for k, rec in enumerate(canon):
        txt = gid_text(doc, f"chlabel-{k + 1}") or ""
        val.check(f"svg-channel-label:{k + 1}", rec["name"] in txt,
                  f"{txt!r} lacks {rec['name']!r}")
    if has_merge:
        txt = gid_text(doc, "chlabel-merge") or ""
        val.check("svg-merge-label", "Merge" in txt, repr(txt))

    # ---- geometry: bboxes, aspect, alignment, gaps -----------------------
    bboxes = {}
    aspect_bad = []
    for si in range(n_samples):
        for k in range(n_ch):
            gid = f"img-{si + 1}-{k + 1}"
            els = gid_elements(doc, gid)
            if not els:
                continue
            bb = doc.bbox(els[0])
            if not bb:
                aspect_bad.append(f"{gid}: empty bbox")
                continue
            bboxes[gid] = bb
            h, w = _panel_source_shape(ctx, si, k)
            bw, bh = bb[2] - bb[0], bb[3] - bb[1]
            err = abs((bw / bh) / (w / float(h)) - 1.0) if bh > 0 else 1.0
            if err >= 0.01:
                aspect_bad.append(f"{gid}: {err:.4f}")
        if has_merge:
            gid = f"merge-{si + 1}"
            els = gid_elements(doc, gid)
            if els:
                bb = doc.bbox(els[0])
                if bb:
                    bboxes[gid] = bb
                    h, w = _panel_source_shape(ctx, si, 0, is_merge=True)
                    bw, bh = bb[2] - bb[0], bb[3] - bb[1]
                    err = abs((bw / bh) / (w / float(h)) - 1.0) if bh > 0 else 1.0
                    if err >= 0.01:
                        aspect_bad.append(f"{gid}: {err:.4f}")
    val.check("svg-panel-aspect", not aspect_bad, f"aspect error >=1%: {aspect_bad}")

    # column / row alignment and uniform gaps (tolerance 0.15 mm)
    tol_mm = 0.15
    col_issues, row_issues, gap_issues = [], [], []
    col_groups = {}
    row_groups = {}
    for si in range(n_samples):
        for k in range(n_cols):
            gid = f"merge-{si + 1}" if (has_merge and k == n_ch) else f"img-{si + 1}-{k + 1}"
            if gid in bboxes:
                col_groups.setdefault(k, []).append((si, bboxes[gid]))
                row_groups.setdefault(si, []).append((k, bboxes[gid]))
    for c, items in col_groups.items():
        xs0 = [bb[0] for _si, bb in items]
        ws = [bb[2] - bb[0] for _si, bb in items]
        if (max(xs0) - min(xs0)) * PT_TO_MM > tol_mm:
            col_issues.append(f"col {c + 1} x0 spread {(max(xs0) - min(xs0)) * PT_TO_MM:.3f} mm")
        if (max(ws) - min(ws)) * PT_TO_MM > tol_mm:
            col_issues.append(f"col {c + 1} width spread {(max(ws) - min(ws)) * PT_TO_MM:.3f} mm")
    for r, items in row_groups.items():
        ys0 = [bb[1] for _k, bb in items]
        hs = [bb[3] - bb[1] for _k, bb in items]
        if (max(ys0) - min(ys0)) * PT_TO_MM > tol_mm:
            row_issues.append(f"row {r + 1} y0 spread {(max(ys0) - min(ys0)) * PT_TO_MM:.3f} mm")
        if (max(hs) - min(hs)) * PT_TO_MM > tol_mm:
            row_issues.append(f"row {r + 1} height spread {(max(hs) - min(hs)) * PT_TO_MM:.3f} mm")
    val.check("svg-column-alignment", not col_issues, "; ".join(col_issues))
    val.check("svg-row-alignment", not row_issues, "; ".join(row_issues))
    # gaps
    h_gaps_all = []
    for r, items in sorted(row_groups.items()):
        ordered = sorted(items, key=lambda t: t[1][0])
        gaps = [(b[1][0] - a[1][2]) * PT_TO_MM for a, b in zip(ordered[:-1], ordered[1:])]
        h_gaps_all.extend(gaps)
        if gaps and max(abs(g - gaps[0]) for g in gaps) > tol_mm:
            gap_issues.append(f"row {r + 1} horizontal gaps differ: {gaps}")
    if h_gaps_all and max(h_gaps_all) - min(h_gaps_all) > tol_mm:
        gap_issues.append(f"horizontal gap spread {max(h_gaps_all) - min(h_gaps_all):.3f} mm")
    if any(g < -tol_mm for g in h_gaps_all):
        gap_issues.append(f"overlapping panels: {h_gaps_all}")
    row_bounds = []
    for r, items in sorted(row_groups.items()):
        row_bounds.append((r, min(bb[1] for _k, bb in items),
                           max(bb[3] for _k, bb in items)))
    v_gaps = [(row_bounds[i + 1][1] - row_bounds[i][2]) * PT_TO_MM
              for i in range(len(row_bounds) - 1)]
    if v_gaps and max(abs(g - v_gaps[0]) for g in v_gaps) > tol_mm:
        gap_issues.append(f"vertical gaps differ: {v_gaps}")
    if any(g < -tol_mm for g in v_gaps):
        gap_issues.append(f"overlapping rows: {v_gaps}")
    val.check("svg-uniform-gaps", not gap_issues, "; ".join(gap_issues))

    # ordering: sample rows top->bottom, channel columns left->right, merge last
    name_ys = []
    for si in range(n_samples):
        els = gid_elements(doc, f"name-{si + 1}")
        bb = doc.bbox(els[0]) if els else None
        if bb:
            name_ys.append((bb[1] + bb[3]) / 2.0)
    val.check("svg-row-order", all(name_ys[i] < name_ys[i + 1]
                                   for i in range(len(name_ys) - 1)),
              f"name y centers={name_ys}")
    label_xs = []
    labels = [f"chlabel-{k + 1}" for k in range(n_ch)] + (["chlabel-merge"] if has_merge else [])
    for gid in labels:
        els = gid_elements(doc, gid)
        bb = doc.bbox(els[0]) if els else None
        label_xs.append((bb[0] + bb[2]) / 2.0 if bb else None)
    val.check("svg-column-order",
              all(x is not None for x in label_xs) and
              all(label_xs[i] < label_xs[i + 1] for i in range(len(label_xs) - 1)),
              f"title x centers={label_xs}")

    # ---- scale bars --------------------------------------------------------
    bar_issues = []
    measured = {"gaps_mm": h_gaps_all, "v_gaps_mm": v_gaps,
                "col_widths_mm": {}, "bboxes": bboxes}
    for c, items in col_groups.items():
        ws = [(bb[2] - bb[0]) * PT_TO_MM for _si, bb in items]
        measured["col_widths_mm"][c] = sum(ws) / len(ws) if ws else 0.0
    row_heights_mm = {}
    for r, items in row_groups.items():
        hs = [(bb[3] - bb[1]) * PT_TO_MM for _k, bb in items]
        row_heights_mm[r] = sum(hs) / len(hs) if hs else 0.0
    measured["row_heights_mm"] = row_heights_mm
    for si, sample in enumerate(samples):
        px = sample.get("pixel_size_um")
        if px is None:
            continue
        bar_els = gid_elements(doc, f"scalebar-{si + 1}")
        label_txt = gid_text(doc, f"scalelabel-{si + 1}")
        if not bar_els:
            bar_issues.append(f"sample {si + 1}: scalebar gid missing")
            continue
        bb_bar = doc.bbox(bar_els[0])
        if not bb_bar:
            bar_issues.append(f"sample {si + 1}: empty scalebar bbox")
            continue
        parsed = parse_bar_text(label_txt)
        if not parsed:
            bar_issues.append(f"sample {si + 1}: unparseable label {label_txt!r}")
            continue
        if has_bare_um(label_txt):
            bar_issues.append(f"sample {si + 1}: forbidden unit 'um' in {label_txt!r}")
        if not nice_length_ok(parsed["value"]):
            bar_issues.append(
                f"sample {si + 1}: label {parsed['value']} is not 1/2/5 x 10^n")
        # find containing panel belonging to this sample
        containing = None
        for k in range(n_cols):
            gid = f"merge-{si + 1}" if (has_merge and k == n_ch) else f"img-{si + 1}-{k + 1}"
            bb_p = bboxes.get(gid)
            if not bb_p:
                continue
            cx = (bb_bar[0] + bb_bar[2]) / 2.0
            cy = (bb_bar[1] + bb_bar[3]) / 2.0
            if (bb_p[0] - 1e-4 <= cx <= bb_p[2] + 1e-4 and
                    bb_p[1] - 1e-4 <= cy <= bb_p[3] + 1e-4):
                containing = (gid, bb_p)
                break
        if containing is None:
            bar_issues.append(f"sample {si + 1}: bar is not inside its sample's panel")
            continue
        gid_panel, bb_p = containing
        inside = (bb_bar[0] >= bb_p[0] - 1e-4 and bb_bar[1] >= bb_p[1] - 1e-4 and
                  bb_bar[2] <= bb_p[2] + 1e-4 and bb_bar[3] <= bb_p[3] + 1e-4)
        if not inside:
            bar_issues.append(f"sample {si + 1}: bar bbox exceeds panel {gid_panel}")
        bw = bb_bar[2] - bb_bar[0]
        pw = bb_p[2] - bb_p[0]
        frac_measured = bw / pw if pw > 0 else 0.0
        # expected fraction from source pixel size and label length
        k_idx = int(gid_panel.split("-")[-1]) - 1 if gid_panel.startswith("img-") else 0
        h, w = _panel_source_shape(ctx, si, k_idx, is_merge=gid_panel.startswith("merge-"))
        fov = w * float(px)
        exp_frac = parsed["value_um"] / fov
        rel_err = abs(frac_measured - exp_frac) / exp_frac if exp_frac > 0 else 1.0
        if rel_err >= 0.01:
            bar_issues.append(
                f"sample {si + 1}: measured frac {frac_measured:.5f} vs expected "
                f"{exp_frac:.5f} (err {rel_err:.4f})")
        if not (0.08 - 1e-9 <= frac_measured <= 0.40 + 1e-9):
            bar_issues.append(
                f"sample {si + 1}: bar fraction {frac_measured:.4f} outside 8%-40%")
        if (bb_bar[3] - bb_bar[1]) <= 0:
            bar_issues.append(f"sample {si + 1}: zero-height bar")
    val.check("svg-scalebar-geometry-and-label", not bar_issues, "; ".join(bar_issues))

    # ---- embedded raster content / resolution / colours -------------------
    raster_issues, gray_issues, merge_issues = [], [], []
    ranges = []
    if isinstance(finfo, dict) and isinstance(finfo.get("samples"), list) and finfo["samples"]:
        for c in finfo["samples"][0].get("channels", []):
            ranges.append((c.get("display_min"), c.get("display_max")))
    bands = []
    for rec in canon:
        rgb, _ = expected_band(rec.get("emission_nm"))
        bands.append(rgb)
        if rgb not in ALLOWED_BANDS:
            merge_issues.append(f"channel {rec['name']}: non-conforming band {rgb}")
    for si in range(n_samples):
        for k in range(n_ch):
            gid = f"img-{si + 1}-{k + 1}"
            els = gid_elements(doc, gid)
            if not els:
                continue
            img = embedded_image(els[0])
            if img is None:
                raster_issues.append(f"{gid}: no embedded PNG")
                continue
            bb = bboxes.get(gid)
            if bb:
                panel_px300 = (bb[2] - bb[0]) / 72.0 * 300.0
                h, w = _panel_source_shape(ctx, si, k)
                required = min(w, int(round(panel_px300)))
                if img.width < required - 1:
                    raster_issues.append(
                        f"{gid}: embedded width {img.width} < required {required}")
            arr = ctx["arrays"][si][k]
            if arr is None or len(ranges) <= k or ranges[k][0] is None:
                continue
            got = displayed_array(doc, els[0], img, "RGB")
            chroma = max(float(np.abs(got[..., 0] - got[..., 1]).max()),
                         float(np.abs(got[..., 1] - got[..., 2]).max()))
            if chroma > 1.0:
                gray_issues.append(f"{gid}: not grayscale (max chroma {chroma:.2f})")
            lo, hi = float(ranges[k][0]), float(ranges[k][1])
            if hi > lo:
                exp = np.clip((np.asarray(arr, dtype=np.float32) - lo) / (hi - lo),
                              0.0, 1.0) * 255.0
                exp_img = Image.fromarray(np.clip(np.rint(exp), 0, 255).astype(np.uint8))
                if exp_img.size != img.size:
                    exp_img = exp_img.resize(img.size, Image.Resampling.NEAREST)
                exp_arr = np.asarray(exp_img, dtype=np.float32)
                gray = got.mean(axis=2)
                mae = float(np.abs(gray - exp_arr).mean())
                if mae > 2.0:
                    gray_issues.append(f"{gid}: display mapping MAE {mae:.3f}")
        if has_merge:
            gid = f"merge-{si + 1}"
            els = gid_elements(doc, gid)
            if not els:
                continue
            img = embedded_image(els[0])
            if img is None:
                raster_issues.append(f"{gid}: no embedded PNG")
                continue
            bb = bboxes.get(gid)
            if bb:
                panel_px300 = (bb[2] - bb[0]) / 72.0 * 300.0
                h, w = _panel_source_shape(ctx, si, 0, is_merge=True)
                required = min(w, int(round(panel_px300)))
                if img.width < required - 1:
                    raster_issues.append(
                        f"{gid}: embedded width {img.width} < required {required}")
            if len(ranges) == n_ch and all(r[0] is not None for r in ranges):
                merge = _expected_merge(ctx, si, ranges, bands)
                exp_rgb = np.clip(np.rint(merge * 255.0), 0, 255).astype(np.uint8)
                exp_img = Image.fromarray(exp_rgb)
                if exp_img.size != img.size:
                    exp_img = exp_img.resize(img.size, Image.Resampling.NEAREST)
                got = displayed_array(doc, els[0], img, "RGB")
                mae = float(np.abs(got - np.asarray(exp_img, dtype=np.float32)).mean())
                if mae > 2.5:
                    merge_issues.append(f"{gid}: merge colour MAE {mae:.3f}")
    val.check("svg-embedded-raster-resolution", not raster_issues,
              "; ".join(raster_issues))
    val.check("svg-grayscale-mapping", not gray_issues, "; ".join(gray_issues))
    val.check("svg-merge-colours", not merge_issues, "; ".join(merge_issues))
    measured["image_ids"] = image_ids
    return measured


def check_report(out_dir, ctx, finfo, measured, result, val):
    report = fk.read_json(out_dir / "figure_report.json", None)
    val.check("figure-report-present", isinstance(report, dict),
              "figure_report.json missing")
    if not isinstance(report, dict):
        return None
    samples = ctx["samples"]
    canon = ctx["canon"]
    n_ch = len(canon)
    has_merge = ctx["has_merge"]
    cfg = report.get("config") or {}
    val.check("report-width-cm", abs(float(cfg.get("width_cm", -1)) - ctx["width_cm"]) < 1e-6,
              f"{cfg.get('width_cm')} vs {ctx['width_cm']}")
    val.check("report-sample-count", cfg.get("n_samples") == len(samples),
              f"{cfg.get('n_samples')} vs {len(samples)}")
    val.check("report-channel-count", cfg.get("n_channels") == n_ch,
              f"{cfg.get('n_channels')} vs {n_ch}")
    val.check("report-merge-flag", bool(cfg.get("has_merge")) == has_merge,
              f"{cfg.get('has_merge')} vs {has_merge}")
    cols = report.get("columns") or []
    val.check("report-column-count", len(cols) == n_ch,
              f"{len(cols)} vs {n_ch}")
    for k, rec in enumerate(canon):
        if k >= len(cols):
            break
        c = cols[k]
        rgb, band = expected_band(rec.get("emission_nm"))
        val.check(f"report-column-order:{k + 1}", c.get("name") == rec["name"],
                  f"{c.get('name')!r} vs {rec['name']!r}")
        if rec.get("emission_nm") is not None:
            val.check(f"report-emission:{k + 1}",
                      abs(float(c.get("emission_nm", -1)) - float(rec["emission_nm"])) < 1e-6,
                      f"{c.get('emission_nm')} vs {rec['emission_nm']}")
        val.check(f"report-band-rgb:{k + 1}",
                  tuple(round(float(x), 6) for x in (c.get("band_rgb") or [])) == rgb,
                  f"{c.get('band_rgb')} vs {rgb}")
        val.check(f"report-band-name:{k + 1}", c.get("band") == band,
                  f"{c.get('band')} vs {band}")
        # display ranges agree with figure_info
        if isinstance(finfo, dict) and finfo.get("samples"):
            s0 = finfo["samples"][0].get("channels", [])
            if k < len(s0):
                val.check(f"report-range-matches-info:{k + 1}",
                          c.get("display_min") == s0[k].get("display_min") and
                          c.get("display_max") == s0[k].get("display_max"),
                          f"{c.get('display_min')}-{c.get('display_max')} vs "
                          f"{s0[k].get('display_min')}-{s0[k].get('display_max')}")
    # layout consistency with measured SVG geometry
    layout = report.get("layout") or {}
    val.check("report-figure-width-mm",
              abs(float(layout.get("figure_width_mm", -1)) - ctx["width_cm"] * 10.0) <= 0.2,
              f"{layout.get('figure_width_mm')}")
    if measured.get("gaps_mm"):
        gaps = measured["gaps_mm"]
        gap_avg = sum(gaps) / len(gaps)
        val.check("report-column-gap-matches-svg",
                  abs(float(layout.get("column_gap_mm", -1)) - gap_avg) <= 0.2,
                  f"report {layout.get('column_gap_mm')} vs svg {gap_avg:.3f}")
    if measured.get("v_gaps_mm"):
        vg = sum(measured["v_gaps_mm"]) / len(measured["v_gaps_mm"])
        val.check("report-row-gap-matches-svg",
                  abs(float(layout.get("row_gap_mm", -1)) - vg) <= 0.2,
                  f"report {layout.get('row_gap_mm')} vs svg {vg:.3f}")
    if measured.get("col_widths_mm"):
        cw = list(measured["col_widths_mm"].values())
        val.check("report-column-width-matches-svg",
                  abs(float(layout.get("column_width_mm", -1)) - cw[0]) <= 0.2,
                  f"report {layout.get('column_width_mm')} vs svg {cw[0]:.3f}")
    rects = layout.get("panel_rects_mm") or report.get("panel_rects_mm") or []
    expected_rect = len(samples) * (n_ch + (1 if has_merge else 0))
    val.check("report-panel-rect-count", len(rects) == expected_rect,
              f"{len(rects)} vs {expected_rect}")
    # internal consistency: same column -> same x/width; same row -> same y/height
    by_col, by_row = {}, {}
    for r in rects:
        by_col.setdefault(r.get("column"), []).append(r)
        by_row.setdefault(r.get("sample"), []).append(r)
    align_bad = []
    for c, items in by_col.items():
        xs = [float(i.get("x_mm", 0)) for i in items]
        ws = [float(i.get("width_mm", 0)) for i in items]
        if (max(xs) - min(xs)) > 0.15 or (max(ws) - min(ws)) > 0.15:
            align_bad.append(f"col {c}: x={xs}, w={ws}")
    for r, items in by_row.items():
        ys = [float(i.get("y_mm", 0)) for i in items]
        hs = [float(i.get("height_mm", 0)) for i in items]
        if (max(ys) - min(ys)) > 0.15 or (max(hs) - min(hs)) > 0.15:
            align_bad.append(f"row {r}: y={ys}, h={hs}")
    val.check("report-geometry-consistent", not align_bad, "; ".join(align_bad))
    # report rect sizes agree with SVG bboxes
    bboxes = measured.get("bboxes") or {}
    rect_bad = []
    for r in rects:
        gid = r.get("gid")
        if gid not in bboxes:
            continue
        bb = bboxes[gid]
        w_mm = (bb[2] - bb[0]) * PT_TO_MM
        h_mm = (bb[3] - bb[1]) * PT_TO_MM
        if abs(float(r.get("width_mm", 0)) - w_mm) > 0.2 or \
                abs(float(r.get("height_mm", 0)) - h_mm) > 0.2:
            rect_bad.append(f"{gid}: report {r.get('width_mm')}x{r.get('height_mm')} "
                            f"vs svg {w_mm:.3f}x{h_mm:.3f}")
    val.check("report-panel-rects-match-svg", not rect_bad, "; ".join(rect_bad))

    # scale bar records: conversion invariants
    bars = report.get("scale_bars") or []
    exp_bars = sum(1 for s in samples if s.get("pixel_size_um") is not None)
    val.check("report-scalebar-count", len(bars) == exp_bars,
              f"{len(bars)} vs {exp_bars}")
    bar_bad = []
    for b in bars:
        if not isinstance(b, dict):
            bar_bad.append("non-dict bar record")
            continue
        px = b.get("pixel_size_um")
        length = b.get("length_um")
        pixels = b.get("pixels")
        frac = b.get("fraction_of_width")
        if not all(isinstance(v, (int, float)) for v in (px, length, pixels, frac)):
            bar_bad.append(f"sample {b.get('sample')}: missing numeric fields")
            continue
        if abs(pixels * px - length) > max(1e-7, 1e-6 * abs(length)):
            bar_bad.append(f"sample {b.get('sample')}: pixels*px != length")
        if abs(pixels / b.get("image_width_px", 1) - frac) > 1e-6:
            bar_bad.append(f"sample {b.get('sample')}: pixels/width != fraction")
        if not (0.08 - 1e-9 <= frac <= 0.40 + 1e-9):
            bar_bad.append(f"sample {b.get('sample')}: fraction {frac} out of 8-40%")
        conv = b.get("conversion_check") or {}
        if conv.get("ok") is not True:
            bar_bad.append(f"sample {b.get('sample')}: conversion_check not ok")
        err = b.get("svg_length_error")
        if err is not None and float(err) >= 0.01:
            bar_bad.append(f"sample {b.get('sample')}: svg_length_error {err}")
    val.check("report-scalebar-conversion", not bar_bad, "; ".join(bar_bad))

    # gid list + diagnostics separation
    gids = report.get("gids") or []
    expected_g = [g for g in (
        [f"img-{i + 1}-{k + 1}" for i in range(len(samples)) for k in range(n_ch)] +
        ([f"merge-{i + 1}" for i in range(len(samples))] if has_merge else []) +
        [f"name-{i + 1}" for i in range(len(samples))] +
        [g for i in range(len(samples)) if samples[i].get("pixel_size_um") is not None
         for g in (f"scalebar-{i + 1}", f"scalelabel-{i + 1}")] +
        [f"chlabel-{k + 1}" for k in range(n_ch)] +
        (["chlabel-merge"] if has_merge else []))]
    val.check("report-gid-list", sorted(gids) == sorted(expected_g),
              f"missing={sorted(set(expected_g) - set(gids))}, "
              f"extra={sorted(set(gids) - set(expected_g))}")
    for key in ("anomalies", "uncertainties", "missing"):
        val.check(f"report-{key}-list", isinstance(report.get(key), list),
                  f"{key} not a list")
    r_anoms = report.get("anomalies") or []
    r_uncs = report.get("uncertainties") or []
    r_miss = report.get("missing") or []
    if isinstance(result, dict):
        res_issues = " ".join(str(x) for x in (result.get("issues") or []))
        res_unc = " ".join(str(x) for x in (result.get("uncertainty") or []))
        res_miss = [str(x) for x in (result.get("missing") or [])]
        for a in r_anoms:
            code = a.get("code") if isinstance(a, dict) else str(a)
            if code and code not in res_issues:
                val.check(f"diagnostics-anomaly-in-result:{code}", False,
                          "anomaly missing from result.issues")
        for u in r_uncs:
            code = u.get("code") if isinstance(u, dict) else str(u)
            if code and code not in res_unc:
                val.check(f"diagnostics-uncertainty-in-result:{code}", False,
                          "uncertainty missing from result.uncertainty")
        val.check("diagnostics-missing-in-result",
                  sorted(res_miss) == sorted(str(x) for x in r_miss),
                  f"result.missing {res_miss} vs report.missing {r_miss}")
        val.check("diagnostics-fields-separate",
                  all(k in result for k in ("issues", "uncertainty", "missing")),
                  "issues/uncertainty/missing must be separate result fields")
    rep_val = report.get("validation") or {}
    val.check("report-validation-ok", rep_val.get("ok") is True,
              f"report validation errors: {rep_val.get('errors')}")
    return report


def check_png_pdf(out_dir, ctx, val):
    png_path = out_dir / "figure.png"
    pdf_path = out_dir / "figure.pdf"
    val.check("png-present", png_path.is_file(), "figure.png missing")
    if png_path.is_file():
        try:
            from PIL import Image
            import numpy as np
            with Image.open(png_path) as im:
                dpi = im.info.get("dpi") or (0, 0)
                dpi_val = float(dpi[0]) if isinstance(dpi, (tuple, list)) else float(dpi)
                val.check("png-dpi-300", abs(dpi_val - 300.0) <= 1.0, f"dpi={dpi_val}")
                exp_w = ctx["width_cm"] / 2.54 * 300.0
                val.check("png-width-300dpi", abs(im.width - exp_w) <= 2.5,
                          f"{im.width} vs {exp_w:.1f}")
                val.check("png-height-positive", im.height > 10, f"{im.height}")
                small = im.convert("RGB").resize((min(256, im.width), min(256, im.height)))
                arr = np.asarray(small, dtype=np.uint8)
                mask = (arr[..., 0] < 245) | (arr[..., 1] < 245) | (arr[..., 2] < 245)
                frac = float(mask.mean()) if mask.size else 0.0
                val.check("png-nonblank", frac > 0.05, f"nonwhite={frac:.3f}")
        except Exception as exc:  # noqa: BLE001
            val.check("png-readable", False, str(exc))
    val.check("pdf-present", pdf_path.is_file(), "figure.pdf missing")
    if pdf_path.is_file():
        raw = pdf_path.read_bytes()
        val.check("pdf-header", raw.startswith(b"%PDF"),
                  raw[:16].decode("latin-1", "ignore"))
        val.check("pdf-eof", b"%%EOF" in raw[-2048:], "missing %%EOF")
        val.check("pdf-nonempty", len(raw) > 1000, f"{len(raw)} bytes")
        try:
            try:
                import pymupdf as fitz  # optional; not required at evaluation time
            except Exception:  # noqa: BLE001
                import fitz  # type: ignore
            with fitz.open(str(pdf_path)) as doc:
                val.check("pdf-pages", doc.page_count == 1, f"{doc.page_count} pages")
        except Exception:  # noqa: BLE001
            pass


def validate_contract(input_dir, out_dir):
    out_dir = Path(out_dir).resolve()
    val = fk.Validation()
    ctx = load_contract_context(input_dir)
    val.check("figure-json-present", bool(ctx.get("figure_path")), "figure.json missing")
    val.check("figure-has-samples", bool(ctx["samples"]), "no samples in figure.json")
    result = check_result(out_dir, ctx, val)
    finfo = check_figure_info(out_dir, ctx, val)
    measured = check_svg(out_dir, ctx, finfo, val)
    check_report(out_dir, ctx, finfo, measured, result, val)
    check_png_pdf(out_dir, ctx, val)
    return val


# --------------------------------------------------------------------------- #
# legacy run.py mode
# --------------------------------------------------------------------------- #
def validate_legacy(input_path, result_path, report_path):
    out = os.path.dirname(os.path.abspath(result_path))
    case = fk.load_case(input_path)
    result = fk.read_json(result_path, {}) or {}
    report = fk.read_json(os.path.join(out, "panel_report.json"), {}) or {}
    val = fk.Validation()
    val.check("result-present", bool(result), "result.json missing")
    val.check("case-id", str(result.get("case_id")) == fk.case_id_of(case),
              f"{result.get('case_id')} != {fk.case_id_of(case)}")
    val.check("status", result.get("status") in ("ok", "partial", "empty", "error"),
              str(result.get("status")))
    contract = fk.contract_copy(case)
    if contract is not None:
        val.check("contract-preserved", result.get("output_contract") == contract,
                  "output_contract not verbatim")
        # output_contract field self-check
        comp = result.get("contract_compliance") or {}
        selfcheck = result.get("contract_selfcheck") or {}
        keys = list(comp.get("keys_seen") or [])
        unmapped = set(str(x) for x in (comp.get("unmapped") or []))
        unresolved = [k for k in keys
                      if not (k in result and result.get(k) is not None) and
                      not (k in unmapped and result.get(k) is None)]
        val.check("contract-keys-resolved", not unresolved,
                  f"unresolved contract keys: {unresolved}")
        val.check("contract-selfcheck", selfcheck.get("all_resolved") is True,
                  f"selfcheck unresolved: {selfcheck.get('unresolved')}")
    for field in ("issues", "uncertainty", "missing"):
        val.check(f"result-{field}-list", isinstance(result.get(field), list),
                  f"{field} must be a list")
    for a in result.get("artifacts") or []:
        p = os.path.join(out, a.get("path", ""))
        val.check(f"artifact:{a.get('path')}", os.path.isfile(p), "missing")
        if os.path.isfile(p):
            val.check(f"hash:{os.path.basename(p)}", fk.sha256(p) == a.get("sha256"),
                      "sha mismatch")

    val.check("report-present", bool(report), "panel_report.json missing")
    channels = report.get("channels") or []
    panels = report.get("panels") or []
    bars = report.get("scale_bars") or []
    val.check("channels", len(channels) >= 1, "no channels")
    val.check("panels", len(panels) >= 1, "no panels")
    labels = [p.get("label") for p in panels]
    val.check("labels-unique", len(set(labels)) == len(labels),
              f"duplicate labels {labels}")
    for c in channels:
        val.check(f"range:{c.get('name')}",
                  (c.get("display_max") or 0) > (c.get("display_min") or 0),
                  "empty display range")
        val.check(f"color:{c.get('name')}", bool(fk.parse_color(c.get("color"))[0]),
                  "invalid rendered colour")
    if report.get("pixel_size_um"):
        val.check("bars-all-panels", len(bars) == len(panels), "scale bar missing")
        for b in bars:
            expected_px = b["length_um"] / report["pixel_size_um"]
            val.check(f"bar-px:{b.get('panel')}", abs(b["pixels"] - expected_px) < 1e-6,
                      f"{b['pixels']} vs {expected_px}")
            val.check(f"bar-fraction:{b.get('panel')}",
                      0 < b["fraction_of_width"] <= 0.45, "bar too wide")
    else:
        val.check("no-fake-bar", len(bars) == 0,
                  "scale bar drawn without pixel size")
    src = report.get("image")
    src_path = os.path.join(os.path.dirname(os.path.abspath(input_path)), src) if src else None
    if src_path and os.path.isfile(src_path):
        try:
            from PIL import Image
            im = Image.open(src_path)
            w, h = im.size
            val.check("panel-width", panels[0].get("width_px") == w,
                      f"{panels[0].get('width_px')} vs {w}")
            val.check("panel-height", panels[0].get("height_px") == h,
                      f"{panels[0].get('height_px')} vs {h}")
        except Exception as exc:  # noqa: BLE001
            val.warn("image-readable", False, str(exc))

    svg = os.path.join(out, "figure.svg")
    if os.path.isfile(svg):
        try:
            doc = fk.SVGDocument(svg)
            text = " ".join(t["text"] for t in doc.texts())
            val.check("svg-label", all(lbl in text for lbl in labels), "panel label missing")
            if report.get("pixel_size_um"):
                val.check("svg-scale-text", "µm" in text or "μm" in text,
                          "scale label missing")
            val.check("svg-embedded-raster",
                      len([e for e in doc.root.iter()
                           if fk.local_name(e.tag) == "image"]) >= 1,
                      "no raster image embedded")
            val.check("svg-size",
                      abs(doc.size["mm_w"] - report.get("figure_width_mm", 180)) < 1,
                      f"{doc.size['mm_w']}")
        except Exception as exc:  # noqa: BLE001
            val.check("svg-parse", False, str(exc))
    else:
        val.check("svg-present", False, "figure.svg missing")
    png = os.path.join(out, "figure.png")
    if os.path.isfile(png):
        pi = fk.png_info(png)
        val.check("png-readable", "error" not in pi, pi.get("error", ""))
        val.check("png-nonblank", pi.get("nonwhite_fraction", 0) > 0.2, "blank")
        expected = report.get("figure_width_mm", 180) / 25.4 * report.get("dpi", 300)
        val.check("png-width", abs(pi["width"] - expected) <= 2,
                  f"{pi['width']} vs {expected:.1f}")
    else:
        val.check("png-present", False, "figure.png missing")
    val.check("result-validation",
              bool((result.get("validation") or {}).get("ok")),
              "result.validation.ok false")
    return val


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--input", default="/input/case.json")
    ap.add_argument("--result", default=None)
    ap.add_argument("--report", default=None)
    ap.add_argument("--out", default=None)
    args = ap.parse_args(argv)

    inp = os.path.abspath(args.input)
    is_contract = os.path.isdir(inp) or os.path.basename(inp).lower() == "figure.json"
    if is_contract:
        input_dir = inp if os.path.isdir(inp) else os.path.dirname(inp)
        out_dir = args.out or (os.path.dirname(os.path.abspath(args.result))
                               if args.result else "/app/output")
        report_path = args.report or os.path.join(out_dir, "validation.json")
        val = validate_contract(input_dir, out_dir)
    else:
        result_path = args.result or "/app/output/result.json"
        report_path = args.report or "/app/output/validation.json"
        val = validate_legacy(inp, result_path, report_path)
    rep = val.as_dict()
    fk.write_json(report_path, rep)
    print(json.dumps({"mode": "contract" if is_contract else "legacy",
                      "ok": rep["ok"], "errors": len(rep["errors"]),
                      "warnings": len(rep["warnings"])}, ensure_ascii=False))
    for e in rep["errors"]:
        print("ERROR:", e)
    return 0 if rep["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
