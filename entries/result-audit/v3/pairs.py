from statistics import mean,median
def run(d):
    m={}
    for r in d["rows"]:
        k=(r["split"],r["metric"],r["units"])
        t=m.setdefault(k,{})
        if r["model"] in t:raise ValueError("duplicate result")
        t[r["model"]]=r
    out=[];a,b=d["order"]
    for k,rs in m.items():
        if a not in rs or b not in rs or not rs[a].get("test_ids") or sorted(rs[a]["test_ids"])!=sorted(rs[b]["test_ids"]):
            out.append(dict(key=k,review="unmatched evaluation set"));continue
        out.append(dict(key=k,delta=rs[b]["value"]-rs[a]["value"],order=[b,a]))
    return out

if __name__=="__main__":
    import json,sys
    from pathlib import Path
    data=json.loads(Path(sys.argv[1]).read_text(encoding="utf-8-sig"))
    print(json.dumps(run(data),ensure_ascii=False,indent=2,allow_nan=False))
