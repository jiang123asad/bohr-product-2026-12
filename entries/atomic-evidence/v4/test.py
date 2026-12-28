from bind import *
from demo import generate
from tempfile import TemporaryDirectory
with TemporaryDirectory() as d:
    p=Path(d)/'example';generate(p)
    plan=json.loads((p/'plan.json').read_text())
    r=bind(p,plan)
    assert len(r['records'])==20 and not r['review']
    assert r==bind(p,plan)
    text=(p/'observations.txt').read_bytes().decode()
    for t in r['records']:
        e=t['spans'][0]
        assert text[e['start']:e['end']]==e['quote']
    plan['claims'][0]['evidence'][0]['quote']='fixed exposure'
    plan['claims'][1]['evidence'][0]['quote']='not present'
    plan['claims'][2]['relation']='unmapped'
    plan['claims'][3].pop('qualifiers')
    r=bind(p,plan)
    assert len(r['review'])==4 and len(r['records'])==16
print('PASS 20 offsets, deterministic replay, repeated quote, absent quote, unmapped relation and missing qualifiers')
