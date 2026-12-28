from overlap import *
x=json.loads(Path('example.json').read_text());x['databases'].append('D')
r=report(x)
assert r['total_candidates']==3
assert r['only']['B']==['record:b2'] and r['only']['A']==[]
assert r['overlap'][0]['keys']==['doi:10.0000/demo']
assert r['per_source']['B']['missing']['volume']==2
assert r['per_source']['D']['records']==0
x['records'][0].pop('query')
assert report(x)['unassigned']==['a1']
print('PASS singletons, overlap, field gaps, empty source, unassigned provenance')
