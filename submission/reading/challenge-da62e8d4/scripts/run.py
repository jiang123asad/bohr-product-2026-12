#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Run candidate numerical methods and compare them with paper reference values.

Executes each supplied candidate in an isolated working directory with a timeout
and a recorded environment, parses metrics from JSON/CSV/stdout, compares them
with pre-declared tolerances, and attributes deviations to runtime, dependency,
missing metric, implementation/parameter, or reference/data differences.

The organizer's synthetic trials are not the original authors' code, physics or
a full PMLB reproduction. Missing original data/repositories are retained as
missing, never simulated.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import platform
import re
import shlex
import shutil
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import reading_common as rc  # noqa: E402

CHALLENGE_ID = "challenge-da62e8d4"
VERSION = "1.2.0"
MAX_CANDIDATES = 6
TIMEOUT_DEFAULT = 120
METRIC_RE = re.compile(r"([A-Za-z_][A-Za-z0-9_.\- ]{0,60}?)\s*[=:]\s*([-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?)")
REF_RE = re.compile(r"\b(RMSE|MAE|MSE|accuracy|R2|R\^2|AUC|F1|error|loss)\b[^.\n]{0,40}?([-+]?\d+(?:\.\d+)?)", re.I)


def discover_files(input_dir):
    root = Path(input_dir)
    code = []
    for p in sorted(root.rglob("*")):
        if p.suffix.lower() in (".py", ".r", ".jl", ".ipynb"):
            if p.name.lower() in ("run.py", "validate.py", "selftest.py", "setup.py", "conftest.py"):
                continue
            code.append(p)
    return code


def candidate_specs(case, input_dir):
    raw = case.get("candidates") or case.get("implementations") or case.get("methods") or []
    specs = []
    if isinstance(raw, dict):
        raw = [dict(v, id=k) if isinstance(v, dict) else {"id": k, "path": v}
               for k, v in raw.items()]
    for i, c in enumerate(raw if isinstance(raw, list) else [], 1):
        if isinstance(c, str):
            c = {"path": c}
        if not isinstance(c, dict):
            continue
        cid = str(c.get("id") or c.get("candidate_id") or c.get("name") or f"candidate-{i}")
        path = c.get("path") or c.get("file") or c.get("script")
        command = c.get("command") or c.get("cmd")
        code = c.get("code")
        specs.append({"id": cid, "path": path, "command": command, "code": code,
                      "params": c.get("parameters") or c.get("params") or {},
                      "reference": c.get("reference") or c.get("reference_values"),
                      "timeout": c.get("timeout") if c.get("timeout") is not None else c.get("timeout_s"),
                      "env": c.get("env") or {},
                      "note": c.get("note")})
    if specs:
        return specs[:MAX_CANDIDATES]
    for i, p in enumerate(discover_files(input_dir), 1):
        specs.append({"id": p.stem, "path": str(p), "command": None, "code": None,
                      "params": {}, "reference": None, "timeout": None, "env": {},
                      "note": "auto-discovered"})
    return specs[:MAX_CANDIDATES]


def _finalize_references(refs, case):
    """Apply defaults without discarding per-reference comparison metadata."""
    out = []
    for original in refs:
        r = dict(original)
        metric = r.get("metric") or r.get("name")
        if metric in (None, ""):
            raise ValueError("reference value without metric")
        r["metric"] = str(metric)
        if r.get("tolerance") is None:
            r["tolerance"] = case.get("default_tolerance", 0.05)
        if not r.get("tolerance_type"):
            r["tolerance_type"] = case.get("tolerance_type", "relative")
        r["tolerance_type"] = str(r["tolerance_type"]).lower()
        r["tolerance_type"] = {"rel": "relative", "abs": "absolute",
                               "percentage": "percent", "%": "percent"}.get(
                                   r["tolerance_type"], r["tolerance_type"])
        try:
            if isinstance(r.get("value"), bool) or isinstance(r.get("tolerance"), bool):
                raise ValueError("boolean is not a numeric reference")
            r["value"] = float(r.get("value"))
            r["tolerance"] = float(r["tolerance"])
        except (TypeError, ValueError) as exc:
            raise ValueError(f"invalid numeric reference for {r['metric']}: {exc}") from exc
        if not math.isfinite(r["value"]) or not math.isfinite(r["tolerance"]) or r["tolerance"] < 0:
            raise ValueError(f"reference {r['metric']} requires finite value/tolerance and tolerance >= 0")
        if r["tolerance_type"] not in ("relative", "absolute", "percent"):
            raise ValueError(f"reference {r['metric']} has invalid tolerance_type {r['tolerance_type']}")
        for key in ("source", "page", "paragraph_id", "quote", "unit"):
            r.setdefault(key, None)
        out.append(r)
    return out


