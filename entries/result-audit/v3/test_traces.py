from traces import run
x=dict(id="curve1",unit="a.u.",source="demo rows 1-4",xy=[[0,0],[1,4],[2,4],[3,2]])
r=run(dict(traces=[x]))[0]
assert r["net"]==2 and r["peak_points"]==[[1,4],[2,4]]
x["xy"][2][0]=1
assert "review" in run(dict(traces=[x]))[0]
print("PASS traces")
