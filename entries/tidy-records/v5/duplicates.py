"""Record linkage suggestions, never destructive merges."""
from clean import *
from collections import defaultdict
def group(log,keys):
    if not {'source','locator','run'}<=set(keys):raise ValueError('preserve provenance and replicate')
    batches=defaultdict(list);hold=[]
    def signature(r):
        return tuple((k,D(v) if k in ['value','spread','low','high'] else v)
                     for k,v in sorted(r.items()) if k not in ['id','source','locator'])
    for r in log:
        raw=r['raw'];row=r['result']
        if r['issues'] or any(raw.get(k) is None or not str(raw[k]).strip() for k in keys):
            hold.append(r['id']);continue
        key=tuple(str(raw[k]) for k in keys)+(row['metric'],)
        batches[key].append((r['id'],signature(row)))
    candidates=[]
    for key,rows in batches.items():
        if len(rows)<2:continue
        candidates.append(dict(key=key,ids=[x[0] for x in rows],
            disposition='conflicting values' if len(set(x[1] for x in rows))>1 else 'check repeated extraction'))
    return dict(fields=keys+['metric'],review=candidates,incomplete=hold)
if __name__=='__main__':
    print(json.dumps(group(json.loads(Path(sys.argv[1]).read_text(encoding='utf8')),sys.argv[2:]),indent=2,ensure_ascii=False))
