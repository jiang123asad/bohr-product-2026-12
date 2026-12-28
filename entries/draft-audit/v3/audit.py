"""Check a draft against an explicit source ledger; no network or model required."""
import json,re,sys,hashlib
from pathlib import Path

def audit(folder):
    folder=Path(folder).resolve()
    def get(name):
        path=(folder/name).resolve()
        if folder not in path.parents:raise ValueError('source outside staging folder')
        return path.read_text(encoding='utf-8-sig')
    plan=json.loads(get('ledger.json'));draft=get(plan['draft']);lines=draft.splitlines()
    errors=[];checked=set();seen=set();changes=[]
    def exact(needle,body):
        if not needle:return False
        a=r'(?<![\d.])' if needle[0].isdigit() else ''
        b=r'(?!\d|\.\d)' if needle[-1].isdigit() else ''
        return bool(re.search(a+re.escape(needle)+b,body))
    for c in plan['claims']:
        k=c['id'];i=c['line']
        if k in seen:errors.append([k,'duplicate'])
        seen.add(k)
        if type(i)!=int or not 1<=i<=len(lines) or not exact(c['fragment'],lines[i-1]):
            errors.append([k,'draft mismatch']);continue
        checked.add(i);refs=[]
        for ref in c.get('sources',[]):
            text=get(ref['file']).splitlines()
            j=ref['line']
            if type(j)!=int or not 1<=j<=len(text) or not exact(ref['quote'],text[j-1]):
                errors.append([k,'source mismatch',ref]);continue
            refs.append(ref['quote'])
        if not refs:errors.append([k,'no verified source'])
        for t in c.get('preserve',[]):
            if not exact(t,c['fragment']) or not any(exact(t,s) for s in refs):errors.append([k,'fact mismatch',t])
        if not c.get('action') or not c.get('reason'):errors.append([k,'change record missing'])
        changes.append(dict(id=k,line=i,action=c.get('action'),reason=c.get('reason'),sources=len(refs)))
    missing=[s for s in plan.get('sections',[]) if s not in lines]
    if missing:errors.append(['missing sections',missing])
    unlinked=[i for i,line in enumerate(lines,1) if re.search(r'\d',line) and i not in checked]
    return dict(sha256=hashlib.sha256(draft.encode()).hexdigest(),errors=errors,review_numeric_lines=unlinked,
                change_log=changes,status='review' if errors or unlinked else 'mechanical_checks_passed')
if __name__=='__main__':
    result=audit(sys.argv[1]);print(json.dumps(result,ensure_ascii=False,indent=2))
    if result['errors']:raise SystemExit(2)
