from plans import *
s=json.loads(Path(__file__).with_name('example.json').read_text())
r=ledger(s)
assert r['pass_resource_screen']==['A.1']
a,b,c=r['rows']
assert a['slack']=={'minutes':10,'credits':0}
assert b['failures']==['excluded R1']
assert set(c['failures'])=={'exceeds credits','exceeds minutes'}
assert c['lines'][1]['blocks']==3 and c['usage']['credits']==21
s['plans'][0]['choices']['mode']='unknown'
assert not ledger(s)['pass_resource_screen']
for bad in ['NaN','-1','Infinity']:
    try:num(bad)
    except ValueError:continue
    raise AssertionError
print('PASS exact cap, exclusion, billing blocks, two overruns, no feasible choice, invalid quantities')
