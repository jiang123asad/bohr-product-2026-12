import re, sys, json
from pathlib import Path
import yaml

root = Path('submission')
problems = []
for skill in sorted(root.glob('*/*/SKILL.md')):
    text = skill.read_text(encoding='utf-8', errors='replace')
    parts = text.split('---')
    if len(parts) < 3:
        problems.append((str(skill), 'no frontmatter'))
        continue
    try:
        fm = yaml.safe_load(parts[1])
    except Exception as e:
        problems.append((str(skill), f'YAML error: {e}'))
        continue
    if not isinstance(fm, dict):
        problems.append((str(skill), 'frontmatter not a mapping'))
        continue
    name = fm.get('name')
    desc = fm.get('description')
    if not name or not re.fullmatch(r'[a-z0-9][a-z0-9-]{1,63}', str(name)):
        problems.append((str(skill), f'bad name: {name!r}'))
    if not desc or len(str(desc)) < 20:
        problems.append((str(skill), 'missing/short description'))
    if 'TODO' in text or 'FIXME' in text:
        problems.append((str(skill), 'TODO/FIXME in SKILL.md'))

# Credential-like patterns
patterns = [
    re.compile(r'(?i)(api[_-]?key|secret|password|passwd|token)\s*[:=]\s*["\']?[A-Za-z0-9_\-]{12,}'),
    re.compile(r'sk-[A-Za-z0-9]{20,}'),
    re.compile(r'ghp_[A-Za-z0-9]{20,}'),
    re.compile(r'AKIA[0-9A-Z]{16}'),
]
cred = []
for p in root.rglob('*'):
    if p.is_file() and p.suffix.lower() in {'.md', '.txt', '.json', '.yaml', '.yml', '.py', '.sh', '.js', '.csv', '.tex', '.toml'}:
        try:
            t = p.read_text(encoding='utf-8', errors='replace')
        except Exception:
            continue
        for pat in patterns:
            m = pat.search(t)
            if m:
                cred.append((str(p), m.group(0)[:40]))

print('FRONTMATTER PROBLEMS', len(problems))
for x in problems: print(' ', x)
print('CREDENTIAL HITS', len(cred))
for x in cred[:20]: print(' ', x)
