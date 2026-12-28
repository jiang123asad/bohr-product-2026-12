"""Detect unsupported upgrades in a human-coded, facet-by-facet comparison."""
import json,sys
from pathlib import Path
def inspect(pairs):
    result=[];seen=set()
    for p in pairs:
        k=(p['claim_id'],p['source_id'])
        if k in seen:raise ValueError('split independent propositions and cite each source once')
        seen.add(k)
        flags=[];unresolved=[]
        for name,a in p['asserted'].items():
            b=p['reported'].get(name)
            if not a or not b:unresolved.append(name);continue
            if a!=b:flags.append(dict(dimension=name,claim=a,source=b))
        if not p['asserted'] or not p.get('locator'):unresolved.append('context')
        if p['decision']=='supports' and (flags or unresolved):action='reopen full-support verdict'
        elif flags:action='explain differences and justify wording'
        elif unresolved:action='obtain missing passage or qualify'
        else:action='reread context, no coded difference'
        result.append(dict(pair=k,differences=flags,unknown=unresolved,review=action))
    return result
if __name__=='__main__':
    print(json.dumps(inspect(json.loads(Path(sys.argv[1]).read_text(encoding='utf8'))),indent=2,ensure_ascii=False))
