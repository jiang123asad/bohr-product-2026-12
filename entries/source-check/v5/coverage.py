"""Reconcile mandatory review facets with findings, including negative checks."""
from review import review
from pathlib import Path
import json,sys
def cover(root,plan,checklist):
    ref=review(root,plan)
    valid=set(ref['mechanical_pass'])-{k for k,_ in ref['review']}
    expected=checklist['required']
    if not expected or len(set(expected))!=len(expected):raise ValueError('need distinct facet IDs')
    groups={};errors=[]
    for r in checklist['checks']:
        k=r['facet_id']
        if k not in expected or k in groups:errors.append([k,'unknown or duplicate']);continue
        groups[k]=r
        if not r.get('reason'):errors.append([k,'missing review note'])
        status=r['status']
        if status not in ['checked','partial','unavailable']:errors.append([k,'bad state'])
        if status!='unavailable' and (not r.get('sections') or not r.get('ids')):errors.append([k,'no evidence of review'])
        if status!='checked' and not r.get('next_step'):errors.append([k,'missing handover'])
        for idx in r.get('ids',[]):
            if idx not in valid:errors.append([k,'unverified finding',idx])
    used={i for g in groups.values() for i in g.get('ids',[])}
    return dict(unchecked=[k for k in expected if k not in groups],
        deferred=[k for k,g in groups.items() if g['status']!='checked'],
        orphaned=sorted(valid-used),errors=errors,replay_errors=ref['review'])
if __name__=='__main__':
    a,b=map(Path,sys.argv[1:])
    print(json.dumps(cover(a.parent,*[json.loads(p.read_text(encoding='utf8')) for p in [a,b]]),indent=2,ensure_ascii=False))
