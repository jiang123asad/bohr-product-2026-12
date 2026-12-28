"""Descriptive statistics and exclusions by analysis column. No automatic trimming."""
import json,sys,math
from pathlib import Path
from collections import defaultdict
from statistics import mean,stdev
def quant(x,p):
    h=(len(x)-1)*p;i=math.floor(h);k=h-i
    return (1-k)*x[i]+k*x[min(i+1,len(x)-1)]
def describe(rows):
    ordered=sorted(v for _,v in rows)
    if not ordered:return dict(n=0)
    a,b,c=[quant(ordered,q) for q in (.25,.5,.75)]
    spread=c-a
    return dict(n=len(rows),mean=mean(ordered),sample_sd=stdev(ordered) if len(rows)>1 else None,
        median=b,q1=a,q3=c,minimum=ordered[0],maximum=ordered[-1],
        check_only=[i for i,v in rows if v<a-1.5*spread or v>c+1.5*spread])
def run(data):
    group=defaultdict(list);seen=set();audit=[];units=data['units']
    missing=data['missing'];raw=data['rows']
    for r in raw:
        i=r['id']
        if i in seen:raise ValueError('repeated row identifier')
        seen.add(i)
        g=r['group']
        if not isinstance(g,str) or not g.strip():raise ValueError('supply group label or record group exclusion separately')
        for field in units:
            dest=group[g,field];v=r[field];err=None
            if v is None or v in missing.get(field,[]):err='missing'
            elif type(v) not in (int,float) or not math.isfinite(v):err='inspect type and units'
            if err:audit.append(dict(id=i,field=field,group=g,reason=err,raw=v))
            else:dest.append([i,v])
    return dict(exclusions=audit,summary=[dict(group=g,field=f,unit=units[f],included_ids=[i for i,_ in values],
        **describe(values)) for (g,f),values in group.items()])
if __name__=='__main__':print(json.dumps(run(json.loads(Path(sys.argv[1]).read_text(encoding='utf8'))),indent=2,ensure_ascii=False,allow_nan=False))
