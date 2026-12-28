from sensitivity import run
r=dict(id="1",batch="b",channel="c",unit="V",value=2)
x=run(dict(rows=[r,dict(r,id="2",value=10),dict(r,id="3",channel="d")]))
assert x[0]["leave_one_out"][1]["mean_shift"]==-4
assert x[1]["leave_one_out"][0]["mean_shift"] is None
print("PASS sensitivity")
