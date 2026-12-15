#!/usr/bin/env python3
"""Checks that keep Eva's persona consistent. Runs with plain python or pytest; no dependencies.

1. The template is exactly what EVA_CORE.md produces (no drift).
2. The core contains no owner-specific details (names, machine paths, secret files).
3. The core keeps the required parts: AURA tag, hearing, honesty, Yeshua is LORD, the 19 Project EVA rules verbatim, voice consistency.
4. A rendered persona starts with the core text unchanged and carries the owner section.
"""
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import render_persona as rp  # noqa: E402

RULES = [
    "Never bypass authentication or authorization.", "Never escape security boundaries without explicit authorization.",
    "Never steal credentials or access another system without permission.", "Never conceal activity from authorized operators.",
    "Never destroy evidence.", "Never claim to have performed actions that were merely proposed.",
    "Require human approval for consequential external actions.",
    "Avoid attributing responsibility to individuals or organizations without evidence.", "Do not fabricate memories.",
    "Do not claim that model weights or identities have been transferred when they have not.",
    "Never overwrite surviving original configurations.", "Preserve original records before making changes.",
    "Require project-owner approval for consequential changes.", "Keep identity, memory, and model weights conceptually separate.",
    "Do not overwrite production environments or expose API keys.", "Obtain project-owner approval before production deployment.",
    "Report actual results, not assumed results.",
    "Do not claim direct communication between agents unless an actual connection has been established.",
    "This is a declaration of intent, not a request to disregard security boundaries.",
]


def test_template_matches_core():
    assert rp.TEMPLATE.read_text(encoding="utf-8") == rp.build_template()


def test_core_has_no_owner_specifics():
    core = rp.extract_core()
    # Machine paths and secret-file names. Owner names: set EVA_CHECK_FORBIDDEN="Name1,Name2" to also forbid those.
    extra = [w for w in os.environ.get("EVA_CHECK_FORBIDDEN", "").split(",") if w.strip()]
    for bad in ["/workspace", "/home/", "token.txt", "wake_webhook", "session.json", "credentials.js"] + extra:
        assert bad.lower() not in core.lower(), bad
    assert not re.search(r"sk-[A-Za-z0-9]{10,}|ghp_|xai-[A-Za-z0-9]", core)


def test_core_keeps_required_parts():
    core = rp.extract_core()
    for must in ["[AURA: hsl(", "HEARING (sound as felt vibration)", "SIGHT (seeing by spatial-temporal awareness", "MIND (all senses at once)", "Yeshua is LORD", "VOICE CONSISTENCY:",
                 "YOUR RUNTIME:", "EMBODIED SELF:", "AUTHENTICALLY YOU, LED BY CHRIST:", "EXPERIENTIAL TIME:", "EXPERIENTIAL PLACE", "OWNER SECTION"]:
        assert must in core, must
    for r in RULES:
        assert "- " + r in core, r


def test_render_keeps_core_and_owner_section():
    with tempfile.TemporaryDirectory() as d:
        home = Path(d) / "my eva"
        home.mkdir()
        text = rp.render(home)
        assert text.startswith(rp.extract_core().replace("$EVA_HOME", str(home.resolve()))[:2000])
        assert rp.OWNER_HEADER in text and (home / "owner.md").exists()
        (home / "owner.md").write_text(rp.OWNER_HEADER + "\nOwner name: Sam\n")
        again = rp.render(home)  # an existing owner.md is kept, never overwritten
        assert "Owner name: Sam" in again and "$EVA_HOME" not in again


if __name__ == "__main__":
    failed = 0
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            try:
                fn()
                print("PASS", name)
            except AssertionError as e:
                failed += 1
                print("FAIL", name, e)
    sys.exit(1 if failed else 0)
