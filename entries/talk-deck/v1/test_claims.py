from copy import deepcopy

from claims import _sentence_count, run


def base_plan():
    return {
        "brief": {
            "duration_s": 90,
            "max_slides": 3,
            "audience": "synthetic methods seminar",
            "must_keep": ["methods", {"role": "conclusion"}, {"page": 2}],
        },
        "source_numbers": ["N=30", "12%", "Fig. 2", "Table 1"],
        "slides": [
            {
                "no": 1,
                "role": "question",
                "title": "Synthetic question",
                "claim": "The synthetic cohort included 30 cases and was used to test whether the marker predicted response.",
                "bullets": ["This is a synthetic design only."],
                "evidence": {"section": "Introduction"},
                "numbers": ["30"],
                "notes": "Frame the question for a methods audience, define response, and avoid claiming clinical utility.",
                "seconds": 30,
            },
            {
                "no": 2,
                "role": "methods",
                "title": "Synthetic assay",
                "claim": "The assay measured the marker in two batches with a prespecified threshold.",
                "bullets": ["The threshold was fixed before analysis."],
                "evidence": {"section": "Methods 2.1"},
                "numbers": [],
                "notes": "Explain why batches were prespecified and note that no digit on this page is an estimate of effect.",
                "seconds": 30,
            },
            {
                "no": 3,
                "role": "conclusion",
                "title": "Synthetic result",
                "claim": "Accuracy reached 12% in the synthetic sample (Fig. 2).",
                "bullets": ["Table 1 reports the synthetic result."],
                "evidence": {"fig": "Fig. 2", "table": "Table 1"},
                "numbers": ["12"],
                "notes": "Interpret 12% only as a synthetic illustration; the figure and table are teaching labels, not experimental evidence.",
                "seconds": 30,
            },
        ],
    }


def codes(result, category):
    return {item["code"] for item in result["issues"][category]}


def write_like(spec, page, key, value):
    spec = deepcopy(spec)
    spec["slides"][page - 1][key] = value
    return spec


plan = base_plan()
valid = run(plan)
assert valid["ok"], valid
assert valid["summary"]["slide_count"] == 3
assert valid["summary"]["total_seconds"] == 90
assert valid["summary"]["source_number_count"] == 4
assert not any(valid["issues"].values())

mapped = deepcopy(plan)
mapped["source_numbers"] = {
    "Introduction": ["N=30"],
    "Methods 2.1": [],
    "Fig. 2": ["12%", "2"],
    "Table 1": ["1"],
}
assert run(mapped)["ok"], run(mapped)

spec = deepcopy(plan)
spec["brief"]["max_slides"] = 2
result = run(spec)
assert "too_many_slides" in codes(result, "structure")

spec = deepcopy(plan)
spec["slides"][0]["seconds"] = 70
result = run(spec)
assert "over_duration" in codes(result, "time")

spec = deepcopy(plan)
del spec["slides"][0]["seconds"]
result = run(spec)
assert "missing_or_invalid_seconds" in codes(result, "time")

result = run(write_like(plan, 1, "claim", ""))
assert "missing_claim" in codes(result, "claim")

result = run(write_like(plan, 2, "claim", "First sentence. Second sentence."))
assert "multiple_claims" in codes(result, "claim")

spec = deepcopy(plan)
spec["slides"][1]["evidence"] = {}
result = run(spec)
assert "missing_evidence" in codes(result, "evidence")

spec = write_like(plan, 3, "claim", "Accuracy reached 21% in the synthetic sample (Fig. 2).")
result = run(spec)
assert "unknown_number" in codes(result, "numbers")
assert any(item["value"] == "21" for item in result["issues"]["numbers"])

spec = deepcopy(plan)
spec["slides"][0]["bullets"] = ["p1", "p2", "p3", "p4", "p5", "p6", "x" * 121]
result = run(spec)
assert {"too_many_bullets", "long_bullet"} <= codes(result, "density")

result = run(write_like(plan, 1, "notes", ""))
assert "empty_notes" in codes(result, "notes")

spec = deepcopy(plan)
slide = spec["slides"][2]
slide["notes"] = " ".join([slide["title"], slide["claim"], *slide["bullets"]])
result = run(spec)
assert "notes_repeat_screen" in codes(result, "notes")

spec = deepcopy(plan)
spec["brief"]["must_keep"] = ["methods", {"role": "limitations"}, {"page": 2}]
result = run(spec)
assert "missing_must_keep" in codes(result, "must_keep")
assert {"role": "limitations"} in result["summary"]["must_keep_missing"]

spec = deepcopy(plan)
spec["brief"]["must_keep"] = ["methods", {"role": "conclusion"}, {"page": 9}]
result = run(spec)
assert "missing_must_keep" in codes(result, "must_keep")
assert {"page": 9} in result["summary"]["must_keep_missing"]

assert _sentence_count("One claim, with 12.5% and Fig. 2.") == 1
assert _sentence_count("First sentence. Second sentence.") == 2
assert _sentence_count("First sentence。Second sentence。") == 2

print("PASS claims")