def normalize_references(raw, case):
    """Normalize list/dict references, including candidate-specific overrides."""
    refs = []
    if isinstance(raw, dict):
        if (raw.get("metric") or raw.get("name")) and raw.get("value") is not None:
            refs.append(dict(raw))
        else:
            for k, v in raw.items():
                if isinstance(v, dict):
                    refs.append({"metric": k, **v})
                else:
                    refs.append({"metric": k, "value": v})
    elif isinstance(raw, list):
        for x in raw:
            if isinstance(x, dict) and (x.get("metric") or x.get("name")):
                refs.append(dict(x))
            elif isinstance(x, (int, float)) and not isinstance(x, bool):
                refs.append({"metric": f"value_{len(refs) + 1}", "value": x})
    return _finalize_references(refs, case)


def reference_values(case, input_dir):
    raw = case.get("reference_values") or case.get("references") or case.get("paper_values") or []
    refs = normalize_references(raw, case)
    if not refs:
        # reference-values.csv / results table
        raw_csv = []
        for p in sorted(Path(input_dir).rglob("*.csv")):
            rows = rc.read_csv(p)
            for row in rows:
                low = {str(k).strip().lower(): v for k, v in row.items() if k is not None}
                metric = low.get("metric") or low.get("name") or low.get("key")
                val = low.get("value")
                if val in (None, ""):
                    val = low.get("paper") or low.get("reference")
                if metric and val not in (None, ""):
                    rec = {"metric": metric, "value": val, "source": str(p)}
                    for key in ("tolerance", "tolerance_type", "unit", "page", "paragraph_id", "quote"):
                        if low.get(key) not in (None, ""):
                            rec[key] = low[key]
                    raw_csv.append(rec)
        refs = _finalize_references(raw_csv, case)
    if not refs:
        # task/paper text patterns
        raw_text = []
        for p in list(Path(input_dir).rglob("*.txt")) + list(Path(input_dir).rglob("*.md")):
            if p.name.lower() == "task.md":
                continue
            try:
                txt = rc.read_text(p)
            except Exception:
                continue
            for m in REF_RE.finditer(txt):
                raw_text.append({"metric": m.group(1), "value": m.group(2), "source": str(p),
                                 "quote": txt[max(0, m.start() - 80):m.end() + 80].replace("\n", " ")})
        refs = _finalize_references(raw_text, case)
    return refs


def merge_reference_sets(global_refs, override_raw, case):
    """Override matching metrics without discarding the other global references."""
    overrides = normalize_references(override_raw, case)
    positions = {normalize_metric_key(r["metric"]): i for i, r in enumerate(global_refs)}
    merged = [dict(r) for r in global_refs]
    for ref in overrides:
        key = normalize_metric_key(ref["metric"])
        if key in positions:
            merged[positions[key]] = ref
        else:
            positions[key] = len(merged)
            merged.append(ref)
    return merged


def materialize(spec, input_dir, work_dir):
    src = None
    if spec.get("path"):
        p = Path(spec["path"])
        if not p.is_absolute():
            p = input_dir / spec["path"]
        if p.exists():
            src = p
    if src:
        spec["resolved_path"] = str(src)
        return src
    if spec.get("code"):
        suffix = ".py" if "python" in str(spec.get("command") or "python") else ".txt"
        safe_id = re.sub(r"[^A-Za-z0-9_.-]", "_", spec["id"])[:40] or "candidate"
        digest = hashlib.sha256(spec["code"].encode("utf-8")).hexdigest()[:8]
        p = work_dir / f"{safe_id}-{digest}{suffix}"
        p.write_text(spec["code"], encoding="utf-8")
        spec["resolved_path"] = str(p)
        return p
    return None


