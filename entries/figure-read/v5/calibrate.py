"""Per-axis least squares calibration. Pixel ranges describe reading sensitivity only."""
from pathlib import Path
from math import isfinite,log10,sqrt
import json,sys
def fit(axis):
    mode=axis['scale'];ticks=axis['ticks']
    if mode not in ['linear','log10'] or len(ticks)<2:raise ValueError('need two or more ticks on an unbroken numeric axis')
    ps=[float(p) for p,t in ticks];vs=[float(t) for p,t in ticks]
    if not all(map(isfinite,ps+vs)) or len(set(ps))!=len(ps) or len(set(vs))!=len(vs):raise ValueError('invalid ticks')
    ys=[log10(t) for t in vs] if mode=='log10' else vs
    n=len(ps);cx=sum(ps)/n;cy=sum(ys)/n
    a=sum((p-cx)*(v-cy) for p,v in zip(ps,ys))/sum((p-cx)**2 for p in ps)
    if not a:raise ValueError('flat axis')
    b=cy-a*cx;res=[p-(y-b)/a for p,y in zip(ps,ys)]
    tol=float(axis['tolerance_px'])
    if not isfinite(tol) or tol<0 or max(map(abs,res))>tol:raise ValueError('check ticks, axis type, break or image skew')
    def read(p,err):
        if not isfinite(p) or not isfinite(err) or err<0:raise ValueError('invalid reading')
        def f(x):return 10**(a*x+b) if mode=='log10' else a*x+b
        values=[f(p),f(p-err),f(p+err)]
        if not all(map(isfinite,values)):raise ValueError('overflow')
        return dict(value=values[0],sensitivity=sorted(values[1:]),outside=p-err<min(ps) or p+err>max(ps))
    return dict(scale=mode,slope=a,intercept=b,residual_px=res,two_ticks_only=n==2,ticks=ticks,unit=axis['unit']),read
def convert(panel):
    axes={};readers={};errors=[];points=[]
    for k,axis in panel['axes'].items():
        try:axes[k],readers[k]=fit(axis)
        except (ValueError,ArithmeticError,KeyError,TypeError) as exc:errors.append([k,str(exc)])
    for row in panel['points']:
        try:
            x=readers[row['xaxis']];y=readers[row['yaxis']]
            dx,dy=row['radius_px'];cx,cy=row['center']
            endpoints=[y(t,dy) for t in row.get('caps_y',[])]
            points.append(dict(record=row,x=x(cx,dx),y=y(cy,dy),caps_y=endpoints))
        except (ValueError,ArithmeticError,KeyError,TypeError) as exc:errors.append([row.get('id'),str(exc)])
    return dict(panel=panel['panel'],locator=panel['locator'],axes=axes,points=points,review=errors)
if __name__=='__main__':print(json.dumps(convert(json.loads(Path(sys.argv[1]).read_text(encoding='utf8'))),indent=2,ensure_ascii=False,allow_nan=False))
