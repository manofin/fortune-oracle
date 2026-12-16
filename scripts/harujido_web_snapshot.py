#!/usr/bin/env python3
"""Private SQLite snapshots and aggregate-only recovery into a new file."""
import argparse
import json
from pathlib import Path
import sys

root = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(root / "web"), str(root / "plugins")]
from harujido_web.snapshots import PublicationUncertainError, backup, restore_aggregates


class SnapshotArgumentParser(argparse.ArgumentParser):
    def error(self, message):
        print(json.dumps({"ok": False, "error": "snapshot_failed",
                          "hint": "Check snapshot command options with --help."}))
        self.exit(2)


def main():
    parser = SnapshotArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("operation", choices=("backup", "restore-aggregates"))
    parser.add_argument("--source", required=True)
    parser.add_argument("--destination", required=True, help="New file in an existing owner-only directory outside this checkout")
    parser.add_argument("--recipient-cert", help="Public X.509 certificate required for backup")
    parser.add_argument("--private-key", help="Offline decryption key for encrypted aggregate recovery")
    parser.add_argument("--timeout", type=float, default=10, help="Snapshot work budget in seconds, at most 60; not an OS I/O interrupt")
    args = parser.parse_args()
    try:
        if args.operation == "backup":
            if args.recipient_cert is None or args.private_key is not None:
                raise ValueError("Invalid backup options")
            result = backup(args.source, args.destination, recipient_cert=args.recipient_cert, timeout=args.timeout)
        else:
            if args.recipient_cert is not None:
                raise ValueError("Invalid recovery options")
            result = restore_aggregates(args.source, args.destination, private_key=args.private_key, timeout=args.timeout)
    except PublicationUncertainError:
        print(json.dumps({"ok": False, "error": "publication_uncertain",
                          "hint": "Check the destination privately before retrying; no existing source was replaced."}))
        return 1
    except Exception:
        # Paths, SQL errors and private values are deliberately absent from output.
        print(json.dumps({"ok": False, "error": "snapshot_failed",
                          "hint": "Check private file/directory permissions, supported schema, new destination and lock/time budget."}))
        return 1
    print(json.dumps(result))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
