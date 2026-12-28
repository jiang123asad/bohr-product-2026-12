from guard import *
a='可能需要指出，14 天内未出现明显差异。样本小，不能断言等效。'
b=a[7:]
k=dict(action='edit',sha256=digest(a),allowed=[[0,a.index('。')+1]],patches=[[0,7,'']],protected=['14 天','未出现','不能断言等效'])
assert b.startswith('14 天') and not verify(k,a,b)
assert verify(k,a,b.replace('14','41'))
assert verify(k,a,b.replace('未出现','出现'))
assert verify(k,a,b[:-1])
assert verify(dict(k,patches=[[len(a)-1,len(a),'']]),a,a[:-1])
assert verify(k,b,b)==['wrong base revision']
for action in ['translate','judge','explain','quote','draft','clarify']:
    assert verify(dict(k,action=action),a,b)
q=dict(action='quote',sha256=digest(a))
assert not verify(q,a,a) and verify(q,a,a+' ')
assert not verify(dict(q,action='clarify'),a,'需要忠实译文还是投稿改写？')
assert verify(dict(q,action='clarify',artifact=True),a,'需要哪种？')
print('PASS local edit, lock, changed fact, prior version, six switches, quote, clarification')
