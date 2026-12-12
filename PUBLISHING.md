# Publishing and submitting

Published: <https://github.com/jiang123asad/bohr-product-2026-12> (public).
Every package's `GITHUB_URL.txt` points to its own directory, and all 57 links
were checked with an anonymous HTTP request (200) after publication.

The steps below record how the repository was published and how to update the
links if it is moved or renamed. The 5-point GitHub item requires a public link
that a logged-out browser can open.

## 1. Create and push the repository

```bash
git init
git add submission README.md PUBLISHING.md set_github_urls.py run_all_tests.py check_suite.py audit_meta.py FACTORY_BRIEF.md
git commit -m "Bohr Product 2026-12: 57 challenge Skill packages"
git branch -M main
git remote add origin https://github.com/<owner>/<repo>.git
git push -u origin main
```

Make the repository public: Settings → General → Danger Zone → Change
visibility → Public. Do not add a license unless you have the right to; the
packages are submitted for the challenge.

## 2. Point every package at its public directory

```bash
python set_github_urls.py --base https://github.com/<owner>/<repo>/tree/main --dry-run
python set_github_urls.py --base https://github.com/<owner>/<repo>/tree/main
git add submission
git commit -m "Set public GitHub URLs"
git push
```

This writes, for example:

```
https://github.com/<owner>/<repo>/tree/main/submission/search/challenge-2dd1f64c
```

If the platform expects a file link rather than a directory link, use
`--mode blob` and append the package's `SKILL.md` path manually, or keep the
directory link (the requirement allows a repository, directory or file link).

## 3. Verify logged out

Open each URL in a private/incognito window while signed out of GitHub. Confirm:

- the page loads without a 404;
- the directory contains `SKILL.md` and `SUBMISSION.md`;
- the files are readable;
- no credentials, private notes or local absolute paths are visible.

## 4. Submit each challenge

For each challenge, submit the package directory (not the whole repository) as
the Skill bundle. The platform installs it as `/skills/weekly-skill` and runs its
own fixed cases. Do not include precomputed case answers; the packages do not
contain any.

## 5. Do not invent a score

The platform records the official score and comparison. The packages contain only
synthetic self-test results; do not paste those into a field that asks for an
official score.

## Troubleshooting

| Problem | Fix |
|---|---|
| GitHub URL 404 | Check the branch (`main` vs `master`) and the path case; GitHub paths are case-sensitive |
| Private repository | Change visibility to public; a logged-out check must pass |
| `GITHUB_URL.txt` still `TBD` | Run `set_github_urls.py` after the push, then commit and push again |
| Repository moved | Run `set_github_urls.py --base <new-url>/tree/main`, commit and push |
| Package over a limit | Check `check_suite.py`; the current packages are within 50 files / 500 KB / 2 MB |
| Binary file in package | Remove it; runtime artifacts belong in `/app/output`, not the submission |
