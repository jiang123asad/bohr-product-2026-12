"""Cross-check a slide-by-slide handoff against an editable PowerPoint file."""
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE as T
from pathlib import Path
import hashlib,json,re,sys
def flatten(shapes):
    for s in shapes:
        if s.shape_type==T.GROUP:yield from flatten(s.shapes)
        else:yield s
def facts(s):
    if s.has_text_frame:yield s.text
    if s.has_table:
        for r in s.table.rows:
            for c in r.cells:
                if not c.is_spanned:yield c.text
    if s.has_chart:
        for series in s.chart.series:
            yield str(series.name)
            yield ' '.join(map(str,series.values))
def check(deck,work):
    p=Presentation(deck);plan=work['pages'];issues=[];summary=[]
    if len(p.slides)!=work['count'] or len(plan)!=work['count']:issues.append('slide count')
    if [i['page'] for i in plan]!=list(range(1,len(plan)+1)):issues.append('page order')
    if not all(type(i['seconds']) is int and i['seconds']>0 for i in plan):issues.append('invalid seconds')
    else:
        seconds=sum(i['seconds'] for i in plan)
        if not work['min_seconds']<=seconds<=work['max_seconds']:issues.append(['time',seconds])
    for i,(slide,page) in enumerate(zip(p.slides,plan),1):
        shapes=list(flatten(slide.shapes))
        parts={str(s.shape_id):list(facts(s)) for s in shapes}
        text='\n'.join(line for ls in parts.values() for line in ls)
        notes=slide.notes_slide.notes_text_frame if slide.has_notes_slide else None
        if not notes or not notes.text.strip():issues.append([i,'notes'])
        if not page.get('role') or not page.get('claim') or page['claim'] not in text:
            issues.append([i,'missing claim or role'])
        if not page.get('sources'):issues.append([i,'unmapped page'])
        for m in page.get('sources',[]):
            sid=str(m['shape_id']);needle=m['visible']
            if not m.get('locator') or not m.get('source') or not needle or not any(
                re.search(r'(?<![\d.])'+re.escape(needle)+r'(?!\d|[.]\d)',s) for s in parts.get(sid,[])):
                issues.append([i,'check source link',sid,needle])
        summary.append(dict(page=i,layout=slide.slide_layout.name,shape_ids=list(parts),
           native_text=sum(s.has_text_frame and bool(s.text.strip()) for s in shapes),
           tables=sum(s.has_table for s in shapes),charts=sum(s.has_chart for s in shapes),
           pictures=sum(s.shape_type==T.PICTURE for s in shapes),
           visible_text_hash=hashlib.sha256(text.encode()).hexdigest()))
    return dict(issues=issues,pages=summary)
if __name__=='__main__':
    r=check(sys.argv[1],json.loads(Path(sys.argv[2]).read_text(encoding='utf8')))
    print(json.dumps(r,ensure_ascii=False,indent=2))
    if r['issues']:sys.exit(2)
