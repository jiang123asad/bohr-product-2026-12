"""Two-sided contrast, mean difference in the original unit. Inputs must already be validated."""
from math import isfinite,sqrt
from statistics import mean,variance
from scipy.stats import t
from pathlib import Path
import json,sys
def contrast(d):
    def read(rows):
        x={a:b for a,b in rows}
        if len(x)!=len(rows) or len(x)<2:raise ValueError('nonunique or insufficient IDs')
        if any(type(v) not in (int,float) or not isfinite(v) for v in x.values()):raise ValueError('clean values first')
        return x
    x,y=map(read,[d['x'],d['y']]);nx,ny=len(x),len(y)
    level=d['level'];kind=d['design']
    if not 0<level<1 or not d['unit']:raise ValueError('level and unit required')
    delta=mean(x.values())-mean(y.values())
    if kind=='paired':
        if x.keys()!=y.keys():raise ValueError('unmatched pairs')
        diff=[v-y[k] for k,v in x.items()];delta=mean(diff)
        se=sqrt(variance(diff)/nx);df=nx-1
    elif kind=='independent':
        if x.keys() & y.keys():raise ValueError('shared subject IDs')
        a,b=variance(x.values())/nx,variance(y.values())/ny
        se=sqrt(a+b)
        if not se:raise ValueError('zero sampling variance')
        df=(a+b)**2/(a*a/(nx-1)+b*b/(ny-1))
    else:raise ValueError('unsupported design')
    if not se:raise ValueError('degenerate differences')
    stat=delta/se;width=t.ppf((1+level)/2,df)*se
    return dict(design=kind,order='x minus y',n_x=nx,n_y=ny,unit=d['unit'],mean_difference=delta,
        standard_error=se,t=stat,df=df,p_two_sided=2*t.sf(abs(stat),df),level=level,
        interval=[delta-width,delta+width])
if __name__=='__main__':print(json.dumps(contrast(json.loads(Path(sys.argv[1]).read_text(encoding='utf8'))),indent=2,allow_nan=False))
