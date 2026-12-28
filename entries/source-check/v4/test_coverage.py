from coverage import *
from copy import deepcopy
p=Path(__file__).parent
a,b=[json.loads((p/f).read_text(encoding='utf8')) for f in ['example.json','checklist.json']]
def run(c):return cover(p,a,c)
assert run(b)['deferred']==['version'] and not run(b)['errors']
c=deepcopy(b);c['checks'].pop()
assert run(c)['unchecked']==['version']
c['checks'][0]['ids']=['unknown']
assert run(c)['orphaned']==['f1'] and run(c)['errors']
c=deepcopy(b);c['checks'][1].pop('next_step')
assert run(c)['errors']
a['findings'][0]['claim']['start']=10
assert run(b)['replay_errors'] and run(b)['errors']
print('PASS deferred, missing, orphaned, handover, stale claim')
