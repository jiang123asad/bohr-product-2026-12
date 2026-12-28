"""Generate a synthetic twenty-claim example in a new directory."""
from pathlib import Path
import sys,json
def generate(root):
    root.mkdir(exist_ok=False)
    text=[];rows=[]
    for i,label in enumerate(['amber','blue','cyan','green','red'],1):
        condition=f'in scene {i} under fixed exposure'
        subjects=[label+' patch',label+' outline',label+' caption',label+' border']
        objects=['more area than the reference','one visible break','a second label','the frame edge']
        predicates=['covered','showed','did not contain','may have touched']
        group=[]
        for j,(s,o,pred) in enumerate(zip(subjects,objects,predicates)):
            stmt=f'The {s} {pred} {o} {condition}'
            group.append(stmt)
            row=dict(id=f'S{i}.{j+1}',subject=s,relation=['covers','shows','contains','touches'][j],object=o,
                statement=stmt+'.',polarity=['positive','positive','negative','uncertain'][j],
                basis='hypothesis' if j==3 else 'direct',qualifiers=dict(scene=i,exposure='fixed'),
                confidence_reason='Hedged observation' if j==3 else 'Explicitly stated in synthetic observation',
                evidence=[dict(doc='synthetic',locator=f'paragraph {i}, clause {j+1}',quote=stmt)])
            rows.append(row)
        text.append('. '.join(group)+'.')
    plan=dict(sources={'synthetic':dict(file='observations.txt',version='1',title='Synthetic scenes',author='Demo author',year=2026,doi=None)},
        relations={'covers':'extent comparison','shows':'visible observation','contains':'presence','touches':'contact'},claims=rows)
    (root/'observations.txt').write_bytes('\n'.join(text).encode())
    (root/'plan.json').write_text(json.dumps(plan,indent=2),encoding='utf8')
if __name__=='__main__':generate(Path(sys.argv[1]))
