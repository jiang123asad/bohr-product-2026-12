from grid import *
d=json.loads(Path('demo.json').read_text())
r=grid(d)
assert not r['issues']
a,b=r['matrix']
assert a['cells']['failures']['raw']['value']==0 and b['cells']['failures']['raw']['value'] is None
d['cells'][2]['quote']='20 minute allowance'
assert grid(d)['issues']==[['mockB','time_min','unverified quote']]
d['cells'].pop()
assert grid(d)['issues'][-1][-1]=='unchecked'
print('PASS complete matrix, true zero, explicit gap, wrong document same paragraph ID, unchecked cell')
