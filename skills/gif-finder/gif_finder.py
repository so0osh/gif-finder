#!/usr/bin/env python3
"""gif-finder: search GIPHY and report picker-verifiable keywords.

Stdlib only. See docs/superpowers/specs/2026-09-09-gif-finder-design.md.
"""
from __future__ import annotations

import re
from pathlib import Path

API_ROOT = "https://api.giphy.com/v1/gifs/search"
MAX_CALLS = 12
MAX_QUERIES = 4
DISCOVERY_LIMIT = 10
VERIFY_LIMIT = 25
MODE_COUNTS = {"table": 5, "terse": 3, "preview": 5}
RATINGS = ("g", "pg", "pg-13", "r")
CONFIG_PATH = Path.home() / ".gif-finder.json"
DEFAULTS = {"rating": "g", "output": "table"}
REPO_ROOT = Path(__file__).resolve().parents[2]

# GIPHY titles arrive as "Excited Happy Dance GIF by Chris Cimino". Nobody
# types the "GIF by <user>" part into a picker.
_GIF_SUFFIX = re.compile(r"\s*\bGIF\b(\s+by\s+.*)?$", re.IGNORECASE)


def clean_title(title: str | None) -> str:
    """Strip GIPHY's trailing 'GIF' / 'GIF by <user>', collapse space, lowercase."""
    return " ".join(_GIF_SUFFIX.sub("", title or "").split()).lower()


def slug_words(slug: str | None) -> str:
    """'excited-happy-dance-l0MYt5jPR6QX5pnqM' -> 'excited happy dance'."""
    parts = [p for p in (slug or "").split("-") if p]
    if len(parts) > 1:
        parts = parts[:-1]  # the last segment is the GIF id
    return " ".join(parts).lower()


def keyword_for(gif: dict) -> str:
    """The picker query for a GIF: its cleaned title, else its slug words.

    A one-word title is too generic to locate a specific GIF, so the slug —
    which GIPHY builds from the uploader's own tags — is preferred over it.
    """
    title = clean_title(gif.get("title"))
    if len(title.split()) >= 2:
        return title
    return slug_words(gif.get("slug")) or title


def rank_of(gif_id: str, results: list) -> int | None:
    """1-based position of `gif_id` in `results`, or None if absent."""
    for position, gif in enumerate(results, start=1):
        if gif.get("id") == gif_id:
            return position
    return None


def merge_candidates(per_query: list[tuple[str, list]]) -> list[dict]:
    """Flatten (query, results) pairs into unique candidates.

    The first query to surface a GIF owns it; `found_by` and `found_rank`
    record that sighting, which later serves as a zero-cost fallback keyword.
    Ordering is by found_rank so the budget is spent on strong hits first.
    """
    seen: dict[str, dict] = {}
    for query, results in per_query:
        for position, gif in enumerate(results, start=1):
            gif_id = gif.get("id")
            if not gif_id or gif_id in seen:
                continue
            seen[gif_id] = {"gif": gif, "found_by": query, "found_rank": position}
    return sorted(seen.values(), key=lambda c: c["found_rank"])
