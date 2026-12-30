#!/usr/bin/env python3
"""Pure-function tests for the audit helpers; no pipeline run required."""
from __future__ import annotations

import json
import shutil
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import common as C  # noqa: E402
import audit as A  # noqa: E402

failures: list[str] = []


def check(name: str, cond: bool, detail: str = "") -> None:
    print(("PASS " if cond else "FAIL ") + name + (f" :: {detail}" if detail and not cond else ""))
    if not cond:
        failures.append(name)


def main() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

    # ---- formatted number tokens ----
    check("fmt integer-valued float", C.fmt_num(10.0) == "10", C.fmt_num(10.0))
    check("fmt zero", C.fmt_num(0.0) == "0", C.fmt_num(0.0))
    check("fmt negative", C.fmt_num(-1.0) == "-1", C.fmt_num(-1.0))
    check("fmt alpha", C.fmt_num(0.05) == "0.05", C.fmt_num(0.05))
    check("fmt small p", C.fmt_num(1.85683e-21, 6) == "1.85683e-21", C.fmt_num(1.85683e-21, 6))

    # ---- output_contract type check ----
    contract = {"pipeline": "object", "report": "string", "n": "number",
                "items": "array", "k": "integer", "ok": "boolean"}
    good = {"pipeline": {"nodes": []}, "report": "hello", "n": 1.5, "items": [1], "k": 3, "ok": True}
    cl = C.check_contract(contract, good)
    check("contract all fields ok", cl["summary"]["failed"] == 0 and cl["summary"]["total"] == 6, str(cl["summary"]))
    int_as_number = dict(good, n=2)
    check("integer accepted for number", C.check_contract(contract, int_as_number)["summary"]["failed"] == 0)
    bad = dict(good)
    bad["pipeline"] = []
    bad["n"] = "x"
    del bad["report"]
    cl_bad = C.check_contract(contract, bad)
    check("contract detects type and missing",
          set(cl_bad["summary"]["failed_fields"]) == {"pipeline", "report", "n"}, str(cl_bad["summary"]))
    cl_unmapped = C.check_contract({"a": "number", "b": "object"}, {"a": 1})
    check("contract reports unmapped field",
          cl_unmapped["summary"]["failed_fields"] == ["b"] and cl_unmapped["summary"]["unmapped_fields"] == ["b"],
          str(cl_unmapped["summary"]))
    empty = C.check_contract({"report": "array"}, {"report": []})
    check("contract flags empty field", empty["entries"][0]["empty"] is True and empty["entries"][0]["ok"] is True)

    # ---- header unit parsing ----
    unit_cases = {
        "response_mg_L": ("response", "mg/l"),
        "time_h": ("time", "h"),
        "sepal length (cm)": ("sepal length", "cm"),
        "body_weight_kg": ("body_weight", "kg"),
        "dose_umol_L": ("dose", "µmol/l"),
        "species": ("species", None),
        "class": ("class", None),
        "pH": ("pH", None),
        "rate [%]": ("rate", "%"),
    }
    for col, expected in unit_cases.items():
        got = C.split_unit_from_name(col)
        check(f"unit split {col}", got == expected, str(got))
    units = C.column_units(["response_mg_L", "group"])
    check("unit table shape", units[0]["unit"] == "mg/l" and units[0]["status"] == "declared_in_header"
          and units[1]["status"] == "undeclared", str(units))

    # ---- robust outlier screen ----
    pairs = [(f"r{i}", v) for i, v in enumerate([10.0, 10.1, 10.2, 10.0, 10.1, 10.2, 10.0, 10.1, 10.2, 50.0], start=1)]
    out = C.robust_outliers(pairs)
    check("outlier flags the extreme only",
          out["n_flagged"] == 1 and out["flagged"][0]["source_row"] == "r10"
          and out["flagged"][0]["value"] == 50.0 and out["n_screened"] == 10, str(out))
    check("outlier policy retains rows", "retained" in out["policy"])
    const = C.robust_outliers([("a", 5.0), ("b", 5.0), ("c", 5.0), ("d", 5.0)])
    check("constant column has no flags", const["n_flagged"] == 0 and const["rule"] in {"none", "iqr"}, str(const))
    tiny = C.robust_outliers([("a", 1.0), ("b", 2.0)])
    check("n<3 is not screened", tiny["rule"] == "insufficient_n" and tiny["n_flagged"] == 0, str(tiny))

    # ---- DAG acyclicity ----
    nodes = [{"id": "ingest"}, {"id": "clean"}, {"id": "report"}]
    ok, left = A.dag_is_acyclic(nodes, [{"from": "ingest", "to": "clean"}, {"from": "clean", "to": "report"}])
    check("acyclic chain", ok and left == [], f"{ok} {left}")
    ok2, left2 = A.dag_is_acyclic(nodes, [{"from": "ingest", "to": "clean"}, {"from": "clean", "to": "ingest"}])
    check("cycle detected", not ok2 and sorted(left2) == ["clean", "ingest"], f"{ok2} {left2}")

    # ---- claim check verification ----
    tmp = Path(tempfile.mkdtemp(prefix="step_test_audit_"))
    try:
        C.write_json(tmp / "art.json", {"a": {"mean": 1.23456, "n": 10}, "reason": "no group column detected"})
        good_claim = {
            "claim_id": "C001", "text": "mean=1.235, n=10.", "value": 1.23456,
            "source": "art.json", "locator": "a.mean", "unit": "mg/l", "status": "supported",
            "checks": [
                {"artifact": "art.json", "locator": "a.mean", "value": 1.23456, "sig": 4, "token": "1.235", "unit": "mg/l"},
                {"artifact": "art.json", "locator": "a.n", "value": 10, "sig": 4, "token": "10", "unit": "rows"},
            ],
        }
        check("verify good claim", A.verify_claim(good_claim, tmp) == [], str(A.verify_claim(good_claim, tmp)))

        bad_token = json.loads(json.dumps(good_claim))
        bad_token["checks"][0]["token"] = "1.23"
        codes = {i["code"] for i in A.verify_claim(bad_token, tmp)}
        check("verify catches token mismatch", "token_mismatch" in codes, str(codes))

        bad_num = dict(good_claim, text="mean=1.235, n=10, extra=7.")
        codes = {i["code"] for i in A.verify_claim(bad_num, tmp)}
        check("verify catches uncited number", "uncited_number" in codes, str(codes))

        ticked = dict(good_claim, text="group `1` mean=1.235, n=10.")
        check("backticked identifiers are not numeric claims", A.verify_claim(ticked, tmp) == [],
              str(A.verify_claim(ticked, tmp)))

        bad_val = dict(good_claim, value=2.0)
        codes = {i["code"] for i in A.verify_claim(bad_val, tmp)}
        check("verify catches primary value mismatch", "primary_value_mismatch" in codes, str(codes))

        bad_loc = json.loads(json.dumps(good_claim))
        bad_loc["checks"][0]["locator"] = "a.missing"
        codes = {i["code"] for i in A.verify_claim(bad_loc, tmp)}
        check("verify catches unresolved locator", "check_unresolved" in codes, str(codes))

        no_checks = dict(good_claim, checks=[])
        codes = {i["code"] for i in A.verify_claim(no_checks, tmp)}
        check("verify catches missing checks", "claim_has_no_checks" in codes, str(codes))

        explanatory = {
            "claim_id": "C002", "text": "No group column was detected.", "value": None,
            "source": "art.json", "locator": "reason", "unit": None, "status": "supported",
            "checks": [{"artifact": "art.json", "locator": "reason", "value": None, "sig": 4,
                        "token": None, "unit": None}],
        }
        check("verify explanatory claim", A.verify_claim(explanatory, tmp) == [], str(A.verify_claim(explanatory, tmp)))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    # ---- v1.2 selection helpers, header-less CSV, task-text plan ----
    check("data row detected for headerless numeric",
          C.looks_like_data_row(["5.1", "3.5", "1.4", "0.2", "Iris-setosa"]))
    check("year header is not data",
          not C.looks_like_data_row(["site", "2019", "2020", "2021"]))
    check("text header is not data",
          not C.looks_like_data_row(["subject", "group", "response"]))
    check("group-like names", C.is_group_like_name("class") and C.is_group_like_name("treatment_arm")
          and C.is_group_like_name("Species"), "group name hints")
    check("outcome-like names", C.is_outcome_like_name("concrete_compressive_strength")
          and C.is_outcome_like_name("response_mg_L") and not C.is_outcome_like_name("species"),
          "outcome name hints")
    check("integer coded class", C.integer_coded(["1", "2", "3", "1", "2", "3"]))
    check("floats not integer coded", not C.integer_coded([1.2, 2.4, 3.6]))
    check("single level not coded", not C.integer_coded([1, 1, 1, 1]))
    check("many levels not coded", not C.integer_coded([str(i) for i in range(1, 20)]))

    iris_vals = {
        "sepal length (cm)": [5.1, 5.4, 5.0, 6.0, 6.2, 6.4, 6.7, 6.9, 7.1, 5.5],
        "sepal width (cm)": [3.5, 3.2, 3.6, 2.7, 2.9, 3.0, 3.1, 2.8, 3.3, 3.4],
        "petal length (cm)": [1.4, 1.5, 1.3, 4.2, 4.5, 4.7, 5.8, 6.1, 6.3, 1.6],
        "petal width (cm)": [0.2, 0.3, 0.2, 1.3, 1.4, 1.5, 2.3, 2.5, 2.4, 0.4],
        "species": ["setosa"] * 3 + ["versicolor"] * 3 + ["virginica"] * 3 + ["setosa"],
    }
    prof_iris = {c: C.infer_type(v) for c, v in iris_vals.items()}
    tp_iris = C.task_plan_from_text(list(iris_vals), prof_iris,
                                    "Compare petal length across the three Iris species.")
    check("task plan iris", tp_iris["outcome"] == "petal length (cm)" and tp_iris["group"] == "species",
          str(tp_iris))
    wine_prof = {"class": C.infer_type(["1", "2", "3"] * 5),
                 "alcohol": C.infer_type([12.1, 13.2, 12.8] * 5),
                 "malic_acid": C.infer_type([2.1, 1.8, 3.2] * 5)}
    tp_wine = C.task_plan_from_text(list(wine_prof), wine_prof,
                                    "Compare alcohol content across the three wine classes.")
    check("task plan wine", tp_wine["outcome"] == "alcohol" and tp_wine["group"] == "class", str(tp_wine))
    cc_prof = {"cement": C.infer_type([100.1, 200.2, 300.3, 400.4]),
               "water": C.infer_type([150.1, 180.2, 160.3, 170.4]),
               "age": C.infer_type([1, 3, 7, 28]),
               "concrete_compressive_strength": C.infer_type([20.1, 30.2, 40.3, 50.4])}
    tp_cc = C.task_plan_from_text(list(cc_prof), cc_prof,
                                  "Analyze the factors affecting concrete compressive strength.")
    check("task plan concrete", tp_cc["outcome"] == "concrete_compressive_strength"
          and tp_cc["group"] is None, str(tp_cc))
    tp_none = C.task_plan_from_text(list(iris_vals), prof_iris,
                                    "Run the full chain and do not invent numbers.")
    check("task plan ignores unrelated text", tp_none["outcome"] is None and tp_none["group"] is None,
          str(tp_none))
    simple_prof = {"subject": C.infer_type(["S1", "S2", "S3", "S4"]),
                   "response": C.infer_type([1.1, 1.2, 1.3, 1.4]),
                   "group": C.infer_type(["A", "B", "A", "B"])}
    tp_simple = C.task_plan_from_text(list(simple_prof), simple_prof,
                                      "Is there a difference in response between groups?")
    check("task plan difference in", tp_simple["outcome"] == "response" and tp_simple["group"] == "group",
          str(tp_simple))

    tmp_csv = Path(tempfile.mkdtemp(prefix="step_test_csv_"))
    try:
        (tmp_csv / "noheader.csv").write_text(
            "5.1,3.5,1.4,0.2,setosa\n4.9,3.0,1.4,0.2,setosa\n6.3,3.3,6.0,2.5,virginica\n", encoding="utf-8")
        t_nh = C.read_csv_table(tmp_csv / "noheader.csv")
        check("headerless csv keeps all rows",
              len(t_nh.rows) == 3 and t_nh.columns[0] == "col_1" and len(t_nh.columns) == 5,
              str((t_nh.columns, len(t_nh.rows))))
        check("headerless csv row numbers", [r["__row__"] for r in t_nh.rows] == [1, 2, 3],
              str([r["__row__"] for r in t_nh.rows]))
        (tmp_csv / "header.csv").write_text(
            "sepal_length,sepal_width,species\n5.1,3.5,setosa\n4.9,3.0,setosa\n", encoding="utf-8")
        t_h = C.read_csv_table(tmp_csv / "header.csv")
        check("headed csv keeps header",
              t_h.columns == ["sepal_length", "sepal_width", "species"] and len(t_h.rows) == 2,
              str((t_h.columns, len(t_h.rows))))
    finally:
        shutil.rmtree(tmp_csv, ignore_errors=True)

    if failures:
        print("TEST FAIL: " + ", ".join(failures))
        return 1
    print("PASS audit")
    return 0


if __name__ == "__main__":
    sys.exit(main())
