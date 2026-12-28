import unittest
from conditions import checks
def run(m):
    return checks(dict(row=1,file='demo',path='p',mathml='<math>'+m+'</math>'))
class Conditions(unittest.TestCase):
    def test_nested(self):
        r=run('<mfrac><mi>x</mi><msqrt><mi>y</mi></msqrt></mfrac>')
        self.assertEqual(r['review'][0]['target'],r'\sqrt{y}')
        self.assertEqual(r['review'][1]['kind'],'root')
    def test_stack(self):
        r=run('<mfrac linethickness="0"><mi>x</mi><mi>y</mi></mfrac>')
        self.assertEqual([x['kind'] for x in r['review']],['stack'])
    def test_ambiguous(self):
        r=run('<msub><mi>x</mi><mi>i</mi></msub><msup><mi>x</mi><mi>i</mi></msup>')
        self.assertEqual([z['operation'] for z in r['scripted_symbols']['x']],['msub','msup'])
    def test_annotation(self):
        r=run('<semantics><mi>log</mi><annotation-xml><mi>exp</mi></annotation-xml></semantics>')
        self.assertEqual(len(r['review']),1)
    def test_matrix(self):
        r=run('<mtable><mtr><mtd><mn>1</mn></mtd></mtr><mtr><mtd/><mtd/></mtr></mtable>')
        self.assertEqual(r['review'][0]['target'],[1,2])
if __name__=='__main__':unittest.main()
