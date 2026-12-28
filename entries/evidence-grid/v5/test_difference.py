from difference import *
from compare import base
from copy import deepcopy
a={k:'same' for k in base}
a.update(id='X',value='0.85',units='fraction',direction='higher',confirmed=True,confirmation_note='matched synthetic design')
a['evidence']={k:['X','p2'] for k in a}
b=deepcopy(a);b['id']='Y';b['value']='0.90';b['evidence']={k:['Y','p3'] for k in b}
def run():return derive({'arms':[a,b]})[0]
assert run()['descriptive_only']['delta']=='0.05'
b['budget']='higher'
assert 'descriptive_only' not in run()
b['budget']='same';b['confirmed']=False
assert 'hold' in run()
b['confirmed']=True;b['value']='<0.90'
assert 'hold' in run()
b['value']='0'
assert run()['descriptive_only']['delta']=='-0.85'
print('PASS decimal delta, direction, different budgets, missing sign-off, censored bound and true zero')
