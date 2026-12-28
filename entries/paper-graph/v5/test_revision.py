from revision import run
a=[dict(id="r1",context="A"),dict(id="r2")]
b=[dict(id="r1",context="B"),dict(id="r3")]
r=run(dict(old=a,new=b,dependencies={"Q":["r1"],"S":["r9"]}))
assert r["changes"]=={"r1":"modified","r2":"missing","r3":"new"} and r["recheck"]==["Q"]
print("PASS revision")
