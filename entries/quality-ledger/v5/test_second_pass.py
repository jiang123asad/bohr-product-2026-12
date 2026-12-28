from second_pass import run
a=dict(paper="A",item="bias",grade="unknown",location="appendix")
assert not run(dict(first=[a],second=[a]))
assert run(dict(first=[a],second=[dict(a,location="methods")]))[0]["changes"]==["location"]
assert run(dict(first=[a],second=[]))[0]["changes"]==["missing"]
print("PASS second_pass")