def command_for(spec, input_dir, run_dir):
    cmd = spec.get("command")
    if isinstance(cmd, str):
        try:
            cmd = shlex.split(cmd, posix=(os.name != "nt"))
            if os.name == "nt":
                # posix=False preserves surrounding quotes; subprocess does not.
                cmd = [t[1:-1] if len(t) >= 2 and t[0] == t[-1] == '"' else t for t in cmd]
        except Exception:
            cmd = [cmd]
    if not cmd:
        p = spec.get("resolved_path")
        if not p:
            return None
        if str(p).lower().endswith(".py"):
            cmd = [sys.executable, str(p)]
        elif str(p).lower().endswith(".r"):
            cmd = ["Rscript", str(p)]
        elif str(p).lower().endswith(".jl"):
            cmd = ["julia", str(p)]
        else:
            return None
    out = []
    for token in cmd:
        token = str(token).replace("{path}", spec.get("resolved_path") or "")
        token = token.replace("{python}", sys.executable).replace("{work}", str(run_dir))
        token = token.replace("{input}", str(input_dir))
        out.append(token)
    return out


def normalize_metric_key(key):
    key = str(key or "").strip().strip("-_ ").lower()
    key = re.sub(r"[\s\-]+", "_", key)
    return re.sub(r"_+", "_", key)


def _finite_number(value):
    try:
        if isinstance(value, bool):
            return None
        number = float(value)
        return number if math.isfinite(number) else None
    except (TypeError, ValueError):
        return None


def parse_metrics(run_dir, stdout, stderr):
    metrics = {}
    for line in (stdout or "").splitlines():
        for m in METRIC_RE.finditer(line):
            key = normalize_metric_key(m.group(1))
            value = _finite_number(m.group(2))
            if key and len(key) <= 60 and value is not None:
                # Logs often contain progress and a summary; priority is stable.
                metrics.setdefault(key, value)
    for p in sorted(Path(run_dir).rglob("*.json")):
        try:
            obj = json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            continue
        flat = {}
        def walk(x, prefix=""):
            if isinstance(x, dict):
                for k, v in x.items():
                    walk(v, f"{prefix}{k}.")
            elif isinstance(x, (int, float)) and not isinstance(x, bool):
                key = normalize_metric_key(prefix.rstrip("."))
                value = _finite_number(x)
                if key and value is not None:
                    flat.setdefault(key, value)
        walk(obj)
        for k, v in flat.items():
            metrics.setdefault(k, v)
    for p in sorted(Path(run_dir).rglob("*.csv")):
        try:
            rows = rc.read_csv(p)
        except Exception:
            continue
        for row in rows:
            low = {str(k).strip().lower(): v for k, v in row.items() if k is not None}
            metric = low.get("metric") or low.get("name") or low.get("key")
            val = low.get("value") or low.get("result") or low.get("reproduced")
            value = _finite_number(val)
            if metric and value is not None:
                metrics.setdefault(normalize_metric_key(metric), value)
    return metrics


def find_metric(metrics, name):
    """Return an exact or unique suffix match; never pick arbitrary substrings."""
    n = normalize_metric_key(name)
    if n in metrics and _finite_number(metrics[n]) is not None:
        return n, metrics[n]
    matches = []
    for k, v in metrics.items():
        if _finite_number(v) is None:
            continue
        key = normalize_metric_key(k)
        flattened = key.replace(".", "_")
        target_flat = n.replace(".", "_")
        if key == n or flattened == target_flat or key.endswith("." + n) or key.endswith("_" + n):
            matches.append((k, v))
    if len(matches) == 1:
        return matches[0]
    return None, None


