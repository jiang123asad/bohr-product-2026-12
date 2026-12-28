from domains import run
d=dict(domains=["design","bias"],concerns=["major"],items=[dict(id=str(i),domain="bias",grade=g,critical=True) for i,g in enumerate(["NA","unknown","major"])])
r=run(d)
assert r["bias"]["applicable"]==2 and r["bias"]["assessed"]==1
assert r["bias"]["critical"]==["2"] and not r["design"]["expected"]
print("PASS domains")
