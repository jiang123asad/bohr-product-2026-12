import json, os, re, subprocess, sys, time
from pathlib import Path

ROOT = Path('submission')
TEXT_EXT = {'.md', '.txt', '.json', '.yaml', '.yml', '.csv', '.tex', '.py', '.sh', '.js', '.html', '.css', '.svg', '.toml', '.cff', '.gitignore', ''}
BINARY_EXT = {'.png', '.jpg', '.jpeg', '.pdf', '.docx', '.pptx', '.xlsx', '.tif', '.tiff', '.eps', '.zip'}

rows = []
for skill in sorted(ROOT.glob('*/*/SKILL.md')):
    pkg = skill.parent
    files = [p for p in pkg.rglob('*') if p.is_file() and '__pycache__' not in p.parts]
    total = sum(p.stat().st_size for p in files)
    mx = max((p.stat().st_size for p in files), default=0)
    bad_utf8 = []
    binary = []
    for p in files:
        if p.suffix.lower() in BINARY_EXT:
            binary.append(p.name)
        try:
            p.read_bytes().decode('utf-8')
        except UnicodeDecodeError:
            bad_utf8.append(p.name)
    fm_name = fm_desc = ''
    head = skill.read_text(encoding='utf-8', errors='replace').split('---')
    if len(head) >= 3:
        fm = head[1]
        m = re.search(r'^name:\s*(.+)$', fm, re.M)
        if m: fm_name = m.group(1).strip()
        m = re.search(r'^description:\s*(.+)$', fm, re.M)
        if m: fm_desc = m.group(1).strip()[:40]
    has = {x: (pkg / x).exists() for x in ('SUBMISSION.md', 'GITHUB_URL.txt', 'README.md', 'scripts/run.py', 'scripts/validate.py', 'scripts/selftest.py')}
    rows.append((str(pkg), len(files), total, mx, len(binary), len(bad_utf8), fm_name, has))

for r in rows:
    pkg, n, total, mx, nb, nu, fm, has = r
    flags = []
    if n > 50: flags.append('FILES>50')
    if mx > 500_000: flags.append('FILE>500KB')
    if total > 2_000_000: flags.append('TOTAL>2MB')
    if nb: flags.append(f'BIN={nb}')
    if nu: flags.append(f'UTF8={nu}')
    if not has['SUBMISSION.md']: flags.append('NO_SUB')
    if not has['GITHUB_URL.txt']: flags.append('NO_URL')
    if not all(has[k] for k in ('scripts/run.py', 'scripts/validate.py', 'scripts/selftest.py')): flags.append('NO_SCRIPTS')
    print(f'{pkg}\tfiles={n}\tKB={total/1024:.1f}\tmaxKB={mx/1024:.1f}\t{fm}\t{" ".join(flags)}')
print('PACKAGES', len(rows), 'TOTAL_KB', round(sum(r[2] for r in rows)/1024, 1))
