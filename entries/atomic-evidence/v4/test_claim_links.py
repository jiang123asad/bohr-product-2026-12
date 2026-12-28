from link_claims import *
from copy import deepcopy
a={'claim':dict(id='x',subject='signal',relation='exceeds',object='reference',qualifiers={'scene':1},polarity='positive',basis='direct'),'spans':[1]}
def run(changes,spans=[1]):
    b=deepcopy(a);b['claim'].update(id='y',**changes);b['spans']=spans
    return compare({'records':[a,b]})
for c,label in [({},'check repeated extraction'),({'qualifiers':{'scene':2}},'different conditions'),({'polarity':'negative'},'opposite polarity'),({'polarity':'uncertain'},'modal difference'),({'basis':'derived'},'different evidence class')]:
    assert run(c)[0]['review']==label
assert run({},[2])[0]['review']=='parallel evidence'
assert not run({'subject':'reference','object':'signal'})
print('PASS condition, polarity, modality, reversed direction, evidence class, repeated and parallel evidence')
