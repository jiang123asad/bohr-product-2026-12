from locked import *
from tempfile import TemporaryDirectory
from pptx.util import Pt
with TemporaryDirectory() as d:
    a,b=[Path(d)/(n+'.pptx') for n in 'ab']
    p=Presentation();s=p.slides.add_slide(p.slide_layouts[1])
    t=s.shapes.title;t.text='Measured change 12%'
    p.save(a)
    ref=[1,t.shape_id]
    locks=[dict(before=ref,after=ref,permitted=['bounds'])]
    t.left+=Pt(10);p.save(b)
    r=compare(a,b,locks)[0]
    assert not r['review'] and 'bounds' in r['changes']
    t.text='Measured change 21%';p.save(b)
    assert compare(a,b,locks)[0]['review']==['text']
    locks[0]['after']=[1,999]
    assert 'missing' in compare(a,b,locks)[0]['review']
    print('PASS permitted layout change, unauthorized numeric edit and missing shape')
