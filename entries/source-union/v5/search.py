"""Execute field-scoped, conjunctive groups of synonym alternatives on local response rows."""
import re,json,sys,unicodedata
from pathlib import Path
def norm(t):return ' '.join(unicodedata.normalize('NFKC',t).casefold().split())
def match(text,needle):
    s=norm(needle)
    if not s:raise ValueError('empty alternative')
    return s in norm(text) if re.search(r'[\u3400-\u9fff]',s) else bool(re.search(r'(?<!\w)'+re.escape(s)+r'(?!\w)',norm(text)))
def search(plan,q):
    if not q['groups'] or not q['fields']:raise ValueError('empty query')
    rows=[]
    for r in plan['records']:
        if r['db']!=q['db']:continue
        fields={k:v for k,v in r['fields'].items() if k in q['fields'] and isinstance(v,str) and v.strip()}
        parts=[[(k,term) for term in g for k,v in fields.items() if match(v,term)] for g in q['groups']]
        excluded=[(k,term) for term in q.get('exclude',[]) for k,v in fields.items() if match(v,term)]
        missing=sorted(set(q['fields'])-fields.keys())
        status='excluded' if excluded else 'candidate' if all(parts) else 'incomplete' if missing else 'no match'
        rows.append(dict(id=r['id'],locator=r['locator'],matches=parts,negative=excluded,missing=missing,status=status))
    return dict(query=q,rows=rows)
if __name__=='__main__':print(json.dumps(search(*[json.loads(Path(f).read_text(encoding='utf8')) for f in sys.argv[1:]]),indent=2,ensure_ascii=False))
