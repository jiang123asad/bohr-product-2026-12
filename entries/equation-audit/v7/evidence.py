"""Make a local index for source checking. Exact fragments remain human-review candidates."""
import json, re, sys, hashlib
from pathlib import Path
from extract import ET,local,ident,dump

def segments(p):
    if p.suffix.lower() in {'.xml','.mml','.nxml','.xhtml'}:
        text=p.read_bytes()
        if re.search(br'<!ENTITY\s',text,re.I):raise ValueError('XML entity declaration')
        root=ET.fromstring(text)
        def walk(node,path):
            kind=local(node)
            if kind in ('p','para','abstract','title','caption','tr','label','note','td','th','def','simple-para','list-item'):
                body=' '.join(''.join(node.itertext()).split())
                if body:yield path,body
                if kind not in ('abstract','caption','list-item'):return
            count={}
            for c in node:
                name=local(c);count[name]=count.get(name,0)+1
                suffix='#'+ident(c) if ident(c) else ''
                yield from walk(c,path+'/'+name+'['+str(count[name])+']'+suffix)
        yield from walk(root,'/'+local(root))
    elif p.suffix.lower()=='.pdf':
        try:import pymupdf as fitz
        except ImportError:import fitz
        with fitz.open(p) as doc:
            for i,page in enumerate(doc,1):
                for j,b in enumerate(page.get_text('blocks'),1):
                    if b[4].strip():yield f'p{i}:block{j}',' '.join(b[4].split())
    elif p.suffix.lower()=='.json':
        def walk(v,loc):
            if isinstance(v,(str,float,int)):yield loc,' '.join(str(v).split())
            elif isinstance(v,list):
                for i,c in enumerate(v):yield from walk(c,loc+'/'+str(i))
            elif isinstance(v,dict):
                for k,c in v.items():yield from walk(c,loc+'/'+k.replace('~','~0').replace('/','~1'))
        yield from walk(json.loads(p.read_text(encoding='utf-8-sig')),'')
    elif p.suffix.lower() in {'.txt','.md','.tsv','.csv','.tex'}:
        for i,line in enumerate(p.read_text(encoding='utf-8-sig').splitlines(),1):
            if line.strip():yield f'L{i}',' '.join(line.split())
    else:raise ValueError('manual review: unsupported file type')

def build(root,dest):
    root=Path(root).resolve();dest=Path(dest).resolve()
    if dest==root or root in dest.parents:raise ValueError('index must be outside input')
    dest.mkdir(exist_ok=True,parents=True)
    files=[];count=0
    with (dest/'passages.jsonl').open('w',encoding='utf8') as w:
        for p in sorted(root.rglob('*')):
            if not p.is_file():continue
            info=dict(file=p.relative_to(root).as_posix(),count=0);files.append(info)
            try:
                if p.is_symlink() or root not in p.resolve().parents:raise ValueError('link skipped')
                info['sha256']=hashlib.sha256(p.read_bytes()).hexdigest()
                for loc,body in segments(p):
                    count+=1;info['count']+=1
                    w.write(json.dumps(dict(row=count,file=info['file'],locator=loc,body=body),ensure_ascii=False)+'\n')
                if info['count']==0:info['review']='empty text layer or no supported segments'
            except Exception as ex:info['review']=str(ex)
    dump(dest/'passage-files.json',files)
    print('passages',count,'manual review',sum('review' in x for x in files))

def search(dest,terms):
    if not terms:raise ValueError('provide one or more literal search terms')
    patterns=[]
    for term in terms:
        if not term.strip():raise ValueError('empty term')
        bounded=term[0].isascii() and term[0].isalnum()
        end=term[-1].isascii() and term[-1].isalnum()
        patterns.append(re.compile((r'(?<![\w.])' if bounded else '')+re.escape(term)+(r'(?!\w|\.\d)' if end else '')))
    with (Path(dest)/'passages.jsonl').open(encoding='utf8') as f:
        for line in f:
            row=json.loads(line)
            hits=[p.search(row['body']) for p in patterns]
            if all(hits):
                yield row

def verify(dest,claims):
    data={row['row']:row for row in map(json.loads,(Path(dest)/'passages.jsonl').read_text(encoding='utf8').splitlines())}
    results=[]
    for c in claims:
        r=data.get(c['row']);quote=' '.join(c['quote'].split())
        status='no_row' if r is None else 'wrong_file' if r['file']!=c['file'] else 'missing' if not quote or quote not in r['body'] else 'multiple' if r['body'].count(quote)>1 else 'matched'
        results.append(dict(claim=c['id'],status=status,locator=r and r['locator'],row=c['row']))
    return results

if __name__=='__main__':
    mode,*args=sys.argv[1:]
    if mode=='index':build(*args)
    elif mode=='find':
        for r in search(args[0],args[1:]):print(json.dumps(r,ensure_ascii=False))
    elif mode=='verify':
        rows=verify(args[0],json.loads(Path(args[1]).read_text(encoding='utf8')))
        print(json.dumps(rows,ensure_ascii=False,indent=2))
        if any(x['status']!='matched' for x in rows):raise SystemExit(2)
    else:raise SystemExit('index, find or verify')
