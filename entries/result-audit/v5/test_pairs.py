from pairs import run
a=dict(split="fold1",model="x",value=.75,test_ids=[1,3],metric="accuracy",units="fraction")
b=dict(a,model="y",value=1,test_ids=[3,1])
d=dict(order=["x","y"],rows=[a,b])
assert run(d)[0]["delta"]==.25
b["test_ids"]=[1,4]
assert "review" in run(d)[0]
print("PASS pairs")
