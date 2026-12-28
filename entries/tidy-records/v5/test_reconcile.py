from reconcile import *
from tempfile import TemporaryDirectory
root=Path(__file__).parent
a=root/'rows.json';b=root/'rules.json'
with TemporaryDirectory() as d:
    p=Path(d)/'result'
    export(a,b,p)
    def run():return check(a,b,p,['source','locator','run'])
    assert run()['point_candidates']==['b','c']
    f=p/'normalized.csv';s=f.read_text(encoding='utf-8-sig')
    for t in [s.replace('1.50','1.05'),s.splitlines(True)[0]+''.join(s.splitlines(True)[2:]),s+s.splitlines(True)[1]]:
        f.write_text(t,encoding='utf8')
        assert run()['errors'] and not run()['point_candidates']
    f.write_text(s,encoding='utf8')
    (p/'review.json').write_text('[]')
    assert run()['errors']
print('PASS clean reimport, modified value, lost row, extra row, missing review')
