"""Check row conservation and compare the exported CSV against source records and the ledger."""
from clean import *
from collections import Counter
from duplicates import group
def check(src,cfg,out,keys):
    def load(p):return json.loads(p.read_text(encoding='utf8'))
    errors=[]
    raw=load(src);cfgdata=load(cfg)
    ledger=load(out/'changes.json')
    with (out/'normalized.csv').open(encoding='utf-8-sig',newline='') as f:
        rd=csv.DictReader(f);rows=list(rd)
        if len(rd.fieldnames)!=len(set(rd.fieldnames)):errors.append('duplicate columns')
    ids=[r['id'] for r in raw]
    if len(set(ids))!=len(ids):errors.append('duplicate input id')
    for name,items in [('table',rows),('changes',ledger)]:
        if Counter(ids)!=Counter(r['id'] for r in items):errors.append(name+' ID mismatch')
    original={r['id']:r for r in raw}
    byid={r['id']:r for r in rows}
    expected,rerun,q=clean(raw,cfgdata)
    if rerun!=ledger:errors.append('ledger does not match rerun')
    if load(out/'review.json')!=q:errors.append('review differs')
    hashes=load(out/'manifest.json')
    for p in [src,cfg]:
        if hashes.get(p.name)!=hashlib.sha256(p.read_bytes()).hexdigest():errors.append('changed '+p.name)
    for r in expected:
        i=r['id'];t=byid.get(i,{})
        if any(str(r.get(k) or '')!=t.get(k) for k in set(r)|set(t)):errors.append('table mismatch '+i)
    link=group(rerun,keys)
    hold=set(link['incomplete'])
    for pair in link['review']:hold.update(pair['ids'])
    points=[r['id'] for r in expected if r.get('type')=='point' and r['id'] not in hold]
    return dict(errors=errors,total=len(ids),types=Counter(r.get('type','unparsed') for r in expected),
                duplicate_review=link,point_candidates=[] if errors else points)
if __name__=='__main__':
    report=check(*map(Path,sys.argv[1:4]),sys.argv[4:])
    print(json.dumps(report,ensure_ascii=False,indent=2))
    if report['errors']:sys.exit(2)