def compare(refs, metrics):
    out = []
    for r in refs:
        mk, mv = find_metric(metrics, r["metric"])
        rec = {"metric": r["metric"], "reference": r["value"], "observed": mv,
               "observed_key": mk, "unit": r.get("unit"), "tolerance": r["tolerance"],
               "tolerance_type": r.get("tolerance_type", "relative"), "limit": None,
               "status": "not_reported", "abs_error": None, "rel_error": None,
               "within_tolerance": None, "source": r.get("source"), "page": r.get("page"),
               "paragraph_id": r.get("paragraph_id"), "quote": r.get("quote")}
        if mv is None or _finite_number(mv) is None:
            rec["observed"] = None
            rec["observed_key"] = None
            out.append(rec); continue
        mv = float(mv)
        rec["observed"] = mv
        err = abs(mv - r["value"])
        rel = None if r["value"] == 0 else err / abs(r["value"])
        if rec["tolerance_type"] == "relative":
            limit = float(r["tolerance"]) * abs(r["value"])
        elif rec["tolerance_type"] == "percent":
            limit = float(r["tolerance"]) * abs(r["value"]) / 100.0
        else:
            limit = float(r["tolerance"])
        rec.update({"abs_error": err, "rel_error": rel, "limit": limit, "within_tolerance": err <= limit,
                    "relative_error_defined": rel is not None,
                    "status": "pass" if err <= limit else "fail"})
        out.append(rec)
    return out


ENV_KEYS = ("PYTHONHASHSEED", "OMP_NUM_THREADS", "MKL_NUM_THREADS", "CUDA_VISIBLE_DEVICES", "TZ")


def execution_environment(overrides=None):
    env = os.environ.copy()
    # Recorded defaults describe the child, not whatever the parent inherited.
    env["PYTHONHASHSEED"] = "0"
    env["OMP_NUM_THREADS"] = "1"
    env["MKL_NUM_THREADS"] = "1"
    for k, v in (overrides or {}).items():
        env[str(k)] = str(v)
    return env


def environment_snapshot(run_dir):
    effective = execution_environment()
    env = {
        "python_version": sys.version.split()[0],
        "python_executable": sys.executable,
        "platform": platform.platform(),
        "machine": platform.machine(),
        "processor": platform.processor(),
        "cwd": str(run_dir),
        "cpu_count": os.cpu_count(),
        "env": {k: effective.get(k) for k in ENV_KEYS if k in effective},
        "packages": {},
    }
    try:
        from importlib.metadata import version, PackageNotFoundError
    except Exception:
        version = None
    for name in ("numpy", "scipy", "pandas", "scikit-learn", "matplotlib", "sympy", "torch", "tensorflow", "jax"):
        try:
            env["packages"][name] = version(name) if version else None
        except Exception:
            env["packages"][name] = None
    return env


