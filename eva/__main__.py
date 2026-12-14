"""Offline CLI. The default provider is mock and does not call an API.

    python -m eva --once "hello"
    python -m eva --list-identities
    python -m eva serve --data-dir DIR
    python -m eva context --data-dir DIR --message TEXT
    python -m eva remember --data-dir DIR --role user --content TEXT
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from .bridge.briefing import build_context, remember, render_context
from .bridge.http import serve
from .identity.loader import list_identities
from .runtime import build_runtime, default_data_dir, export_runtime


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if args and args[0] in {"serve", "context", "remember"}:
        return _command(args)
    return _legacy(args)


def _command(args: list[str]) -> int:
    name = args[0]
    parser = argparse.ArgumentParser(prog=f"eva {name}")
    parser.add_argument("--data-dir", required=True)
    if name == "serve":
        parser.add_argument("--host", default=os.environ.get("EVA_RUNTIME_HOST", "127.0.0.1"))
        parser.add_argument("--port", type=int, default=int(os.environ.get("EVA_RUNTIME_PORT", "8765")))
        parser.add_argument("--dev", action="store_true", help="Allow no token only on 127.0.0.1")
        parsed = parser.parse_args(args[1:])
        serve(parsed.host, parsed.port, Path(parsed.data_dir), dev=parsed.dev)
        return 0
    if name == "context":
        parser.add_argument("--message", default="")
        parser.add_argument("--place", default=None)
        parser.add_argument(
            "--place-kind",
            default=None,
            choices=["home", "outdoors", "church", "travel", "other", "sound"],
        )
        parser.add_argument("--json", action="store_true")
        parsed = parser.parse_args(args[1:])
        payload = build_context(
            Path(parsed.data_dir),
            message=parsed.message,
            place=parsed.place,
            place_kind=parsed.place_kind,
        )
        if parsed.json:
            print(json.dumps(payload, ensure_ascii=False))
        else:
            print(render_context(payload))
        return 0
    parser.add_argument("--role", required=True, choices=["user", "assistant"])
    parser.add_argument("--content", required=True)
    parser.add_argument("--place", default=None)
    parser.add_argument(
        "--place-kind",
        default=None,
        choices=["home", "outdoors", "church", "travel", "other", "sound"],
    )
    parser.add_argument(
        "--no-place",
        action="store_true",
        help="Store this record with no place, even if the session already has one.",
    )
    parser.add_argument("--heard-p", type=float, default=None, help="Loudness of one heard clip, 0 to 1.")
    parser.add_argument("--heard-phi", type=float, default=None, help="Pitch-class phase of that clip, in radians.")
    parser.add_argument("--json", action="store_true")
    parsed = parser.parse_args(args[1:])
    saved = remember(
        Path(parsed.data_dir),
        role=parsed.role,
        content=parsed.content,
        place=parsed.place,
        place_kind=parsed.place_kind,
        heard_p=parsed.heard_p,
        heard_phi=parsed.heard_phi,
        no_place=parsed.no_place,
    )
    if parsed.json:
        print(json.dumps(saved, ensure_ascii=False))
    else:
        place = saved["place"] or "not stated"
        line = (
            f"remembered role={saved['role']} place={place} "
            f"salience={saved['salience']} record={saved['record_id']}"
        )
        if saved["heard_p"] is not None:
            applied = "applied" if saved["hearing_applied"] else "stored-only"
            line += f" hearing={applied}"
        print(line)
    return 0


def _legacy(argv: list[str]) -> int:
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
        choices=["home", "outdoors", "church", "travel", "other", "sound"],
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
