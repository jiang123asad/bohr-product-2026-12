#!/usr/bin/env python3
"""Offline Opentrons simulation with hash-linked, non-execution evidence.

Requires the optional ``opentrons`` Python package and an explicit protocol file.
This utility never connects to or runs a robot.  It writes a result JSON even on
failure so ``run.py`` can expose the failure in structured preflight.
"""
from __future__ import annotations

import argparse
import json
import sys
from importlib import metadata
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import common as C  # noqa: E402


def write_result(path: Path, result: dict) -> None:
    C.write_json(path, result)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Simulate, never execute, an Opentrons protocol")
    ap.add_argument("--protocol", required=True, help="Explicit Python/JSON protocol file")
    ap.add_argument("--out", required=True, help="Simulation evidence JSON; normally /app/work/opentrons_simulation.json")
    ap.add_argument("--runlog", default=None, help="Human-readable runlog; default: <out>.runlog.txt")
    ap.add_argument("--custom-labware", action="append", default=[],
                    help="Directory containing custom labware definitions; repeat as needed")
    args = ap.parse_args(argv)
    protocol = Path(args.protocol).resolve()
    out = Path(args.out).resolve()
    runlog_path = Path(args.runlog).resolve() if args.runlog else out.with_suffix(".runlog.txt")
    base = {
        "schema_version": "opentrons-simulation/v1",
        "mode": "offline_simulation_only",
        "hardware_execution": False,
        "protocol_path": str(protocol),
        "protocol_sha256": C.sha256_file(protocol) if protocol.is_file() else None,
        "runlog_path": str(runlog_path),
        "runlog_sha256": None,
        "custom_labware_paths": [str(Path(p).resolve()) for p in args.custom_labware],
        "started_at": C.utc_now(),
    }
    if not protocol.is_file():
        result = {**base, "status": "error", "error": f"Protocol file not found: {protocol}"}
        write_result(out, result)
        print(json.dumps({"ok": False, "status": result["status"], "error": result["error"]}, ensure_ascii=False))
        return 2
    try:
        from opentrons import simulate as ot_simulate  # type: ignore
    except Exception as exc:
        result = {**base, "status": "unavailable",
                  "error": f"Optional opentrons package is unavailable: {type(exc).__name__}: {exc}",
                  "install_note": "Install a Python-version-compatible opentrons release in the execution environment; do not mark simulation as passed without it."}
        write_result(out, result)
        print(json.dumps({"ok": False, "status": result["status"], "error": result["error"]}, ensure_ascii=False))
        return 3

    try:
        with protocol.open("rb") as handle:
            runlog, _bundle = ot_simulate.simulate(
                handle, file_name=str(protocol),
                custom_labware_paths=args.custom_labware or None,
            )
        rendered = ot_simulate.format_runlog(runlog)
        C.write_text(runlog_path, rendered + ("\n" if not rendered.endswith("\n") else ""))
        try:
            version = metadata.version("opentrons")
        except metadata.PackageNotFoundError:
            version = None
        result = {**base, "status": "passed", "simulator": "opentrons.simulate.simulate",
                  "opentrons_package_version": version, "command_count": len(runlog),
                  "runlog_sha256": C.sha256_file(runlog_path), "finished_at": C.utc_now(),
                  "note": "A passed offline simulation is not a hardware run, labware calibration, safety review or execution authorization."}
        write_result(out, result)
        print(json.dumps({"ok": True, "status": "passed", "command_count": len(runlog),
                          "out": str(out), "runlog": str(runlog_path)}, ensure_ascii=False))
        return 0
    except Exception as exc:
        result = {**base, "status": "failed", "error": f"{type(exc).__name__}: {exc}",
                  "finished_at": C.utc_now(),
                  "note": "Simulation failed; no hardware execution was attempted and no pass is claimed."}
        write_result(out, result)
        print(json.dumps({"ok": False, "status": "failed", "error": result["error"]}, ensure_ascii=False))
        return 1


if __name__ == "__main__":
    sys.exit(main())
