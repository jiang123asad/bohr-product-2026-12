from example_source import EXAMPLE
import unittest, json
from pathlib import Path
from tempfile import TemporaryDirectory
from extract import scan,latex,ET
from replay import replay
class Audit(unittest.TestCase):
    def setUp(self):
        self.src=Path(__file__).parent
        self.plan=json.loads((self.src/'example.json').read_text())
    def test_structure(self):
        with TemporaryDirectory() as tmp:
            p=Path(tmp)
            (p/'a.xml').write_bytes(EXAMPLE.encode())
            r=scan(p,p/'out')[0]
            self.assertEqual(r['source_id'],'e1')
            self.assertIn('15 m',str(r['context']))
            self.assertEqual(r['latex_candidate'],r'{v}_{avg} = \frac{L}{t}')
    def test_collision(self):
        a=ET.fromstring('<mfrac><mi>a</mi><mi>b</mi></mfrac>')
        b=ET.fromstring('<msub><mi>a</mi><mi>b</mi></msub>')
        self.assertEqual(''.join(a.itertext()),''.join(b.itertext()))
        self.assertNotEqual(latex(a,[]),latex(b,[]))
    def test_power(self):
        n=ET.fromstring('<msubsup><mi>x</mi><mi>j</mi><mn>2</mn></msubsup>')
        self.assertEqual(latex(n,[]),'{x}_{j}^{2}')
    def test_replay(self):
        r=replay(self.plan)[-1]
        self.assertEqual(r['value'],'3.75');self.assertTrue(r['within_tolerance'])
    def test_units(self):
        self.plan['steps'][-1]['op']='+'
        with self.assertRaisesRegex(ValueError,'unit mismatch'):replay(self.plan)
    def test_zero(self):
        self.plan['steps'][1]['value']='0'
        with self.assertRaises(ArithmeticError):replay(self.plan)
    def test_empty(self):
        with TemporaryDirectory() as tmp:
            self.assertEqual(scan(Path(tmp),Path(tmp)/'out'),[])
    def test_bad_xml(self):
        with TemporaryDirectory() as tmp:
            p=Path(tmp);(p/'bad.xml').write_text('<x>')
            scan(p,p/'out')
            self.assertEqual(len(json.loads((p/'out/inventory.json').read_text())['errors']),1)
if __name__=='__main__':unittest.main()
