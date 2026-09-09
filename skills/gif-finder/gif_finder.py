#!/usr/bin/env python3
"""gif-finder: search GIPHY and report picker-verifiable keywords.

Stdlib only. See docs/superpowers/specs/2026-09-09-gif-finder-design.md.
"""
from __future__ import annotations

import json
import os
import re
import sys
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
MAX_COUNT = 10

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


def key_from_env_file(path: Path) -> str | None:
    """Read GIPHY_API_KEY out of a .env-style file. Returns None if absent."""
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return None
    for line in lines:
        name, _, value = line.partition("=")
        if name.strip() == "GIPHY_API_KEY":
            return value.strip().strip("\"'") or None
    return None


def api_key() -> str | None:
    """Resolve the GIPHY API key.

    Order: GIPHY_API_KEY env var, then <repo root>/.env, then
    ~/.gif-finder.env. The repo .env is gitignored and therefore does not
    survive plugin installation, which is why the home-directory file exists.
    """
    from_env = os.environ.get("GIPHY_API_KEY", "").strip()
    if from_env:
        return from_env
    for candidate in (REPO_ROOT / ".env", Path.home() / ".gif-finder.env"):
        key = key_from_env_file(candidate)
        if key:
            return key
    return None


def load_config() -> dict:
    """Read ~/.gif-finder.json over the defaults. Never raises."""
    config = dict(DEFAULTS)
    try:
        stored = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return config
    except (json.JSONDecodeError, OSError, UnicodeDecodeError) as exc:
        print(f"gif-finder: ignoring unreadable {CONFIG_PATH}: {exc}", file=sys.stderr)
        return config
    if isinstance(stored, dict):
        config.update(stored)
    else:
        print(f"gif-finder: {CONFIG_PATH} is not an object, ignoring", file=sys.stderr)
    return config


def resolve_count(flag: int | None, config: dict, output: str) -> int:
    """Flag beats config beats mode default. Clamped to 1..MAX_COUNT."""
    chosen = flag if flag is not None else config.get("count")
    if not isinstance(chosen, int):
        chosen = MODE_COUNTS.get(output, MODE_COUNTS["table"])
    return max(1, min(MAX_COUNT, chosen))
