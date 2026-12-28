"""Exact ordered packing into disjoint windows on one resource, in whole minutes."""
from pathlib import Path
import json,sys
def pack(windows,jobs):
    if not windows or not jobs:raise ValueError('empty calendar or jobs')
    def valid(x):return type(x) is int and x>=0
    last=0
    for a,b in windows:
        if not valid(a) or not valid(b) or a<last or b<=a:raise ValueError('invalid window or overlap')
        last=b
    total=sum(b-a for a,b in windows)
    if any(not valid(j['duration']) or not j['duration'] for j in jobs):raise ValueError('invalid duration')
    if len({j['id'] for j in jobs})!=len(jobs):raise ValueError('duplicate job')
    slack=total-sum(j['duration'] for j in jobs)
    pos=0;finish=0;slots=[]
    for j in jobs:
        release=j.get('release',0);due=j.get('due',last)
        if not valid(release) or not valid(due):raise ValueError('invalid timing')
        while pos<len(windows):
            a,b=windows[pos];start=max(finish,a,release)
            end=start+j['duration']
            if end<=min(due,b):
                slots.append(dict(job=j['id'],window=pos+1,start=start,end=end))
                finish=end
                break
            pos+=1
        else:return dict(placed=slots,first_blocked=j['id'],aggregate_slack=slack,status='infeasible in this order')
    return dict(placed=slots,aggregate_slack=slack,status='fits')
if __name__=='__main__':
    print(json.dumps(pack(**json.loads(Path(sys.argv[1]).read_text(encoding='utf8'))),indent=2))
