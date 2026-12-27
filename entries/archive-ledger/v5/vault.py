"""Offline, non-destructive research library with content and provenance indices."""
import argparse,csv,hashlib,json,os,re,shutil,sqlite3,unicodedata
from pathlib import Path
from collections import defaultdict
def read(f):return json.loads(Path(f).read_text(encoding='utf-8-sig'))
def write(f,x):Path(f).write_text(json.dumps(x,ensure_ascii=False,indent=2,sort_keys=True),encoding='utf8')
def digest(p):
    h=hashlib.sha256()
    with p.open('rb') as f:
        for chunk in iter(lambda:f.read(1048576),b''):h.update(chunk)
    return h.hexdigest()
def norm(s):return unicodedata.normalize('NFKC',s).casefold()
def under(root,name):
    if not name or '\\' in name or ':' in name or name.startswith('/') or any(x in ('','.','..') for x in name.split('/')):raise ValueError('unsafe relative path')
    p=root/name
    if root.resolve() not in p.resolve().parents or any(x.is_symlink() for x in [p,*p.parents] if x!=root):raise ValueError('escaped path')
    return p
def extract(p):
    ext=p.suffix.lower()
    if ext in ('.txt','.md','.tex','.csv','.json','.xml','.html','.bib','.tsv'):
        with p.open(encoding='utf-8-sig',errors='replace') as f:
            for i,line in enumerate(f,1):yield f'L{i}',line.strip()
    elif ext=='.pdf':
        import pymupdf
        with pymupdf.open(p) as doc:
            for i,page in enumerate(doc,1):
                for j,block in enumerate(page.get_text('blocks'),1):yield f'p{i}b{j}',block[4].strip()
    elif ext=='.docx':
        import docx
        d=docx.Document(p)
        for i,para in enumerate(d.paragraphs,1):yield f'paragraph{i}',para.text
        for i,t in enumerate(d.tables,1):
            for j,r in enumerate(t.rows,1):yield f'table{i}row{j}',' | '.join(c.text for c in r.cells)
def store(src,dest,plan=None):
    src=Path(src).resolve();dest=Path(dest).resolve()
    if src==dest or src in dest.parents or not src.is_dir():raise ValueError('use independent destination')
    rules=read(plan) if plan else {}
    dest.mkdir(parents=True,exist_ok=False)
    (dest/'library').mkdir()
    db=sqlite3.connect(dest/'index.sqlite')
    db.execute('create table passages(id text, locator text, body text, searchable text)')
    records=[];errors=[];seen={};collisions=set();versions=defaultdict(list)
    def error(e):errors.append(dict(source=str(e.filename),error=str(e)))
    def event(**kw):
        with (dest/'operations.jsonl').open('a',encoding='utf8') as f:f.write(json.dumps(kw,ensure_ascii=False)+'\n')
    for folder,dirs,files in os.walk(src,onerror=error):
        dirs.sort()
        for d in dirs[:]:
            if (Path(folder)/d).is_symlink():
                dirs.remove(d);errors.append(dict(source=(Path(folder)/d).relative_to(src).as_posix(),error='directory link skipped'))
        for f in sorted(files):
            p=Path(folder)/f;s=p.relative_to(src).as_posix();rule=rules.get(s,{})
            try:
                under(src,s)
                if not p.is_file():raise ValueError('not regular')
                h=digest(p);size=p.stat().st_size
                if rule.get('sha256') and rule['sha256']!=h:raise ValueError('source hash differs from plan')
                target=rule.get('target',s);q=under(dest/'library',target)
                if norm(target) in collisions:raise ValueError('target collision')
                if rule.get('metadata') and not rule.get('evidence'):raise ValueError('metadata requires evidence')
                if rule.get('version') and not rule.get('evidence'):raise ValueError('version requires evidence')
                q.parent.mkdir(parents=True,exist_ok=True)
                event(action='plan-copy',source=s,target=target,sha256=h)
                with p.open('rb') as a,q.open('xb') as b:shutil.copyfileobj(a,b)
                if digest(q)!=h or digest(p)!=h:raise ValueError('changed during copy')
                collisions.add(norm(target))
                rid='D'+str(len(records)+1).zfill(4)
                info=dict(id=rid,source=s,target=target,sha256=h,bytes=size,duplicate_of=seen.get(h),metadata=rule.get('metadata',{}),
                          evidence=rule.get('evidence'),version=rule.get('version'),family=rule.get('family'),passages=0)
                seen.setdefault(h,rid)
                if info['family']:versions[info['family']].append(rid)
                records.append(info)
                event(action='verified',source=s,target=target,id=rid,sha256=h)
                try:
                    for loc,body in extract(q):
                        if body:
                            db.execute('insert into passages values (?,?,?,?)',(rid,loc,body,norm(body)));info['passages']+=1
                except Exception as ex:info['index_error']=str(ex)
                if not info['passages']:info['index_error']=info.get('index_error','empty, scan or unsupported format')
                descriptive={k:info[k] for k in ('source','target','metadata','version','family','evidence') if info[k]}
                body=json.dumps(descriptive,ensure_ascii=False)
                db.execute('insert into passages values (?,?,?,?)',(rid,'metadata',body,norm(body)))
            except Exception as e:
                errors.append(dict(source=s,error=str(e)));event(action='blocked',source=s,reason=str(e))
    for missing in sorted(set(rules)-{r['source'] for r in records}):errors.append(dict(source=missing,error='planned file not archived'))
    db.commit();db.close()
    write(dest/'manifest.json',records);write(dest/'families.json',versions);write(dest/'exceptions.json',errors)
    (dest/'tree.txt').write_text('\n'.join(sorted(r['target'] for r in records)),encoding='utf8')
    with (dest/'crosswalk.csv').open('w',newline='',encoding='utf-8-sig') as f:
        w=csv.writer(f);keys=['id','source','target','bytes','sha256','duplicate_of','family','version','passages'];w.writerow(keys)
        for r in records:w.writerow([r[k] for k in keys])
    report=dict(copied=len(records),unique=len(seen),exceptions=len(errors),index_gaps=[r['id'] for r in records if r.get('index_error')])
    write(dest/'summary.json',report);return report
