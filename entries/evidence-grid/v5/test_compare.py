from compare import *
from copy import deepcopy
a=dict(id='A',task='score',metric='accuracy',units='fraction',budget=20,dataset='test set 1',comparator='baseline',time='day 1',direction='higher')
a['evidence']={k:['mockA','p1'] for k in a}
b=deepcopy(a);b['id']='B';b['evidence']={k:['mockB','p2'] for k in b}
d={'arms':[a,b],'not_applicable':{'material':'synthetic software comparison','pollutant':'synthetic software comparison'}}
assert check(d)[0]['state'].startswith('review')
for k in ['dataset','metric','budget','direction','units']:
    old=b[k];b[k]='different'
    assert check(d)[0]['differences'][0][0]==k
    b[k]=old
b['evidence'].pop('budget')
assert check(d)[0]['gaps']==['budget']
a['pollutant']='dye A';b['pollutant']='dye B'
a['evidence']['pollutant']='A';b['evidence']['pollutant']='B'
assert check(d)[0]['differences'][0][0]=='pollutant'
print('PASS aligned controls, dataset, metric, budget, direction, unit mismatch, evidence gap, distinct dyes')