def run_candidate(spec, input_dir, work_dir, index):
    run_dir = Path(work_dir) / f"run-{index:02d}-{re.sub(r'[^A-Za-z0-9_.-]', '_', spec['id'])[:40]}"
    # A work directory may be reused; prior JSON/CSV files are not new evidence.
    if run_dir.exists():
        if run_dir.is_symlink() or not run_dir.is_dir():
            raise ValueError(f"unsafe candidate run directory: {run_dir}")
        shutil.rmtree(run_dir)
    run_dir.mkdir(parents=True, exist_ok=False)
    cmd = command_for(spec, input_dir, run_dir)
    timeout = spec.get("timeout") if spec.get("timeout") is not None else TIMEOUT_DEFAULT
    rec = {"candidate_id": spec["id"], "command": cmd, "path": spec.get("resolved_path"),
           "status": "not_attempted", "exit_code": None, "duration_s": None,
           "stdout": "", "stderr": "", "metrics": {}, "error": None,
           "timeout_s": timeout, "parameters": spec.get("params") or {}, "note": spec.get("note"),
           "effective_env": {}}
    if not cmd:
        rec["error"] = "no executable path/command"
        return rec
    try:
        if isinstance(timeout, bool) or float(timeout) <= 0 or not math.isfinite(float(timeout)):
            raise ValueError("timeout must be a positive finite number")
    except (TypeError, ValueError) as exc:
        rec["status"] = "failed"
        rec["error"] = str(exc)
        return rec
    env = execution_environment(spec.get("env") or {})
    env["PYTHONPATH"] = str(input_dir) + os.pathsep + str(run_dir) + os.pathsep + env.get("PYTHONPATH", "")
    rec["effective_env"] = {k: env.get(k) for k in ENV_KEYS if k in env}
    t0 = time.time()
    try:
        proc = subprocess.run(cmd, cwd=str(run_dir), env=env, capture_output=True, text=True,
                              encoding="utf-8", errors="replace", timeout=rec["timeout_s"])
        rec["exit_code"] = proc.returncode
        rec["stdout"] = (proc.stdout or "")[-12000:]
        rec["stderr"] = (proc.stderr or "")[-12000:]
        rec["status"] = "ran" if proc.returncode == 0 else "failed"
        if proc.returncode != 0:
            rec["error"] = f"exit code {proc.returncode}"
    except subprocess.TimeoutExpired as exc:
        rec["status"] = "timeout"; rec["error"] = f"timeout after {rec['timeout_s']}s"
        rec["stdout"] = (exc.stdout or "")[-4000:] if isinstance(exc.stdout, str) else ""
        rec["stderr"] = (exc.stderr or "")[-4000:] if isinstance(exc.stderr, str) else ""
    except FileNotFoundError as exc:
        rec["status"] = "failed"; rec["error"] = f"executable not found: {exc}"
    except Exception as exc:
        rec["status"] = "failed"; rec["error"] = f"{type(exc).__name__}: {exc}"
    rec["duration_s"] = round(time.time() - t0, 3)
    rec["metrics"] = parse_metrics(run_dir, rec["stdout"], rec["stderr"])
    if rec["status"] == "ran" and not rec["metrics"]:
        rec["status"] = "ran_no_metrics"
        rec["error"] = "process exited 0 but no metric was parsed"
    return rec


def attribution_for(run, comp, all_runs):
    reasons = []
    if run["status"] in ("failed", "timeout"):
        stderr = (run.get("stderr") or "") + " " + (run.get("error") or "")
        if "ModuleNotFoundError" in stderr or "ImportError" in stderr or "No module named" in stderr:
            reasons.append({"code": "missing_dependency", "detail": stderr.strip()[:300], "confidence": 0.9})
        elif "timeout" in (run.get("error") or "").lower():
            reasons.append({"code": "timeout", "detail": run.get("error"), "confidence": 0.95})
        elif "not found" in stderr.lower() or "No such file" in stderr:
            reasons.append({"code": "missing_file_or_command", "detail": stderr.strip()[:300], "confidence": 0.85})
        else:
            reasons.append({"code": "runtime_error", "detail": stderr.strip()[:300], "confidence": 0.7})
        return reasons
    if run["status"] == "ran_no_metrics":
        reasons.append({"code": "metric_not_reported", "detail": "no JSON/CSV/stdout metric parsed", "confidence": 0.8})
        return reasons
    for c in comp:
        if c["status"] == "not_reported":
            reasons.append({"code": "metric_not_reported", "metric": c["metric"],
                            "detail": "reference metric was not found in candidate output", "confidence": 0.8})
        elif c["status"] == "fail":
            reasons.append({"code": "deviation_beyond_tolerance", "metric": c["metric"],
                            "detail": f"observed={c['observed']} reference={c['reference']} "
                                      f"abs_error={c['abs_error']:.6g} tolerance={c['tolerance']}",
                            "confidence": 0.75})
    if not reasons:
        return []
    # cross-candidate comparison for deviation cases
    fails = [c for c in comp if c["status"] == "fail"]
    if fails:
        other = [r for r in all_runs if r["candidate_id"] != run["candidate_id"] and r["status"] == "ran"]
        if other:
            vals = []
            for r in other:
                _, v = find_metric(r["metrics"], fails[0]["metric"])
                if v is not None:
                    vals.append(v)
            if vals and all(abs(v - fails[0]["observed"]) > 1e-12 for v in vals):
                reasons.append({"code": "implementation_or_parameter_difference",
                                "detail": f"other candidate(s) report {vals} for {fails[0]['metric']}",
                                "confidence": 0.55})
            elif vals:
                reasons.append({"code": "shared_deviation_from_reference",
                                "detail": "candidates agree with each other but not with the reference; check data/reference definition",
                                "confidence": 0.5})
    return reasons


