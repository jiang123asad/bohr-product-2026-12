"""Verify a single authorized deliverable against a frozen source snapshot."""
from pathlib import Path
from hashlib import sha256
import sys,json
def digest(text):return sha256(text.encode('utf8')).hexdigest()
def verify(task,base,actual):
    if digest(base)!=task['sha256']:return ['wrong base revision']
    mode=task['action'];patches=task.get('patches',[])
    errors=[]
    if mode not in ['quote','translate','explain','judge','draft','edit','clarify']:return ['unknown action']
    if mode!='edit' and patches:errors.append('unauthorized source edits')
    if mode=='clarify':
        if task.get('artifact') or not actual.strip().endswith(('?','？')):errors.append('need question only')
    elif not actual.strip():errors.append('empty deliverable')
    if mode=='quote' and base!=actual:errors.append('quotation changed')
    if mode=='edit':
        spans=task['allowed'];cursor=0;parts=[]
        for start,end,repl in patches:
            if not (cursor<=start<=end<=len(base)) or not any(0<=a<=start<=end<=b<=len(base) for a,b in spans):
                return ['invalid edit boundary']
            parts.extend([base[cursor:start],repl]);cursor=end
        if ''.join(parts)+base[cursor:]!=actual:errors.append('unlogged difference')
    for literal in task.get('protected',[]):
        if not literal or literal not in base or actual.count(literal)!=base.count(literal):
            errors.append('check protected literal '+literal)
    return errors
if __name__=='__main__':
    task,base,actual=[Path(s).read_bytes().decode('utf8') for s in sys.argv[1:]]
    e=verify(json.loads(task),base,actual)
    print(json.dumps(dict(snapshot=digest(base),response=digest(actual),review=e),ensure_ascii=False))
    if e:sys.exit(2)
