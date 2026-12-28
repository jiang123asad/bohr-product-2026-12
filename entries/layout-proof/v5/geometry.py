"""Flag placeholder drift against inherited geometry, plus page boundary risks."""
from pptx import Presentation
from pptx.util import Pt
from itertools import combinations
from pathlib import Path
import json,sys
def scan(filename,tolerance=1):
    p=Presentation(filename);findings=[];delta=Pt(tolerance)
    for i,slide in enumerate(p.slides,1):
        layout={s.placeholder_format.idx:s for s in slide.slide_layout.placeholders}
        boxes=[]
        for s in slide.shapes:
            key=[i,s.shape_id,s.name]
            b=(s.left,s.top,s.width,s.height)
            if None in b:
                findings.append(key+['unknown geometry']);continue
            x,y,w,h=b
            if x < -delta or y < -delta or x+w>p.slide_width+delta or y+h>p.slide_height+delta:
                findings.append(key+['outside canvas'])
            if s.is_placeholder:
                m=layout.get(s.placeholder_format.idx)
                if m is not None:
                    ref=[m.left,m.top,m.width,m.height]
                    diff=[round((v-r)/12700,2) if r is not None else None for v,r in zip(b,ref)]
                    if any(v is None or abs(v)>tolerance for v in diff):
                        findings.append(key+['slot difference in pt',diff])
            if s.has_text_frame and s.text.strip() and not s.rotation:
                boxes.append((s.shape_id,x,y,x+w,y+h))
        for a,b in combinations(boxes,2):
            dx=min(a[3],b[3])-max(a[1],b[1]);dy=min(a[4],b[4])-max(a[2],b[2])
            if min(dx,dy)>delta:findings.append([i,a[0],b[0],'text box overlap in pt',round(dx/12700,2),round(dy/12700,2)])
    return findings
if __name__=='__main__':print(json.dumps(scan(sys.argv[1]),ensure_ascii=False,indent=2))
