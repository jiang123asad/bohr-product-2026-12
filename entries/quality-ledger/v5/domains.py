from collections import Counter
def run(d):
    required=set(d["domains"]);seen=set();out={}
    for i in d["items"]:
        if i["id"] in seen or i["domain"] not in required:raise ValueError("duplicate or invalid domain")
        seen.add(i["id"])
    for k in sorted(required):
        rows=[r for r in d["items"] if r["domain"]==k]
        flags=Counter(r["grade"] for r in rows)
        applied=len(rows)-flags["NA"]
        out[k]=dict(counts=flags,expected=len(rows),applicable=applied,
             assessed=applied-flags["unknown"],unknown=[r["id"] for r in rows if r["grade"]=="unknown"],
             critical=[r["id"] for r in rows if r.get("critical") and r["grade"] in d["concerns"]])
    return out

if __name__=="__main__":
    import json,sys
    from pathlib import Path
    data=json.loads(Path(sys.argv[1]).read_text(encoding="utf-8-sig"))
    print(json.dumps(run(data),ensure_ascii=False,indent=2,allow_nan=False))
