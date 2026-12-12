import os, subprocess, sys, time
from pathlib import Path

pkgs = sorted({p.parent for p in Path('submission').glob('*/*/SKILL.md')})
results = []
for pkg in pkgs:
    test = pkg / 'scripts' / 'selftest.py'
    if not test.exists():
        results.append((str(pkg), 'NO_TEST', 0, ''))
        continue
    env = os.environ.copy()
    env['PYTHONIOENCODING'] = 'utf-8'
    t0 = time.time()
    try:
        proc = subprocess.run([sys.executable, str(test)], capture_output=True, text=True,
                              encoding='utf-8', errors='replace', env=env, timeout=180)
        dt = time.time() - t0
        out = (proc.stdout or '') + (proc.stderr or '')
        status = 'PASS' if proc.returncode == 0 and 'SELF-TEST PASS' in out else f'FAIL({proc.returncode})'
        results.append((str(pkg), status, dt, out.strip().splitlines()[-1] if out.strip() else ''))
    except subprocess.TimeoutExpired:
        results.append((str(pkg), 'TIMEOUT', time.time() - t0, ''))

for pkg, status, dt, tail in results:
    print(f'{status:12s} {dt:6.1f}s {pkg}  {tail[:80]}')
print('SUMMARY', sum(1 for r in results if r[1] == 'PASS'), 'pass /', len(results))
