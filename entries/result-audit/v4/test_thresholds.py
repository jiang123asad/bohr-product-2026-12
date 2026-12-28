from thresholds import run
r=dict(id="r",metric="height",basis="synthetic",unit="mm",limit="1.20",operator=">")
x=dict(metric="height",id="x",unit="mm",value=1.2)
d=dict(values=[x],rules=[r,dict(r,id="s",operator=">=")])
assert [v["trigger"] for v in run(d)]==[False,True]
x["unit"]="cm"
assert "review" in run(d)[0]
print("PASS thresholds")
