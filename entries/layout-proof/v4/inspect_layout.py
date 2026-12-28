"""Audit native OOXML slide-to-layout-to-master links, not screenshots or style names."""
from pathlib import Path
from zipfile import ZipFile
from hashlib import sha256
from xml.etree import ElementTree as ET
from posixpath import normpath,dirname,join,basename
import sys,json
R='{http://schemas.openxmlformats.org/officeDocument/2006/relationships}'
def audit(file):
    with ZipFile(file) as z:
        def xml(n):return ET.fromstring(z.read(n))
        def links(n,kind):
            rel=join(dirname(n),'_rels',basename(n)+'.rels')
            if rel not in z.namelist():return {}
            return {a.get('Id'):normpath(join(dirname(n),a.get('Target'))).lstrip('/') for a in xml(rel)
                if a.get('Type').endswith('/'+kind) and a.get('TargetMode')!='External'}
        def single(n,k):
            items=list(links(n,k).values())
            if len(items)!=1:raise ValueError('broken relation '+n+' '+k)
            return items[0]
        def slots(n):
            return [(a.get('idx','0'),a.get('type','obj')) for a in xml(n).findall('.//{*}ph')]
        def fingerprint(n):return sha256(z.read(n)).hexdigest()
        prs='ppt/presentation.xml';root=xml(prs);mapping=links(prs,'slide')
        masters=links(prs,'slideMaster')
        listed={masters[v.get(R+'id')] for v in root.findall('./{*}sldMasterIdLst/{*}sldMasterId')}
        def profile(layout):
            master=single(layout,'slideMaster')
            if master not in listed or layout not in links(master,'slideLayout').values():
                raise ValueError('disconnected layout '+layout)
            theme=single(master,'theme')
            return dict(layout=layout,master=master,theme=theme,name=xml(layout).find('{*}cSld').get('name'),
                        slots=slots(layout),signature=[fingerprint(p) for p in (layout,master,theme)])
        inventory=[profile(l) for m in sorted(listed) for l in links(m,'slideLayout').values()]
        slides=[]
        for i,node in enumerate(root.findall('./{*}sldIdLst/{*}sldId'),1):
            name=mapping[node.get(R+'id')];layout=single(name,'slideLayout');p=profile(layout)
            available={k for k,t in p['slots']}
            x=xml(name)
            slides.append(dict(page=i,part=name,**p,used=slots(name),
                 unmatched=[k for k,t in slots(name) if k not in available],
                 master_visible=x.get('showMasterSp','1') not in ('0','false'),
                 explicit_fonts=sorted({e.get('typeface') for e in x.iter() if e.get('typeface')})))
        return dict(size=xml(prs).find('{*}sldSz').attrib,layouts=inventory,slides=slides)
def compare(template,deck):
    expected=audit(template);actual=audit(deck)
    sig=[x['signature'] for x in expected['layouts']]
    for p in actual['slides']:
        p['exact_template_parts']=p['signature'] in sig
    actual['same_canvas']=all(actual['size'].get(k)==expected['size'].get(k) for k in ('cx','cy'))
    return actual
if __name__=='__main__':
    print(json.dumps(compare(*sys.argv[1:]),ensure_ascii=False,indent=2))
