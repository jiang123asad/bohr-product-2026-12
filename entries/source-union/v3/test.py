from union import *
x=json.loads(Path('example.json').read_text())
r=combine(x);a,b,c=r['candidates']
assert a['ids']==['a1','b1'] and sorted(a['sources'])==['A','B']
assert a['conflicts']==['author'] and a['fields']['author']['value'] is None
assert a['fields']['volume']['value']=='03'
assert len(r['review'][1][-1])==3
assert b['ids']==['b2'] and c['ids']==['c1']
x['records'][1].pop('locator')
assert combine(x)['review'][0]==['b1','provenance']
print('PASS DOI alias, source paths, conflict preservation, same title separate IDs, missing location')
