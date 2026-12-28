"""Inspect a local SQLite snapshot read-only, without modifying its tables or schema."""
from pathlib import Path
from contextlib import closing
from hashlib import sha256
import sqlite3,json,sys
def quoted(s):return '"'+s.replace('"','""')+'"'
def profile(file):
    file=Path(file).resolve(strict=True)
    if Path(str(file)+'-wal').exists():raise ValueError('request a consistent SQLite backup before auditing')
    result=dict(source=file.name,sha256=sha256(file.read_bytes()).hexdigest(),sqlite=sqlite3.sqlite_version,tables=[])
    with closing(sqlite3.connect(file.as_uri()+'?mode=ro',uri=True)) as db:
        db.execute('PRAGMA query_only = ON')
        db.execute('PRAGMA trusted_schema = OFF')
        db.execute('BEGIN')
        tables=db.execute("SELECT name,sql FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name").fetchall()
        for name,sql in tables:
            if 'VIRTUAL TABLE' in (sql or '').upper():continue
            t=quoted(name)
            fields=db.execute('PRAGMA table_info('+t+')').fetchall()
            n=db.execute('SELECT count(*) FROM '+t).fetchone()[0]
            cols=[]
            for pos,key,kind,nn,default,pk in fields:
                c=quoted(key)
                q=f"SELECT count({c}),count(distinct {c}),sum(CASE WHEN typeof({c})='text' AND trim({c})='' THEN 1 ELSE 0 END) FROM {t}"
                known,unique,blank=db.execute(q).fetchone()
                types=db.execute(f'SELECT typeof({c}),count(*) FROM {t} GROUP BY typeof({c})').fetchall()
                cols.append(dict(name=key,declared=kind,pk_order=pk,missing_null=n-known,empty_text=blank or 0,distinct_nonnull=unique,storage=dict(types),query=q))
            group=','.join(quoted(c[1]) for c in fields)
            dup=f'SELECT count(*) FROM (SELECT 1 FROM {t} GROUP BY {group})'
            result['tables'].append(dict(table=name,schema=sql,rows=n,columns=cols,
                repeated_rows=n-db.execute(dup).fetchone()[0],duplicate_sql=dup))
    return result
if __name__=='__main__':print(json.dumps(profile(sys.argv[1]),ensure_ascii=False,indent=2))
