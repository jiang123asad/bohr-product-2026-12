"""Offline two-lane retrieval on a manifest of authorised source segments."""
import json,sys,re,unicodedata,hashlib
from pathlib import Path
from collections import defaultdict
def norm(v):
    return ' '.join(unicodedata.normalize('NFKC',v).casefold().split())
def number(v):
    return re.sub(r'[\s,./\-]','',norm(v)).upper()
def seen(text,term):
    q=norm(term)
    if not q:raise ValueError('empty term')
    if not q.isascii():return q in norm(text)
    return bool(re.search(r'(?<![a-z0-9])'+re.escape(q)+r'(?![a-z0-9])',norm(text)))

def check(records):
    keys=set()
    for row in records:
        k=row['id']
        if not k or k in keys:raise ValueError('invalid or repeated record id')
        keys.add(k)
        if row.get('access')!='allowed':continue
        if not row.get('source'):raise ValueError('missing provenance '+k)
        for m in row.get('numbers',[]):
            if not all(m.get(a) for a in ['role','value','location']):raise ValueError('incomplete number '+k)
        for s in row.get('segments',[]):
            if not s.get('location') or not s.get('field'):raise ValueError('unlocated segment '+k)
    return records

def search(records,query):
    result=[];mode=query['mode']
    for row in check(records):
        audit=dict(id=row['id'],matches=[],decision='no_match')
        result.append(audit)
        if row.get('access')!='allowed':audit['decision']='restricted';continue
        if mode=='number':
            want=number(query['value'])
            if not want:raise ValueError('empty number')
            for n in row.get('numbers',[]):
                if number(n['value'])==want:
                    audit['matches'].append(n)
            if audit['matches']:audit['decision']='exact_field' if any(x['role']==query['role'] for x in audit['matches']) else 'other_role_only'
        elif mode=='topic':
            groups=query['groups'];matched=set()
            if not groups or not all(groups):raise ValueError('empty concept')
            for i,group in enumerate(groups):
                for s in row.get('segments',[]):
                    if query.get('fields') and s['field'] not in query['fields']:continue
                    for synonym in group:
                        if seen(s['text'],synonym):
                            matched.add(i)
                            audit['matches'].append(dict(group=i,term=synonym,field=s['field'],location=s['location']))
            audit['coverage']=[len(matched),len(groups)]
            audit['decision']='candidate' if len(matched)==len(groups) else 'partial' if matched else 'no_match'
        else:raise ValueError('specify number or topic')
    return result

def links(records):
    anchors=defaultdict(list)
    for r in check(records):
        if r.get('access')!='allowed':continue
        for n in r.get('numbers',[]):
            if n['role'] in ['priority','application']:
                anchors[n['role'],number(n['value'])].append((r['id'],n['location']))
    return [dict(role=k[0],value=k[1],evidence=v,status='shared field only') for k,v in anchors.items() if len({x[0] for x in v})>1]

def run(src,dest):
    p=Path(src);plan=json.loads(p.read_text(encoding='utf-8-sig'))
    records=plan['records'];ledger=[]
    for q in plan['queries']:ledger.append(dict(query=q,results=search(records,q)))
    report=dict(input_sha256=hashlib.sha256(p.read_bytes()).hexdigest(),runs=ledger,shared_fields=links(records),
                scope='Local manifest only. Review originals, versions and permissions before reporting.')
    Path(dest).write_text(json.dumps(report,indent=2,ensure_ascii=False),encoding='utf8')
    for r in ledger:print(r['query']['mode'],[(a['id'],a['decision']) for a in r['results']])
if __name__=='__main__':run(*sys.argv[1:])
