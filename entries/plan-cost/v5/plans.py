"""Finite-choice resource ledger for benign non-biological planning exercises."""
from decimal import Decimal as D,ROUND_CEILING
import json,sys
from pathlib import Path
def num(x):
    d=D(str(x))
    if not d.is_finite() or d<0:raise ValueError('need nonnegative finite inputs')
    return d
def ledger(spec):
    caps={k:num(v) for k,v in spec['caps'].items()}
    if not caps or not spec['source'] or not spec['allowed']:raise ValueError('incomplete terms')
    rows=[];ids=set()
    for p in spec['plans']:
        idx=p['version']
        if idx in ids:raise ValueError('duplicate version')
        ids.add(idx)
        reasons=[];lines=[];totals=dict.fromkeys(caps,D(0))
        if set(p['choices'])!=set(spec['allowed']):reasons.append('incomplete or extra variable')
        for k,levels in spec['allowed'].items():
            if p['choices'].get(k) not in levels:reasons.append('domain '+k)
        for key,blocked in spec.get('exclude',{}).items():
            if all(p['choices'].get(k)==v for k,v in blocked.items()):reasons.append('excluded '+key)
        if not p['items']:reasons.append('empty bill')
        for key,qty in p['items'].items():
            item=spec['tariff'][key]
            if not item['source'] or set(item['rates'])!=set(caps):raise ValueError('incomplete tariff '+key)
            step=num(item['block'])
            if not step:raise ValueError('zero block')
            blocks=(num(qty)/step).to_integral_value(rounding=ROUND_CEILING)
            line={k:num(v)*blocks for k,v in item['rates'].items()}
            for k in line:totals[k]+=line[k]
            lines.append(dict(item=key,raw=qty,block=step,blocks=blocks,rates=item['rates'],usage=line,source=item['source']))
        slack={k:caps[k]-totals[k] for k in caps}
        reasons+=['exceeds '+k for k,v in slack.items() if v<0]
        rows.append(dict(version=idx,choices=p['choices'],usage=totals,slack=slack,lines=lines,failures=reasons))
    return dict(source=spec['source'],caps=caps,rows=rows,pass_resource_screen=[r['version'] for r in rows if not r['failures']])
if __name__=='__main__':
    print(json.dumps(ledger(json.loads(Path(sys.argv[1]).read_text(encoding='utf-8-sig'),parse_float=D)),default=str,ensure_ascii=False,indent=2))
