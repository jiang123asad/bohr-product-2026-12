"""Recompute arithmetic bounds on rounded summaries; no inferred observations."""
import json,sys
from decimal import Decimal as D, localcontext, ROUND_FLOOR,ROUND_CEILING
from pathlib import Path

def numeric(x):
    if not isinstance(x,str):raise ValueError('Use quoted decimal values')
    v=D(x)
    if not v.is_finite() or abs(v.adjusted())>100 or len(v.as_tuple().digits)>50:raise ValueError('Check decimal')
    return v

def interval(row):
    value=numeric(row['value'])
    if not row.get('source') or not row.get('precision_basis'):raise ValueError('Locate each value and rounding convention')
    if row.get('exact') is True:
        if 'quantum' in row:raise ValueError('exact and rounded are exclusive')
        return value,value
    if row.get('rounding')!='nearest':raise ValueError('unverified rounding rule')
    q=numeric(row['quantum'])
    if q<=0 or value%q:raise ValueError('incompatible rounding increment')
    return value-q/2,value+q/2

def evaluate(job):
    with localcontext() as c:
        c.prec=300
        a,b=job['baseline'],job['comparison']
        if not job.get('comparability_evidence'):raise ValueError('Explain why a contrast is meaningful')
        for key in ('metric','population','split','unit','aggregation'):
            if not a.get(key) or a[key]!=b.get(key):raise ValueError('unmatched '+key)
        x,y=interval(a);u,v=interval(b)
        if a['unit'] in ('%','fraction'):
            limit=100 if a['unit']=='%' else 1
            if job.get('bounded_proportion') is True:
                if not job.get('bounds_source'):raise ValueError('Locate range constraint')
                x=max(D(0),x);u=max(D(0),u);y=min(D(limit),y);v=min(D(limit),v)
                if x>y or u>v:raise ValueError('outside stated support')
        lo,hi=u-y,v-x
        report=dict(inputs=[[str(x),str(y)],[str(u),str(v)]],
                    difference=[str(lo),str(hi)],unit='percentage points' if a['unit']=='%' else a['unit'],
                    direction='positive' if lo>0 else 'negative' if hi<0 else 'envelope includes zero',
                    scope='rounding envelope only; no uncertainty model or significance test')
        if x<=0:
            report['relative_percent']=None
            report['reason']='baseline not strictly positive over envelope'
        else:
            def ratios(direction):
                c.rounding=direction
                return [(z/w-1)*100 for z in (u,v) for w in (x,y)]
            c.prec=28
            report['relative_percent']=[str(r if r else 0) for r in (min(ratios(ROUND_FLOOR)),max(ratios(ROUND_CEILING)))]
        return report

if __name__=='__main__':
    print(json.dumps(evaluate(json.loads(Path(sys.argv[1]).read_text(encoding='utf8'))),indent=2))

