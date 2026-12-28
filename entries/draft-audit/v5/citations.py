"""Verify local citation links on a Pandoc Markdown working copy."""
import re,json,sys
from pathlib import Path
def doi(s):
    return re.sub(r'^(?:doi:\s*|https?://(?:dx\.)?doi\.org/)','',s.strip().casefold())
def inspect(body,records):
    entries={};bydoi={};errors=[];links=[]
    for r in records:
        k=r['key']
        if k in entries:errors.append(['duplicate key',k])
        entries[k]=r
        d=doi(r.get('doi',''))
        if d:
            if d in bydoi:errors.append(['shared DOI',k,bydoi[d]])
            bydoi[d]=k
        for f in ('title','author','year','source'):
            if not r.get(f):errors.append(['missing metadata',k,f])
    used=set()
    for n,s in enumerate(body.splitlines(),1):
        for k in re.findall(r'(?<![\w.])@([\w][\w.:/-]*)',s):
            k=k.rstrip('.:')
            if k not in entries:errors.append(['missing reference',n,k]);continue
            used.add(k)
            refs=[p for p in entries[k].get('support',[]) if p.get('line')==n and p.get('claim') and p['claim'] in s and p.get('locator') and p.get('excerpt')]
            if not refs:errors.append(['no passage for this claim',n,k])
            for e in refs:links.append(dict(key=k,source=entries[k]['source'],**e))
    return dict(citation_evidence=links,unused=sorted(set(entries)-used),errors=errors)
if __name__=='__main__':
    body,records=[Path(p).read_text(encoding='utf-8-sig') for p in sys.argv[1:]]
    result=inspect(body,json.loads(records))
    print(json.dumps(result,ensure_ascii=False,indent=2))
    if result['errors']:sys.exit(2)
