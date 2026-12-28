from geometry import *
from tempfile import TemporaryDirectory
with TemporaryDirectory() as d:
    f=Path(d)/'geo.pptx';p=Presentation()
    s=p.slides.add_slide(p.slide_layouts[1]);a=s.shapes.title;a.text='A'
    b=s.placeholders[1];b.text='B'
    p.save(f);assert not scan(f)
    b.top=a.top;b.left=-Pt(10)
    p.save(f);issues=scan(f)
    assert {i[3] for i in issues}>={'outside canvas','slot difference in pt','text box overlap in pt'}
    print('PASS baseline, shifted slot, negative x and text overlap')
