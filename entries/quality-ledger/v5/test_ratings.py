from ratings import run
a=dict(paper="A",item="design",grade="concern",reason="selection unclear",location="m",quote="volunteers",impact="limited generalization")
d=dict(sources={"A":{"m":"We recruited volunteers."}},rubric={"design":["concern","pass"],"bias":["low"]},ratings=[a])
assert run(d)["missing"]==[["A","bias"]]
d["ratings"].append(dict(paper="A",item="bias",grade="unknown",reason="appendix missing",next="obtain appendix"))
assert not run(d)["issues"] and run(d)["abstained"]
a["quote"]="randomized"
assert run(d)["issues"][0][1]=="no anchor"
print("PASS ratings")
