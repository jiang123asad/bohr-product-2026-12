#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."

echo "[1/4] basic bilingual example"
python3 -X utf8 scripts/run.py --input examples/case.json --out /tmp/g04-basic
python3 -X utf8 scripts/validate.py --input examples/case.json --result /tmp/g04-basic/result.json --report /tmp/g04-basic/validation.json

echo "[2/4] symbols, scripts, narrow container and bottom clamp"
python3 -X utf8 scripts/run.py --input examples/symbols_case.json --out /tmp/g04-symbols
python3 -X utf8 scripts/validate.py --input examples/symbols_case.json --result /tmp/g04-symbols/result.json --report /tmp/g04-symbols/validation.json

echo "[3/4] end-to-end self-test"
python3 -X utf8 scripts/selftest.py

echo "[4/4] inspect outputs"
ls -l /tmp/g04-basic /tmp/g04-symbols
