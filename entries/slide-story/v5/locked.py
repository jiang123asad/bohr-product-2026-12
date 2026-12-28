"""Compare selected protected objects by page and shape ID across two decks."""
from story import *
def signature(shape):
    result={'text':list(facts(shape)),
        'bounds':[shape.left,shape.top,shape.width,shape.height,shape.rotation],
        'type':int(shape.shape_type)}
    if shape.shape_type==T.PICTURE:
        result['image']=hashlib.sha256(shape.image.blob).hexdigest()
        result['crop']=[shape.crop_left,shape.crop_top,shape.crop_right,shape.crop_bottom]
    return result
def compare(old,new,locks):
    a,b=[Presentation(f) for f in (old,new)]
    def obj(p,s):
        page,idx=s
        if not 1<=page<=len(p.slides):return None
        matches=[x for x in flatten(p.slides[page-1].shapes) if x.shape_id==idx]
        if len(matches)==1:return signature(matches[0])
    result=[];seen=set()
    for lock in locks:
        x,y=lock['before'],lock['after']
        if tuple(x) in seen:raise ValueError('duplicate source mapping')
        seen.add(tuple(x))
        before,after=obj(a,x),obj(b,y)
        if before is None or after is None:
            result.append(dict(mapping=lock,review='missing or ambiguous object'));continue
        changes={k:[before.get(k),after.get(k)] for k in sorted(set(before)|set(after)) if before.get(k)!=after.get(k)}
        result.append(dict(mapping=lock,changes=changes,review=sorted(set(changes)-set(lock.get('permitted',[])))))
    return result
if __name__=='__main__':
    print(json.dumps(compare(sys.argv[1],sys.argv[2],json.loads(Path(sys.argv[3]).read_text(encoding='utf8'))),ensure_ascii=False,indent=2))
