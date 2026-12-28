"""Exact affine conversions for quantities with explicit units and anchored provenance."""
import re,sys,json,csv,hashlib
from decimal import Decimal as D,localcontext
from pathlib import Path
N=r'[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?'
def convert(raw,scale,offset):
    with localcontext() as ctx:
        ctx.prec=60
        s=raw.strip().replace('−','-')
        a,b=D(scale),D(offset)
        if not a.is_finite() or a<=0 or not b.is_finite():raise ValueError('invalid rule')
        def apply(x):return str(D(x)*a+b)
        m=re.fullmatch(r'(<=|>=|<|>|≤|≥)?\s*('+N+r')',s)
        if m:return {'type':'bound' if m[1] else 'point','op':m[1] or '=','value':apply(m[2])}
        m=re.fullmatch(r'('+N+r')\s*(±|\+/-|–|to|\.\.)\s*('+N+r')',s)
        if not m:raise ValueError('unparsed')
        x,sep,y=m.groups()
        if sep in ('±','+/-'):
            if D(y)<0:raise ValueError('negative spread')
            return {'type':'plus_minus','value':apply(x),'spread':str(D(y)*a)}
        if D(x)>D(y):raise ValueError('reversed endpoints')
        return {'type':'interval','low':apply(x),'high':apply(y)}
def clean(data,config):
    out=[];log=[];review=[];seen=set()
    for r in data:
        i=r['id'];problems=[]
        if not i or i in seen:raise ValueError('missing or repeated row identifier')
        seen.add(i)
        row=dict(id=i,source=r.get('source'),locator=r.get('locator'))
        if not row['source'] or not row['locator']:problems.append('source gap')
        matches=[rule for rule in config['rules'] if r['field'] in rule['fields'] and r['unit']==rule['from']]
        action=None
        if r['raw'].strip() in config['missing']:problems.append('missing')
        elif len(matches)!=1:problems.append('ambiguous or unknown field/unit')
        else:
            action=matches[0]
            row.update(metric=action['metric'],unit=action['to'])
            try:row.update(convert(r['raw'],action['scale'],action.get('offset','0')))
            except (ValueError,ArithmeticError) as e:problems.append(str(e))
        row['status']='hold' if problems else 'converted'
        out.append(row);log.append(dict(id=i,raw=r,rule=action,result=row,issues=problems))
        if problems:review.append(dict(id=i,issues=problems))
    return out,log,review
def export(src,config,dest):
    dest.mkdir(parents=True,exist_ok=False)
    records,rules=[json.loads(p.read_text(encoding='utf-8-sig')) for p in [src,config]]
    rows,log,review=clean(records,rules)
    with (dest/'normalized.csv').open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,'id source locator metric type op value spread low high unit status'.split())
        w.writeheader();w.writerows(rows)
    for name,content in [('changes',log),('review',review),('manifest',{p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in [src,config]})]:
        (dest/(name+'.json')).write_text(json.dumps(content,ensure_ascii=False,indent=2),encoding='utf8')
    print(len(rows),'rows',len(review),'review')
if __name__=='__main__':export(*map(Path,sys.argv[1:]))
