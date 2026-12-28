from decimal import Decimal
def run(d):
    out=[]
    for row in d["values"]:
        for rule in d["rules"]:
            if row["metric"]!=rule["metric"]:continue
            item=dict(row=row["id"],rule=rule["id"],basis=rule["basis"])
            if row["unit"]!=rule["unit"] or row.get("value") is None:
                out.append(dict(**item,review="unit or missing"));continue
            x,t=map(lambda v:Decimal(str(v)),[row["value"],rule["limit"]])
            if not x.is_finite() or not t.is_finite():raise ValueError("invalid value")
            hit={">":x>t,">=":x>=t,"<":x<t,"<=":x<=t}[rule["operator"]]
            out.append(dict(**item,trigger=hit,margin=str(x-t)))
    return out

if __name__=="__main__":
    import json,sys
    from pathlib import Path
    data=json.loads(Path(sys.argv[1]).read_text(encoding="utf-8-sig"))
    print(json.dumps(run(data),ensure_ascii=False,indent=2,allow_nan=False))
