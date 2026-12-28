def run(d):
    def index(rows):
        z={r["id"]:r for r in rows}
        if len(z)!=len(rows):raise ValueError("duplicate ID")
        return z
    a=index(d["old"]);b=index(d["new"])
    changes={i:("new" if i not in a else "missing" if i not in b else "modified") for i in sorted(a.keys()|b.keys()) if a.get(i)!=b.get(i)}
    return dict(changes=changes,recheck=[q for q,ids in d["dependencies"].items() if set(ids)&changes.keys()],rerun_discovery=bool(changes))

if __name__=="__main__":
    import json,sys
    from pathlib import Path
    data=json.loads(Path(sys.argv[1]).read_text(encoding="utf-8-sig"))
    print(json.dumps(run(data),ensure_ascii=False,indent=2,allow_nan=False))
