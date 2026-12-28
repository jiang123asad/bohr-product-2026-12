from story import *
from tempfile import TemporaryDirectory
from copy import deepcopy
with TemporaryDirectory() as d:
    p=Presentation()
    dest=Path(d)/'test.pptx'
    plan=dict(count=2,min_seconds=60,max_seconds=60,pages=[])
    for n,claim in enumerate(['Snapshot sample','Responses reached 12 of 30'],1):
        slide=p.slides.add_slide(p.slide_layouts[5])
        title=slide.shapes.title;title.text=claim
        slide.notes_slide.notes_text_frame.text='Explain this illustrative synthetic sample.'
        plan['pages'].append(dict(page=n,claim=claim,role='design' if n==1 else 'result',seconds=30,
          sources=[dict(shape_id=title.shape_id,source='synthetic',visible=claim,locator='line '+str(n))]))
    p.save(dest)
    assert not check(dest,plan)['issues']
    for key,value in [('seconds',40),('claim','wrong'),('page',5),('sources',[])]:
        wrong=deepcopy(plan);wrong['pages'][1][key]=value
        assert check(dest,wrong)['issues']
    wrong=deepcopy(plan);wrong['pages'][1]['sources'][0]['visible']='2'
    assert check(dest,wrong)['issues']
    slide.notes_slide.notes_text_frame.text='';p.save(dest)
    assert check(dest,plan)['issues']==[[2,'notes']]
print('PASS two slides, time, visible claim, page sequence, citation, numeric substring, notes')
