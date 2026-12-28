"""Compare manually aligned quotations across two explicitly related records."""
import difflib,json,re,sys
from pathlib import Path
def diff(data):
    left,right=data['records']
    if not data.get('link_evidence') or left==right:raise ValueError('distinct versions and relation evidence required')
    seen=set()
    for d in (left,right):
        if not all(d.get(f) for f in ['id','date','source','kind']):raise ValueError('incomplete record')
    def parts(s):
        return re.findall(r'\d+(?:\.\d+)?|[A-Za-z]+|[^\s]',s)
    def compare(row):
        key=row['feature']
        if key in seen:raise ValueError('duplicate feature')
        seen.add(key)
        a,b=row.get('left'),row.get('right')
        if not all(c and c.get('locator') and c.get('quote','').strip() for c in (a,b)):
            return dict(feature=key,state='unverified',evidence=row)
        x,y=parts(a['quote']),parts(b['quote'])
        changes=[dict(op=t,before=x[i:j],after=y[k:l]) for t,i,j,k,l in
                 difflib.SequenceMatcher(None,x,y,autojunk=False).get_opcodes() if t!='equal']
        return dict(feature=key,evidence=row,state='changed' if changes else 'same tokens',changes=changes)
    return dict(records=[left,right],link_evidence=data['link_evidence'],comparison=[compare(r) for r in data['alignment']])
if __name__=='__main__':
    print(json.dumps(diff(json.loads(Path(sys.argv[1]).read_text(encoding='utf-8-sig'))),ensure_ascii=False,indent=2))
