from statistics import mean,median
def run(d):
    if len({r["id"] for r in d["rows"]})!=len(d["rows"]):raise ValueError("duplicate id")
    groups={}
    for r in d["rows"]:groups.setdefault((r["batch"],r["channel"],r["unit"]),[]).append(r)
    out=[]
    for key,rows in groups.items():
        xs=[r["value"] for r in rows]
        effects=[]
        for j,r in enumerate(rows):
            rest=xs[:j]+xs[j+1:]
            effects.append(dict(id=r["id"],mean_shift=mean(rest)-mean(xs) if rest else None))
        out.append(dict(group=key,n=len(xs),mean=mean(xs),median=median(xs),leave_one_out=effects))
    return out

if __name__=="__main__":
    import json,sys
    from pathlib import Path
    data=json.loads(Path(sys.argv[1]).read_text(encoding="utf-8-sig"))
    print(json.dumps(run(data),ensure_ascii=False,indent=2,allow_nan=False))
