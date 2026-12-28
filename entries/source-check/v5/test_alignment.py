from alignment import *
x=json.loads(Path(__file__).with_name('pairs.json').read_text())
r=inspect(x)[0]
assert r['unknown']==['population'] and r['differences'][0]['dimension']=='strength'
x[0]['decision']='supports'
assert inspect(x)[0]['review'].startswith('reopen')
x[0]['reported']=dict(x[0]['asserted'])
assert inspect(x)[0]['review'].startswith('reread')
x[0]['locator']=''
assert inspect(x)[0]['unknown']==['context']
try:inspect(x+x)
except ValueError:pass
else:raise AssertionError
print('PASS missing population, strength, overclaim, coded match, missing anchor and duplicate pair')
