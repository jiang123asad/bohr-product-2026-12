from collections import deque
def run(d):
    limit=d["depth"]
    if not 1<=limit<=6:raise ValueError("use a bounded query")
    queue=deque([(d["origin"],[],[d["origin"]])]);out=[]
    while queue:
        u,path,used=queue.popleft()
        for e in d["edges"]:
            if e["from"]!=u or e["to"] in used or e["relation"] not in d["relations"]:continue
            if e.get("status")!="confirmed" or not e.get("evidence") or e.get("context")!=d["context"]:continue
            p=path+[e];v=e["to"]
            if v==d["target"]:out.append(p)
            elif len(p)<limit:queue.append((v,p,used+[v]))
    return out

if __name__=="__main__":
    import json,sys
    from pathlib import Path
    data=json.loads(Path(sys.argv[1]).read_text(encoding="utf-8-sig"))
    print(json.dumps(run(data),ensure_ascii=False,indent=2,allow_nan=False))
