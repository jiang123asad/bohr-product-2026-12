"""Check an explicit arithmetic ledger, never parse or execute supplied code."""
from decimal import Decimal as D,localcontext
import json,sys
from pathlib import Path
def replay(plan):
    seen={};rows=[]
    with localcontext() as ctx:
        ctx.prec=36
        for item in plan['steps']:
            k=item['id']
            if k in seen:raise ValueError('duplicate '+k)
            if not item.get('source'):raise ValueError('missing locator '+k)
            refs=item.get('args',[])
            vals=[seen[x][0] for x in refs];dims=[seen[x][1] for x in refs]
            op=item['op']
            if op=='given':
                v=D(str(item['value']));u=item['dim']
                if len(u)!=7 or any(type(i)!=int for i in u):raise ValueError('SI vector '+k)
            elif op in ('+','-','*','/'):
                x,y=vals;a,b=dims
                if op in ('+','-'):
                    if a!=b:raise ValueError('unit mismatch '+k)
                    v=x+y if op=='+' else x-y;u=a
                elif op=='*':v=x*y;u=[i+j for i,j in zip(a,b)]
                else:v=x/y;u=[i-j for i,j in zip(a,b)]
            elif op=='sqrt':
                x,=vals;a,=dims
                if any(i%2 for i in a):raise ValueError('fractional dimensions '+k)
                v=x.sqrt();u=[i//2 for i in a]
            else:raise ValueError('unknown operation '+op)
            if not v.is_finite():raise ValueError('nonfinite '+k)
            if 'expected_dim' in item and item['expected_dim']!=u:raise ValueError('unexpected dimension '+k)
            seen[k]=(v,u)
            row=dict(id=k,op=op,args=refs,value=str(v),dim=u,source=item['source'])
            if 'reported' in item:
                delta=v-D(str(item['reported']));tol=D(str(item['abs_tolerance']))
                if tol<0:raise ValueError('negative tolerance')
                row.update(delta=str(delta),within_tolerance=abs(delta)<=tol)
            rows.append(row)
    return rows
if __name__=='__main__':
    result=replay(json.loads(Path(sys.argv[1]).read_text(encoding='utf8')))
    print(json.dumps(result,ensure_ascii=False,indent=2))
