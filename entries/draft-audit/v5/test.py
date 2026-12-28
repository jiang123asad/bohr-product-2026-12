from audit import *
import shutil,tempfile
with tempfile.TemporaryDirectory() as tmp:
    p=Path(tmp)/'test'
    shutil.copytree(Path(__file__).parent/'example',p)
    assert audit(p)['status']=='mechanical_checks_passed'
    raw=(p/'source.txt').read_text()
    for bad in ['9 of 240','19 of 24','9 of 24.5','9 of 23']:
        (p/'source.txt').write_text(raw.replace('9 of 24',bad))
        assert audit(p)['errors']
    (p/'source.txt').write_text(raw)
    draft=(p/'draft.md').read_text()
    (p/'draft.md').write_text(draft.rstrip()+'\nUntraced 42%.\n')
    assert audit(p)['review_numeric_lines']==[5]
    print('PASS clean pair, four denominator/numerator shifts, untraced numeric line')
