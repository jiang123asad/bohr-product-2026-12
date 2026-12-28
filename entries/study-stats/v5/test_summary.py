from summarize import *
d=json.loads(Path('measurements.json').read_text())
r=run(d)
a,b,c,e=r['summary']
assert [i['n'] for i in [a,b,c,e]]==[5,3,0,1]
assert (a['q1'],a['median'],a['q3'],a['mean'])==(1,2,3,10)
assert a['check_only']==['5'] and e['sample_sd'] is None
assert len(r['exclusions'])==3 and a['minimum']==0
assert quant([0,4],.75)==3
print('PASS column denominators, linear quartiles, retained outlier, missing group, singleton SD')
