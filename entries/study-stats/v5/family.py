"""Holm adjustment for one explicitly enumerated hypothesis family."""
from pathlib import Path
import sys,json
def holm(family):
    rows=family['tests'];m=len(rows)
    ids=[r['id'] for r in rows];planned=family['planned']
    if not m or len(set(ids))!=m or sorted(ids)!=sorted(planned):raise ValueError('reconcile planned hypotheses')
    if not 0<family['alpha']<1:raise ValueError('invalid alpha')
    if any(type(r['p']) not in (int,float) or not 0<=r['p']<=1 for r in rows):raise ValueError('verify all p values')
    order=sorted(rows,key=lambda r:r['p'])
    adjusted={};prev=0
    for j,r in enumerate(order):
        prev=max(prev,min(1,(m-j)*r['p']))
        adjusted[r['id']]=prev
    return [dict(r,p_holm=adjusted[r['id']],reject=adjusted[r['id']]<=family['alpha']) for r in rows]
if __name__=='__main__':print(json.dumps(holm(json.loads(Path(sys.argv[1]).read_text(encoding='utf8'))),indent=2))
