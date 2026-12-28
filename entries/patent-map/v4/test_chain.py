from claims import *
doc=json.loads(Path(__file__).with_name('chain.json').read_text())
chains=expand(doc)['chains']
assert [[j['claim'] for j in k] for k in chains[3]['chains']]==[[1,2,4],[3,4]]
doc['claims'][3].pop('join')
assert 'review' in expand(doc)['chains'][3]
doc['claims'][1]['parents']=[2]
assert 'cycle' in expand(doc)['chains'][1]['review']
doc['claims'][1]['parents']=[8]
assert 'unavailable parent' in expand(doc)['chains'][1]['review']
print('PASS two separate branches, missing join, cycle, unavailable parent')
