"""Construct a reversible multi-source candidate union; do not resolve conflicts silently."""
import json,sys,re,unicodedata
from collections import defaultdict
from pathlib import Path
def normalize(raw):
    s=re.sub(r'^(https?://(?:dx\.)?doi\.org/|doi:\s*)','',raw.strip().lower())
    return s if re.fullmatch(r'10\.\d{4,9}/\S+',s) else None
def title(s):return re.sub(r'[\W_]+',' ',unicodedata.normalize('NFKC',s).casefold()).strip()
def combine(plan):
    groups=defaultdict(list);titles=defaultdict(set);ids=set();review=[]
    for r in plan['records']:
        i=r['id']
        if i in ids:raise ValueError('nonunique receipt id')
        ids.add(i)
        if not r.get('locator') or not r.get('query') or r['db'] not in plan['databases']:
            review.append([i,'provenance']);continue
        f=r['fields'];doi=normalize(f.get('doi') or '')
        k='doi:'+doi if doi else 'record:'+i
        if f.get('doi') and not doi:review.append([i,'verify identifier'])
        if f.get('title'):titles[title(f['title'])].add(k)
        groups[k].append(r)
    result=[]
    for k,records in groups.items():
        fields={};conflicts=[]
        for field in plan['fields']:
            values=[]
            for r in records:
                v=r['fields'].get(field)
                if v is not None and v!='':
                    values.append(dict(record=r['id'],source=r['db'],locator=r['locator'],query=r['query'],raw=v,
                                       key=normalize(v) if field=='doi' else v))
            different=set(json.dumps(v['key'],ensure_ascii=False,sort_keys=True) for v in values)
            if len(different)>1:conflicts.append(field)
            fields[field]=dict(values=values,value=values[0]['key'] if len(different)==1 else None)
        if conflicts:review.append([k,'field conflict',conflicts])
        result.append(dict(key=k,ids=[r['id'] for r in records],sources=sorted({r['db'] for r in records}),
                   fields=fields,conflicts=conflicts))
    for s,keys in titles.items():
        if s and len(keys)>1:review.append([s,'similar title only',sorted(keys)])
    return dict(candidates=result,review=review)
if __name__=='__main__':print(json.dumps(combine(json.loads(Path(sys.argv[1]).read_text(encoding='utf8'))),ensure_ascii=False,indent=2))
