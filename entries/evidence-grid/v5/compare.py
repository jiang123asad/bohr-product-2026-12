"""Test exact comparability of normalized study arms, retaining all blockers."""
import json,sys
from pathlib import Path
from itertools import combinations
base=['task','metric','units','material','pollutant','budget','dataset','comparator','time','direction']
def check(data):
    fields=list(dict.fromkeys(base+data.get('additional',[])))
    rows=data['arms']
    if len(set(r['id'] for r in rows))!=len(rows):raise ValueError('duplicate arm')
    out=[]
    for a,b in combinations(rows,2):
        mismatch=[];gaps=[];skipped=[]
        for f in fields:
            def valid(r):
                return r.get(f) is not None and r.get(f)!='' and r.get('evidence',{}).get(f)
            if f in data.get('not_applicable',{}) and data['not_applicable'][f] and all(r.get(f) is None for r in (a,b)):
                skipped.append([f,data['not_applicable'][f]]);continue
            if not valid(a) or not valid(b):gaps.append(f)
            elif a[f]!=b[f]:mismatch.append([f,a[f],b[f]])
        state='different conditions' if mismatch else 'insufficient evidence' if gaps else 'review for quantitative comparison'
        out.append(dict(pair=[a['id'],b['id']],state=state,differences=mismatch,gaps=gaps,not_applicable=skipped))
    return out
if __name__=='__main__':print(json.dumps(check(json.loads(Path(sys.argv[1]).read_text(encoding='utf8'))),indent=2,ensure_ascii=False))
