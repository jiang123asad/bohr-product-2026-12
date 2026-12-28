"""Build a document-by-field matrix, linking every reported cell to its own source."""
from pathlib import Path
import json,sys
def grid(data):
    docs={d['source_document_id']:d['paragraphs'] for d in data['documents']}
    fields=data['fields']
    if len(docs)!=len(data['documents']) or len(set(fields))!=len(fields):raise ValueError('duplicate document or field')
    cells={};issues=[]
    for r in data['cells']:
        d=r['source_document_id'];f=r['field'];k=(d,f)
        if d not in docs or f not in fields:raise ValueError('unknown coordinate')
        if k in cells:raise ValueError('split multi-valued fields by condition before entry')
        p=r.get('paragraph_id');q=r.get('quote','')
        problem=None
        if r['status']=='reported':
            if p not in docs[d] or not q.strip() or docs[d][p].count(q)!=1:problem='unverified quote'
            elif r.get('value') is None or r['value']=='':problem='missing reported value'
        elif r['status'] in ['not_reported','unclear','inapplicable','conflict']:
            if r.get('value') is not None or not r.get('reason'):problem='unexplained gap'
        else:problem='unknown status'
        if problem:issues.append([d,f,problem])
        cells[k]=dict(raw=r,verified_anchor=not problem and r['status']=='reported',review=problem)
    matrix=[]
    for d in docs:
        row={}
        for f in fields:
            if (d,f) not in cells:issues.append([d,f,'unchecked'])
            row[f]=cells.get((d,f),dict(review='unchecked'))
        matrix.append(dict(source_document_id=d,cells=row))
    return dict(matrix=matrix,issues=issues)
if __name__=='__main__':print(json.dumps(grid(json.loads(Path(sys.argv[1]).read_text(encoding='utf8'))),indent=2,ensure_ascii=False))
