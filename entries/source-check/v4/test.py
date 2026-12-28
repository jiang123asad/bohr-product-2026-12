from review import *
from copy import deepcopy
root=Path(__file__).parent
plan=json.loads((root/'example.json').read_text(encoding='utf8'))
assert review(root,plan)['mechanical_pass']==['f1']
for patch in [dict(evidence=[]),dict(reason=''),dict(action=''),dict(decision='fake')]:
    p=deepcopy(plan);p['findings'][0].update(patch)
    assert review(root,p)['review']
for patch in [dict(start=0),dict(end=2),dict(quote='caused'),dict(locator='')]:
    p=deepcopy(plan);p['findings'][0]['evidence'][0].update(patch)
    assert review(root,p)['review']
p=deepcopy(plan);p['findings'][0].update(decision='unknown',evidence=[])
assert not review(root,p)['review']
print('PASS traceable finding, explicit uncertainty and eight corruptions')
