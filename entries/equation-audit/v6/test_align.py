from pathlib import Path
from tempfile import TemporaryDirectory
from align import align
from extract import scan
import unittest

def formula(k,tag='mfrac'):
    return f'<disp-formula id="{k}"><math><{tag}><mi>x</mi><mi>y</mi></{tag}></math> tail</disp-formula>'

class Pairing(unittest.TestCase):
    def test_reorder(self):
        with TemporaryDirectory() as d:
            d=Path(d)
            a='publisher-source.xml';b='source-formulas.xml'
            (d/a).write_text('<a>'+formula('a')+formula('b','msup')+formula('c')+'</a>')
            (d/b).write_text('<b>'+formula('b','msup')+formula('a','msub')+formula('x')+formula('z','msup')+formula('n','mover')+'</b>')
            rows=scan(d,d/'work')
            hits=align(rows,a,b)
            self.assertEqual([r['status'] for r in hits],['paired','conflict','ambiguous','candidate_only','unmatched'])
            self.assertEqual(hits[1]['difference']['left'][0],'mfrac')
            self.assertEqual(hits[1]['difference']['right'][0],'msub')
            self.assertEqual(hits[0]['equal_rows'],[2])
            print('Five pairing outcomes and first difference checked.')
if __name__=='__main__':unittest.main()
