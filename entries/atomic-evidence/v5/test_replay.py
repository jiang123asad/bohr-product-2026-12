from replay_atoms import *
from demo import generate
from tempfile import TemporaryDirectory
from copy import deepcopy
with TemporaryDirectory() as folder:
    root=Path(folder)/'source';generate(root)
    result=bind(root,json.loads((root/'plan.json').read_text()))
    f=root/'export.json';f.write_text(json.dumps(result),encoding='utf8')
    data=json.loads(f.read_text(encoding='utf8'))
    assert replay(root,data)==dict(checked=20,errors=[],awaiting_review=0)
    y=deepcopy(data);y['records'][0]['spans'][0]['start']+=1
    assert {v[1] for v in replay(root,y)['errors']}=={'content changed','offset mismatch'}
    y=deepcopy(data);y['records'].append(y['records'][0])
    assert replay(root,y)['errors'][0][1]=='duplicate'
    y=deepcopy(data);y['records'][0]['claim']['polarity']='negative'
    assert replay(root,y)['errors'][0][1]=='content changed'
    p=root/'observations.txt';p.write_bytes(p.read_bytes()+b'\n')
    assert len(replay(root,data)['errors'])==20
print('PASS serialized roundtrip, drifted offsets, duplicate record, polarity edit, revised snapshot')
