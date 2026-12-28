"""Read the serialized export back and verify both offsets and source revision."""
from bind import *
def replay(root,claims):
    root=Path(root).resolve();errors=[];seen=set()
    for record in claims['records']:
        r=dict(record);uid=r.pop('local_id')
        if uid in seen:errors.append([uid,'duplicate'])
        seen.add(uid)
        if 'urn:sha256:'+hashtext(json.dumps(r,ensure_ascii=False,sort_keys=True,separators=(',',':')))!=uid:
            errors.append([uid,'content changed'])
        if not r['spans']:errors.append([uid,'missing spans'])
        for e in r['spans']:
            src=claims['sources'][e['document']]
            f=(root/src['file']).resolve()
            if root not in f.parents:raise ValueError('outside source directory')
            body=f.read_bytes().decode('utf8')
            if hashtext(body)!=e['sha256'] or src['version']!=e['version']:errors.append([uid,'revision mismatch'])
            a,b=e['start'],e['end']
            if not (0<=a<b<=len(body)) or body[a:b]!=e['quote'] or body.count('\n',0,a)+1!=e['line']:
                errors.append([uid,'offset mismatch'])
    return {'checked':len(seen),'errors':errors,'awaiting_review':len(claims['review'])}
if __name__=='__main__':
    report=replay(Path(sys.argv[1]),json.loads(Path(sys.argv[2]).read_text(encoding='utf-8-sig')))
    print(json.dumps(report,indent=2,ensure_ascii=False))
    if report['errors']:sys.exit(2)
