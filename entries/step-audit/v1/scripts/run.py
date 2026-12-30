#!/usr/bin/env python3
"""Multistep scientific data analysis Agent Skill.

Executes an explicit DAG: ingest -> clean -> analyse -> visualise -> report.
Each step writes an intermediate artifact and every node records the SHA-256 of
its inputs and outputs. Every number in the report is a claim in
`claim_ledger.json`; each claim carries one or more locator checks
(artifact + locator + value + unit + text token) that are re-resolved against the
artifacts before the claim may enter the report. If a step cannot be supported by
the data, it is marked skipped/blocked and the report says so instead of
inventing a result.
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import platform
import re
import sys
import time
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as C  # noqa: E402
import audit as A  # noqa: E402

CHALLENGE_ID = "agent-6aefb2fd"
SEED = 20261212
VERSION = "1.2.0"

try:
    import numpy as np  # type: ignore
    HAVE_NUMPY = True
except Exception:
    np = None
    HAVE_NUMPY = False
try:
    from scipy import stats as st  # type: ignore
    HAVE_SCIPY = True
except Exception:
    st = None
    HAVE_SCIPY = False
try:
    import matplotlib  # type: ignore
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt  # type: ignore
    HAVE_MPL = True
except Exception:
    plt = None
    HAVE_MPL = False

PALETTE = ["#0072B2", "#D55E00", "#009E73", "#CC79A7", "#E69F00", "#56B4E9"]
ALPHA = 0.05


def norm(name):
    return re.sub(r"[^a-z0-9]+", "_", str(name).lower()).strip("_")


def clean_num(values):
    out = []
    for v in values:
        p = C.parse_cell(v)
        if p["value"] is not None and math.isfinite(float(p["value"])):
            out.append(float(p["value"]))
    return out


def mean(v):
    return sum(v) / len(v) if v else None


def sd(v):
    if len(v) < 2:
        return None
    m = mean(v)
    return math.sqrt(sum((x - m) ** 2 for x in v) / (len(v) - 1))


def quantile(v, q):
    v = sorted(v)
    if not v:
        return None
    pos = (len(v) - 1) * q
    lo, hi = math.floor(pos), math.ceil(pos)
    return v[lo] + (v[hi] - v[lo]) * (pos - lo)


def welch_t(a, b):
    na, nb = len(a), len(b)
    ma, mb = mean(a), mean(b)
    va, vb = sd(a) ** 2, sd(b) ** 2
    se = math.sqrt(va / na + vb / nb)
    if se == 0:
        return {"ok": False, "reason": "zero standard error"}
    t = (ma - mb) / se
    df = (va / na + vb / nb) ** 2 / ((va / na) ** 2 / (na - 1) + (vb / nb) ** 2 / (nb - 1))
    p = 2 * float(st.t.sf(abs(t), df))
    crit = float(st.t.ppf(0.975, df))
    d = (ma - mb) / math.sqrt(((na - 1) * va + (nb - 1) * vb) / (na + nb - 2)) if va + vb > 0 else None
    return {"ok": True, "method": "Welch t-test", "statistic": t, "df": df, "p": p,
            "mean_a": ma, "mean_b": mb, "mean_diff": ma - mb, "n_a": na, "n_b": nb,
            "ci_level": 95, "ci": [ma - mb - crit * se, ma - mb + crit * se], "cohens_d": d}


def mann_whitney(a, b):
    res = st.mannwhitneyu(a, b, alternative="two-sided")
    r = 2 * float(res.statistic) / (len(a) * len(b)) - 1
    return {"ok": True, "method": "Mann-Whitney U", "statistic": float(res.statistic),
            "p": float(res.pvalue), "rank_biserial": r, "n_a": len(a), "n_b": len(b),
            "median_diff": quantile(a, 0.5) - quantile(b, 0.5)}


def welch_anova(groups):
    res = C.welch_anova(groups)
    if not res.get("ok"):
        return res
    allv = [v for g in groups for v in g]
    grand = mean(allv)
    ss_b = sum(len(g) * (mean(g) - grand) ** 2 for g in groups)
    ss_t = sum((v - grand) ** 2 for v in allv)
    res["eta_squared"] = ss_b / ss_t if ss_t else None
    res["statistic"] = res.get("F")
    res["df"] = res.get("df2")
    return res


def kruskal(groups):
    res = st.kruskal(*groups)
    allv = [v for g in groups for v in g]
    k, n = len(groups), len(allv)
    return {"ok": True, "method": "Kruskal-Wallis", "statistic": float(res.statistic),
            "df": k - 1, "p": float(res.pvalue),
            "epsilon_squared": (float(res.statistic) - k + 1) / (n - k) if n > k else None}


def shapiro(vals):
    if len(vals) < 3:
        return {"p": None, "normal": False, "note": "n<3"}
    try:
        p = float(st.shapiro(vals).pvalue)
        return {"p": p, "normal": p > ALPHA}
    except Exception as exc:
        return {"p": None, "normal": False, "note": str(exc)}


def choose_columns(table, case, task_text="", overrides=None):
    """Pick the primary outcome and group column with a recorded provenance.

    Priority: CLI override > explicit plan in case.json > task text mention >
    deterministic name/structure heuristics. Every choice records where it came
    from in ``selection`` so the report can state whether the plan was explicit.
    """
    overrides = overrides or {}
    plan = C.deep_find(case, ["analysis_plan", "pipeline_plan", "plan"]) or {}
    if not isinstance(plan, dict):
        plan = {}
    explicit_out = overrides.get("outcome") or plan.get("outcome") or C.deep_find(
        case, ["outcome", "dependent_variable", "response", "endpoint"])
    explicit_group = overrides.get("group") or plan.get("group") or C.deep_find(
        case, ["group", "factor", "treatment", "condition", "arm"])

    def match(name):
        if not isinstance(name, str):
            return None
        for c in table.columns:
            if c == name or norm(c) == norm(name):
                return c
        # allow an explicit plan name without the header unit, e.g. "response"
        # to match a column "response_mg_L" whose unit is parsed separately
        for c in table.columns:
            if norm(C.split_unit_from_name(c)[0]) == norm(name):
                return c
        return None

    outcome, group = match(explicit_out), match(explicit_group)
    outcome_src = "explicit_plan" if outcome else None
    group_src = "explicit_plan" if group else None
    if overrides.get("outcome") and not outcome:
        outcome_src = "override_unmatched"
    if overrides.get("group") and not group:
        group_src = "override_unmatched"
    prof = {c: C.infer_type(table.texts(c)) for c in table.columns}
    numeric = [c for c in table.columns if prof[c]["inferred_type"] == "number" and not norm(c).endswith("_id")]
    cats = [c for c in table.columns if prof[c]["inferred_type"] in {"categorical", "text"}
            and 1 < prof[c]["unique"] < max(2, int(0.8 * max(1, len(table))))
            and norm(c) not in {"subject", "subject_id", "participant", "participant_id",
                                "patient", "patient_id", "sample", "sample_id"}
            and not norm(c).endswith("_id")]
    # integer-coded class columns (e.g. UCI wine `class` = 1/2/3) are numeric by type
    coded = [c for c in numeric
             if C.is_group_like_name(c) and C.integer_coded(table.texts(c))]
    from_task: dict = {}
    if (outcome is None or group is None) and task_text:
        from_task = C.task_plan_from_text(table.columns, prof, task_text)
        if outcome is None and from_task.get("outcome"):
            outcome = from_task["outcome"]
            outcome_src = "task_text"
        if group is None and from_task.get("group"):
            group = from_task["group"]
            group_src = "task_text"
    if not group:
        preferred = [c for c in cats if norm(c) in {"group", "treatment", "condition", "arm",
                                                    "cohort", "class", "species", "category"}]
        if preferred:
            group, group_src = preferred[0], "heuristic_categorical"
        elif cats:
            group, group_src = cats[0], "heuristic_categorical"
        elif coded:
            group, group_src = coded[0], "heuristic_integer_code"
    if not outcome:
        candidates = [c for c in numeric if c != group]
        hinted = [c for c in candidates if C.is_outcome_like_name(c)]
        if hinted:
            outcome, outcome_src = hinted[0], "heuristic_name"
        elif candidates:
            outcome, outcome_src = candidates[0], "heuristic_first_numeric"
    timecol = next((c for c in table.columns if norm(c) in {"time", "time_h", "timepoint", "day", "date"} or
                    prof[c]["inferred_type"] == "date"), None)
    selection = {"outcome_source": outcome_src, "group_source": group_src,
                 "task_outcome": from_task.get("outcome"), "task_group": from_task.get("group"),
                 "task_snippet": from_task.get("task_snippet", "") if from_task else "",
                 "overrides": {k: v for k, v in overrides.items() if v}}
    return {"outcome": outcome, "group": group, "time": timecol, "numeric": numeric,
            "categorical": cats, "coded": coded, "explicit": bool(explicit_out or explicit_group),
            "selection": selection}


def ref_file(path, base_dir):
    p = Path(path)
    if not p.is_absolute():
        cand = Path(base_dir) / p
        p = cand if cand.exists() else p
    if p.exists() and p.is_file():
        return {"path": str(path).replace("\\", "/"), "sha256": C.sha256_file(p),
                "bytes": p.stat().st_size, "exists": True}
    return {"path": str(path).replace("\\", "/"), "sha256": None, "bytes": None, "exists": False}


def stamp_node_hashes(nodes, out_dir, input_dir):
    """Attach SHA-256 / byte size of every node input and output for lineage checks."""
    for n, rec in enumerate(nodes):
        rec["order"] = n
        rec["input_files"] = [ref_file(x, out_dir) if (Path(out_dir) / x).exists() else ref_file(x, input_dir)
                              for x in rec.get("inputs", [])]
        rec["output_files"] = [ref_file(x, out_dir) for x in rec.get("outputs", [])]
    return nodes


class Pipeline:
    def __init__(self, out_dir: Path, seed: int):
        self.out = out_dir
        self.seed = seed
        self.started = time.time()
        self.nodes = []
        self.claims: list[dict] = []
        self.claim_n = 0
        self.unsupported: list[dict] = []

    def node(self, step_id, status, depends_on, inputs, outputs, detail="", error=None, started=None):
        rec = {"id": step_id, "status": status, "depends_on": depends_on,
               "inputs": inputs, "outputs": outputs, "detail": detail,
               "started_at": datetime.utcfromtimestamp(started).isoformat() + "Z" if started else None,
               "duration_s": round(time.time() - started, 4) if started else None}
        if error:
            rec["error"] = str(error)
        self.nodes.append(rec)
        return rec

    @staticmethod
    def chk(artifact, locator, value, sig=4, unit=None, token=None):
        """Build one locator check: artifact + dot locator + exact value + text token."""
        numeric = isinstance(value, (int, float)) and not isinstance(value, bool)
        if token is None and numeric:
            token = C.fmt_num(value, sig)
        return {"artifact": artifact, "locator": locator, "value": value, "unit": unit,
                "sig": sig, "token": token}

    def claim(self, section, text, value, unit, source, locator, method, uncertainty=None, checks=None):
        self.claim_n += 1
        cid = f"C{self.claim_n:03d}"
        if checks is None:
            checks = [self.chk(source, locator, value, unit=unit)]
        rec = {"claim_id": cid, "section": section, "text": text,
               "value": value, "unit": unit, "source": source, "locator": locator,
               "method": method, "status": "pending", "uncertainty": uncertainty,
               "checks": checks, "report_line": f"- {text} [{cid}]"}
        self.claims.append(rec)
        return rec

    def resolve(self, artifact, locator):
        p = self.out / str(artifact)
        if not p.exists():
            raise FileNotFoundError(f"source missing: {artifact}")
        if p.suffix == ".json":
            val = C.read_json(p)
            for part in str(locator).split("."):
                if part == "":
                    continue
                val = val[int(part)] if isinstance(val, list) else val[part]
            return val
        if p.suffix == ".csv":
            with open(p, "r", encoding="utf-8", newline="") as fh:
                reader = csv.DictReader(fh)
                rows = list(reader)
            key = str(locator)
            if key == "rows":
                return len(rows)
            if key == "n_columns":
                return len(reader.fieldnames or [])
            if key.startswith("row:"):
                _, idx, col = key.split(":", 2)
                return rows[int(idx)].get(col)
            raise KeyError(f"unsupported csv locator: {locator}")
        raise KeyError(f"unsupported artifact type: {artifact}")

    def verify_claims(self):
        for c in self.claims:
            results = []
            all_ok = True
            for chk in c.get("checks") or []:
                art = chk.get("artifact") or c["source"]
                loc = chk.get("locator")
                item = {"artifact": art, "locator": loc, "expected": chk.get("value"),
                        "unit": chk.get("unit"), "text_token": chk.get("token"),
                        "resolved": None, "ok": False, "detail": ""}
                try:
                    val = self.resolve(art, loc)
                    item["resolved"] = val if isinstance(val, (int, float, str, bool, type(None))) else str(val)
                    v = chk.get("value")
                    if v is None:
                        ok = val is not None
                        if not ok:
                            item["detail"] = "explanatory locator resolved to null"
                    elif isinstance(v, bool) or isinstance(val, bool):
                        ok = str(val) == str(v)
                    elif isinstance(v, (int, float)) and isinstance(val, (int, float)):
                        ok = abs(float(val) - float(v)) <= max(1e-9, abs(float(v)) * 1e-9)
                    else:
                        ok = str(val) == str(v)
                    if ok and isinstance(v, float) and not isinstance(v, bool) and chk.get("token") is not None:
                        expect_tok = C.fmt_num(v, chk.get("sig", 4))
                        if expect_tok != chk["token"]:
                            ok = False
                            item["detail"] = f"text token {chk['token']!r} != formatted value {expect_tok!r}"
                    if ok:
                        item["ok"] = True
                    elif not item["detail"]:
                        item["detail"] = f"value mismatch: artifact={val!r} check={v!r}"
                except Exception as exc:
                    item["detail"] = f"locator failed: {exc}"
                results.append(item)
                all_ok = all_ok and item["ok"]
            c["check_results"] = results
            c["status"] = "supported" if all_ok else "unsupported"
            if all_ok:
                c["verification"] = f"{len(results)}/{len(results)} locator checks resolved"
            else:
                bad = [r for r in results if not r["ok"]]
                c["verification"] = "; ".join(f"{r['artifact']}#{r['locator']}: {r['detail']}" for r in bad)[:500]
                self.unsupported.append(c)

    def render_report(self, title, limits, plan):
        lines = [f"# {title}", "",
                 f"Case `{plan['case_id']}`.", ""]
        for section in ["Data", "Cleaning", "Analysis", "Anomalies", "Figure", "Limitations"]:
            items = [c for c in self.claims if c["section"] == section and c["status"] == "supported"]
            if not items:
                continue
            lines += [f"## {section}", ""]
            for c in items:
                lines.append(c["report_line"])
            lines.append("")
        if self.unsupported:
            lines += ["## Unsupported or unverified statements", ""]
            for c in self.unsupported:
                lines.append(f"- `{c['claim_id']}` was withheld: {c.get('verification', 'not verified')}. No value is reported.")
            lines.append("")
        if limits:
            lines += ["## Explicit limits", ""] + [f"- (limit) {x}" for x in limits] + [""]
        return "\n".join(lines)


def load_tables(input_dir, case, rb):
    explicit: list[Path] = []
    for ref in C.paths_from_case(case):
        p = C.resolve_path(ref, input_dir)
        if p and p.suffix.lower() in C.DATA_SUFFIXES and p not in explicit:
            explicit.append(p)

    def read_some(files):
        tables = []
        for f in files:
            got = C.read_tables(f)
            for t in got:
                if t.columns:
                    tables.append((f, t))
            if got:
                rb.add_source(f)
        return tables

    # when the case names readable data files, analyse only those; otherwise (or when
    # the named files yield no table) scan the input directory.
    tables = read_some(explicit) if explicit else []
    if not tables:
        extra = [f for f in C.discover_files(input_dir, case, C.DATA_SUFFIXES) if f not in explicit]
        tables = read_some(extra)
    return tables


def known_contract_map():
    return {
        "pipeline": "pipeline", "claim_ledger": "claim_ledger", "ledger": "claim_ledger",
        "counts": "counts", "analysis": "analysis", "test": "test", "figure": "figure",
        "report": "summary", "summary": "summary", "report_md": "summary", "report_text": "summary",
        "manifest": "manifest", "run_manifest": "manifest", "ingest": "ingest",
        "clean_summary": "clean_summary", "clean": "clean_summary", "cleaning": "clean_summary",
        "cleaned_data": "cleaned_data", "cleaned": "cleaned_data", "cleaned_table": "cleaned_data",
        "cleaned_csv": "cleaned_data", "cleaned_path": "cleaned_data",
        "missing": "missing", "anomalies": "anomalies", "uncertainty": "uncertainty",
        "evidence": "evidence", "sources": "sources", "artifacts": "artifacts",
        "contract_checklist": "contract_checklist", "audit_report": "audit_report",
        "audit": "audit", "validation": "validation", "change_records": "change_records",
    }


def finalize_contract(rb, status, summary_text):
    """Apply the output contract, run the field self-check, and set the final status."""
    known = known_contract_map()
    rb.finish(status, summary_text)  # summary must be populated before contract mapping
    for _ in range(3):
        rb.apply_contract(known)
        rb.data["contract_checklist"] = C.check_contract(rb.data.get("output_contract"), rb.data)
    checklist = rb.data["contract_checklist"]
    if checklist["summary"]["failed"] and status == "ok":
        rb.data["status"] = "partial"
    if checklist["summary"]["failed"]:
        rb.data["uncertainty"].append(
            "output_contract fields not satisfied: " + ", ".join(checklist["summary"]["failed_fields"]))
    if checklist["summary"]["empty"]:
        rb.data["uncertainty"].append(
            "output_contract fields present but empty: " + ", ".join(
                e["field"] for e in checklist["entries"] if e["empty"]))
    return checklist


def run(args) -> int:
    out_dir = C.ensure_dir(args.out)
    input_path = Path(args.input)
    input_dir = Path(args.input_dir) if args.input_dir else (input_path.parent if input_path.exists() else Path("/input"))
    case, err = C.load_case(args.input)
    rb = C.ResultBuilder(case, CHALLENGE_ID, out_dir, input_dir)
    if err:
        rb.data["uncertainty"].append(err)
        rb.finish("error", f"Cannot read input: {err}")
        rb.apply_contract({})
        rb.write()
        return 2
    task = C.load_task(args.task)
    rb.add_source(args.input)
    if args.task and Path(args.task).exists():
        rb.add_source(args.task)
    plan_meta = {"case_id": rb.data["case_id"]}
    P = Pipeline(out_dir, args.seed)
    intermediate = C.ensure_dir(out_dir / "intermediate")
    limits = []

    # ---------------- ingest ----------------
    t0 = time.time()
    tables = load_tables(input_dir, case, rb)
    if not tables:
        P.node("ingest", "failed", [], [], [], "no readable table")
        P.claim("Data", "No readable tabular input was found; no analysis was run.", None, None,
                "intermediate/00_ingest.json", "tables", "file discovery")
        C.write_json(intermediate / "00_ingest.json", {"tables": [], "status": "empty"})
        P.verify_claims()
        sup = sum(1 for c in P.claims if c["status"] == "supported")
        stamp_node_hashes(P.nodes, out_dir, input_dir)
        pipeline = {"nodes": P.nodes, "edges": [], "seed": P.seed,
                    "status": "partial" if sup < len(P.claims) else "ok"}
        C.write_json(out_dir / "pipeline.json", pipeline)
        C.write_json(out_dir / "claim_ledger.json", {"claims": P.claims, "unsupported": P.unsupported,
                                                     "supported": sup, "total": len(P.claims)})
        C.write_text(out_dir / "report.md", P.render_report("Multistep analysis report", ["No input data."], plan_meta))
        manifest = {"seed": args.seed, "python": sys.version.split()[0], "platform": platform.platform(),
                    "versions": {"numpy": getattr(np, "__version__", None) if HAVE_NUMPY else None,
                                 "scipy": getattr(st, "__version__", None) if HAVE_SCIPY else None,
                                 "matplotlib": getattr(matplotlib, "__version__", None) if HAVE_MPL else None,
                                 "skill": VERSION},
                    "inputs": [{"path": s["path"], "sha256": s["sha256"]} for s in rb.data["sources"]],
                    "node_status": {n["id"]: n["status"] for n in P.nodes},
                    "started_at": datetime.utcfromtimestamp(P.started).isoformat() + "Z",
                    "duration_s": round(time.time() - P.started, 3),
                    "command": {"input": str(args.input), "out": str(args.out), "stage": args.stage},
                    "caveats": ["No readable tabular input."]}
        C.write_json(out_dir / "run_manifest.json", manifest)
        rb.data["pipeline"] = pipeline
        rb.data["claim_ledger"] = {"claims": P.claims, "unsupported": P.unsupported,
                                   "supported": sup, "total": len(P.claims)}
        rb.data["counts"] = {"input_rows": 0, "rows_after_dedup": 0, "duplicates_removed": 0,
                             "complete_outcome_rows": 0, "missing_outcome_rows": 0,
                             "outliers_flagged": 0, "steps": len(P.nodes), "steps_completed": 0,
                             "steps_skipped": 0, "steps_blocked": 0,
                             "claims_total": len(P.claims), "claims_supported": sup,
                             "locator_checks": sum(len(c.get("checks") or []) for c in P.claims)}
        rb.data["manifest"] = manifest
        rb.data["summary"] = "No readable tabular input; 0 rows analysed."
        rb.data["missing"] = [{"kind": "missing_table", "detail": "no readable tabular input found",
                               "artifact": "intermediate/00_ingest.json", "locator": "status"}]
        rb.data["anomalies"] = [{"kind": "step_failed", "step": "ingest", "detail": "no readable table",
                                 "artifact": "pipeline.json", "locator": "nodes.0.status"}]
        rb.data["uncertainty"] = ["No readable tabular input was found; no analysis was run."]
        rb.data["evidence"] = [{"claim_id": c["claim_id"], "claim": c["text"], "quote": c["text"],
                                "source": c["source"], "locator": c["locator"],
                                "checks": [{"artifact": x.get("artifact"), "locator": x.get("locator"),
                                            "value": x.get("value"), "unit": x.get("unit")}
                                           for x in c.get("checks") or []]}
                               for c in P.claims if c["status"] == "supported"]
        rb.data["cleaned_data"] = None
        rb.data["test"] = {}
        rb.data["audit_report"] = "audit_report.json"
        rb.data["audit"] = {"ok": True, "challenge_id": CHALLENGE_ID, "checks_total": 0,
                            "checks_failed": 0, "warnings_total": 0, "errors": [], "warnings": [],
                            "status": "provisional"}
        checklist = finalize_contract(rb, "empty", "No readable tabular input; 0 rows analysed.")
        C.write_json(out_dir / "contract_checklist.json", checklist)
        rb.add_artifact(out_dir / "contract_checklist.json", "report")
        rb.write()
        audit_report = A.audit_outputs(out_dir / "result.json", out_dir, input_dir)
        C.write_json(out_dir / "audit_report.json", audit_report)
        rb.data["audit"] = audit_report["summary"]
        for _ in range(3):
            rb.apply_contract(known_contract_map())
            rb.data["contract_checklist"] = C.check_contract(rb.data.get("output_contract"), rb.data)
        rb.write()
        return 0

    def table_rank(item):
        t = item[1]
        generic = all(re.match(r"^(col_\d+|\d+(\.\d+)?)$", str(c)) for c in t.columns) if t.columns else True
        return (len(t), 0 if generic else 1, len(t.columns))

    source_file, table = max(tables, key=table_rank)
    units_table = C.column_units(table.columns)
    col_profile = []
    for c in table.columns:
        prof_c = C.infer_type(table.texts(c))
        col_profile.append({"column": c, "inferred_type": prof_c["inferred_type"],
                            "missing": prof_c["missing"], "censored": prof_c["censored"],
                            "unique": prof_c["unique"], "numeric_rate": prof_c["numeric_rate"]})
    ingest = {"source": C.rel_to(source_file, input_dir), "table": table.name,
              "source_sha256": C.sha256_file(source_file), "source_bytes": source_file.stat().st_size,
              "rows": len(table), "columns": table.columns, "n_columns": len(table.columns),
              "column_profile": col_profile, "unit_table": units_table, "reader_notes": table.notes,
              "candidate_tables": [{"source": C.rel_to(f, input_dir), "table": t.name, "rows": len(t),
                                    "columns": len(t.columns)} for f, t in tables],
              "selected_rule": "largest table by row count; ties prefer non-generic column names"}
    a_ing = "intermediate/00_ingest.json"
    C.write_json(intermediate / "00_ingest.json", ingest)
    P.node("ingest", "completed", [], [ingest["source"]], [a_ing],
           f"{len(table)} rows x {len(table.columns)} columns", started=t0)
    c_rows = P.chk(a_ing, "rows", len(table))
    c_cols = P.chk(a_ing, "n_columns", len(table.columns))
    P.claim("Data", f"The input table contains {c_rows['token']} rows and {c_cols['token']} columns.",
            len(table), "rows", a_ing, "rows", "direct count", checks=[c_rows, c_cols])
    P.claim("Data", f"The analysed file is `{ingest['source']}` (table `{table.name}`).",
            ingest["source"], None, a_ing, "source", "file discovery")

    # ---------------- clean ----------------
    t0 = time.time()
    seen = set()
    kept = []
    dup = 0
    for row in table.rows:
        key = tuple(str(row.get(c)).strip().lower() for c in table.columns)
        if key in seen:
            dup += 1
            continue
        seen.add(key)
        rec = dict(row)
        rec["__source_row"] = row.get("__row__", row.get("__source_row"))
        kept.append(rec)
    clean_table = C.Table(table.name, table.columns, kept, table.source, table.sheet, table.notes)
    cols = choose_columns(clean_table, case, task,
                          {"outcome": getattr(args, "outcome", None), "group": getattr(args, "group", None)})
    outcome, group = cols["outcome"], cols["group"]
    unit_idx = next((i for i, u in enumerate(units_table) if u["column"] == outcome), None) if outcome else None
    outcome_unit = units_table[unit_idx]["unit"] if unit_idx is not None else None
    outcome_unit_status = units_table[unit_idx]["status"] if unit_idx is not None else None
    complete = 0
    missing_outcome = 0
    miss_kinds: dict[str, int] = {}
    out_pairs: list[tuple] = []
    if outcome:
        for row in clean_table.rows:
            p = C.parse_cell(row.get(outcome))
            if p["value"] is None:
                missing_outcome += 1
                kind = p.get("missing_kind") or "missing"
                miss_kinds[kind] = miss_kinds.get(kind, 0) + 1
            else:
                complete += 1
                out_pairs.append((row.get("__source_row"), float(p["value"])))
    outliers = C.robust_outliers(out_pairs)
    C.write_csv(intermediate / "01_cleaned.csv", clean_table.rows, ["__source_row"] + clean_table.columns)
    clean_summary = {"input_rows": len(table), "duplicate_rows_removed": dup,
                     "rows_after_dedup": len(kept), "outcome": outcome, "group": group,
                     "selection": cols["selection"],
                     "outcome_unit": outcome_unit, "outcome_unit_status": outcome_unit_status,
                     "complete_outcome_rows": complete, "missing_outcome_rows": missing_outcome,
                     "missing_outcome_kinds": miss_kinds,
                     "missing_policy": "complete-case per analysis; no imputation",
                     "outlier_policy": "flagged by robust modified z / IQR rule; retained in the primary analysis",
                     "outliers": outliers,
                     "cleaned_csv": {"path": "intermediate/01_cleaned.csv", "rows": len(kept),
                                     "columns": ["__source_row"] + clean_table.columns}}
    a_clean = "intermediate/02_clean_summary.json"
    C.write_json(intermediate / "02_clean_summary.json", clean_summary)
    P.node("clean", "completed", ["ingest"], [a_ing],
           ["intermediate/01_cleaned.csv", a_clean],
           f"removed {dup} exact duplicates; {complete} complete outcome rows; "
           f"{outliers['n_flagged']} outlier flag(s)", started=t0)
    P.claim("Cleaning", f"{dup} exact duplicate rows were removed before analysis.", dup, "rows",
            a_clean, "duplicate_rows_removed", "exact row match")
    P.claim("Cleaning", f"After duplicate removal, {len(kept)} rows remained.", len(kept), "rows",
            a_clean, "rows_after_dedup", "row count")
    c_csv_rows = P.chk("intermediate/01_cleaned.csv", "rows", len(kept))
    c_csv_cols = P.chk("intermediate/01_cleaned.csv", "n_columns", len(clean_table.columns) + 1)
    P.claim("Cleaning", f"The cleaned table `intermediate/01_cleaned.csv` contains {c_csv_rows['token']} rows and "
                        f"{c_csv_cols['token']} columns (including `__source_row`).",
            len(kept), "rows", "intermediate/01_cleaned.csv", "rows", "CSV re-read",
            checks=[c_csv_rows, c_csv_cols])
    if outcome:
        P.claim("Cleaning", f"{complete} rows had a complete numeric value for `{outcome}`.",
                complete, "rows", a_clean, "complete_outcome_rows", "complete-case count")
        if missing_outcome:
            P.claim("Cleaning", f"{missing_outcome} row(s) were excluded from the outcome analysis for a missing or invalid value "
                                f"(kinds in `missing_outcome_kinds`).",
                    missing_outcome, "rows", a_clean, "missing_outcome_rows", "missing-value count")
        u_s = f" {outcome_unit}" if outcome_unit else ""
        if unit_idx is not None and outcome_unit:
            c_unit = P.chk(a_ing, f"unit_table.{unit_idx}.unit", outcome_unit)
            P.claim("Data", f"Column `{outcome}` declares unit {u_s.strip()} in its header; values are analysed in that unit without conversion.",
                    outcome_unit, None, a_ing, f"unit_table.{unit_idx}.unit", "header unit parse", checks=[c_unit])
        elif unit_idx is not None:
            c_status = P.chk(a_ing, f"unit_table.{unit_idx}.status", "undeclared")
            P.claim("Data", f"Column `{outcome}` has no declared unit in its header; values are reported as raw column values.",
                    "undeclared", None, a_ing, f"unit_table.{unit_idx}.status", "header unit parse",
                    checks=[c_status])
            limits.append(f"No unit declared for `{outcome}`; values are raw column units.")
        # anomaly screening claim (flag only, never delete)
        c_k = P.chk(a_clean, "outliers.n_flagged", outliers["n_flagged"])
        c_n = P.chk(a_clean, "outliers.n_screened", outliers["n_screened"])
        c_thr = P.chk(a_clean, "outliers.threshold", outliers["threshold"])
        P.claim("Anomalies",
                f"Outlier screening (modified z-score > {c_thr['token']}, IQR fallback when MAD is zero) flagged "
                f"{c_k['token']} of {c_n['token']} complete `{outcome}` values; flagged rows are retained, not deleted.",
                outliers["n_flagged"], "rows", a_clean, "outliers.n_flagged", "robust outlier screen",
                checks=[c_k, c_n, c_thr])
        for i, f in enumerate(outliers["flagged"][:50]):
            cf_row = P.chk(a_clean, f"outliers.flagged.{i}.source_row", f["source_row"], token=str(f["source_row"]))
            cf_val = P.chk(a_clean, f"outliers.flagged.{i}.value", f["value"], unit=outcome_unit)
            cf_score = P.chk(a_clean, f"outliers.flagged.{i}.score", f["score"])
            P.claim("Anomalies",
                    f"Flagged row {cf_row['token']} (`{outcome}`={cf_val['token']}{u_s}, score={cf_score['token']}) retained in the analysis.",
                    f["value"], outcome_unit, a_clean, f"outliers.flagged.{i}.value", "robust outlier screen",
                    checks=[cf_row, cf_val, cf_score])

    # ---------------- analyse ----------------
    t0 = time.time()
    a_an = "intermediate/03_analysis.json"
    a_test = "intermediate/04_test.json"
    analysis = {"performed": False, "reason": None, "descriptives": [], "test": None,
                "outcome": outcome, "group": group, "outcome_unit": outcome_unit,
                "alpha": ALPHA, "exploratory": True, "normality": [],
                "associations": [], "associations_screened": 0,
                "selection": cols.get("selection")}
    groups: dict[str, list[float]] = {}
    u_s = f" {outcome_unit}" if outcome_unit else ""
    if not outcome:
        analysis["reason"] = "no numeric outcome column was detected"
        P.node("analyse", "skipped", ["clean"], ["intermediate/01_cleaned.csv"], [a_an],
               analysis["reason"], started=t0)
        P.claim("Analysis", "No numeric outcome column was detected, so no inferential test was performed.",
                None, None, a_an, "reason", "design check")
        limits.append("Analysis step skipped: no numeric outcome.")
    elif not group:
        analysis["reason"] = "no group column was detected; descriptive statistics only"
        vals = [v for _, v in out_pairs]
        desc = {"n": len(vals), "mean": mean(vals), "sd": sd(vals), "median": quantile(vals, 0.5),
                "min": min(vals) if vals else None, "max": max(vals) if vals else None}
        analysis["descriptives"] = [{"group": "all", **desc}]
        P.claim("Analysis", "No group column was detected, so no between-group test was performed.",
                None, None, a_an, "reason", "design check")
        if desc["n"] >= 1:
            c_n = P.chk(a_an, "descriptives.0.n", desc["n"])
            c_mean = P.chk(a_an, "descriptives.0.mean", desc["mean"], unit=outcome_unit)
            c_med = P.chk(a_an, "descriptives.0.median", desc["median"], unit=outcome_unit)
            P.claim("Analysis", f"Descriptive only: n={c_n['token']}, mean={c_mean['token']}{u_s}, "
                                f"median={c_med['token']}{u_s} for `{outcome}`.",
                    desc["n"], "rows", a_an, "descriptives.0.n", "descriptive statistics",
                    checks=[c_n, c_mean, c_med])
        # No group factor: screen every other numeric feature for association with the outcome.
        # Spearman is used because the design has no grouping assumption; it is exploratory.
        associations = []
        if HAVE_SCIPY:
            for cname in [c for c in cols["numeric"] if c != outcome]:
                pairs_xy = []
                for row in clean_table.rows:
                    px = C.parse_cell(row.get(cname))
                    py = C.parse_cell(row.get(outcome))
                    if px["value"] is not None and py["value"] is not None:
                        pairs_xy.append((float(px["value"]), float(py["value"])))
                if len(pairs_xy) < 3:
                    continue
                xs = [p[0] for p in pairs_xy]
                ys = [p[1] for p in pairs_xy]
                if len(set(xs)) < 2 or len(set(ys)) < 2:
                    continue
                try:
                    res = st.spearmanr(xs, ys)
                    rho, pval = float(res.statistic), float(res.pvalue)
                except Exception:
                    continue
                if not (math.isfinite(rho) and math.isfinite(pval)):
                    continue
                associations.append({"column": cname, "n_pairs": len(pairs_xy),
                                     "spearman_rho": rho, "p": pval})
            associations.sort(key=lambda a: (-abs(a["spearman_rho"]), a["column"]))
        analysis["associations"] = associations
        analysis["associations_screened"] = len(associations)
        if associations:
            analysis["performed"] = True
            analysis["association_method"] = ("Spearman rank correlation (two-sided), exploratory; "
                                              "no multiplicity correction")
            analysis["reason"] = ("no group column was detected; descriptive statistics and an exploratory "
                                  "Spearman association screen only (no between-group test)")
            c_k = P.chk(a_an, "associations_screened", len(associations))
            P.claim("Analysis",
                    f"Without a group column, `{outcome}` was screened against {c_k['token']} other numeric feature(s) "
                    "with Spearman rank correlation (two-sided, exploratory; no multiplicity correction); strongest first.",
                    len(associations), None, a_an, "associations_screened", "association screen",
                    checks=[c_k])
            for i, a in enumerate(associations[:5]):
                c_rho = P.chk(a_an, f"associations.{i}.spearman_rho", a["spearman_rho"])
                c_p = P.chk(a_an, f"associations.{i}.p", a["p"], sig=4)
                c_n = P.chk(a_an, f"associations.{i}.n_pairs", a["n_pairs"])
                P.claim("Analysis",
                        f"Association screen: `{a['column']}` vs `{outcome}` Spearman rho={c_rho['token']}, "
                        f"p={c_p['token']}, n={c_n['token']} pairs.",
                        a["spearman_rho"], None, a_an, f"associations.{i}.spearman_rho",
                        "Spearman rank correlation", checks=[c_rho, c_p, c_n])
        limits.append("No group column: no between-group comparison; "
                      + ("an exploratory Spearman association screen was run instead." if associations
                         else "no p-value reported."))
        an_status = "completed" if analysis["performed"] else "skipped"
        P.node("analyse", an_status, ["clean"], ["intermediate/01_cleaned.csv"], [a_an],
               (f"no group column; association screen on {len(associations)} feature(s)")
               if associations else analysis["reason"], started=t0)
    elif not HAVE_SCIPY:
        analysis["reason"] = "scipy is not installed; inferential testing is not supported"
        P.node("analyse", "blocked", ["clean"], ["intermediate/01_cleaned.csv"], [a_an],
               analysis["reason"], started=t0)
        P.claim("Analysis", "Inferential testing was not run because scipy is unavailable in this runtime.",
                None, None, a_an, "reason", "dependency check")
        limits.append("Analysis blocked: scipy missing.")
    else:
        for row in clean_table.rows:
            p = C.parse_cell(row.get(outcome))
            g = row.get(group)
            if p["value"] is None or g is None or str(g).strip() == "":
                continue
            groups.setdefault(str(g).strip(), []).append(float(p["value"]))
        groups = {g: v for g, v in sorted(groups.items()) if len(v) >= 2}
        descs = []
        for g, vals in groups.items():
            descs.append({"group": g, "n": len(vals), "mean": mean(vals), "sd": sd(vals),
                          "median": quantile(vals, 0.5), "q1": quantile(vals, 0.25),
                          "q3": quantile(vals, 0.75), "min": min(vals), "max": max(vals)})
        analysis["descriptives"] = descs
        analysis["groups"] = list(groups.keys())
        for i, d in enumerate(descs):
            c_n = P.chk(a_an, f"descriptives.{i}.n", d["n"])
            c_mean = P.chk(a_an, f"descriptives.{i}.mean", d["mean"], unit=outcome_unit)
            c_sd = P.chk(a_an, f"descriptives.{i}.sd", d["sd"], unit=outcome_unit)
            c_med = P.chk(a_an, f"descriptives.{i}.median", d["median"], unit=outcome_unit)
            P.claim("Analysis", f"Group `{d['group']}`: n={c_n['token']}, mean={c_mean['token']}{u_s}, "
                                f"SD={c_sd['token']}{u_s}, median={c_med['token']}{u_s}.",
                    d["n"], "rows", a_an, f"descriptives.{i}.n", "grouped descriptive statistics",
                    checks=[c_n, c_mean, c_sd, c_med])
        if len(groups) >= 2:
            gs = list(groups.values())
            norm_res = [shapiro(v) for v in gs]
            analysis["normality"] = [{"group": g, "p": nr["p"], "normal": nr["normal"], "note": nr.get("note")}
                                     for g, nr in zip(groups.keys(), norm_res)]
            normals = [nr["normal"] for nr in norm_res]
            if len(gs) == 2:
                test = welch_t(gs[0], gs[1]) if all(normals) else mann_whitney(gs[0], gs[1])
            else:
                test = welch_anova(gs) if all(normals) else kruskal(gs)
            analysis["test"] = test
            if test.get("ok"):
                analysis["performed"] = True
                checks = []
                parts = []
                for i, nr in enumerate(analysis["normality"]):
                    if nr["p"] is not None:
                        chk_n = P.chk(a_an, f"normality.{i}.p", nr["p"], sig=4)
                        checks.append(chk_n)
                        parts.append(f"`{nr['group']}` p={chk_n['token']} ({'normal' if nr['normal'] else 'non-normal'})")
                    else:
                        parts.append(f"`{nr['group']}` p=not tested ({nr.get('note') or 'n<3'})")
                c_alpha = P.chk(a_an, "alpha", analysis["alpha"])
                c_method = P.chk(a_an, "test.method", test["method"])
                checks += [c_alpha, c_method]
                P.claim("Analysis",
                        "Normality screening (Shapiro-Wilk, alpha=" + c_alpha["token"] + "): " + "; ".join(parts) +
                        f". Test selected: {test['method']}.",
                        test["method"], None, a_an, "test.method", "assumption screening", checks=checks)
                c_p = P.chk(a_an, "test.p", test["p"], sig=6)
                P.claim("Analysis",
                        f"Exact p-value: {c_p['token']} (two-sided, alpha={c_alpha['token']}, exploratory; no multiplicity correction).",
                        test["p"], None, a_an, "test.p", test["method"], checks=[c_p, c_alpha])
                stat = test.get("statistic", test.get("F"))
                if stat is not None:
                    c_s = P.chk(a_an, "test.statistic", stat, sig=6)
                    df_checks = []
                    df = test.get("df")
                    if isinstance(df, (int, float)):
                        df_checks.append(P.chk(a_an, "test.df", df))
                    txt = f"Test statistic: {c_s['token']} ({test['method']}"
                    if df_checks:
                        txt += f", df={df_checks[0]['token']}"
                    txt += ")."
                    P.claim("Analysis", txt, stat, None, a_an, "test.statistic", test["method"],
                            checks=[c_s] + df_checks)
                eff_key = ("cohens_d" if "cohens_d" in test else
                           "rank_biserial" if "rank_biserial" in test else
                           "eta_squared" if "eta_squared" in test else
                           "epsilon_squared" if "epsilon_squared" in test else None)
                if eff_key and test.get(eff_key) is not None:
                    eff = test[eff_key]
                    analysis["effect"] = eff
                    c_e = P.chk(a_an, f"test.{eff_key}", eff)
                    label = {"cohens_d": "Cohen d", "rank_biserial": "rank-biserial correlation",
                             "eta_squared": "eta squared", "epsilon_squared": "epsilon squared"}[eff_key]
                    P.claim("Analysis", f"Effect size: {c_e['token']} ({label}, {test['method']}).",
                            eff, None, a_an, f"test.{eff_key}", test["method"], checks=[c_e])
                if test.get("ci"):
                    c_md = P.chk(a_an, "test.mean_diff", test["mean_diff"], unit=outcome_unit)
                    c_lo = P.chk(a_an, "test.ci.0", test["ci"][0], unit=outcome_unit)
                    c_hi = P.chk(a_an, "test.ci.1", test["ci"][1], unit=outcome_unit)
                    c_lvl = P.chk(a_an, "test.ci_level", test.get("ci_level", 95))
                    P.claim("Analysis",
                            f"Mean difference ({test['method']}): {c_md['token']}{u_s} "
                            f"({c_lvl['token']}% CI [{c_lo['token']}, {c_hi['token']}]{u_s}).",
                            test["mean_diff"], outcome_unit, a_an, "test.mean_diff", test["method"],
                            checks=[c_md, c_lo, c_hi, c_lvl])
                elif test.get("median_diff") is not None:
                    c_md = P.chk(a_an, "test.median_diff", test["median_diff"], unit=outcome_unit)
                    P.claim("Analysis", f"Median difference ({test['method']}): {c_md['token']}{u_s}.",
                            test["median_diff"], outcome_unit, a_an, "test.median_diff", test["method"],
                            checks=[c_md])
            else:
                analysis["reason"] = test.get("reason", "test not estimable")
                limits.append("Inferential test not estimable: " + str(analysis["reason"]))
        else:
            analysis["reason"] = "fewer than two groups with n>=2"
            limits.append("Fewer than two groups with n>=2; no test.")
        C.write_json(intermediate / "03_analysis.json", analysis)
        C.write_json(intermediate / "04_test.json", analysis.get("test") or {})
        P.node("analyse", "completed" if analysis["performed"] else "skipped", ["clean"],
               ["intermediate/01_cleaned.csv"], [a_an, a_test],
               analysis.get("reason") or f"{len(descs)} groups; {analysis.get('test', {}).get('method')}", started=t0)

    if not (intermediate / "03_analysis.json").exists():
        C.write_json(intermediate / "03_analysis.json", analysis)
    if not (intermediate / "04_test.json").exists():
        C.write_json(intermediate / "04_test.json", analysis.get("test") or {})

    # ---------------- visualise ----------------
    t0 = time.time()
    a_fig = "intermediate/05_figure_spec.json"
    fig_svg = out_dir / "figure.svg"
    fig_png = out_dir / "figure.png"
    fig_spec = {"chart": None, "rendered": False, "n": 0, "reason": None, "dpi": 300,
                "outcome": outcome, "group": group, "unit": outcome_unit,
                "x": group, "y": outcome,
                "error_bars": "mean +/- 1.96*SE" if group else None,
                "files": {"svg": "figure.svg", "png": "figure.png"}}
    if not HAVE_MPL:
        fig_spec["reason"] = "matplotlib is not installed"
        P.node("visualise", "blocked", ["clean"], ["intermediate/01_cleaned.csv"], [a_fig],
               fig_spec["reason"], started=t0)
        P.claim("Figure", "No figure was rendered because matplotlib is unavailable.", None, None,
                a_fig, "reason", "dependency check")
        limits.append("Visualisation blocked: matplotlib missing.")
    elif not outcome:
        fig_spec["reason"] = "no numeric outcome to plot"
        P.node("visualise", "skipped", ["clean"], ["intermediate/01_cleaned.csv"], [a_fig],
               fig_spec["reason"], started=t0)
        P.claim("Figure", "No figure was produced because no numeric outcome was detected.", None, None,
                a_fig, "reason", "data check")
    else:
        try:
            fig, ax = plt.subplots(figsize=(85 / 25.4, 65 / 25.4))
            plt.rcParams.update({"svg.fonttype": "none", "font.size": 8, "axes.labelsize": 8,
                                 "xtick.labelsize": 7, "ytick.labelsize": 7,
                                 "axes.spines.top": False, "axes.spines.right": False})
            if group and analysis.get("descriptives"):
                descs = analysis["descriptives"]
                xs = list(range(len(descs)))
                means = [d["mean"] for d in descs]
                los = [d["mean"] - (1.96 * d["sd"] / math.sqrt(d["n"])) if d["sd"] else 0 for d in descs]
                his = [(1.96 * d["sd"] / math.sqrt(d["n"])) if d["sd"] else 0 for d in descs]
                ax.bar(xs, means, color=PALETTE[:len(descs)], width=0.6, edgecolor="white")
                ax.errorbar(xs, means, yerr=[los, his], fmt="none", ecolor="#222222", capsize=3, linewidth=0.8)
                for i, d in enumerate(descs):
                    vals = groups.get(d["group"], [])
                    rng = np.random.default_rng(args.seed + i) if HAVE_NUMPY else None
                    jit = rng.uniform(-0.15, 0.15, len(vals)) if rng is not None else [0] * len(vals)
                    ax.scatter([i + j for j in jit], vals, s=5, color="#222222", alpha=0.4, linewidths=0)
                ax.set_xticks(xs)
                ax.set_xticklabels([f"{d['group']}\n(n={d['n']})" for d in descs])
                ylabel = f"{outcome} ({outcome_unit})" if outcome_unit else outcome
                ax.set_ylabel(ylabel)
                ax.set_xlabel(group)
                fig_spec.update({"chart": "bar_with_ci", "n": sum(d["n"] for d in descs),
                                 "y_label": ylabel, "x_label": group,
                                 "groups": [{"label": d["group"], "n": d["n"], "mean": d["mean"],
                                             "sd": d["sd"]} for d in descs]})
            elif (not group) and analysis.get("associations"):
                top = analysis["associations"][0]
                xs_a, ys_a = [], []
                for r in clean_table.rows:
                    px = C.parse_cell(r.get(top["column"]))
                    py = C.parse_cell(r.get(outcome))
                    if px["value"] is not None and py["value"] is not None:
                        xs_a.append(float(px["value"]))
                        ys_a.append(float(py["value"]))
                ax.scatter(xs_a, ys_a, s=6, color=PALETTE[0], alpha=0.55, linewidths=0)
                mx, my = mean(xs_a), mean(ys_a)
                den = sum((x - mx) ** 2 for x in xs_a)
                if den > 0:
                    slope = sum((x - mx) * (y - my) for x, y in zip(xs_a, ys_a)) / den
                    intercept = my - slope * mx
                    lo_x, hi_x = min(xs_a), max(xs_a)
                    ax.plot([lo_x, hi_x], [slope * lo_x + intercept, slope * hi_x + intercept],
                            color="#D55E00", linewidth=0.8, label="OLS line")
                xlabel = top["column"]
                ylabel = f"{outcome} ({outcome_unit})" if outcome_unit else outcome
                ax.set_xlabel(xlabel)
                ax.set_ylabel(ylabel)
                ax.set_title(f"Spearman rho={C.fmt_num(top['spearman_rho'], 3)} (n={top['n_pairs']})", fontsize=7)
                fig_spec.update({"chart": "scatter", "n": top["n_pairs"], "x_label": xlabel, "y_label": ylabel,
                                 "x": top["column"], "y": outcome, "error_bars": None,
                                 "association": {"column": top["column"], "spearman_rho": top["spearman_rho"],
                                                 "p": top["p"], "n_pairs": top["n_pairs"]},
                                 "trend_line": "OLS"})
            else:
                vals = [float(C.parse_cell(r.get(outcome))["value"]) for r in clean_table.rows
                        if C.parse_cell(r.get(outcome))["value"] is not None]
                ax.hist(vals, bins=max(5, min(30, int(round(math.sqrt(len(vals)))))), color=PALETTE[0],
                        edgecolor="white")
                xlabel = f"{outcome} ({outcome_unit})" if outcome_unit else outcome
                ax.set_xlabel(xlabel)
                ax.set_ylabel("Count")
                fig_spec.update({"chart": "histogram", "n": len(vals), "x_label": xlabel, "bins": None})
            fig.tight_layout(pad=0.4)
            fig.savefig(fig_svg, format="svg", bbox_inches="tight", pad_inches=0.02)
            fig.savefig(fig_png, format="png", dpi=fig_spec["dpi"], bbox_inches="tight", pad_inches=0.02)
            plt.close(fig)
            fig_spec["rendered"] = True
            fig_spec["reason"] = None
            C.write_json(intermediate / "05_figure_spec.json", fig_spec)
            P.node("visualise", "completed", ["clean"], ["intermediate/01_cleaned.csv"],
                   ["figure.svg", "figure.png", a_fig],
                   f"{fig_spec['chart']} with n={fig_spec['n']}", started=t0)
            c_n = P.chk(a_fig, "n", fig_spec["n"])
            c_dpi = P.chk(a_fig, "dpi", fig_spec["dpi"])
            P.claim("Figure", f"Figure rendered as {fig_spec['chart']} with {c_n['token']} observations "
                              f"(editable SVG text, PNG {c_dpi['token']} dpi){(' in ' + outcome_unit) if outcome_unit else ''}.",
                    fig_spec["n"], "observations", a_fig, "n", "rendered from cleaned data", checks=[c_n, c_dpi])
        except Exception as exc:
            fig_spec["reason"] = f"render failed: {exc}"
            C.write_json(intermediate / "05_figure_spec.json", fig_spec)
            P.node("visualise", "blocked", ["clean"], ["intermediate/01_cleaned.csv"],
                   [a_fig], fig_spec["reason"], error=exc, started=t0)
            P.claim("Figure", "The figure could not be rendered; the failure is recorded and no figure is claimed.",
                    None, None, a_fig, "reason", "render check")
            limits.append("Visualisation failed: " + str(exc))

    if not (intermediate / "05_figure_spec.json").exists():
        C.write_json(intermediate / "05_figure_spec.json", fig_spec)

    # ---------------- report ----------------
    t0 = time.time()
    P.claim("Limitations", "All p-values are exploratory: no confirmatory endpoint was pre-registered in the input.",
            True, None, a_an, "exploratory", "design metadata")
    if not case.get("analysis_plan"):
        sel = cols.get("selection") or {}
        limits.append("No explicit analysis plan in the input; outcome `{}` ({}) and group `{}` ({}) were selected by rule.".format(
            outcome, sel.get("outcome_source") or "none", group, sel.get("group_source") or "none"))
    P.verify_claims()
    report = P.render_report("Multistep scientific data analysis report", limits, plan_meta)
    C.write_text(out_dir / "report.md", report)
    P.node("report", "completed" if not P.unsupported else "partial", ["analyse", "visualise"],
           [a_an, a_fig], ["report.md", "claim_ledger.json"],
           f"{len(P.claims) - len(P.unsupported)}/{len(P.claims)} claims verified", started=t0)

    # write the ledger, stamp SHA-256 lineage on every node, then write pipeline / manifest
    C.write_json(out_dir / "claim_ledger.json", {"claims": P.claims, "unsupported": P.unsupported,
                                                 "supported": len(P.claims) - len(P.unsupported),
                                                 "total": len(P.claims)})
    stamp_node_hashes(P.nodes, out_dir, input_dir)
    edges = [{"from": "ingest", "to": "clean"}, {"from": "clean", "to": "analyse"},
             {"from": "clean", "to": "visualise"}, {"from": "analyse", "to": "report"},
             {"from": "visualise", "to": "report"}]
    pipeline = {"nodes": P.nodes, "edges": edges, "seed": args.seed,
                "status": "ok" if all(n["status"] == "completed" for n in P.nodes) else "partial"}
    C.write_json(out_dir / "pipeline.json", pipeline)
    manifest = {"seed": args.seed, "python": sys.version.split()[0], "platform": platform.platform(),
                "versions": {"numpy": getattr(np, "__version__", None) if HAVE_NUMPY else None,
                             "scipy": getattr(st, "__version__", None) if HAVE_SCIPY else None,
                             "matplotlib": getattr(matplotlib, "__version__", None) if HAVE_MPL else None,
                             "skill": VERSION},
                "inputs": [{"path": s["path"], "sha256": s["sha256"]} for s in rb.data["sources"]],
                "node_status": {n["id"]: n["status"] for n in P.nodes},
                "started_at": datetime.utcfromtimestamp(P.started).isoformat() + "Z",
                "duration_s": round(time.time() - P.started, 3),
                "command": {"input": str(args.input), "out": str(args.out), "stage": args.stage,
                            "outcome": getattr(args, "outcome", None), "group": getattr(args, "group", None)},
                "caveats": limits}
    C.write_json(out_dir / "run_manifest.json", manifest)

    counts = {"input_rows": len(table), "rows_after_dedup": len(kept), "duplicates_removed": dup,
              "complete_outcome_rows": complete, "missing_outcome_rows": missing_outcome,
              "outliers_flagged": outliers["n_flagged"],
              "steps": len(P.nodes),
              "steps_completed": sum(1 for n in P.nodes if n["status"] == "completed"),
              "steps_skipped": sum(1 for n in P.nodes if n["status"] == "skipped"),
              "steps_blocked": sum(1 for n in P.nodes if n["status"] == "blocked"),
              "claims_total": len(P.claims), "claims_supported": len(P.claims) - len(P.unsupported),
              "locator_checks": sum(len(c.get("checks") or []) for c in P.claims)}
    rb.data["counts"] = counts
    rb.data["pipeline"] = pipeline
    rb.data["claim_ledger"] = {"claims": P.claims, "unsupported": P.unsupported,
                               "supported": counts["claims_supported"], "total": counts["claims_total"]}
    rb.data["analysis"] = analysis
    rb.data["test"] = analysis.get("test") or {}
    rb.data["figure"] = fig_spec
    rb.data["manifest"] = manifest
    rb.data["ingest"] = ingest
    rb.data["clean_summary"] = clean_summary
    rb.data["cleaned_data"] = "intermediate/01_cleaned.csv"
    rb.data["missing"] = []
    rb.data["anomalies"] = []
    rb.data["evidence"] = []
    for c in P.claims:
        if c["status"] == "supported":
            rb.data["evidence"].append({
                "claim_id": c["claim_id"], "claim": c["text"][:300], "quote": c["text"][:500],
                "source": c["source"], "locator": c["locator"],
                "checks": [{"artifact": x.get("artifact"), "locator": x.get("locator"),
                            "value": x.get("value"), "unit": x.get("unit")} for x in c.get("checks") or []]})

    # missing: data gaps and missing capabilities only (separate from anomalies/uncertainty)
    if missing_outcome:
        rb.data["missing"].append({"kind": "missing_values", "column": outcome, "rows": missing_outcome,
                                   "value_kinds": miss_kinds,
                                   "policy": "complete-case per analysis; no imputation",
                                   "artifact": a_clean, "locator": "missing_outcome_rows"})
    if not outcome:
        rb.data["missing"].append({"kind": "missing_column", "role": "outcome",
                                   "detail": "no numeric outcome column detected",
                                   "artifact": a_an, "locator": "reason"})
    elif not group and HAVE_SCIPY:
        rb.data["missing"].append({"kind": "missing_column", "role": "group",
                                   "detail": "no group column detected; between-group test not run",
                                   "artifact": a_an, "locator": "reason"})
    if outcome and group and not HAVE_SCIPY:
        rb.data["missing"].append({"kind": "missing_capability", "name": "scipy",
                                   "impact": "inferential test blocked",
                                   "artifact": a_an, "locator": "reason"})
    if not HAVE_MPL:
        rb.data["missing"].append({"kind": "missing_capability", "name": "matplotlib",
                                   "impact": "figure not rendered",
                                   "artifact": a_fig, "locator": "reason"})
    if not case.get("analysis_plan"):
        rb.data["missing"].append({"kind": "missing_plan",
                                   "detail": "no explicit analysis_plan; outcome/group inferred deterministically",
                                   "artifact": a_clean, "locator": "outcome"})
    for c in P.claims:
        if c["status"] == "unsupported":
            rb.data["missing"].append({"kind": "withheld_claim", "claim_id": c["claim_id"],
                                       "detail": c.get("verification", ""),
                                       "artifact": "claim_ledger.json", "locator": c["claim_id"]})

    # anomalies: outlier flags, non-completed steps, withheld claims
    if outcome:
        for i, f in enumerate(outliers["flagged"][:50]):
            rb.data["anomalies"].append({"kind": "outlier", "column": outcome, "source_row": f["source_row"],
                                         "value": f["value"], "score": f["score"], "rule": outliers["method"],
                                         "action": "flagged and retained in the primary analysis",
                                         "artifact": a_clean, "locator": f"outliers.flagged.{i}"})
    for i, n in enumerate(P.nodes):
        if n["status"] != "completed":
            rb.data["anomalies"].append({"kind": f"step_{n['status']}", "step": n["id"],
                                         "detail": n.get("detail", ""),
                                         "artifact": "pipeline.json", "locator": f"nodes.{i}.status"})
    for c in P.unsupported:
        rb.data["anomalies"].append({"kind": "withheld_claim", "claim_id": c["claim_id"],
                                     "detail": c.get("verification", ""),
                                     "artifact": "claim_ledger.json", "locator": c["claim_id"]})

    if P.unsupported:
        rb.data["uncertainty"].append(f"{len(P.unsupported)} claims failed locator verification and were withheld from the report.")
    if any(n["status"] in {"skipped", "blocked"} for n in P.nodes):
        rb.data["uncertainty"].append("At least one pipeline step was skipped or blocked; see pipeline.json and report.md.")
    if outliers["n_flagged"]:
        rb.data["uncertainty"].append(f"{outliers['n_flagged']} outcome value(s) were flagged by the robust outlier screen "
                                      "and retained; review the flagged rows before publication.")
    if not HAVE_SCIPY:
        rb.data["uncertainty"].append("scipy missing: no inferential test.")
    if not HAVE_MPL:
        rb.data["uncertainty"].append("matplotlib missing: no figure.")
    if missing_outcome:
        rb.data["uncertainty"].append(f"{missing_outcome} rows had a missing or invalid outcome value and were excluded complete-case.")
    rb.data["uncertainty"].extend(limits)

    # contract placeholders so the provisional result.json has every mapped field before audit;
    # audit_report.json itself is deliberately not listed in result.artifacts: the audit report
    # is recomputable from result.json + artifacts, so listing its own hash would be circular.
    rb.data["audit_report"] = "audit_report.json"
    rb.data["audit"] = {"ok": True, "challenge_id": CHALLENGE_ID, "checks_total": 0,
                        "checks_failed": 0, "warnings_total": 0, "errors": [], "warnings": [],
                        "status": "provisional"}
    status = "ok" if pipeline["status"] == "ok" and not P.unsupported else "partial"
    summary_text = (f"Ran {counts['steps_completed']}/{len(P.nodes)} steps; "
                    f"{counts['claims_supported']}/{counts['claims_total']} report claims verified "
                    f"({counts['locator_checks']} locator checks); {outliers['n_flagged']} outlier flag(s) retained; "
                    f"{len(rb.data['missing'])} missing item(s).")
    checklist = finalize_contract(rb, status, summary_text)
    C.write_json(out_dir / "contract_checklist.json", checklist)
    for p, kind in [(out_dir / "report.md", "report"), (out_dir / "pipeline.json", "pipeline"),
                    (out_dir / "claim_ledger.json", "ledger"), (out_dir / "run_manifest.json", "manifest"),
                    (out_dir / "figure.svg", "figure"), (out_dir / "figure.png", "figure"),
                    (out_dir / "contract_checklist.json", "report"),
                    (intermediate / "00_ingest.json", "data"), (intermediate / "01_cleaned.csv", "data"),
                    (intermediate / "02_clean_summary.json", "data"), (intermediate / "03_analysis.json", "data"),
                    (intermediate / "04_test.json", "data"), (intermediate / "05_figure_spec.json", "data")]:
        if p.exists():
            rb.add_artifact(p, kind)

    # provisional result.json for the independent audit pass
    rb.write()

    audit_report = A.audit_outputs(out_dir / "result.json", out_dir, input_dir)
    C.write_json(out_dir / "audit_report.json", audit_report)
    rb.data["audit_report"] = "audit_report.json"
    rb.data["audit"] = audit_report["summary"]
    if not audit_report["summary"]["ok"]:
        if rb.data["status"] == "ok":
            rb.data["status"] = "partial"
        rb.data["uncertainty"].append("audit_report: " + "; ".join(audit_report["errors"][:10]))

    # final contract pass and result.json (artifact hashes stay valid: only `audit` values changed)
    for _ in range(3):
        rb.apply_contract(known_contract_map())
        rb.data["contract_checklist"] = C.check_contract(rb.data.get("output_contract"), rb.data)
    C.write_json(out_dir / "contract_checklist.json", rb.data["contract_checklist"])
    rb.write()
    return 0


def parse_args(argv=None):
    ap = argparse.ArgumentParser(description="Multistep scientific data analysis")
    ap.add_argument("--input", default="/input/case.json")
    ap.add_argument("--task", default="/input/task.md")
    ap.add_argument("--out", default="/app/output")
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--input-dir", default=None)
    ap.add_argument("--seed", type=int, default=SEED)
    ap.add_argument("--outcome", default=None, help="explicit outcome column name (overrides plan/task text)")
    ap.add_argument("--group", default=None, help="explicit group column name (overrides plan/task text)")
    ap.add_argument("--stage", default="run", choices=["plan", "run"])
    return ap.parse_args(argv)


if __name__ == "__main__":
    sys.exit(run(parse_args()))
