from routes import run
def edge(a,b):return {"from":a,"to":b,"relation":"cites","status":"confirmed","evidence":a+" p1","context":"literature"}
d=dict(origin="A",target="C",depth=2,relations=["cites"],context="literature",edges=[edge("A","B"),edge("B","A"),edge("B","C")])
assert len(run(d))==1
assert not run(dict(d,depth=1))
d["edges"][2]["status"]="tentative"
assert not run(d)
print("PASS routes")
