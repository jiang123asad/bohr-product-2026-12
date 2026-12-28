from family import holm
f={'planned':['A','B','C','D'],'alpha':.05,'tests':[{'id':k,'p':p} for k,p in zip('BACD',[.02,.003,.02,.99])]}
r=holm(f)
assert [v['p_holm'] for v in r]==[.06,.012,.06,.99]
assert [v['id'] for v in r if v['reject']]==['A']
for flaw in [f['tests'][:-1],f['tests']+[f['tests'][0]],f['tests'][:-1]+[dict(id='D',p=None)]]:
    try:holm(dict(f,tests=flaw))
    except ValueError:continue
    raise AssertionError
print('PASS Holm step-down, ties, planned family, missing p, duplicate and omitted hypothesis')
