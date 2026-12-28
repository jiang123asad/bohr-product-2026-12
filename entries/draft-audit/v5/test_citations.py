from citations import inspect
s='The sample was voluntary [@a].'
a=dict(key='a',author='Example',year=2025,title='Synthetic note',source='fictional example',doi='doi:10.0000/A',
       support=[dict(line=1,claim='sample was voluntary',locator='paragraph 1',excerpt='Volunteers enrolled.')])
assert not inspect(s,[a])['errors']
assert inspect(s.replace('voluntary','random'),[a])['errors']
assert inspect(s+'\n'+s,[a])['errors']==[['no passage for this claim',2,'a']]
assert inspect(s,[])['errors']==[['missing reference',1,'a']]
b=dict(a,key='b',doi='https://doi.org/10.0000/a')
assert inspect(s,[a,b])['unused']==['b']
assert inspect(s,[a,b])['errors']==[['shared DOI','b','a']]
assert ['duplicate key','a'] in inspect(s,[a,a])['errors']
print('PASS 7 synthetic citation checks')
