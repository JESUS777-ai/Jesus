"""Offline CLI. The default provider is mock and does not call an API.

    python -m eva --once "hello"
    python -m eva --list-identities
    python -m eva --once "hello" --export /tmp/eva-backup
"""
from __future__ import annotations

import argparse
import os
import sys

from .identity.loader import list_identities
from .runtime import build_runtime, default_data_dir, export_runtime


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="eva", description="PSISHIFT Eva recovery runtime")
    parser.add_argument("--once", metavar="TEXT", help="Send one message and print the reply")
    parser.add_argument("--data-dir", default=None, help="Directory for memory, audit, and state")
    parser.add_argument("--provider", default=os.environ.get("EVA_PROVIDER", "mock"))
    parser.add_argument("--identity", default=os.environ.get("EVA_IDENTITY_VERSION") or None)
    parser.add_argument("--export", default=None, help="Write a backup bundle to this directory")
    parser.add_argument("--list-identities", action="store_true")
    parser.add_argument(
        "--place",
        default=None,
        help="Explicit place label for this turn. Not looked up from a network or device.",
    )
    parser.add_argument(
        "--place-kind",
        default=None,
        choices=["home", "outdoors", "church", "travel", "other"],
        help="Optional kind for --place. If omitted, a few words in the label choose it.",
    )
    args = parser.parse_args(argv)

    if args.list_identities:
        for item in list_identities():
            mark = " default" if item["default"] else ""
            print(f"{item['id']}\t{item['label']}{mark}\t{item['summary']}")
        return 0

    if not args.once and not args.export:
        parser.error("pass --once TEXT, --list-identities, or --export DIR")

    data_dir = args.data_dir or default_data_dir()
    manager = build_runtime(
        data_dir,
        provider=args.provider,
        identity_version=args.identity,
    )
    if args.once:
        session_id = manager.start()
        result = manager.turn(session_id, args.once, place=args.place, place_kind=args.place_kind)
        print(result.reply)
        if not result.ok:
            return 2
    if args.export:
        manifest = export_runtime(manager, args.export)
        print(f"exported {manifest['identity_version']} includes_model_weights={manifest['includes_model_weights']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
