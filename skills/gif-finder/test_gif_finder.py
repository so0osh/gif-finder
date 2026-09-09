#!/usr/bin/env python3
"""Runnable checks for gif_finder. No framework, no network.

Run all:  python skills/gif-finder/test_gif_finder.py
Run one:  python skills/gif-finder/test_gif_finder.py test_clean_title_strips_gif_by
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gif_finder as gf

CHECKS = []


def check(fn):
    CHECKS.append(fn)
    return fn


@check
def test_clean_title_strips_gif_by():
    assert gf.clean_title("Excited Happy Dance GIF by Chris Cimino") == "excited happy dance"


@check
def test_clean_title_strips_bare_gif_suffix():
    assert gf.clean_title("Awkward Turtle GIF") == "awkward turtle"


@check
def test_clean_title_collapses_whitespace_and_lowercases():
    assert gf.clean_title("  Mild   PANIC  ") == "mild panic"


@check
def test_clean_title_handles_empty_and_bare_gif():
    assert gf.clean_title("") == ""
    assert gf.clean_title("GIF") == ""
    assert gf.clean_title(None) == ""


@check
def test_slug_words_drops_trailing_id():
    assert gf.slug_words("excited-happy-dance-l0MYt5jPR6QX5pnqM") == "excited happy dance"


@check
def test_slug_words_keeps_single_segment():
    assert gf.slug_words("dancing") == "dancing"
    assert gf.slug_words("") == ""


@check
def test_keyword_for_prefers_multiword_title():
    gif = {"title": "Awkward Turtle GIF by Someone", "slug": "awkward-turtle-abc123"}
    assert gf.keyword_for(gif) == "awkward turtle"


@check
def test_keyword_for_falls_back_to_slug_when_title_too_short():
    gif = {"title": "Dancing GIF", "slug": "dancing-happy-friday-abc123"}
    assert gf.keyword_for(gif) == "dancing happy friday"


@check
def test_keyword_for_survives_missing_fields():
    assert gf.keyword_for({}) == ""


@check
def test_rank_of_is_one_based():
    results = [{"id": "a"}, {"id": "b"}, {"id": "c"}]
    assert gf.rank_of("a", results) == 1
    assert gf.rank_of("c", results) == 3


@check
def test_rank_of_returns_none_on_miss():
    assert gf.rank_of("zzz", [{"id": "a"}]) is None
    assert gf.rank_of("a", []) is None


@check
def test_merge_candidates_dedupes_keeping_first_sighting():
    per_query = [
        ("eye roll", [{"id": "a"}, {"id": "b"}]),
        ("unimpressed", [{"id": "b"}, {"id": "c"}]),
    ]
    merged = gf.merge_candidates(per_query)
    assert [c["gif"]["id"] for c in merged] == ["a", "b", "c"]
    by_id = {c["gif"]["id"]: c for c in merged}
    assert by_id["b"]["found_by"] == "eye roll"
    assert by_id["b"]["found_rank"] == 2


@check
def test_merge_candidates_sorts_by_found_rank():
    per_query = [
        ("first", [{"id": "x"}, {"id": "y"}, {"id": "z"}]),
        ("second", [{"id": "w"}]),
    ]
    merged = gf.merge_candidates(per_query)
    assert [c["gif"]["id"] for c in merged] == ["x", "w", "y", "z"]


@check
def test_merge_candidates_skips_entries_without_id():
    merged = gf.merge_candidates([("q", [{"title": "no id"}, {"id": "a"}])])
    assert [c["gif"]["id"] for c in merged] == ["a"]


if __name__ == "__main__":
    wanted = sys.argv[1:]
    to_run = [f for f in CHECKS if not wanted or f.__name__ in wanted]
    if wanted and not to_run:
        sys.exit(f"no such check: {', '.join(wanted)}")
    for fn in to_run:
        fn()
        print(f"  ok  {fn.__name__}")
    print(f"OK ({len(to_run)} checks)")
