from precision import evaluate
from pathlib import Path
import unittest,json
class Bounds(unittest.TestCase):
    def setUp(self):
        self.p=json.loads(Path(__file__).with_name('rounded.json').read_text())
    def test_overlap(self):
        r=evaluate(self.p)
        self.assertEqual(r['direction'],'envelope includes zero')
        self.assertEqual(list(map(float,r['difference'])),[0,.2])
        self.assertEqual(r['unit'],'percentage points')
    def test_zero(self):
        self.p['baseline']['value']='0.0'
        self.assertIsNone(evaluate(self.p)['relative_percent'])
    def test_split(self):
        self.p['baseline']['split']='other'
        self.assertRaisesRegex(ValueError,'split',evaluate,self.p)
    def test_unknown(self):
        self.p['baseline']['rounding']='unknown'
        self.assertRaisesRegex(ValueError,'rounding',evaluate,self.p)
    def test_sign(self):
        self.p['comparison']['value']='79.0'
        self.assertEqual(evaluate(self.p)['direction'],'negative')
    def test_exact(self):
        for k in ('baseline','comparison'):
            self.p[k].pop('quantum')
            self.p[k]['exact']=True
        self.assertEqual(list(map(float,evaluate(self.p)['relative_percent'])),[.125,.125])
if __name__=='__main__':unittest.main()
