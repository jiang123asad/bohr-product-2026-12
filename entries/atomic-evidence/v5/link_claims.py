"""Review evidence clusters without erasing independent sources or qualifiers."""
from collections import defaultdict
from pathlib import Path
from itertools import combinations
import sys,json
def canonical(obj):
    return json.dumps(obj,sort_keys=True,ensure_ascii=False,separators=(',',':'))
def compare(data):
    groups=defaultdict(list);edges=[]
    for row in data['records']:
        c=row['claim'];key=tuple(canonical(c[k]) for k in ('subject','relation','object'))
        groups[key].append(row)
    for group in groups.values():
        for a,b in combinations(group,2):
            x,y=a['claim'],b['claim']
            if x['qualifiers']!=y['qualifiers']:label='different conditions'
            elif x['polarity']!=y['polarity']:
                label='opposite polarity' if {x['polarity'],y['polarity']}=={'positive','negative'} else 'modal difference'
            elif x['basis']!=y['basis']:label='different evidence class'
            elif a['spans']==b['spans']:label='check repeated extraction'
            else:label='parallel evidence'
            edges.append(dict(left=x['id'],right=y['id'],review=label))
    return edges
if __name__=='__main__':
    print(json.dumps(compare(json.loads(Path(sys.argv[1]).read_text(encoding='utf-8-sig'))),ensure_ascii=False,indent=2))
