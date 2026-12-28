"""Cross-check independent transcriptions or a publisher file and its derived subset.
Presentation equality is not algebraic equivalence or scientific validation."""
import json,re,hashlib,sys
from collections import defaultdict,Counter
from pathlib import Path
from extract import ET,local,dump

def structure(node):
    tag=local(node)
    if tag in ('annotation','annotation-xml','mspace'):return None
    if tag=='semantics' and len(node):return structure(node[0])
    children=[s for c in node if (s:=structure(c)) is not None]
    text=' '.join((node.text or '').split()) if not children else ''
    if tag in ('mrow','math') and len(children)==1 and not node.attrib:return children[0]
    attrs={k:v for k,v in node.attrib.items() if k in {
        'mathvariant','accent','accentunder','fence','form','notation','open','close','separators','bevelled','linethickness'}}
    return [tag,text,attrs,children]

def first_diff(a,b,path='root'):
    if a==b:return None
    if a is None or b is None or a[:3]!=b[:3]:return dict(at=path,left=a and a[:3],right=b and b[:3])
    for i,(x,y) in enumerate(zip(a[3],b[3]),1):
        d=first_diff(x,y,path+'/'+a[0]+f'[{i}]')
        if d:return d
    return dict(at=path,left_arity=len(a[3]),right_arity=len(b[3]))

def canonical(row):
    # ElementTree serialization may contain the original element's tail.
    xml=row['mathml']
    m=re.search(r'</(?:[\w.-]+:)?math\s*>',xml)
    return structure(ET.fromstring(xml[:m.end()] if m else xml))

def align(rows,reference,subset):
    ix=defaultdict(list);sig=defaultdict(list);arb={}
    for r in rows:
        if r['file'] not in (reference,subset):continue
        tree=canonical(r);arb[r['row']]=tree
        if r['file']==reference:
            if r['source_id']:ix[r['source_id']].append(r)
            sig[json.dumps(tree,sort_keys=True)].append(r)
    out=[]
    for r in rows:
        if r['file']!=subset:continue
        a=arb[r['row']];hit=ix.get(r['source_id'],[])
        basis='id' if hit else 'structure_only'
        if not hit:hit=sig.get(json.dumps(a,sort_keys=True),[])
        same=[x for x in hit if arb[x['row']]==a]
        if len(same)==1:state='paired' if basis=='id' else 'candidate_only'
        elif not hit:state='unmatched'
        elif len(same)>1 or len(hit)>1:state='ambiguous'
        else:state='conflict'
        out.append(dict(derived_row=r['row'],source_id=r['source_id'],status=state,basis=basis,
            original_rows=[x['row'] for x in hit],equal_rows=[x['row'] for x in same],
            difference=first_diff(arb[hit[0]['row']],a) if state=='conflict' else None))
    return out

if __name__=='__main__':
    root=Path(sys.argv[1])
    rows=[json.loads(x) for x in (root/'equations.jsonl').read_text(encoding='utf8').splitlines()]
    names=set(x['file'] for x in rows)
    def select(name):
        matches=[s for s in names if s==name or s.endswith('/'+name)]
        if len(matches)!=1:raise SystemExit(f'Choose a unique file for {name}. Matches {matches}')
        return matches[0]
    source,derived=sys.argv[2:] or ['publisher-source.xml','source-formulas.xml']
    a,b=map(select,[source,derived])
    if a==b:raise SystemExit('Choose different files')
    matches=align(rows,a,b)
    dump(root/'alignment.json',dict(reference=a,subset=b,rows=matches))
    print(dict(Counter(r['status'] for r in matches)))
