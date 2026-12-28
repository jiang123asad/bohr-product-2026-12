from clean import *
root=Path(__file__).parent
d,c=[json.loads((root/f).read_text(encoding='utf8')) for f in ['rows.json','rules.json']]
rows,log,q=clean(d,c)
assert len(log)==len(rows)==len(d)==7
assert [i['id'] for i in q]==['e','f']
assert rows[0]['spread']=='2' and rows[0]['value']=='283.15'
assert D(rows[1]['value'])==D(rows[2]['value'])==D('1.5')
assert rows[3]['op']=='<' and rows[3]['value']=='0.02'
assert rows[-1]['high']=='0.25'
assert convert('-5..-1','1','0')['low']=='-5'
for bad in ['2..1','2 ± -1','3,000','trace']:
    try:convert(bad,'1','0')
    except ValueError:continue
    raise AssertionError
c['rules'].append(c['rules'][0])
assert clean(d,c)[0][0]['status']=='hold'
print('PASS 7 records, signed range, malformed values and ambiguous rule')
