"""Self-authored mechanics fixture. No competition manuscript or hidden labels."""
from review import *
from tempfile import TemporaryDirectory
from docx import Document
from docx.enum.text import WD_COLOR_INDEX
from copy import deepcopy

def demo(tmp):
    f=Path(tmp)/'fixture.docx'
    d=Document()
    def mark(p,s):
        r=p.add_run(s);r.font.highlight_color=WD_COLOR_INDEX.YELLOW;return r
    p=d.add_paragraph('问卷只覆盖报名志愿者。')
    runs=[mark(p,'仅限'),mark(p,'本样本')]
    d.add_comment(runs,'保留取样范围',author='Demo')
    p.add_run('的描述统计。')
    p=d.add_paragraph('流程顺序为：')
    mark(p,'第一，');p.add_run('登记。');mark(p,'第二，');p.add_run('按登记号复核。')
    p=d.add_table(rows=1,cols=1).cell(0,0).paragraphs[0]
    mark(p,'非常重要的是');p.add_run('，收回十份。')
    d.add_paragraph('非常重要的是')
    d.save(f)
    doc=extract(f)
    assert len(doc['highlights'])==4 and doc['highlights'][0]['quote']=='仅限本样本'
    assert doc['comments']['0']=='保留取样范围' and doc['comment_ranges']['0']['commentRangeStart'][0]==1
    assert doc['paragraphs'][2]['table']
    groups={'candidate_groups':[dict(id='D-2',members=['第一，','第二，'],paragraph_anchor='流程顺序')]}
    assert grouping(doc,groups)[0]['matches']==[[2,[['第一，',6],['第二，',12]]]]
    cfg=dict(genre='调查工作记录',scope='仅处理高亮',candidates=[
        dict(id='D-1',quote='仅限本样本',paragraph=1,locks=['本样本']),
        dict(id='D-2',quote='第一，',paragraph=2),
        dict(id='D-3',quote='非常重要的是')])
    assert map_rows(doc,cfg)[2]['review']=='ambiguous'
    cfg['candidates'][2]['paragraph']=3
    assert all(x['review']=='unique' for x in map_rows(doc,cfg))
    def row(i,decision,feature,fn,reason,way,protect):
        return dict(id='D-'+str(i),verdict=decision,feature=feature,function=fn,reason=reason,direction=way,protect=protect,
                    evidence=[dict(paragraph=i,quote=doc['paragraphs'][i-1]['text'])])
    rows=[row(1,'应保留','仅限','限定外推','志愿者不能代表总体','保留范围','本样本'),
          row(2,'应保留','成组序数','标示依赖','复核依赖先取得登记号','两处作为一组保留','先登记后复核'),
          row(3,'应修改','泛化强调','提高语势','表内只报告回收数量，未解释重要性依据','仅收束强调成分','十份')]
    assert not validate(doc,cfg,rows)
    wrong=deepcopy(rows);wrong[0]['protect']='范围';wrong[1]['rewrite']='x';wrong[2]['evidence'][0]['quote']='十一份'
    errors=validate(doc,cfg,wrong+wrong[:1]);assert len(errors)>=5
    return dict(kind='自建模拟材料，非 P01',input=[p['text'] for p in doc['paragraphs']],config=cfg,groups=groups,
                result=rows,negative_checks=errors,method='synthetic hand-authored fixtures, deterministic structural tests, no model or seed')
if __name__=='__main__':
    with TemporaryDirectory() as p:
        r=demo(p)
        print(json.dumps(r,ensure_ascii=False,indent=2))
