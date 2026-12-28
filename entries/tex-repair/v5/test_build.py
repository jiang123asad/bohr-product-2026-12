from build import scan
from inspect_build import compare
from pathlib import Path
from tempfile import TemporaryDirectory
with TemporaryDirectory() as tmp:
    p=Path(tmp)
    a=p/'old';a.mkdir()
    b=Path(__file__).parent/'example'
    s=(b/'main.tex').read_text()
    (a/'main.tex').write_text(s.replace('ref{tab:time}','ref{tab:tme}')+'\n% \\label{tab:tme}\n')
    assert scan(a)['static_review'][0][0]=='unresolved reference'
    assert not scan(b)['static_review']
    assert scan(a)['numbers']==scan(b)['numbers']
    compare(a,b,p/'out')
    assert 'tab:tme' in (p/'out/source.diff').read_text()
    print('PASS: stale reference found, comment ignored, repaired, numeric ledger unchanged, diff retained')
    (a/'second.tex').write_text(r'\label{tab:time}\cite{missing}')
    assert {r[0] for r in scan(a)['static_review']}=={'duplicate label','unresolved citation','unresolved reference'}
    print('PASS: multiple simultaneous diagnostics')
