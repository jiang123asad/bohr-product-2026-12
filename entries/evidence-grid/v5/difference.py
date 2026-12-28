"""Calculate only authorized descriptive differences, never pooled effects."""
from compare import check
from pathlib import Path
from decimal import Decimal
import json,sys
def derive(data):
    pairs=check(data);records={r['id']:r for r in data['arms']}
    for entry in pairs:
        first,second=entry['pair']
        if entry['gaps'] or entry['differences']:continue
        rows=[records[i] for i in [first,second]]
        if not all(r.get('confirmed') is True and r.get('confirmation_note') and r.get('evidence',{}).get('value') for r in rows):
            entry['hold']='need signed-off inputs and value evidence';continue
        try:
            a,b=[Decimal(str(r['value'])) for r in rows]
            if not a.is_finite() or not b.is_finite():raise ValueError
        except (ArithmeticError,ValueError,KeyError):
            entry['hold']='not exact numeric point values';continue
        entry['descriptive_only']=dict(order='second minus first',a=str(a),b=str(b),delta=str(b-a),
            unit=rows[0]['units'],direction=rows[0]['direction'],sources=[r['evidence']['value'] for r in rows])
    return pairs
if __name__=='__main__':print(json.dumps(derive(json.loads(Path(sys.argv[1]).read_text(encoding='utf8'))),indent=2,ensure_ascii=False))
