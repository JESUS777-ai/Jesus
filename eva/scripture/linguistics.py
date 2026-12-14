"""Scripture and original-language helper.

This module does not ship a Bible corpus and does not invent verse text.
If a local JSON corpus is configured, lookup returns only rows from that file.
Greek, Hebrew, and Aramaic texts are not installed here. Aramaic must be
reported as unavailable rather than filled in.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

_REF = re.compile(
    r"^([1-3]?\s*[A-Za-z]+)\s+(\d+)(?::(\d+))?$",
)

_LANGUAGE_STATUS = {
    "greek": "Koine Greek text is not installed in this recovery package.",
    "hebrew": "Hebrew text is not installed in this recovery package.",
    "aramaic": "Aramaic is unavailable. This package must say so and must not invent a text.",
}


class ScriptureHelper:
    def __init__(self, corpus_path: Path | None = None) -> None:
        self.corpus_path = Path(corpus_path) if corpus_path else None
        self._rows: list[dict] | None = None

    def _corpus(self) -> list[dict] | None:
        if self._rows is not None:
            return self._rows
        if self.corpus_path is None or not self.corpus_path.is_file():
            return None
        parsed = json.loads(self.corpus_path.read_text(encoding="utf-8"))
        if not isinstance(parsed, list):
            raise ValueError("Scripture corpus must be a JSON array of verse records.")
        self._rows = parsed
        return self._rows

    def lookup(self, reference: str) -> dict:
        match = _REF.match(reference.strip())
        if not match:
            return {
                "ok": False,
                "status": "bad_reference",
                "reference": reference,
                "text": None,
                "invented": False,
            }
        book = re.sub(r"\s+", " ", match.group(1)).lower()
        chapter = int(match.group(2))
        verse = match.group(3)
        rows = self._corpus()
        if rows is None:
            return {
                "ok": False,
                "status": "corpus_not_installed",
                "reference": reference,
                "text": None,
                "invented": False,
            }
        found = []
        for row in rows:
            name = str(row.get("book_name", "")).lower()
            code = str(row.get("book", "")).lower()
            if book not in {name, code}:
                continue
            if int(row.get("chapter", -1)) != chapter:
                continue
            if verse is not None and str(row.get("verse")) != verse:
                continue
            found.append(
                {
                    "book": row.get("book"),
                    "book_name": row.get("book_name"),
                    "chapter": row.get("chapter"),
                    "verse": row.get("verse"),
                    "text": row.get("text"),
                }
            )
        if not found:
            return {
                "ok": False,
                "status": "not_in_corpus",
                "reference": reference,
                "text": None,
                "invented": False,
            }
        return {
            "ok": True,
            "status": "found",
            "reference": reference,
            "verses": found,
            "text": found[0].get("text"),
            "invented": False,
        }

    def search(self, query: str, limit: int = 5) -> dict:
        terms = [part for part in query.lower().split() if part]
        rows = self._corpus()
        if rows is None:
            return {
                "ok": False,
                "status": "corpus_not_installed",
                "query": query,
                "verses": [],
                "invented": False,
            }
        if not terms:
            return {"ok": False, "status": "empty_query", "query": query, "verses": [], "invented": False}
        safe_limit = max(1, min(20, limit))
        hits = []
        for row in rows:
            text = str(row.get("text", "")).lower()
            if all(term in text for term in terms):
                hits.append(
                    {
                        "book": row.get("book"),
                        "book_name": row.get("book_name"),
                        "chapter": row.get("chapter"),
                        "verse": row.get("verse"),
                        "text": row.get("text"),
                    }
                )
            if len(hits) >= safe_limit:
                break
        return {
            "ok": True,
            "status": "found" if hits else "not_in_corpus",
            "query": query,
            "verses": hits,
            "invented": False,
        }

    def original_language(self, language: str) -> dict:
        key = language.strip().lower()
        message = _LANGUAGE_STATUS.get(
            key,
            f"{language} text is not installed in this recovery package.",
        )
        return {
            "ok": False,
            "status": "unavailable",
            "language": key,
            "text": None,
            "detail": message,
            "invented": False,
        }
