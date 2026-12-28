"""Extract scope-sensitive review obligations, not proofs of validity."""
import json,sys
from pathlib import Path

from extract import latex,ET,local,dump

def checks(row):
    # Structural warnings and special cases must be verified against the source.
    raw=row['mathml']
    import re
    close=re.search(r'</(?:[\w.-]+:)?math\s*>',raw)
    m=ET.fromstring(raw[:close.end()] if close else raw)
    issues=[];instances={}
    def add(pos,kind,target,question):
        issues.append(dict(path=pos,kind=kind,target=target,review=question))
    def walk(n,pos):
        k=local(n)
        if k in ('annotation','annotation-xml','mphantom'):return
        if k=='semantics':
            if len(n):walk(n[0],pos+'/display')
            return
        t=latex(n,[])
        if k=='mfrac' and len(n)==2:
            if n.get('linethickness') in ('0','0px','0pt'):
                add(pos,'stack',t,'Check for a binomial coefficient or stacked label before dividing.')
            else:add(pos,'denominator',latex(n[1],[]),'For a quotient, prove the denominator is nonzero on the stated domain.')
        if k=='msqrt' or k=='mroot' and len(n)==2:
            power='2' if k=='msqrt' else latex(n[1],[])
            add(pos,'root',t,'Root index '+power+'. Check real/complex domain, sign and chosen branch.')
        if k in ('msub','msubsup','msup') and len(n)>=2:
            base=latex(n[0],[])
            instances.setdefault(base,[]).append(dict(path=pos,form=t,operation=k))
            if k=='msubsup':add(pos,'limits',t,'Distinguish indexed powers from operator bounds or tensor indices.')
        if k=='mtable':
            sizes=[len([c for c in r if local(c)=='mtd']) for r in n if local(r) in ('mtr','mlabeledtr')]
            add(pos,'table',sizes,'Check for piecewise conditions, alignment or a matrix. Verify dimensions and branch coverage.')
        if k in ('mi','mo') and t in (r'\log',r'\ln',r'\exp'):
            add(pos,'function',t,'Identify argument and units. For a real logarithm check positivity and base.')
        if k in ('munderover','munder') and len(n)>1:
            add(pos,'scope',t,'Identify operator, bound variables, limit order and any normalization.')
        for i,c in enumerate(n,1):walk(c,pos+'/'+local(c)+f'[{i}]')
    walk(m,'math')
    return dict(row=row['row'],file=row['file'],locator=row['path'],review=issues,scripted_symbols=instances)
if __name__=='__main__':
    root=Path(sys.argv[1]);ids=set(map(int,sys.argv[2:]))
    rows=[json.loads(l) for l in (root/'equations.jsonl').read_text(encoding='utf8').splitlines()]
    report=[checks(r) for r in rows if not ids or r['row'] in ids]
    dump(root/'conditions.json',report)
    print(len(report),'equations;',sum(len(r['review']) for r in report),'checks')

