from consistency import check
from copy import deepcopy
text='Follow-up: 38% reported use.\nUsers at follow-up: 9/24.\nFigure 2. Follow-up use, 37.5%.'
rows=[dict(section=s,line=i,quote=q,context='follow-up respondents',value=v) for i,(s,q,v) in enumerate(zip(['abstract','results','figure'],text.splitlines(),['38%','9/24','37.5%']),1)]
plan=[dict(id='r1',counts=[9,24],context='follow-up respondents',required=['abstract','results','figure'],mentions=rows)]
assert not check(text,plan)['errors']
for old,new in [('9/24','9/25'),('38%','37%'),('37.5%','137.5%')]:
    import json
    assert check(text.replace(old,new),json.loads(json.dumps(plan).replace(old,new)))['errors']
for key,bad in [('line',3),('context','baseline'),('section','other'),('value','8%')]:
    p=deepcopy(plan)
    p[0]['mentions'][0][key]=bad
    assert check(text,p)['errors']
plan[0]['counts']=[0,0]
assert check(text,plan)['errors']
print('PASS 3 linked mentions, 8 negative checks')
