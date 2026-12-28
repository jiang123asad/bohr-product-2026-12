"""Idempotent local ingest replay. No network and no delivery side effects."""
import re,json,sys
from pathlib import Path
from datetime import datetime,timezone,timedelta
from copy import deepcopy
def date(s):
    d=datetime.fromisoformat(s.replace('Z','+00:00'))
    if not d.tzinfo:raise ValueError('explicit timezone required')
    return d.astimezone(timezone.utc)
def key(r):
    doi=re.sub(r'^(?:https?://(?:dx\.)?doi.org/|doi:\s*)','',r.get('doi','').strip().lower())
    if doi:
        if not re.fullmatch(r'10\.\d{4,9}/\S+',doi):raise ValueError('review DOI')
        return 'doi:'+doi
    if r.get('accession'):return r['source']+':'+r['accession']
    raise ValueError('missing stable key')
def replay(c):
    state=deepcopy(c['previous']);start=date(state['through']);stop=date(c['until'])
    if stop<start or c['lookback_hours']<0:raise ValueError('invalid window')
    lower=start-timedelta(hours=c['lookback_hours'])
    sources=set(c['expected']);missing=sorted(sources-set(c['complete']))
    if not sources:raise ValueError('missing source scope')
    entries=[];draft=[];issues=[];seen=set(state['events']);known=set(state['works'])
    def chronology(v):
        try:return date(v['ingest']),str(v['row'])
        except (ValueError,KeyError,AttributeError):return datetime.max.replace(tzinfo=timezone.utc),str(v['row'])
    for r in sorted(c['items'],key=chronology):
        try:
            if not r.get('locator') or r['source'] not in sources:raise ValueError('check source')
            when=date(r['ingest']);k=key(r)
            if not r['revision'] or not r['decision_note']:raise ValueError('missing revision or reason')
            if r['decision'] not in ('include','exclude','review'):raise ValueError('unresolved eligibility')
            if r['event'] not in ('record','correction','retraction','version'):raise ValueError('event type')
            event=json.dumps([k,r['revision'],r['event']],separators=(',',':'),ensure_ascii=False)
        except (KeyError,ValueError,TypeError,AttributeError) as e:
            issues.append([r['row'],str(e)]);continue
        entries.append(dict(record=r,key=k,late=when<start,event_id=event))
        if not lower<=when<stop:kind='outside'
        elif r['decision']=='exclude':kind='excluded'
        elif r['decision']=='review':kind='manual';issues.append([r['row'],'manual review'])
        elif event in seen:kind='suppressed'
        else:
            kind=r['event'] if r['event']!='record' else ('update' if k in known else 'first observed')
            if r.get('related') and r.get('relation_evidence'):
                entries[-1]['relation']=[r['related'],r['relation_evidence']]
            draft.append(dict(event_id=event,key=k,action=kind,row=r['row']))
            known.add(k);seen.add(event)
        entries[-1]['decision']=kind
    blocked=bool(missing or issues)
    return dict(start=start.isoformat(),stop=stop.isoformat(),lower=lower.isoformat(),
        missing=missing,issues=issues,rows=entries,candidate_digest=[] if blocked else draft,
        next_state=state if blocked else dict(through=stop.isoformat(),events=sorted(seen),works=sorted(known)),
        status='hold' if blocked else 'local draft only')
if __name__=='__main__':print(json.dumps(replay(json.loads(Path(sys.argv[1]).read_text(encoding='utf8'))),ensure_ascii=False,indent=2))