def verify(dest,src=None):
    d=Path(dest);rows=read(d/'manifest.json')
    errors=list(read(d/'exceptions.json'))
    for r in rows:
        pairs=[(d/'library',r['target'])]
        if src:pairs.append((Path(src),r['source']))
        for root,name in pairs:
            try:
                if digest(under(root,name))!=r['sha256']:errors.append([r['id'],name,'hash mismatch'])
            except Exception as ex:errors.append([r['id'],name,str(ex)])
    for root,k in [(d/'library','target')]+([(Path(src),'source')] if src else []):
        extra={p.relative_to(root).as_posix() for p in root.rglob('*') if p.is_file()}-{r[k] for r in rows}
        errors.extend([x,'unlisted'] for x in sorted(extra))
    return dict(checked=len(rows),errors=errors)
def restore(dest,out):
    dest=Path(dest)
    if verify(dest)['errors']:raise ValueError('unverified archive')
    out=Path(out).resolve()
    if dest.resolve() in out.parents:raise ValueError('restore outside archive')
    out.mkdir(parents=True,exist_ok=False)
    rows=read(dest/'manifest.json')
    for r in rows:
        q=under(out,r['source']);q.parent.mkdir(parents=True,exist_ok=True)
        with under(dest/'library',r['target']).open('rb') as a,q.open('xb') as b:shutil.copyfileobj(a,b)
    return verify(dest,out)
def search(d,terms):
    db=sqlite3.connect((Path(d)/'index.sqlite').resolve().as_uri()+'?mode=ro',uri=True)
    try:
        q='select id,locator,body from passages where '+' AND '.join('instr(searchable,?)>0' for _ in terms)+' order by locator="metadata",id,rowid'
        return list(db.execute(q,list(map(norm,terms))))
    finally:db.close()
if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('command',choices=['store','verify','restore','search'])
    ap.add_argument('args',nargs='+');a=ap.parse_args()
    result=search(a.args[0],a.args[1:]) if a.command=='search' else dict(store=store,verify=verify,restore=restore)[a.command](*a.args)
    print(json.dumps(result,ensure_ascii=False,indent=2))
    if isinstance(result,dict) and (result.get('exceptions') or result.get('errors')):raise SystemExit(2)