def write_artifacts(result, out_dir):
    out = Path(out_dir)
    rc.dump_json({k: result[k] for k in ("case_id", "sources", "reference_values", "candidates",
                                        "environment", "comparison", "reproducibility", "missing")},
                 out / "reproduction-plan.json")
    rc.dump_json(result["environment"], out / "environment.json")
    log = []
    for r in result["candidates"]:
        log.append(f"=== {r['candidate_id']} | {r['status']} | exit={r['exit_code']} | {r['duration_s']}s ===")
        log.append("command: " + " ".join(r.get("command") or []))
        log.append("parameters: " + json.dumps(r.get("parameters") or {}, ensure_ascii=False, sort_keys=True))
        log.append("effective_env: " + json.dumps(r.get("effective_env") or {}, ensure_ascii=False, sort_keys=True))
        log.append("--- stdout ---"); log.append(r.get("stdout") or "")
        log.append("--- stderr ---"); log.append(r.get("stderr") or "")
        log.append("")
    rc.write_text("\n".join(log), out / "run-log.txt")
    rows = []
    for c in result["comparison"]:
        rows.append({"candidate_id": c["candidate_id"], "metric": c["metric"],
                     "reference": c["reference"], "observed": c["observed"],
                     "abs_error": c["abs_error"], "rel_error": c["rel_error"],
                     "tolerance": c["tolerance"], "tolerance_type": c["tolerance_type"],
                     "limit": c.get("limit"), "status": c["status"],
                      "within_tolerance": c.get("within_tolerance"),
                     "source": c.get("source"), "page": c.get("page")})
    fields = ["candidate_id", "metric", "reference", "observed", "abs_error", "rel_error",
              "tolerance", "tolerance_type", "limit", "status", "within_tolerance", "source", "page"]
    rc.write_csv(rows, out / "comparison.csv", fields)
    rc.write_csv(rows, out / "results.csv", fields[:-2])
    att = ["# Attribution", ""]
    for c in result["candidates"]:
        att.append(f"## {c['candidate_id']} — {c['status']}")
        if not c.get("attribution"):
            att.append("- No deviation: the candidate met every supplied tolerance.")
        for a in c.get("attribution") or []:
            att.append(f"- **{a['code']}**: {a.get('detail')} (confidence {a.get('confidence')})")
        att.append("")
    rc.write_text("\n".join(att), out / "attribution.md")
    rep = ["# Reproduction report", "", result["summary"], "", "## Materials", ""]
    for s in result["sources"]:
        rep.append(f"- `{s['path']}` — {s['status']} — {s.get('note') or ''}")
    rep += ["", "## Reference values", ""]
    for r in result["reference_values"]:
        rep.append(f"- {r['metric']} = {r['value']} (tolerance {r['tolerance']} {r['tolerance_type']}; {r.get('source') or 'case'})")
    rep += ["", "## Runs", ""]
    for c in result["candidates"]:
        rep.append(f"### {c['candidate_id']}")
        rep.append(f"- command: `{' '.join(c.get('command') or [])}`")
        rep.append(f"- status: {c['status']}, exit: {c['exit_code']}, duration: {c['duration_s']}s")
        rep.append(f"- parameters: `{json.dumps(c.get('parameters') or {}, ensure_ascii=False, sort_keys=True)}`")
        rep.append(f"- effective environment: `{json.dumps(c.get('effective_env') or {}, ensure_ascii=False, sort_keys=True)}`")
        for a in c.get("attribution") or []:
            rep.append(f"- attribution: **{a['code']}** — {a.get('detail')}")
        rep.append("")
    rep += ["## Comparisons", "", "| Candidate | Metric | Reference | Observed | Abs. error | Limit | Status |",
            "|---|---|---:|---:|---:|---:|---|"]
    for c in result["comparison"]:
        rep.append(f"| {c['candidate_id']} | {c['metric']} | {c['reference']} | {c['observed']} | "
                   f"{c['abs_error']} | {c.get('limit')} | {c['status']} |")
    rep.append("")
    rep += ["## Reproducibility", "", f"- classification: **{result['reproducibility']['classification']}**",
            f"- reason: {result['reproducibility']['reason']}", "", "## Limits", ""]
    for u in result.get("uncertainty") or []:
        rep.append(f"- {u}")
    rc.write_text("\n".join(rep) + "\n", out / "report.md")
    return ["reproduction-plan.json", "environment.json", "run-log.txt", "comparison.csv",
            "results.csv", "attribution.md", "report.md"]


