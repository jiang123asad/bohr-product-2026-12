from duplicates import *
p=Path(__file__).parent
rows,c=[json.loads((p/f).read_text(encoding='utf8')) for f in ['rows.json','rules.json']]
def run():return group(clean(rows,c)[1],['source','locator','run'])
assert not run()['review']
rows.append(dict(rows[1],id='h',raw='1.5',unit='m/s'))
assert run()['review'][0]['ids']==['b','h']
rows[-1]['run']='2'
assert not run()['review']
rows[-1]['run']='1';rows[-1]['raw']='1.6'
assert run()['review'][0]['disposition']=='conflicting values'
rows[-1].pop('run')
assert run()['incomplete']==['e','f','h']
print('PASS independent replicates, same cell conversion, conflict and missing key')
