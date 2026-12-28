def run(d):
    def index(rs):
        m={(r["paper"],r["item"]):r for r in rs}
        if len(m)!=len(rs):raise ValueError("duplicate review")
        return m
    a=index(d["first"]);b=index(d["second"]);out=[]
    for k in sorted(a.keys()|b.keys()):
        changes=["missing"] if k not in a or k not in b else [f for f in ["grade","location","quote","reason","impact"] if a[k].get(f)!=b[k].get(f)]
        if changes:out.append(dict(key=k,changes=changes))
    return out

if __name__=="__main__":
    import json,sys
    from pathlib import Path
    data=json.loads(Path(sys.argv[1]).read_text(encoding="utf-8-sig"))
    print(json.dumps(run(data),ensure_ascii=False,indent=2,allow_nan=False))
