def run(d):
    issues=[];seen=set();hold=[]
    for r in d["ratings"]:
        key=(r["paper"],r["item"])
        if key in seen:issues.append([key,"duplicate"])
        seen.add(key)
        if r["item"] not in d["rubric"] or r["paper"] not in d["sources"]:issues.append([key,"scope"]);continue
        if not r.get("reason"):issues.append([key,"no rationale"])
        if r["grade"] in ("unknown","NA"):
            if r["grade"]=="unknown":
                hold.append(key)
                if not r.get("next"):issues.append([key,"no recovery"])
        elif r["grade"] not in d["rubric"][r["item"]]:issues.append([key,"invalid grade"])
        else:
            text=d["sources"][r["paper"]].get(r.get("location"),"")
            if not r.get("quote","").strip() or r["quote"] not in text:issues.append([key,"no anchor"])
            if not r.get("impact"):issues.append([key,"missing impact"])
    missing=[[p,k] for p in d["sources"] for k in d["rubric"] if (p,k) not in seen]
    return dict(issues=issues,missing=missing,abstained=hold)

if __name__=="__main__":
    import json,sys
    from pathlib import Path
    data=json.loads(Path(sys.argv[1]).read_text(encoding="utf-8-sig"))
    print(json.dumps(run(data),ensure_ascii=False,indent=2,allow_nan=False))
