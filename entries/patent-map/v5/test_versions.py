from versions import *
data=json.loads(Path(__file__).with_name('versions.json').read_text(encoding='utf8'))
res=diff(data)['comparison']
assert [i['state'] for i in res]==['changed','changed','unverified','same tokens']
assert res[0]['changes'][0]['before']==['≤','1.5']
assert res[1]['changes'][0]['after']==['无']
data['link_evidence']=''
try:diff(data)
except ValueError:pass
else:raise AssertionError
print('PASS 4 features and relation gate')
