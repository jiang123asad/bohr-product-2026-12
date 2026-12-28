"""Resolve only explicit claim dependencies inside a single identified version."""
import json,sys
from pathlib import Path
def expand(doc):
    rows=doc['claims'];nodes={r['id']:r for r in rows}
    if len(nodes)!=len(rows):raise ValueError('duplicate claim id')
    if not all(doc.get(k) for k in ('document','version','source')):raise ValueError('identify the version')
    def visit(i,path):
        if i in path:raise ValueError('dependency cycle '+str(i))
        if i not in nodes:raise ValueError('unavailable parent '+str(i))
        r=nodes[i]
        if not r.get('locator') or not r.get('limits'):raise ValueError('missing evidence')
        parents=r.get('parents',[])
        if len(parents)>1 and r.get('join')!='alternative':
            raise ValueError('unresolved dependency semantics')
        alternatives=[]
        for j in parents:
            alternatives+=visit(j,path+[i])
            if len(alternatives)>256:raise ValueError('too many alternatives')
        evidence=dict(claim=i,location=r['locator'],additional_limits=r['limits'])
        return [a+[evidence] for a in alternatives or [[]]]
    out=[]
    for r in rows:
        try:out.append(dict(id=r['id'],chains=visit(r['id'],[])))
        except ValueError as e:out.append(dict(id=r['id'],review=str(e)))
    return dict(document=doc['document'],version=doc['version'],source=doc['source'],chains=out)
if __name__=='__main__':
    print(json.dumps(expand(json.loads(Path(sys.argv[1]).read_text(encoding='utf8'))),indent=2,ensure_ascii=False))
