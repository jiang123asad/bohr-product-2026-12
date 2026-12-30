"""Regression tests for parity.py using synthetic (non-official) samples."""
from parity import run

good = {
    "source": [
        {"id": "P1", "text": "The catalyst loading was 5 mg and the yield reached 40-60% after 2 h [12]."},
        {"id": "P2", "text": "Fig. 1 shows that the signal did not change at 25 °C (Eq. (3))."},
        {"id": "P3", "text": "Only samples with at least 3 replicates were included (Table 2)."},
    ],
    "target": [
        {"id": "P1", "text": "催化剂用量为 5 mg，2 h 后产率达到 40-60% [12]。"},
        {"id": "P2", "text": "图1 显示，在 25 °C 下信号未发生变化（式(3)）。"},
        {"id": "P3", "text": "仅纳入至少 3 次重复的样品（表2）。"},
    ],
}
r = run(good)
assert r["issues"] == [], r["issues"]
assert r["review"] == [], r["review"]
assert r["counts"]["aligned_segments"] == 3
assert r["alignment"]["order_ok"] is True
assert r["alignment"]["missing_in_target"] == [] and r["alignment"]["extra_in_target"] == []

seg = {
    "segments": [
        {"id": "Q1", "section": "title", "src": "A study of 10 samples [3-5].", "tgt": "一项纳入 10 个样品的研究 [3-5]。"},
        {"id": "Q2", "section": "body", "src": "Fig. 2 and Table 1 agree.", "tgt": "图2 与表1 一致。"},
    ]
}
r = run(seg)
assert r["issues"] == [], r["issues"]
assert r["review"] == [], r["review"]

bad = {
    "source": [
        {"id": "S1", "text": "The yield was 12.5 mg and Fig. 1 shows the result [12]."},
        {"id": "S2", "text": "The signal did not change and only 3 samples were used (Table 2)."},
        {"id": "S3", "text": "Samples were stored at 4 °C."},
        {"id": "S4", "text": "The rate was 40-60%."},
        {"id": "S5", "text": "No difference was observed in the baseline."},
    ],
    "target": [
        {"id": "S2", "text": "信号发生变化，使用了 3 个样品（表2）。"},
        {"id": "S1", "text": "产率为 12 mg，显示了结果。"},
        {"id": "S3", "text": "Samples were stored at 4 °C."},
        {"id": "S5", "text": ""},
        {"id": "S6", "text": "多余段。"},
    ],
}
r = run(bad)
kinds = [x["kind"] for x in r["issues"]]
assert "order_mismatch" in kinds
assert "missing_target" in kinds
assert "extra_target" in kinds
assert "empty_target" in kinds
assert r["counts"]["issue_kinds"]["order_mismatch"] == 1
assert r["alignment"]["missing_in_target"] == ["S4"]
assert r["alignment"]["extra_in_target"] == ["S6"]
assert r["alignment"]["order_ok"] is False
s1 = [x for x in r["issues"] if x.get("id") == "S1"]
assert {x["kind"] for x in s1} == {"missing_number", "added_number", "missing_marker"}
mn = next(x for x in s1 if x["kind"] == "missing_number")
assert mn["missing"] == ["1", "12.5"]
an = next(x for x in s1 if x["kind"] == "added_number")
assert an["added"] == ["12"]
mm = next(x for x in s1 if x["kind"] == "missing_marker")
assert {m["marker"] for m in mm["missing"]} == {"fig:1", "cit:12"}
s2 = [x for x in r["review"] if x.get("id") == "S2"]
assert len(s2) == 1 and s2[0]["kind"] == "negation_check"
assert set(s2[0]["groups"]) == {"negation", "only"}
s3 = [x for x in r["review"] if x.get("id") == "S3"]
assert [x["kind"] for x in s3] == ["identical_to_source"]
assert [x["kind"] for x in r["issues"] if x.get("id") == "S5"] == ["empty_target"]

dup = {
    "source": [{"id": "D1", "text": "Alpha 2 mg."}, {"id": "D1", "text": "Beta 3 mg."}],
    "target": [{"id": "D1", "text": "甲 2 mg。"}, {"id": "D2", "text": "乙 3 mg。"}],
}
r = run(dup)
assert r["alignment"]["duplicate_source"] == ["D1"]
assert r["alignment"]["extra_in_target"] == ["D2"]
assert r["counts"]["issue_kinds"]["duplicate_id"] == 1

u = {"source": [{"id": "U1", "text": "The dose was 5 mg."}], "target": [{"id": "U1", "text": "剂量为 5 克。"}]}
r = run(u)
assert r["issues"] == []
assert [x["kind"] for x in r["review"]] == ["unit_check"]

p = {"source": [{"id": "U2", "text": "The yield was 50%."}], "target": [{"id": "U2", "text": "产率为 50。"}]}
r = run(p)
assert r["issues"] == []
assert [x["kind"] for x in r["review"]] == ["unit_check"] and r["review"][0]["unit"] == "%"

p2 = {"source": [{"id": "U3", "text": "The yield was 50%."}], "target": [{"id": "U3", "text": "产率为 50％。"}]}
r = run(p2)
assert r["issues"] == [] and r["review"] == []

lr = {
    "source": [{"id": "L1", "text": "The catalyst was recovered by filtration and dried in a vacuum oven before reuse in the next cycle."}],
    "target": [{"id": "L1", "text": "催化剂回收。"}],
}
r = run(lr)
assert r["issues"] == []
assert [x["kind"] for x in r["review"]] == ["length_ratio"]
r = run({"source": lr["source"], "target": lr["target"], "length_ratio_bounds": [0.01, 3]})
assert r["review"] == []

mp = {"source": {"M1": "Fig. 3 shows 7 samples."}, "target": {"M1": "图3 显示 7 个样品。"}}
r = run(mp)
assert r["issues"] == [] and r["review"] == []

neg_ok = {"source": [{"id": "N0", "text": "This was not significant."}], "target": [{"id": "N0", "text": "这不显著。"}]}
r = run(neg_ok)
assert r["issues"] == [] and r["review"] == []

nl = {
    "source": [{"id": "N1", "text": "We used no less than 3 samples."}],
    "target": [{"id": "N1", "text": "我们使用了至少 3 个样品。"}],
}
r = run(nl)
assert r["issues"] == [] and r["review"] == []

sm = {"segments": [{"id": "X1", "src": "text 1 mg", "tgt": ""}]}
r = run(sm)
assert [x["kind"] for x in r["issues"]] == ["empty_target"]

print("PASS parity")
