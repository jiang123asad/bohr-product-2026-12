from anchors import run
def item(i,t,m):return dict(id=i,type=t,mention=m,source="D",paragraph="p",quote=m)
e={"id":"r","from":"a","to":"b","relation":"uses","source":"D","paragraph":"p","quote":"Study uses L","context":"pilot"}
d=dict(nodes=[item("a","study","Study"),item("b","tool","L")],schema={"uses":[["study","tool"]]},edges=[e],text={"D":{"p":"Study uses L"}})
assert run(d)["anchored_edges"]==["r"]
e.update({"from":"b","to":"a"})
assert run(d)["review"][0][1]=="direction or type"
d["nodes"][0]["mention"]="missing"
assert run(d)["bad_nodes"]==["a"]
print("PASS anchors")
