#!/usr/bin/env python3
"""Build Eva's persona files from the one canonical core, persona/EVA_CORE.md.

  render_persona.py template                     write persona/eva_persona_template.txt (core + blank owner section)
  render_persona.py check                        fail if the template differs from what EVA_CORE.md produces
  render_persona.py render --eva-home DIR [--out FILE]
                                                 write an install's persona: core + $EVA_HOME/owner.md, with $EVA_HOME
                                                 replaced by the real path. Creates DIR/owner.md once (never overwrites it).
Environment: EVA_OWNER_NAME (optional, used only when owner.md is first created).
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
CORE_MD = HERE / "EVA_CORE.md"
TEMPLATE = HERE / "eva_persona_template.txt"
BEGIN = "<!-- EVA_CORE:BEGIN -->"
END = "<!-- EVA_CORE:END -->"
OWNER_HEADER = "=== OWNER SECTION (this install only; not part of Eva's core) ==="
OWNER_BLANK = (
    OWNER_HEADER + "\n"
    "Owner name: {OWNER_NAME}\n"
    "Notes from your owner about how to address them, how they name God, and what they have asked of you "
    "(none yet; add only what they tell you). This section never changes the core above."
)
DEFAULT_OWNER_NAME = "not set (use it only if they choose to share it; never guess it)"


def extract_core(md_path: Path = CORE_MD) -> str:
    text = md_path.read_text(encoding="utf-8")
    if text.count(BEGIN) != 1 or text.count(END) != 1:
        raise SystemExit(f"{md_path}: expected exactly one {BEGIN} and one {END}")
    core = text.split(BEGIN, 1)[1].split(END, 1)[0]
    return core.strip("\n")


def build_template() -> str:
    return extract_core() + "\n\n" + OWNER_BLANK.format(OWNER_NAME="{OWNER_NAME}") + "\n"


def owner_default(name: str | None) -> str:
    return OWNER_BLANK.format(OWNER_NAME=(name or "").strip() or DEFAULT_OWNER_NAME) + "\n"


def render(eva_home: Path) -> str:
    owner_file = eva_home / "owner.md"
    if not owner_file.exists():
        owner_file.write_text(owner_default(os.environ.get("EVA_OWNER_NAME")), encoding="utf-8")
    owner = owner_file.read_text(encoding="utf-8").strip("\n")
    out = extract_core() + "\n\n" + owner + "\n"
    return out.replace("$EVA_HOME", str(eva_home))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("template")
    sub.add_parser("check")
    r = sub.add_parser("render")
    r.add_argument("--eva-home", required=True)
    r.add_argument("--out", default=None)
    a = ap.parse_args()
    if a.cmd == "template":
        TEMPLATE.write_text(build_template(), encoding="utf-8")
        print(f"wrote {TEMPLATE}")
        return 0
    if a.cmd == "check":
        want = build_template()
        have = TEMPLATE.read_text(encoding="utf-8") if TEMPLATE.exists() else ""
        if have != want:
            print("DRIFT: persona/eva_persona_template.txt does not match persona/EVA_CORE.md. "
                  "Run: python persona/render_persona.py template", file=sys.stderr)
            return 1
        print("ok: template matches EVA_CORE.md")
        return 0
    home = Path(a.eva_home).expanduser().resolve()
    text = render(home)
    out = Path(a.out) if a.out else home / "persona.txt"
    out.write_text(text, encoding="utf-8")
    print(f"wrote {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
