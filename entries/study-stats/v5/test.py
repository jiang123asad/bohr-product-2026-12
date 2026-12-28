from profile_db import *
from tempfile import TemporaryDirectory
with TemporaryDirectory() as folder:
    file=Path(folder)/'example.db'
    with closing(sqlite3.connect(file)) as db:
        db.execute('CREATE TABLE "sample data" ("set" TEXT,"length" REAL)')
        db.executemany('INSERT INTO "sample data" VALUES (?,?)',[('A',2),('A',2),('B',0),('B',None),('B',' '),('B','unknown')])
        db.commit()
    digest=sha256(file.read_bytes()).hexdigest()
    a=profile(file)
    assert a['sha256']==digest==sha256(file.read_bytes()).hexdigest()
    t=a['tables'][0];col=t['columns'][1]
    assert t['rows']==6 and t['repeated_rows']==1
    assert col['missing_null']==col['empty_text']==1
    assert col['storage']=={'null':1,'real':3,'text':2}
    assert a==profile(file)
print('PASS read-only, spaced names, SQLite types, duplicate, missing, blank, numeric zero, reproducibility')
