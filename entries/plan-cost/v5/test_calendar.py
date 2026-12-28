from booking import *
s=json.loads(Path(__file__).with_name('calendar.json').read_text())
r=pack(**s)
assert r['first_blocked']=='view2' and r['aggregate_slack']==10
j=s['jobs']
assert pack([[0,30],[40,60]],j)['status']=='fits'
j[1]['release']=11
assert pack([[0,30],[40,60]],j)['first_blocked']=='view2'
j[1]['due']=30
assert pack([[0,30],[40,60]],j)['first_blocked']=='view1'
try:pack([[0,30],[29,60]],j)
except ValueError:pass
else:raise AssertionError
print('PASS fragmentation, exact boundary, release, due, overlap')
