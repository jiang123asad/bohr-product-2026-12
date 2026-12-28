from locate import *
import unittest
class Retrieval(unittest.TestCase):
    def setUp(self):
        cfg=json.loads(Path(__file__).with_name('demo.json').read_text())
        self.docs=cfg['records'];self.num,self.theme=cfg['queries']
    def test_roles(self):
        self.assertEqual([x['decision'] for x in search(self.docs,self.num)],['exact_field','other_role_only','no_match','restricted'])
    def test_topic(self):
        self.assertEqual([x['decision'] for x in search(self.docs,self.theme)],['candidate','partial','candidate','restricted'])
    def test_fields(self):
        self.theme['fields']=['claim']
        self.assertEqual(search(self.docs,self.theme)[2]['decision'],'no_match')
    def test_link(self):
        self.assertEqual(len(links(self.docs)),1)
        self.assertEqual(links(self.docs)[0]['role'],'priority')
    def test_missing(self):
        self.docs[0]['segments'][0].pop('location')
        self.assertRaises(ValueError,search,self.docs,self.theme)
    def test_variant(self):
        self.assertNotEqual(number('ZZ001A1'),number('ZZ001B1'))
        self.assertNotEqual(number('ZZ001'),number('ZZ1'))
        self.assertFalse(seen('optically','optical'))
if __name__=='__main__':unittest.main()
