"""Read highlighted Word runs without changing the manuscript. No automatic verdicts."""
import argparse,hashlib,json,sys,re,zipfile
from pathlib import Path
from xml.etree import ElementTree as E
W='{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'
def read(p):return json.loads(Path(p).read_text(encoding='utf-8-sig'))
def write(p,d):Path(p).write_text(json.dumps(d,ensure_ascii=False,indent=2),encoding='utf8')
def attr(n,k):return n.get(W+k) if n is not None else None
def part(z,path):return E.fromstring(z.read(path))
def yellow(prop):
    if prop is None:return None
    h=attr(prop.find(W+'highlight'),'val')
    if h:return h.lower()=='yellow'
    c=attr(prop.find(W+'shd'),'fill')
    if c:return c.upper() in ('FFFF00','FFF000')
def extract(src):
    pars=[];spans=[];comments={};ranges={}
    with zipfile.ZipFile(src) as z:
        root=part(z,'word/document.xml')
        if 'word/comments.xml' in z.namelist():
            for c in part(z,'word/comments.xml').findall(W+'comment'):
                comments[attr(c,'id')]=''.join(t.text or '' for t in c.iter(W+'t'))
        parent={ch:n for n in root.iter() for ch in n}
        def ancestors(n):
            while n in parent:
                n=parent[n];yield n
        styles={}
        if 'word/styles.xml' in z.namelist():
            for s in part(z,'word/styles.xml').findall(W+'style'):
                styles[attr(s,'styleId')]=(yellow(s.find(W+'rPr')),attr(s.find(W+'basedOn'),'val'))
        def sty(s):
            seen=set()
            while s in styles and s not in seen:
                seen.add(s);v,s=styles[s]
                if v is not None:return v
        for p in root.iter(W+'p'):
            if any(a.tag in (W+'del',W+'moveFrom') for a in ancestors(p)):continue
            pid=len(pars)+1;text='';active=None
            ps=attr(p.find(W+'pPr/'+W+'pStyle'),'val')
            for r in p.iter():
                if r.tag not in (W+'r',W+'commentRangeStart',W+'commentRangeEnd',W+'commentReference'):continue
                if next(a for a in ancestors(r) if a.tag==W+'p') is not p:continue
                if any(a.tag in (W+'del',W+'moveFrom') for a in ancestors(r)):continue
                if r.tag!=W+'r':
                    ranges.setdefault(attr(r,'id'),{})[r.tag.split('}')[-1]]=[pid,len(text)]
                    continue
                body=''.join((n.text or '') if n.tag==W+'t' else '\t' if n.tag==W+'tab' else '\n' if n.tag in (W+'br',W+'cr') else '' for n in r)
                if not body:continue
                mark=yellow(r.find(W+'rPr'))
                if mark is None:mark=sty(attr(r.find(W+'rPr/'+W+'rStyle'),'val'))
                if mark is None:mark=sty(ps)
                if mark:
                    if active is None:
                        active=dict(anchor='H'+str(len(spans)+1),paragraph=pid,start=len(text),end=len(text),quote='')
                        spans.append(active)
                    active['quote']+=body;active['end']+=len(body)
                else:active=None
                text+=body
            pars.append(dict(paragraph=pid,style=ps,text=text,table=any(a.tag==W+'tc' for a in ancestors(p))))
    return dict(sha256=hashlib.sha256(Path(src).read_bytes()).hexdigest(),paragraphs=pars,highlights=spans,
                comments=comments,comment_ranges=ranges)

def grouping(doc,spec):
    found=[]
    for g in spec.get('candidate_groups',[]):
        entries=[]
        for p in doc['paragraphs']:
            if g.get('paragraph_anchor','') not in p['text']:continue
            offset=0;hits=[]
            for term in g['members']:
                at=p['text'].find(term,offset)
                if at<0:break
                hits.append([term,at]);offset=at+len(term)
            if len(hits)==len(g['members']):entries.append([p['paragraph'],hits])
        found.append(dict(id=g['id'],matches=entries,needs_review=len(entries)!=1))
    return found

def map_rows(doc,config):
    ps=doc['paragraphs'];rows=[];ids=set()
    for c in config['candidates']:
        key=c['id'];quote=c['quote']
        if not key or key in ids or not quote.strip():raise ValueError('empty or duplicate candidate')
        ids.add(key)
        hits=[]
        for p in ps:
            i=p['paragraph']
            if c.get('paragraph') and i!=c['paragraph']:continue
            for m in re.finditer(re.escape(quote),p['text']):
                overlaps=[h['anchor'] for h in doc['highlights'] if h['paragraph']==i and m.start()<h['end'] and h['start']<m.end()]
                if 'anchor' in c and c['anchor'] not in overlaps:continue
                hits.append(dict(paragraph=i,start=m.start(),end=m.end(),marks=overlaps,context=ps[max(0,i-2):i+1]))
        rows.append(dict(id=key,quote=quote,links=hits,review='unique' if len(hits)==1 else 'ambiguous' if hits else 'missing',
                         locks=c.get('locks',[])))
    return rows
def validate(doc,config,rows):
    errors=[];keys=[r.get('id') for r in rows]
    expected=[c['id'] for c in config['candidates']]
    if keys!=expected:errors.append('ID sequence or coverage differs')
    candidates={c['id']:c for c in config['candidates']}
    for r in rows:
        k=r.get('id')
        def issue(s):errors.append(str(k)+' '+s)
        if r.get('verdict') not in ['应修改','应保留']:issue('verdict')
        for f in ['feature','function','reason','direction','protect']:
            if not isinstance(r.get(f),str) or not r[f].strip():issue(f)
        if set(r)&{'rewrite','replacement','new_text','改写','改后'}:issue('rewrite field forbidden')
        if not r.get('evidence'):issue('missing evidence')
        local=False
        for ref in r.get('evidence',[]):
            p=ref.get('paragraph');quote=ref.get('quote','')
            if type(p)!=int or not 1<=p<=len(doc['paragraphs']) or not quote.strip() or quote not in doc['paragraphs'][p-1]['text']:
                issue('unverified quote');continue
            c=candidates.get(k,{})
            if c.get('quote') and c['quote'] in quote and p==c.get('paragraph',p):local=True
        if not local:issue('no candidate occurrence in evidence')
        for term in candidates.get(k,{}).get('locks',[]):
            if term not in r.get('protect',''):issue('unacknowledged lock '+term)
    return errors
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('docx');p.add_argument('work');p.add_argument('--config');p.add_argument('--review');p.add_argument('--spec')
    a=p.parse_args();out=Path(a.work);out.mkdir(parents=True,exist_ok=True)
    doc=extract(a.docx);write(out/'source.json',doc)
    print(len(doc['paragraphs']),'paragraphs',len(doc['highlights']),'marked spans')
    if a.spec:
        spec=read(a.spec);expected=spec.get('material',{}).get('sha256')
        write(out/'groups.json',dict(hash_match=doc['sha256']==expected if expected else None,groups=grouping(doc,spec)))
    if a.config:
        cfg=read(a.config);rows=map_rows(doc,cfg);write(out/'links.json',rows)
        if a.review:
            errors=validate(doc,cfg,read(a.review))
            write(out/'checks.json',dict(errors=errors,sha256=doc['sha256'],ids=[r['id'] for r in rows]))
            print(errors)
            if errors:raise SystemExit(2)
