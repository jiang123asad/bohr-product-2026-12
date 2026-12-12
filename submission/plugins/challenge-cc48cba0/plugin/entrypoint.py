#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Bib Hygiene plugin entry point (stdio JSON protocol v1).

Usage
-----
    python entrypoint.py --request request.json [--response response.json]
    python entrypoint.py --stdin
    python entrypoint.py --self-check

The request is a JSON object with ``workspace.root`` absolute, optional
``workspace.bib_file`` / ``workspace.manuscript_file`` / ``workspace.output_dir``,
``dry_run`` (default true), ``options`` and ``output_contract``.  The response is
written to stdout as one UTF-8 JSON object.  Diagnostics go to stderr only.

Exit codes: 0 = structured response produced (including ``status: error``);
2 = malformed invocation / unreadable request.  This keeps a host from treating
an expected plugin-level failure as a crash.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import bibhygiene  # noqa: E402


def emit(payload: dict, path: str | None = None) -> None:
    text = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    if path:
        Path(path).write_text(text, encoding="utf-8", newline="\n")
    sys.stdout.write(text)
    sys.stdout.flush()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Bib Hygiene plugin (stdio-json-v1)")
    parser.add_argument("--request", help="path to a JSON request file")
    parser.add_argument("--stdin", action="store_true", help="read the request from stdin")
    parser.add_argument("--response", default=None, help="also write the response to this path")
    parser.add_argument("--dry-run", action="store_true", help="force dry-run (writes refused)")
    parser.add_argument("--self-check", action="store_true", help="run the offline parser smoke test")
    args = parser.parse_args(argv)

    if args.self_check:
        result = bibhygiene.self_check()
        emit(result)
        return 0 if result.get("ok") else 1

    try:
        if args.stdin:
            raw = sys.stdin.read()
        elif args.request:
            raw = Path(args.request).read_text(encoding="utf-8-sig")
        else:
            parser.error("one of --request, --stdin or --self-check is required")
            return 2
        request = json.loads(raw)
        if not isinstance(request, dict):
            raise ValueError("request must be a JSON object")
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        emit(
            {
                "case_id": "unknown",
                "challenge_id": bibhygiene.CHALLENGE_ID,
                "status": "error",
                "error": {"code": "invalid_request", "message": str(exc), "detail": None},
                "output_contract": None,
                "validation": {"ok": False, "errors": [str(exc)]},
            }
        )
        return 2

    if args.dry_run:
        request["dry_run"] = True
    response = bibhygiene.execute(request)
    emit(response, args.response)
    return 0


if __name__ == "__main__":
    sys.exit(main())
