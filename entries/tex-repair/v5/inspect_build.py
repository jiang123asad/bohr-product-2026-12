"""Compare sources and inspect an actual rendered PDF. Optional PyMuPDF."""
from build import scan,save
from pathlib import Path
import difflib,re,sys

def compare(a,b,dest):
    x,y=map(scan,[a,b]);out=Path(dest);out.mkdir(parents=True,exist_ok=True)
    changes=[];delta=[]
    for name in sorted(x['sha256'].keys()|y['sha256'].keys()):
        if x['sha256'].get(name)==y['sha256'].get(name):continue
        changes.append(name)
        if name.lower().endswith(('.tex','.cls','.bib','.sty','.ltx')):
            def lines(r):return (r/name).read_text(encoding='utf8',errors='replace').splitlines(True) if (r/name).is_file() else []
            delta.extend(difflib.unified_diff(lines(a),lines(b),fromfile='old/'+name,tofile='new/'+name))
    (out/'source.diff').write_text(''.join(delta),encoding='utf8')
    save(out/'audit.json',dict(changed=changes,before=x,after=y))
    return changes

def inspect(pdf,output):
    import pymupdf
    p=Path(output);p.mkdir(parents=True,exist_ok=True)
    with pymupdf.open(pdf) as doc:
        rows=[]
        for i,page in enumerate(doc,1):
            text=page.get_text()
            outside=[w[:5] for w in page.get_text('words') if not page.rect.contains(pymupdf.Rect(w[:4]))]
            rows.append(dict(page=i,characters=len(text),flags=re.findall(r'\?\?|�|\[citation needed\]',text),outside=outside))
            (p/f'page-{i}.txt').write_text(text,encoding='utf8')
            if i<=8:page.get_pixmap(matrix=pymupdf.Matrix(1.4,1.4)).save(str(p/f'page-{i}.png'))
    save(p/'pages.json',rows);return rows
if __name__=='__main__':
    args=list(map(Path,sys.argv[1:]))
    print(inspect(*args) if len(args)==2 else compare(*args))
