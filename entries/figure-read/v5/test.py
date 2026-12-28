from calibrate import *
p=json.loads(Path(__file__).with_name('example.json').read_text())
r=convert(p)
assert not r['review']
a=r['points'][0]
assert abs(a['x']['value']-5)<1e-9 and abs(a['y']['value']-10)<1e-9
assert a['caps_y'][0]['value']>10>a['caps_y'][1]['value']
assert a['y']['sensitivity'][0]<10<a['y']['sensitivity'][1]
p['points'][0]['center'][0]=200
assert convert(p)['points'][0]['x']['outside']
p['axes']['response']['scale']='linear'
assert convert(p)['review'] and not convert(p)['points']
p['axes']['response']['scale']='log10'
p['axes']['response']['ticks'][0][1]=0
assert convert(p)['review']
print('PASS linear x, reversed log y, cap direction, uncertainty, extrapolation, scale mismatch, nonpositive log')