def main(argv=None):
    global TIMEOUT_DEFAULT
    ap = argparse.ArgumentParser(description="Run candidate numerical methods and compare with paper values.")
    ap.add_argument("--input", default="/input")
    ap.add_argument("--out", default="/app/output")
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--task", default="")
    ap.add_argument("--timeout", type=int, default=TIMEOUT_DEFAULT)
    args = ap.parse_args(argv)
    rc.ensure_utf8_stdout()
    input_dir, out_dir, work_dir = Path(args.input).resolve(), Path(args.out).resolve(), Path(args.work).resolve()
    explicit = None
    if input_dir.is_file() and input_dir.suffix.lower() == ".json":
        explicit = input_dir; input_dir = input_dir.parent
    out_dir.mkdir(parents=True, exist_ok=True); work_dir.mkdir(parents=True, exist_ok=True)
    case, case_path = (rc.load_json(explicit, {}) or {}, explicit) if explicit else rc.find_case(input_dir)
    TIMEOUT_DEFAULT = int(case.get("timeout") or args.timeout)
    builder = rc.ResultBuilder(rc.case_id_of(case), CHALLENGE_ID, case.get("output_contract"), out_dir)
    builder.add_change("start", f"numerical reproduction {VERSION}")
    if case_path:
        builder.add_source(case_path, "ok", "case")

    specs = candidate_specs(case, input_dir)
    refs = reference_values(case, input_dir)
    for spec in specs:
        p = materialize(spec, input_dir, work_dir)
        if p:
            builder.add_source(str(p), "ok", "candidate")
    env = environment_snapshot(work_dir)
    runs = [run_candidate(spec, input_dir, work_dir, i) for i, spec in enumerate(specs, 1)]
    comparison = []
    reported_refs = [dict(r) for r in refs]
    seen_refs = {json.dumps(r, sort_keys=True, ensure_ascii=False, default=str) for r in reported_refs}
    for spec, run in zip(specs, runs):
        run_refs = ([dict(r) for r in refs] if not spec.get("reference")
                    else merge_reference_sets(refs, spec["reference"], case))
        run["reference_values"] = run_refs
        for r in run_refs:
            fingerprint = json.dumps(r, sort_keys=True, ensure_ascii=False, default=str)
            if fingerprint not in seen_refs:
                reported_refs.append(dict(r))
                seen_refs.add(fingerprint)
        # Output printed by a crashed/timed-out process is diagnostic, not a pass.
        comp = compare(run_refs, run["metrics"] if run["status"] == "ran" else {})
        for c in comp:
            c["candidate_id"] = run["candidate_id"]
            c["reference"] = float(c["reference"])
        comparison.extend(comp)
        run["comparison"] = comp
        run["attribution"] = attribution_for(run, comp, runs)

    all_pass = (bool(reported_refs) and bool(runs) and bool(comparison)
                and all(r["status"] == "ran" for r in runs)
                and all(c["status"] == "pass" for c in comparison))
    any_pass = any(c["status"] == "pass" for c in comparison)
    ran = any(r["status"] in ("ran", "ran_no_metrics") for r in runs)
    if not specs:
        classification = "not_attempted"
        reason = "No candidate implementation was supplied; original code/data are missing."
        status = "partial"
    elif not reported_refs:
        classification = "not_attempted"
        reason = "No paper reference value was supplied; the candidates ran but there is nothing to compare."
        status = "partial"
    elif all_pass:
        classification = "reproduced"
        reason = "Every supplied reference metric is within the pre-declared tolerance."
        status = "ok"
    elif any_pass:
        classification = "partially_reproduced"
        reason = "At least one metric is within tolerance and at least one is not."
        status = "partial"
    elif ran:
        classification = "not_reproduced"
        reason = "Candidates ran but no supplied reference metric is within tolerance."
        status = "partial"
    else:
        classification = "not_attempted"
        reason = "No candidate ran successfully."
        status = "partial"

    summary = (f"{len(runs)} candidate(s); {len(reported_refs)} reference metric(s); "
               f"{sum(1 for c in comparison if c['status'] == 'pass')} pass, "
               f"{sum(1 for c in comparison if c['status'] == 'fail')} fail, "
               f"{sum(1 for c in comparison if c['status'] == 'not_reported')} not reported. "
               f"Classification: {classification}.")
    if not specs:
        builder.add_missing("candidate numerical implementation")
        builder.add_missing("original repository / commit")
    if not reported_refs:
        builder.add_missing("paper reference values with tolerance")
    if not any(c["status"] == "pass" for c in comparison) and comparison:
        builder.add_uncertainty("no supplied reference metric matched within tolerance")
    for r in runs:
        if r["status"] in ("failed", "timeout"):
            builder.add_uncertainty(f"candidate {r['candidate_id']} {r['status']}: {r.get('error')}")
        if r["status"] == "ran_no_metrics":
            builder.add_uncertainty(f"candidate {r['candidate_id']} ran but produced no parseable metric")
    builder.add_uncertainty("Candidate scripts are organizer/synthetic trials, not necessarily the original authors' code or physics")
    builder.add_uncertainty("Environment is recorded but not containerized; exact reproduction may require the original dependency lockfile")
    if re.search(r"PMLB|full dataset|original data", rc.task_text(input_dir) or "", re.I):
        builder.add_missing("full original dataset / PMLB reproduction (not supplied)")
    builder.result.update({
        "status": status, "summary": summary,
        "reference_values": reported_refs, "reference_count": len(reported_refs),
        "candidates": runs, "candidate_count": len(runs),
        "comparison": comparison,
        "environment": env,
        "reproducibility": {"classification": classification, "reason": reason,
                            "all_pass": all_pass, "any_pass": any_pass,
                            "tolerance_scope": "pre-declared per metric; no post-hoc tuning"},
        "counts": {"candidates": len(runs), "reference_values": len(reported_refs),
                   "comparisons": len(comparison),
                   "pass": sum(1 for c in comparison if c["status"] == "pass"),
                   "fail": sum(1 for c in comparison if c["status"] == "fail"),
                   "not_reported": sum(1 for c in comparison if c["status"] == "not_reported")},
        "task_notes": rc.task_text(input_dir)[:1500] if rc.task_text(input_dir) else None,
    })
    for c in comparison:
        if c.get("source"):
            builder.add_evidence(f"{c['candidate_id']} / {c['metric']}", c["source"],
                                 f"page={c.get('page')}; paragraph={c.get('paragraph_id')}",
                                 quote=(c.get("quote") or f"reference {c['reference']}")[:300])
    for r in runs:
        if r.get("path"):
            builder.add_evidence(f"candidate {r['candidate_id']}", r["path"], f"exit={r['exit_code']}",
                                 quote=(r.get("command") or [""])[0])
    rc.apply_contract(builder, case.get("output_contract"), CONTRACT_ALIASES)
    builder.add_change("run_complete", f"{len(runs)} candidates, {len(comparison)} comparisons")
    rc.dump_json(builder.result, out_dir / "result.json")
    for name in write_artifacts(builder.result, out_dir):
        builder.add_artifact(name, "reproduction")
    rc.dump_json(builder.result, out_dir / "result.json")
    print(f"{status.upper()} -> {out_dir / 'result.json'} ({len(runs)} candidates, {classification})")
    return 0


CONTRACT_ALIASES = {
    "reproduction": "reproducibility", "reproducibility": "reproducibility",
    "candidates": "candidates", "runs": "candidates", "comparison": "comparison",
    "results": "comparison", "environment": "environment", "reference_values": "reference_values",
    "references": "reference_values", "attribution": "candidates",
}


if __name__ == "__main__":
    sys.exit(main())
