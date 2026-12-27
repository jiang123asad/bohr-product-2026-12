"""Offline MathML concordance. Never evaluates XML expressions."""
import argparse, json, re, hashlib
from pathlib import Path
import xml.etree.ElementTree as ET
from collections import Counter

def local(n): return n.tag.rsplit('}',1)[-1]
def txt(n): return ' '.join(''.join(n.itertext()).split())
def ident(n): return n.get('id') or n.get('{http://www.w3.org/XML/1998/namespace}id')
def key(n): return local(n)+('#'+ident(n) if ident(n) else '')
def dump(p,obj): p.write_text(json.dumps(obj,ensure_ascii=False,indent=2),encoding='utf8')

tokens=dict(zip("αβγδεζηθικλμνξοπρστυφχψωΓΔΘΛΞΠΣΦΨΩ",
  "alpha beta gamma delta epsilon zeta eta theta iota kappa lambda mu nu xi omicron pi rho sigma tau upsilon phi chi psi omega Gamma Delta Theta Lambda Xi Pi Sigma Phi Psi Omega".split()))
tokens.update({'∑':'sum','∫':'int','±':'pm','∞':'infty','≤':'le','≥':'ge','×':'times','⋅':'cdot','∂':'partial','∏':'prod','≈':'approx','∈':'in','≠':'ne','→':'to','∇':'nabla'})
def escaped(t):
    return ''.join(('\\'+tokens[c]+' ' if c in tokens and c!='ο' else {'−':'-','ο':'o','⁢':r'\,','⁡':' ','%':r'\%','_':r'\_','#':r'\#','&':r'\&','{':r'\{','}':r'\}'}.get(c,c)) for c in t).strip()

formats={
 'mfrac':r'\frac{%s}{%s}','msub':r'{%s}_{%s}','msup':r'{%s}^{%s}',
 'msubsup':r'{%s}_{%s}^{%s}','mover':r'\overset{%s}{%s}',
 'munder':r'\underset{%s}{%s}','munderover':r'{%s}_{%s}^{%s}'}
def latex(n,w):
    tag=local(n)
    if tag in ('annotation','annotation-xml','mphantom'):return ''
    if tag=='semantics' and len(n):return latex(n[0],w)
    if tag in ('mi','mn','mo','ms','mtext'):
        t=escaped(txt(n))
        if tag in ('ms','mtext'):return r'\text{'+t+'}'
        if n.get('mathvariant')=='bold':return r'\mathbf{'+t+'}'
        if n.get('mathvariant')=='normal' and tag=='mi':return r'\mathrm{'+t+'}'
        if tag=='mi' and t in ('log','ln','cos','sin','exp','lim','max','min'):return '\\'+t
        return t
    a=[latex(e,w) for e in n];body=' '.join(s for s in a if s)
    if tag in formats:
        if tag in ('mover','munder'):a=a[::-1]
        if len(a)==formats[tag].count('%s'):return formats[tag]%tuple(a)
        w.append('arity:'+tag)
    elif tag=='msqrt':return r'\sqrt{'+body+'}'
    elif tag=='mroot' and len(a)==2:return r'\sqrt['+a[1]+']{'+a[0]+'}'
    elif tag=='mfenced':
        seps=n.get('separators',',').replace(' ','')
        return escaped(n.get('open','('))+''.join((escaped(seps[min(i-1,len(seps)-1)]) if i and seps else '')+t for i,t in enumerate(a))+escaped(n.get('close',')'))
    elif tag=='mtable':return r'\begin{matrix}'+r' \\ '.join(a)+r'\end{matrix}'
    elif tag=='mtr':return ' & '.join(a)
    elif tag=='mspace':return r'\,'
    elif tag not in ('mrow','mtd','math','mstyle','mpadded'):w.append('unhandled:'+tag)
    return body or escaped(txt(n))

def read(file,root):
    raw=file.read_bytes()
    if re.search(br'<!ENTITY\s',raw,re.I):raise ValueError('entity declaration requires safe external conversion')
    tree=ET.fromstring(raw)
    parent={c:p for p in tree.iter() for c in p}
    paths={tree:'/'+key(tree)}
    for p in tree.iter():
        count=Counter()
        for n in p:
            count[local(n)]+=1
            paths[n]=paths[p]+'/'+key(n)+'['+str(count[local(n)])+']'
    source=file.relative_to(root).as_posix()
    items=[]
    for m in tree.iter():
        if local(m)!='math':continue
        anc=[];p=m
        while p is not None:anc.append(p);p=parent.get(p)
        if any(local(e) in ('math','annotation-xml') for e in anc[1:]):continue
        host=next((e for e in anc if local(e) in ('disp-formula','inline-formula','formula','equation','display-formula')),m)
        label=next((txt(e) for e in host if local(e) in ('label','formula-label')),None)
        w=[];tex=latex(m,w)
        symbols=list(dict.fromkeys(txt(e) for e in m.iter() if local(e)=='mi'))
        immediate=next((e for e in anc if local(e) in ('p','para','paragraph')),host)
        container=parent.get(immediate)
        context=[]
        if container is not None:
            siblings=list(container);idx=siblings.index(immediate)
            for e in siblings[max(0,idx-1):idx+3]:
                context.append({'path':paths[e],'text':txt(e)[:1300]})
        items.append(dict(file=source,source_id=ident(host) or ident(m),label=label,path=paths[m],
            latex_candidate=tex,symbol_tokens=symbols,structure=dict(Counter(local(n) for n in m.iter())),
            mathml=ET.tostring(m,encoding='unicode'),context=context,review=w,
            annotations=[txt(n) for n in m.iter() if local(n)=='annotation']))
    return dict(file=source,sha256=hashlib.sha256(raw).hexdigest(),math_count=len(items)),items

def scan(root,dest):
    root=Path(root);dest=Path(dest);dest.mkdir(parents=True,exist_ok=True)
    documents=[];items=[];errors=[]
    for file in sorted(root.rglob('*')):
        if file.suffix.lower() not in ('.xml','.nxml','.mml','.xhtml') or file.is_symlink() or not file.is_file():continue
        try:doc,records=read(file,root)
        except (ValueError,ET.ParseError,OSError) as ex:
            errors.append([file.relative_to(root).as_posix(),str(ex)]);continue
        documents.append(doc);items.extend(records)
    links={}
    for i,item in enumerate(items,1):
        item['row']=i
        if item['source_id']:links.setdefault(item['source_id'],[]).append(i)
    summary=dict(files=documents,errors=errors,by_id=links,count=len(items),review=[r['row'] for r in items if r['review']],
        scope='XML MathML only. No match does not prove absence in other sources.')
    dump(dest/'inventory.json',summary)
    with (dest/'equations.jsonl').open('w',encoding='utf8') as f:
        for r in items:f.write(json.dumps(r,ensure_ascii=False)+'\n')
    (dest/'catalog.tsv').write_text('row\tid\tlabel\tfile\tcandidate\treview\n'+''.join(
        '\t'.join(str(x or '').replace('\t',' ').replace('\n',' ') for x in [r['row'],r['source_id'],r['label'],r['file'],r['latex_candidate'],r['review']])+'\n' for r in items),encoding='utf8')
    print('files',len(documents),'MathML',len(items),'errors',len(errors),'review',summary['review'][:15])
    return items
if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('root');ap.add_argument('dest')
    args=ap.parse_args();scan(args.root,args.dest)
