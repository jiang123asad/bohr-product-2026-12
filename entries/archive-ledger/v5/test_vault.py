from vault import store,verify,restore,search,write,read
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
class Vault(unittest.TestCase):
 def setUp(self):
    self.tmp=TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
    p=Path(self.tmp.name);self.p=p;self.s=p/'in';self.a=p/'archive'
    self.s.mkdir()
    for path,text in [('甲/数据.csv','dose,value\n2,42'),('乙/数据.csv','dose,value\n2,48'),('旧名.txt','dose,value\n2,42'),('索引.txt','乙对应 R2；甲对应 R1')]:
        f=self.s/path;f.parent.mkdir(exist_ok=True);f.write_text(text,encoding='utf8')
    self.plan={k+'/数据.csv':dict(target='measure/'+v+'.csv',family='dose',version=v,evidence='索引.txt L1') for k,v in [('甲','R1'),('乙','R2')]}
 def run_plan(self):
    write(self.p/'map.json',self.plan)
    return store(self.s,self.a,self.p/'map.json')
 def test_roundtrip(self):
    self.assertEqual(self.run_plan()['unique'],3)
    self.assertEqual(verify(self.a,self.s)['errors'],[])
    self.assertEqual(restore(self.a,self.p/'recovered'),dict(checked=4,errors=[]))
    rows=read(self.a/'manifest.json')
    self.assertEqual(sum(bool(r['duplicate_of']) for r in rows),1)
    self.assertEqual(len(read(self.a/'families.json')['dose']),2)
    self.assertEqual([r[1] for r in search(self.a,['2,48'])],['L2'])
 def test_tamper(self):
    self.run_plan();(self.a/'library/measure/R1.csv').write_text('tampered')
    self.assertTrue(verify(self.a)['errors'])
    self.assertRaises(ValueError,restore,self.a,self.p/'unsafe')
 def test_escape(self):
    self.plan['甲/数据.csv']['target']='../escaped.csv'
    self.assertGreater(self.run_plan()['exceptions'],0)
    self.assertFalse((self.a/'escaped.csv').exists())
 def test_collision(self):
    self.plan['乙/数据.csv']['target']='measure/r1.csv'
    self.assertGreater(self.run_plan()['exceptions'],0)
 def test_unproven(self):
    self.plan['乙/数据.csv'].pop('evidence')
    self.assertGreater(self.run_plan()['exceptions'],0)
 def test_repeat(self):
    self.run_plan();self.assertRaises(FileExistsError,self.run_plan)
 def test_extra(self):
    self.run_plan();(self.s/'late.csv').write_text('late')
    self.assertTrue(verify(self.a,self.s)['errors'])
if __name__=='__main__':unittest.main()
