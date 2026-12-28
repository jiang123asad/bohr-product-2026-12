def run(d):
    nodes={v["id"]:v for v in d["nodes"]}
    if len(nodes)!=len(d["nodes"]):raise ValueError("duplicate node")
    def ok(v):
        s=d["text"].get(v["source"],{}).get(v["paragraph"],"")
        return v["quote"].strip() and s.count(v["quote"])==1
    bad=[k for k,v in nodes.items() if not ok(v) or v["mention"] not in v["quote"]]
    errors=[];passed=[];seen=set()
    for e in d["edges"]:
        i=e["id"];a=e["from"];b=e["to"]
        if i in seen:raise ValueError("edge ID repeated")
        seen.add(i)
        if not all(x in nodes and x not in bad for x in (a,b)):errors.append([i,"endpoint"])
        elif [nodes[a]["type"],nodes[b]["type"]] not in d["schema"].get(e["relation"],[]):errors.append([i,"direction or type"])
        elif not ok(e) or not e.get("context"):errors.append([i,"evidence"])
        else:passed.append(i)
    return dict(bad_nodes=bad,review=errors,anchored_edges=passed)

if __name__=="__main__":
    import json,sys
    from pathlib import Path
    data=json.loads(Path(sys.argv[1]).read_text(encoding="utf-8-sig"))
    print(json.dumps(run(data),ensure_ascii=False,indent=2,allow_nan=False))
