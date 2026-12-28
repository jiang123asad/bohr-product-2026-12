"""Check reported percentages at their stated precision and compare repeated results."""
import json,sys,re
from decimal import Decimal,ROUND_HALF_UP
from pathlib import Path
def check(text,plan):
    lines=text.splitlines();errors=[];matches=[]
    for result in plan:
        n,d=result['counts']
        if not all(type(x) is int for x in (n,d)) or not 0<=n<=d or not d:
            errors.append([result['id'],'invalid source counts']);continue
        observed=set()
        for item in result['mentions']:
            tag=[result['id'],item['section'],item['line']]
            i=item['line'];frag=item['quote']
            if not (1<=i<=len(lines) and frag and frag in lines[i-1]):
                errors.append(tag+['stale location']);continue
            observed.add(item['section'])
            if item['context']!=result['context']:errors.append(tag+['context mismatch'])
            raw=item['value']
            if raw not in frag or not re.search(r'(?<![\d.,+\-−])'+re.escape(raw)+r'(?![\d.]?\d)',frag):
                errors.append(tag+['value not anchored']);continue
            if re.fullmatch(r'\d+(?:\.\d+)?%',raw):
                shown=Decimal(raw[:-1])
                expected=(Decimal(n)*100/d).quantize(shown,rounding=ROUND_HALF_UP)
                if shown!=expected:errors.append(tag+['expected',str(expected)+'%']);continue
            elif raw!=f'{n}/{d}':
                errors.append(tag+['check ratio or unsupported notation',f'{n}/{d}']);continue
            matches.append(tag)
        for missing in sorted(set(result['required'])-observed):errors.append([result['id'],'missing section',missing])
    return dict(numeric_matches=matches,errors=errors)
if __name__=='__main__':
    a,b=[Path(p).read_text(encoding='utf-8-sig') for p in sys.argv[1:]]
    out=check(a,json.loads(b))
    print(json.dumps(out,ensure_ascii=False,indent=2))
    if out['errors']:sys.exit(2)
