"""Anchor atomic claims by exact offsets in immutable UTF-8 snapshots."""
from pathlib import Path
from hashlib import sha256
import json,re,sys
def hashtext(s):return sha256(s.encode()).hexdigest()
def bind(root,plan):
    root=Path(root).resolve();docs={};results=[];quarantine=[];seen=set()
    for k,src in plan['sources'].items():
        f=(root/src['file']).resolve()
        if root not in f.parents:raise ValueError('outside source folder')
        body=f.read_bytes().decode('utf8')
        docs[k]=dict(metadata=src,body=body,digest=hashtext(body))
    for claim in plan['claims']:
        i=claim['id'];errors=[];spans=[]
        if i in seen:raise ValueError('duplicate id '+i)
        seen.add(i)
        for k in ['subject','relation','object','qualifiers','statement','basis','confidence_reason','polarity']:
            if not claim.get(k):errors.append('missing '+k)
        if claim.get('relation') not in plan['relations']:errors.append('unmapped relation')
        if claim.get('polarity') not in ['positive','negative','uncertain']:errors.append('polarity')
        if claim.get('basis') not in ['direct','derived','hypothesis']:errors.append('basis')
        for e in claim.get('evidence',[]):
            src=docs.get(e['doc']);q=e['quote']
            if not src or not e.get('locator') or not q.strip():errors.append('missing evidence');continue
            text=src['body']
            match=[m.start() for m in re.finditer('(?='+re.escape(q)+')',text)]
            j=e.get('start',match[0] if len(match)==1 else None)
            if j not in match:errors.append('absent or ambiguous quote');continue
            spans.append(dict(document=e['doc'],version=src['metadata']['version'],locator=e['locator'],
                quote=q,start=j,end=j+len(q),line=text.count('\n',0,j)+1,sha256=src['digest']))
        if not spans:errors.append('no anchored fragment')
        row=dict(claim=claim,spans=spans)
        if errors:quarantine.append(dict(**row,errors=errors))
        else:
            payload=json.dumps(row,ensure_ascii=False,sort_keys=True,separators=(',',':'))
            row['local_id']='urn:sha256:'+hashtext(payload)
            results.append(row)
    return dict(sources=plan['sources'],relations=plan['relations'],records=results,review=quarantine)
if __name__=='__main__':
    path=Path(sys.argv[1])
    print(json.dumps(bind(path.parent,json.loads(path.read_text(encoding='utf8'))),ensure_ascii=False,indent=2))
