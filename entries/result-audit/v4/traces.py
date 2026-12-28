import math
def run(d):
    out=[];seen=set()
    for a in d["traces"]:
        i=a["id"]
        if i in seen:raise ValueError("repeated trace id")
        seen.add(i);xy=a["xy"]
        if len(xy)<2 or not a.get("unit") or not a.get("source") or not all(type(v) in (int,float) and math.isfinite(v) for p in xy for v in p):
            out.append(dict(id=i,review="incomplete"));continue
        if any(q[0]<=p[0] for p,q in zip(xy,xy[1:])):
            out.append(dict(id=i,review="non-increasing coordinate, inspect acquisition order"));continue
        y=[p[1] for p in xy];peak=max(y)
        out.append(dict(id=i,source=a["source"],unit=a["unit"],n=len(y),net=y[-1]-y[0],peak=peak,
            peak_points=[p for p in xy if p[1]==peak],minimum=min(y),peak_to_end=peak-y[-1]))
    return out

if __name__=="__main__":
    import json,sys
    from pathlib import Path
    data=json.loads(Path(sys.argv[1]).read_text(encoding="utf-8-sig"))
    print(json.dumps(run(data),ensure_ascii=False,indent=2,allow_nan=False))
