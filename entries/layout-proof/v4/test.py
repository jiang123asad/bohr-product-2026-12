from inspect_layout import *
from tempfile import TemporaryDirectory
from pptx import Presentation
from pptx.util import Inches
with TemporaryDirectory() as d:
    a,b,c=[Path(d)/(n+'.pptx') for n in 'abc']
    p=Presentation();p.slide_layouts[1].name='Research result';p.save(a)
    p=Presentation(a);s=p.slides.add_slide(p.slide_layouts[1])
    s.shapes.title.text='Synthetic result'
    s.placeholders[1].text='Two observations'
    s.notes_slide.notes_text_frame.text='Demonstration only.'
    p.save(b)
    r=compare(a,b)
    assert r['same_canvas'] and r['slides'][0]['exact_template_parts']
    assert not r['slides'][0]['unmatched'] and r['slides'][0]['name']=='Research result'
    assert Presentation(b).slides[0].notes_slide.notes_text_frame.text=='Demonstration only.'
    p.slide_width=Inches(12);p.slide_layouts[1].name='Changed'
    s._element.set('showMasterSp','0')
    p.save(c)
    r=compare(a,c)
    assert not r['same_canvas'] and not r['slides'][0]['exact_template_parts']
    assert not r['slides'][0]['master_visible']
    print('PASS real PPTX roundtrip, slot IDs, speaker notes, canvas, layout mutation, hidden master')
