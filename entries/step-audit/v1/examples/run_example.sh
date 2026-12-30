#!/bin/sh
# Minimal synthetic reproduction for the reproducible-multistep-analysis Skill.
# Uses examples/mini_case.json + examples/mini_step.csv only; not a formal case answer.
set -eu
HERE="$(cd "$(dirname "$0")" && pwd)"
PKG="$(cd "$HERE/.." && pwd)"
WORK="${TMPDIR:-/tmp}/step_audit_example"
rm -rf "$WORK"
mkdir -p "$WORK/input" "$WORK/output"
cp "$HERE/mini_step.csv" "$WORK/input/mini_step.csv"
cp "$HERE/mini_case.json" "$WORK/input/case.json"
printf 'Run the full ingest-clean-analyse-visualise-report chain. Do not invent numbers.\n' > "$WORK/input/task.md"

python -X utf8 -B "$PKG/scripts/run.py" \
  --input "$WORK/input/case.json" --task "$WORK/input/task.md" \
  --out "$WORK/output" --seed 20261212
python -X utf8 -B "$PKG/scripts/audit.py" \
  --result "$WORK/output/result.json" --out "$WORK/output" --input-dir "$WORK/input"
python -X utf8 -B "$PKG/scripts/validate.py" \
  --input "$WORK/input/case.json" --result "$WORK/output/result.json" --out "$WORK/output"
python -X utf8 -B "$PKG/scripts/selftest.py"

echo "outputs written to $WORK/output"
