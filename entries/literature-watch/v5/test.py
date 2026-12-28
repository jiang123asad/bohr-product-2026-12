from watch import *
s=json.loads(Path(__file__).with_name('example.json').read_text())
r=replay(s)
assert r['rows'][0]['late'] and [t['row'] for t in r['candidate_digest']]==['1','3']
assert [t['decision'] for t in r['rows']]==['first observed','suppressed','correction','outside']
assert not replay(dict(s,previous=r['next_state']))['candidate_digest']
n=replay(dict(s,previous=r['next_state'],until='2026-03-03T00:00:00Z'))
assert [t['row'] for t in n['candidate_digest']]==['4']
f=replay(dict(s,complete=['A']))
assert not f['candidate_digest'] and f['next_state']==s['previous']
s['items'][0]['ingest']='2026-03-01'
assert replay(s)['status']=='hold'
print('PASS late entry, cross-source DOI, correction, endpoint, replay, incomplete source, timezone')
