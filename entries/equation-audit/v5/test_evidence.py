import unittest,json
from evidence import build,search,verify
from example_source import EXAMPLE
from pathlib import Path
from tempfile import TemporaryDirectory
class Evidence(unittest.TestCase):
    def setUp(self):
        st=TemporaryDirectory();self.addCleanup(st.cleanup)
        base=Path(st.name);self.root=base/'input';self.root.mkdir()
        self.out=base/'out'
        (self.root/'example.xml').write_text(EXAMPLE,encoding='utf8')
        (self.root/'report.md').write_text('315 m 15.7 m 0.15 m\nValidation accuracy 87.2% n=124\nA A',encoding='utf8')
        (self.root/'case.json').write_text('{"source":["no formula"]}')
        (self.root/'scan.png').write_bytes(b'')
        build(self.root,self.out)
    def test_precision(self):
        h=list(search(self.out,['15']))
        self.assertEqual(len(h),1)
        self.assertIn('#s1',h[0]['locator'])
        self.assertEqual(list(search(self.out,['accuracy','87.2%']))[0]['locator'],'L2')
        self.assertEqual(list(search(self.out,['no formula']))[0]['locator'],'/source/0')
        self.assertIn('review',json.loads((self.out/'passage-files.json').read_text())[-1])
    def test_quote(self):
        r=list(search(self.out,['accuracy']))[0]
        c={'id':'C1','row':r['row'],'quote':'accuracy 87.2%','file':r['file']}
        checks=[c,dict(c,file='example.xml'),dict(c,quote='88.2%'),dict(c,row=1000),dict(c,row=c['row']+1,quote='A')]
        self.assertEqual([x['status'] for x in verify(self.out,checks)],['matched','wrong_file','missing','no_row','multiple'])
if __name__=='__main__':unittest.main()
