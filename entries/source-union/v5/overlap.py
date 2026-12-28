"""Count database coverage at candidate level; flag unresolved rows."""
from union import *
from itertools import combinations
from collections import Counter
def report(plan):
    table=combine(plan);sets={db:set() for db in plan['databases']};missing=defaultdict(Counter)
    eligible=Counter();unmapped=set(r['id'] for r in plan['records'])
    for group in table['candidates']:
        unmapped.difference_update(group['ids'])
        for db in group['sources']:sets[db].add(group['key'])
    for row in plan['records']:
        if row['id'] in unmapped:continue
        source=row['db'];eligible[source]+=1
        missing[source].update(f for f in plan['fields'] if row['fields'].get(f) in (None,''))
    overlap=[dict(left=a,right=b,keys=sorted(sets[a]&sets[b])) for a,b in combinations(sets,2)]
    unique={a:sorted(s-set().union(*(t for b,t in sets.items() if a!=b))) for a,s in sets.items()}
    return dict(total_candidates=len(table['candidates']),only=unique,overlap=overlap,
       per_source={d:dict(records=eligible[d],candidates=len(sets[d]),missing=missing[d]) for d in sets},
       unassigned=sorted(unmapped),review=table['review'])
if __name__=='__main__':print(json.dumps(report(json.loads(Path(sys.argv[1]).read_text(encoding='utf8'))),indent=2,ensure_ascii=False))
