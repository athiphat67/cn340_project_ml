"""CLI of the bounded S1 snapshot: ``validate`` / ``build`` / ``verify``.

Every input is passed explicitly (protocol §3.8 rule 3): this tool never
searches for a file, picks the newest revision, downloads a source or falls
back to a default symbol or date.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .build import build
from .spec import SnapshotError, validate
from .verify import verify

EXIT_STOPPED = 2


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="snapshot", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("validate", "build"):
        command = commands.add_parser(name)
        command.add_argument("--input-manifest", type=Path, required=True)
        command.add_argument("--snapshot-config", type=Path, required=True)
        if name == "build":
            command.add_argument("--output-root", type=Path, required=True)
    command = commands.add_parser("verify")
    command.add_argument("--snapshot", type=Path, required=True)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        if args.command == "verify":
            report = json.loads((args.snapshot / "build_report.json").read_text(encoding="utf-8"))
            spec = validate(Path(report["config_path"]), Path(report["manifest_path"]),
                            require_absent_target=False)
            if (spec.config_sha256, spec.manifest_sha256) != (report["config_sha256"],
                                                              report["manifest_sha256"]):
                raise SnapshotError("verify", "config or manifest changed after the build")
            evidence = verify(spec, args.snapshot)
            print(f"READY {args.snapshot} · units={evidence['units']} rows={evidence['row_count']} "
                  f"field_equality_rows={evidence['field_equality']['rows_checked']}")
            return 0

        spec = validate(args.snapshot_config, args.input_manifest,
                        output_root=getattr(args, "output_root", None))
        if args.command == "validate":
            print(f"VALIDATED {spec.snapshot_id} · inputs={len(spec.inputs)} "
                  f"bounds={spec.start}..{spec.end} target={spec.target}")
            return 0
        target = build(spec)
        print(f"BUILT {target} · run verify next; the snapshot is not READY yet")
        return 0
    except SnapshotError as error:
        print(json.dumps(error.to_record(), sort_keys=True), file=sys.stderr)
        return EXIT_STOPPED


if __name__ == "__main__":
    raise SystemExit(main())
