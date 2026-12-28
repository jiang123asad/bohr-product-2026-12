"""Offline LaTeX build and evidence collector. Never run on an untrusted host."""
import re,json,argparse,shutil,subprocess,hashlib,os
from pathlib import Path
from collections import defaultdict

def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()
def save(p,d):
    p.write_text(json.dumps(d,indent=2,ensure_ascii=False),encoding='utf8')
def scan(root):
    occurrences=defaultdict(list);assets={};numbers=[]
    for f in sorted(root.rglob('*')):
        if f.is_symlink():raise ValueError('symlink in project')
        if not f.is_file():continue
        name=f.relative_to(root).as_posix()
        assets[name]=digest(f)
        if f.suffix.lower() not in ('.tex','.bib','.ltx','.sty','.cls'):continue
        for i,line in enumerate(f.read_text(encoding='utf8',errors='replace').splitlines(),1):
            line=re.split(r'(?<!\\)%',line)[0];where=f'{name}:{i}'
            for m in re.finditer(r'\\(label|(?:auto|eq|[cC]|page)?ref|[a-zA-Z]*cite[a-zA-Z]*|bibitem|includegraphics|input|include|documentclass|usepackage|bibliography|addbibresource)\*?\s*(?:\[[^\]]*\]\s*)*\{([^{}]+)\}',line):
                op,val=m.groups()
                for k in val.split(','):
                    group='citation' if 'cite' in op else 'reference' if 'ref' in op else op
                    occurrences[group].append([k.strip(),where])
            for k in re.findall(r'@\w+\s*\{\s*([^,\s]+),',line):occurrences['bibitem'].append([k,where])
            if f.suffix=='.tex':
                for x in re.findall(r'(?<![\w.])[-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?(?:\\%)?',line):numbers.append([x,where])
    issues=[]
    for a,b in [('reference','label'),('citation','bibitem')]:
        known=defaultdict(list)
        for k,w in occurrences[b]:known[k].append(w)
        for k,v in known.items():
            if len(v)>1:issues.append(['duplicate '+b,k,v])
        for k,w in occurrences[a]:
            if k not in known and k!='*':issues.append(['unresolved '+a,k,w])
    return dict(sha256=assets,occurrences=occurrences,numbers=numbers,static_review=issues)
def build(main,dest,engine):
    main=Path(main).resolve();dest=Path(dest).resolve()
    if dest.exists() or main.parent in dest.parents:raise ValueError('Use fresh directory outside source')
    if main.name.startswith('-') or main.suffix!='.tex':raise ValueError('Choose main .tex file')
    src=main.parent
    dest.mkdir(parents=True);before=scan(src);save(dest/'source.json',before)
    root=dest/'project'
    shutil.copytree(src,root,ignore=shutil.ignore_patterns('.git','__pycache__','*.aux','*.log','*.synctex.gz','*.blg','*.bcf'))
    stem=main.stem
    pdf=root/(stem+'.pdf')
    if pdf.exists():raise ValueError('Separate old PDF from clean sources before building')
    report=dict(engine=engine,entry=main.name,steps=[],status='partial',checks=[])
    def log():save(dest/'build.json',report)
    log()
    def run(cmd):
        fn=f"pass-{len(report['steps'])+1:02}.txt"
        env={**os.environ,'openin_any':'p','openout_any':'p','MIKTEX_ENABLE_INSTALLER':'0'}
        try:
            r=subprocess.run(cmd,cwd=root,capture_output=True,timeout=80,env=env)
            text=(r.stdout+b'\n'+r.stderr).decode('utf8','replace');code=r.returncode
        except (OSError,subprocess.TimeoutExpired) as exc:text=str(exc);code=-1
        (dest/fn).write_text(text,encoding='utf8')
        report['steps'].append(dict(argv=cmd,returncode=code,record=fn))
        log();return code==0,text
    ok,version=run([engine,'--version'])
    if not ok:return report
    report['version']=version.strip().splitlines()[0]
    if engine=='tectonic':
        cmd=[engine,'--untrusted','--only-cached','--keep-logs','--keep-intermediates',main.name]
        if os.environ.get('TEX_AUDIT_BUNDLE'):cmd[1:1]=['-b',os.environ['TEX_AUDIT_BUNDLE']]
    else:cmd=[engine,'-no-shell-escape','-file-line-error','-interaction=nonstopmode','-halt-on-error','-recorder',main.name]
    previous=None;stable=False
    for n in range(1,6):
        ok,text=run(cmd)
        lf=root/(stem+'.log')
        logtext=lf.read_text(encoding='utf8',errors='replace') if lf.exists() else text
        if lf.exists():shutil.copyfile(lf,dest/f'tex-{n}.log')
        pattern=r'^!|:\d+: |undefined|multiply defined|Overfull|Missing character|Rerun|may have changed|not found|^error:|^warning:|^l\.\d+|panicked|not cached'
        report['checks']=[s.strip() for s in (text+'\n'+logtext).splitlines() if re.search(pattern,s,re.I)][:100]
        if not ok:break
        if engine=='tectonic':stable=True;break
        aux=root/(stem+'.aux')
        if n==1:
            bcf=root/(stem+'.bcf')
            bib='biber' if bcf.exists() else 'bibtex' if aux.exists() and '\\bibdata' in aux.read_text(errors='ignore') else None
            if bib:
                ok,_=run([bib,stem])
                if not ok:break
        state={p.name:digest(p) for p in root.iterdir() if p.suffix in ('.aux','.toc','.bbl','.out','.lof','.lot')}
        report['steps'][-1]['references']=state
        if previous==state and n>1:stable=True;break
        previous=state
    if ok and pdf.exists() and pdf.read_bytes().startswith(b'%PDF-'):
        report['pdf_hash']=digest(pdf)
        report['status']='built_review' if report['checks'] or not stable else 'built'
        if shutil.which('pdftotext'):run(['pdftotext','-layout',pdf.name,'../rendered.txt'])
    report['source_unchanged']=scan(src)['sha256']==before['sha256']
    log();return report
if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('main');ap.add_argument('dest')
    ap.add_argument('--engine',choices=['tectonic','pdflatex','xelatex','lualatex'],required=True)
    a=ap.parse_args();r=build(a.main,a.dest,a.engine)
    print(r['status'],r['checks'][:4])
    if r['status']=='partial':raise SystemExit(1)
