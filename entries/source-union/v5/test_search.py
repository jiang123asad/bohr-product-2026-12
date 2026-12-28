from search import *
a,q=[json.loads(Path(k).read_text()) for k in ['example.json','query.json']]
assert [r['status'] for r in search(a,q)['rows']]==['candidate','candidate']
a['records'][1]['fields']['title']='Lamp protocol'
a['records'][2]['fields']['title']='Lamp testing'
assert [r['status'] for r in search(a,q)['rows']]==['excluded','incomplete']
assert not match('clamp test','lamp')
assert match('复合光学检测','光学')
print('PASS db filter, synonym groups, exclusion, missing abstract, word boundaries and CJK')
