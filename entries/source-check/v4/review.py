"""Replay quoted passages against local plain-text snapshots, with explicit locators."""
import sys,json,hashlib
from pathlib import Path
def review(root,plan):
    root=Path(root).resolve()
    docs={};hashes={}
    errors=[];verified=[];ids=set()
    for k,name in plan['snapshots'].items():
        p=(root/name).resolve()
        if root not in p.parents:raise ValueError('outside working directory')
        raw=p.read_bytes();hashes[k]=hashlib.sha256(raw).hexdigest()
        docs[k]=raw.decode('utf-8-sig').splitlines()
    def anchor(a):
        if not a or a.get('doc') not in docs or not a.get('locator'):return False
        lines=docs[a['doc']];i=a['start'];j=a['end']
        return (type(i)==type(j)==int and 1<=i<=j<=len(lines) and a['quote'].strip()
                and '\n'.join(lines[i-1:j]).count(a['quote'])==1)
    for f in plan['findings']:
        key=f['id'];problems=[]
        if key in ids:problems.append('duplicate id')
        ids.add(key)
        if not anchor(f.get('claim')):problems.append('claim not uniquely located')
        if not all(f.get(k) for k in ('facet','reason','action','severity','decision')):problems.append('incomplete finding')
        if f.get('decision') not in ['supports','partial','contradicts','unknown','suggestion']:problems.append('unknown label')
        evidence=f.get('evidence',[])
        if not evidence and f.get('decision') not in ('unknown','suggestion'):problems.append('unsupported verdict')
        if any(not anchor(e) for e in evidence):problems.append('recheck evidence location')
        if problems:errors.append([key,problems])
        else:verified.append(key)
    return dict(snapshot_sha256=hashes,mechanical_pass=verified,review=errors)
if __name__=='__main__':
    p=Path(sys.argv[1])
    result=review(p.parent,json.loads(p.read_text(encoding='utf-8-sig')))
    print(json.dumps(result,ensure_ascii=False,indent=2))
    if result['review']:raise SystemExit(2)
