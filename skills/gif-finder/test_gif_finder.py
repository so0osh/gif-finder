#!/usr/bin/env python3
"""Runnable checks for gif_finder. No framework, no network.

Run all:  python skills/gif-finder/test_gif_finder.py
Run one:  python skills/gif-finder/test_gif_finder.py test_clean_title_strips_gif_by
"""
import json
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


@check
def test_key_from_env_file_reads_the_key():
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        p = Path(d) / ".env"
        p.write_text("# comment\nOTHER=1\nGIPHY_API_KEY=abc123\n", encoding="utf-8")
        assert gf.key_from_env_file(p) == "abc123"


@check
def test_key_from_env_file_strips_quotes_and_space():
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        p = Path(d) / ".env"
        p.write_text('GIPHY_API_KEY = "abc123" \n', encoding="utf-8")
        assert gf.key_from_env_file(p) == "abc123"


@check
def test_key_from_env_file_missing_file_and_missing_key():
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        assert gf.key_from_env_file(Path(d) / "nope.env") is None
        p = Path(d) / ".env"
        p.write_text("OTHER=1\n", encoding="utf-8")
        assert gf.key_from_env_file(p) is None


@check
def test_api_key_prefers_environment():
    import os
    old = os.environ.get("GIPHY_API_KEY")
    os.environ["GIPHY_API_KEY"] = "from-env"
    try:
        assert gf.api_key() == "from-env"
    finally:
        if old is None:
            del os.environ["GIPHY_API_KEY"]
        else:
            os.environ["GIPHY_API_KEY"] = old


@check
def test_load_config_returns_defaults_when_absent():
    original = gf.CONFIG_PATH
    gf.CONFIG_PATH = Path("does-not-exist-anywhere.json")
    try:
        cfg = gf.load_config()
        assert cfg["rating"] == "g"
        assert cfg["output"] == "table"
    finally:
        gf.CONFIG_PATH = original


@check
def test_load_config_merges_stored_values():
    import tempfile
    original = gf.CONFIG_PATH
    with tempfile.TemporaryDirectory() as d:
        p = Path(d) / "cfg.json"
        p.write_text('{"rating": "pg-13", "count": 3}', encoding="utf-8")
        gf.CONFIG_PATH = p
        try:
            cfg = gf.load_config()
            assert cfg["rating"] == "pg-13"
            assert cfg["count"] == 3
            assert cfg["output"] == "table"  # untouched default
        finally:
            gf.CONFIG_PATH = original


@check
def test_load_config_survives_corrupt_json():
    import tempfile
    original = gf.CONFIG_PATH
    with tempfile.TemporaryDirectory() as d:
        p = Path(d) / "cfg.json"
        p.write_text("{not json", encoding="utf-8")
        gf.CONFIG_PATH = p
        try:
            assert gf.load_config()["rating"] == "g"
        finally:
            gf.CONFIG_PATH = original


@check
def test_resolve_count_precedence():
    # flag beats config beats mode default
    assert gf.resolve_count(7, {"count": 3}, "table") == 7
    assert gf.resolve_count(None, {"count": 3}, "table") == 3
    assert gf.resolve_count(None, {}, "table") == 5
    assert gf.resolve_count(None, {}, "terse") == 3
    assert gf.resolve_count(None, {}, "preview") == 5


@check
def test_resolve_count_clamps_to_sane_range():
    assert gf.resolve_count(0, {}, "table") == 1
    assert gf.resolve_count(-4, {}, "table") == 1
    assert gf.resolve_count(999, {}, "table") == 10


def stub_api(payloads):
    """Replace gf.get_json with one that pops canned payloads.

    Returns (restore, calls). `calls` accumulates the params of each call.
    """
    calls = []
    queue = list(payloads)

    def fake(params):
        calls.append(params)
        return queue.pop(0) if queue else {"data": []}

    original = gf.get_json
    gf.get_json = fake
    return (lambda: setattr(gf, "get_json", original)), calls


@check
def test_search_passes_expected_params_and_returns_data():
    restore, calls = stub_api([{"data": [{"id": "a"}]}])
    try:
        assert gf.search("eye roll", "g", 10, "KEY") == [{"id": "a"}]
    finally:
        restore()
    assert calls[0]["q"] == "eye roll"
    assert calls[0]["rating"] == "g"
    assert calls[0]["limit"] == 10
    assert calls[0]["api_key"] == "KEY"


@check
def test_search_tolerates_a_response_without_data():
    restore, _ = stub_api([{}])
    try:
        assert gf.search("q", "g", 10, "KEY") == []
    finally:
        restore()


@check
def test_giphy_error_carries_an_exit_code():
    err = gf.GiphyError("boom", 3)
    assert err.code == 3
    assert "boom" in str(err)


@check
def test_rendition_picks_the_first_available():
    gif = {"images": {"preview_gif": {"url": "small.gif"},
                      "original": {"url": "big.gif"}}}
    assert gf.rendition(gif, "preview_gif", "original") == "small.gif"
    assert gf.rendition(gif, "missing", "original") == "big.gif"
    assert gf.rendition({}, "original") == ""


@check
def test_base_row_extracts_the_fields_the_prompt_needs():
    gif = {
        "id": "abc123",
        "title": "Awkward Turtle GIF by Someone",
        "url": "https://giphy.com/gifs/awkward-turtle-abc123",
        "images": {"original": {"url": "https://media.giphy.com/o.gif"},
                   "preview_gif": {"url": "https://media.giphy.com/p.gif"}},
    }
    row = gf.base_row(gif, {"found_by": "awkward", "found_rank": 2})
    assert row["id"] == "abc123"
    assert row["title"] == "Awkward Turtle GIF by Someone"
    assert row["page_url"] == "https://giphy.com/gifs/awkward-turtle-abc123"
    assert row["direct_url"] == "https://media.giphy.com/o.gif"
    assert row["preview_url"] == "https://media.giphy.com/p.gif"
    assert row["found_by"] == "awkward"


@check
def test_base_row_synthesizes_a_direct_url_when_renditions_are_missing():
    row = gf.base_row({"id": "xyz"}, {"found_by": "q", "found_rank": 1})
    assert row["direct_url"] == "https://media.giphy.com/media/xyz/giphy.gif"
    assert row["preview_url"] == row["direct_url"]


@check
def test_budget_spends_down_and_counts():
    b = gf.Budget(2)
    assert b.spend() is True
    assert b.spend() is True
    assert b.spend() is False
    assert b.used == 2
    assert b.remaining == 0


@check
def test_discover_searches_each_query_and_merges():
    restore, calls = stub_api([
        {"data": [{"id": "a"}, {"id": "b"}]},
        {"data": [{"id": "b"}, {"id": "c"}]},
    ])
    b = gf.Budget(12)
    try:
        candidates = gf.discover(["one", "two"], "g", "KEY", b)
    finally:
        restore()
    assert [c["gif"]["id"] for c in candidates] == ["a", "b", "c"]
    assert b.used == 2
    assert [c["q"] for c in calls] == ["one", "two"]
    assert calls[0]["limit"] == gf.DISCOVERY_LIMIT


@check
def test_discover_caps_at_max_queries():
    restore, calls = stub_api([{"data": []}] * 6)
    try:
        gf.discover(["1", "2", "3", "4", "5", "6"], "g", "KEY", gf.Budget(12))
    finally:
        restore()
    assert len(calls) == gf.MAX_QUERIES


@check
def test_discover_stops_when_budget_runs_out():
    restore, calls = stub_api([{"data": []}] * 4)
    try:
        gf.discover(["1", "2", "3", "4"], "g", "KEY", gf.Budget(2))
    finally:
        restore()
    assert len(calls) == 2


@check
def test_verify_one_confirms_by_title_and_reports_rank():
    gif = {"id": "t1", "title": "Awkward Turtle GIF", "slug": "awkward-turtle-t1"}
    candidate = {"gif": gif, "found_by": "awkward", "found_rank": 4}
    # the GIF sits 2nd when you search its own cleaned title
    restore, calls = stub_api([{"data": [{"id": "other"}, {"id": "t1"}]}])
    b = gf.Budget(12)
    try:
        row = gf.verify_one(candidate, "g", "KEY", b)
    finally:
        restore()
    assert row["keyword"] == "awkward turtle"
    assert row["keyword_kind"] == "title"
    assert row["rank"] == 2
    assert row["rank_within"] == gf.VERIFY_LIMIT
    assert "note" not in row
    assert calls[0]["limit"] == gf.VERIFY_LIMIT
    assert b.used == 1


@check
def test_verify_one_falls_back_to_the_discovery_query():
    gif = {"id": "t1", "title": "Awkward Turtle GIF", "slug": "awkward-turtle-t1"}
    candidate = {"gif": gif, "found_by": "awkward moment", "found_rank": 4}
    restore, _ = stub_api([{"data": [{"id": "nope"}]}])  # title search misses
    try:
        row = gf.verify_one(candidate, "g", "KEY", gf.Budget(12))
    finally:
        restore()
    assert row["keyword"] == "awkward moment"
    assert row["keyword_kind"] == "query"
    assert row["rank"] == 4
    assert row["rank_within"] == gf.DISCOVERY_LIMIT


@check
def test_verify_one_notes_an_exhausted_budget_without_spending():
    gif = {"id": "t1", "title": "Awkward Turtle GIF", "slug": "awkward-turtle-t1"}
    candidate = {"gif": gif, "found_by": "awkward", "found_rank": 1}
    restore, calls = stub_api([{"data": [{"id": "t1"}]}])
    b = gf.Budget(0)
    try:
        row = gf.verify_one(candidate, "g", "KEY", b)
    finally:
        restore()
    assert calls == []          # no call attempted
    assert row["keyword_kind"] == "query"
    assert row["rank"] == 1
    assert "call budget" in row["note"]


@check
def test_verify_stops_at_the_requested_count():
    candidates = [
        {"gif": {"id": f"g{i}", "title": f"Thing {i} GIF", "slug": f"thing-{i}-g{i}"},
         "found_by": "q", "found_rank": i}
        for i in range(1, 6)
    ]
    restore, calls = stub_api([{"data": []}] * 5)
    try:
        rows = gf.verify(candidates, "g", "KEY", gf.Budget(12), want=2)
    finally:
        restore()
    assert len(rows) == 2
    assert len(calls) == 2


@check
def test_render_preview_html_embeds_urls_and_attribution():
    rows = [{
        "id": "a1", "title": "Awkward Turtle GIF", "page_url": "https://giphy.com/x",
        "direct_url": "https://media.giphy.com/o.gif",
        "preview_url": "https://media.giphy.com/p.gif",
        "keyword": "awkward turtle", "keyword_kind": "title",
        "rank": 2, "rank_within": 25, "found_by": "awkward",
    }]
    html = gf.render_preview_html("awkward apology", rows)
    assert "https://media.giphy.com/p.gif" in html
    assert "awkward turtle" in html
    assert "Powered by GIPHY" in html
    assert "awkward apology" in html
    assert html.lstrip().startswith("<!doctype html>")


@check
def test_render_preview_html_escapes_hostile_text():
    rows = [{
        "id": "a1", "title": "<script>alert(1)</script>", "page_url": "u",
        "direct_url": "d", "preview_url": "p", "keyword": "k & k",
        "keyword_kind": "title", "rank": 1, "rank_within": 25, "found_by": "q",
    }]
    html = gf.render_preview_html("vibe", rows)
    assert "<script>alert(1)</script>" not in html
    assert "&lt;script&gt;" in html
    assert "k &amp; k" in html


@check
def test_render_preview_html_wires_up_copy_and_gif_copy_controls():
    rows = [{
        "id": "a1", "title": "Awkward Turtle GIF", "page_url": "https://giphy.com/x",
        "direct_url": "https://media.giphy.com/o.gif",
        "preview_url": "https://media.giphy.com/p.gif",
        "keyword": "awkward turtle", "keyword_kind": "title",
        "rank": 2, "rank_within": 25, "found_by": "awkward",
    }]
    html = gf.render_preview_html("awkward apology", rows)
    # a copy button on the keyword, carrying the raw text for the JS to read
    assert 'class="copy-btn"' in html
    assert 'data-copy-text="awkward turtle"' in html
    # clicking the GIF copies it — no more anchor opening the GIPHY page
    assert 'class="gif-btn"' in html
    assert 'data-gif-url="https://media.giphy.com/o.gif"' in html
    assert '<a href="https://giphy.com/x" target="_blank"' not in html
    # the exact toast wording requested, and the clipboard APIs that produce it
    assert "keywords copied to clipboard" in html
    assert "image/gif copied to clipboard" in html
    assert "navigator.clipboard" in html
    assert "createImageBitmap" in html
    # copies the GIF's own URL as an HTML <img> fragment and as plain text,
    # alongside the PNG. text/html is what actually makes a rich paste target
    # re-fetch and play the real animation — confirmed by inspecting what a
    # native browser "Copy image" itself puts on the clipboard (an <img>
    # fragment, not any animated bytes; see the code comment above copyGif).
    assert '"text/html"' in html
    assert '"text/plain"' in html
    # escapeAttr guards the fresh HTML the script builds at copy time (the
    # <img src="..."> fragment) against a URL containing a quote or an
    # angle bracket — a new attack surface this feature introduces, since
    # everywhere else in this file escapes GIPHY data once, server-side
    assert "escapeAttr" in html


@check
def test_render_preview_html_neutralizes_a_hostile_direct_url_in_the_gif_button():
    rows = [{
        "id": "a1", "title": "T", "page_url": "https://giphy.com/x",
        "direct_url": 'javascript:alert(1)" onmouseover="alert(2)',
        "preview_url": "p", "keyword": "k", "keyword_kind": "title",
        "rank": 1, "rank_within": 25, "found_by": "q",
    }]
    html = gf.render_preview_html("vibe", rows)
    assert "javascript:" not in html
    assert "onmouseover" not in html
    assert 'data-gif-url=""' in html


@check
def test_preview_path_uses_out_when_given():
    p = gf.preview_path("some vibe", "C:/tmp/mine.html")
    assert str(p).endswith("mine.html")


@check
def test_preview_path_slugifies_into_tempdir():
    import tempfile
    p = gf.preview_path("Passive-Aggressive Energy!!", None)
    assert str(p).startswith(tempfile.gettempdir())
    assert "passive-aggressive-energy" in p.name
    assert p.suffix == ".html"


@check
def test_main_emits_the_json_contract():
    import io
    import contextlib
    restore, _ = stub_api([
        {"data": [{"id": "a", "title": "Awkward Turtle GIF",
                   "slug": "awkward-turtle-a", "url": "https://giphy.com/gifs/a",
                   "images": {"original": {"url": "o.gif"}}}]},
        {"data": [{"id": "a"}]},
    ])
    original_config = gf.CONFIG_PATH
    gf.CONFIG_PATH = Path("does-not-exist-anywhere.json")
    import os
    old_key = os.environ.get("GIPHY_API_KEY")
    os.environ["GIPHY_API_KEY"] = "TESTKEY"
    buf = io.StringIO()
    try:
        with contextlib.redirect_stdout(buf):
            code = gf.main(["--queries", "awkward", "--count", "1"])
    finally:
        restore()
        gf.CONFIG_PATH = original_config
        if old_key is None:
            del os.environ["GIPHY_API_KEY"]
        else:
            os.environ["GIPHY_API_KEY"] = old_key
    assert code == 0
    payload = json.loads(buf.getvalue())
    assert payload["rating"] == "g"
    assert payload["output"] == "table"
    assert payload["count"] == 1
    assert payload["calls_used"] == 2
    assert payload["queries"] == ["awkward"]
    assert payload["preview_file"] is None
    assert payload["results"][0]["keyword"] == "awkward turtle"
    assert payload["results"][0]["keyword_kind"] == "title"


@check
def test_main_exits_2_without_a_key():
    import os
    import io
    import contextlib
    old_key = os.environ.get("GIPHY_API_KEY")
    os.environ["GIPHY_API_KEY"] = ""
    original_root = gf.REPO_ROOT
    original_home_env = gf.key_from_env_file
    gf.REPO_ROOT = Path("no-such-repo-root")
    gf.key_from_env_file = lambda path: None
    err = io.StringIO()
    try:
        with contextlib.redirect_stderr(err):
            code = gf.main(["--queries", "anything"])
    finally:
        gf.REPO_ROOT = original_root
        gf.key_from_env_file = original_home_env
        if old_key is None:
            del os.environ["GIPHY_API_KEY"]
        else:
            os.environ["GIPHY_API_KEY"] = old_key
    assert code == 2
    assert "GIPHY_API_KEY" in err.getvalue()
    assert "developers.giphy.com" in err.getvalue()


@check
def test_check_key_reports_presence_without_printing_the_key():
    import io
    import os
    import contextlib
    old_key = os.environ.get("GIPHY_API_KEY")
    os.environ["GIPHY_API_KEY"] = "SUPERSECRETVALUE"
    out = io.StringIO()
    try:
        with contextlib.redirect_stdout(out):
            code = gf.main(["--check-key"])
    finally:
        if old_key is None:
            del os.environ["GIPHY_API_KEY"]
        else:
            os.environ["GIPHY_API_KEY"] = old_key
    assert code == 0
    assert out.getvalue().strip() == "ok"
    assert "SUPERSECRETVALUE" not in out.getvalue()  # never echo the key


@check
def test_main_warns_about_unsupported_service_but_continues():
    import io
    import os
    import contextlib
    restore, _ = stub_api([{"data": []}])
    old_key = os.environ.get("GIPHY_API_KEY")
    os.environ["GIPHY_API_KEY"] = "TESTKEY"
    original_config = gf.CONFIG_PATH
    gf.CONFIG_PATH = Path("does-not-exist-anywhere.json")
    err, out = io.StringIO(), io.StringIO()
    try:
        with contextlib.redirect_stderr(err), contextlib.redirect_stdout(out):
            code = gf.main(["--queries", "q", "--service", "tenor"])
    finally:
        restore()
        gf.CONFIG_PATH = original_config
        if old_key is None:
            del os.environ["GIPHY_API_KEY"]
        else:
            os.environ["GIPHY_API_KEY"] = old_key
    assert code == 0
    assert "Tenor" in err.getvalue()
    assert json.loads(out.getvalue())["results"] == []


@check
def test_main_maps_giphy_error_to_its_exit_code():
    import io
    import os
    import contextlib

    def boom(params):
        raise gf.GiphyError("rate limited", 3)

    original = gf.get_json
    gf.get_json = boom
    old_key = os.environ.get("GIPHY_API_KEY")
    os.environ["GIPHY_API_KEY"] = "TESTKEY"
    original_config = gf.CONFIG_PATH
    gf.CONFIG_PATH = Path("does-not-exist-anywhere.json")
    err = io.StringIO()
    try:
        with contextlib.redirect_stderr(err):
            code = gf.main(["--queries", "q"])
    finally:
        gf.get_json = original
        gf.CONFIG_PATH = original_config
        if old_key is None:
            del os.environ["GIPHY_API_KEY"]
        else:
            os.environ["GIPHY_API_KEY"] = old_key
    assert code == 3
    assert "rate limited" in err.getvalue()


@check
def test_safe_url_allows_only_http_and_https():
    assert gf.safe_url("https://media.giphy.com/a.gif") == "https://media.giphy.com/a.gif"
    assert gf.safe_url("http://giphy.com/x") == "http://giphy.com/x"
    assert gf.safe_url("javascript:alert(1)") == "#"
    assert gf.safe_url("data:text/html,<script>") == "#"
    assert gf.safe_url("") == "#"
    assert gf.safe_url(None) == "#"
    assert gf.safe_url("javascript:alert(1)", "") == ""


@check
def test_render_preview_html_neutralizes_hostile_urls():
    rows = [{
        "id": "a1", "title": "T", "page_url": "javascript:alert(1)",
        "direct_url": "javascript:alert(2)", "preview_url": "javascript:alert(3)",
        "keyword": "k", "keyword_kind": "title", "rank": 1, "rank_within": 25,
        "found_by": "q",
    }]
    html_out = gf.render_preview_html("vibe", rows)
    assert "javascript:" not in html_out
    assert 'href="#"' in html_out


@check
def test_main_exits_5_when_the_preview_file_cannot_be_written():
    import io
    import os
    import contextlib
    import tempfile
    restore, _ = stub_api([
        {"data": [{"id": "a", "title": "Awkward Turtle GIF",
                   "slug": "awkward-turtle-a", "url": "https://giphy.com/gifs/a",
                   "images": {"original": {"url": "https://media.giphy.com/o.gif"}}}]},
        {"data": [{"id": "a"}]},
    ])
    old_key = os.environ.get("GIPHY_API_KEY")
    os.environ["GIPHY_API_KEY"] = "TESTKEY"
    original_config = gf.CONFIG_PATH
    gf.CONFIG_PATH = Path("does-not-exist-anywhere.json")
    err = io.StringIO()
    try:
        with tempfile.TemporaryDirectory() as d:
            blocker = Path(d) / "blocker"
            blocker.write_text("i am a file, not a directory", encoding="utf-8")
            # parent of --out is a FILE, so mkdir/write must raise OSError
            bad_out = str(blocker / "preview.html")
            with contextlib.redirect_stderr(err):
                code = gf.main(["--queries", "awkward", "--count", "1",
                                "--output", "preview", "--out", bad_out])
    finally:
        restore()
        gf.CONFIG_PATH = original_config
        if old_key is None:
            del os.environ["GIPHY_API_KEY"]
        else:
            os.environ["GIPHY_API_KEY"] = old_key
    assert code == 5
    assert "could not write the preview file" in err.getvalue()


@check
def test_get_json_rejects_a_non_object_json_body():
    import io
    original = gf.urllib.request.urlopen
    class FakeResponse(io.BytesIO):
        def __enter__(self): return self
        def __exit__(self, *a): return False
    gf.urllib.request.urlopen = lambda url, timeout=None: FakeResponse(b'[1, 2, 3]')
    try:
        try:
            gf.get_json({"api_key": "K", "q": "x"})
            raise AssertionError("expected GiphyError")
        except gf.GiphyError as exc:
            assert exc.code == 4
            assert "not an object" in str(exc)
    finally:
        gf.urllib.request.urlopen = original


@check
def test_main_over_delivers_rows_for_prompt_side_selection():
    import io
    import os
    import contextlib
    def gif(i):
        return {"id": f"g{i}", "title": f"Thing {i} Number GIF",
                "slug": f"thing-{i}-number-g{i}", "url": f"https://giphy.com/gifs/g{i}",
                "images": {"original": {"url": f"https://media.giphy.com/{i}.gif"}}}
    restore, _ = stub_api([{"data": [gif(1), gif(2), gif(3), gif(4)]}] + [{"data": []}] * 6)
    old_key = os.environ.get("GIPHY_API_KEY")
    os.environ["GIPHY_API_KEY"] = "TESTKEY"
    original_config = gf.CONFIG_PATH
    gf.CONFIG_PATH = Path("does-not-exist-anywhere.json")
    buf = io.StringIO()
    try:
        with contextlib.redirect_stdout(buf):
            code = gf.main(["--queries", "thing", "--count", "1"])
    finally:
        restore()
        gf.CONFIG_PATH = original_config
        if old_key is None:
            del os.environ["GIPHY_API_KEY"]
        else:
            os.environ["GIPHY_API_KEY"] = old_key
    assert code == 0
    payload = json.loads(buf.getvalue())
    assert payload["count"] == 1          # what the prompt should render
    assert len(payload["results"]) == 3   # min(1 + 2, 4) — a pool to choose from


if __name__ == "__main__":
    wanted = sys.argv[1:]
    to_run = [f for f in CHECKS if not wanted or f.__name__ in wanted]
    if wanted and not to_run:
        sys.exit(f"no such check: {', '.join(wanted)}")
    failed = []
    for fn in to_run:
        try:
            fn()
        except AssertionError as exc:
            failed.append((fn.__name__, exc))
            print(f"  FAIL  {fn.__name__}: {exc}")
        else:
            print(f"  ok  {fn.__name__}")
    if failed:
        sys.exit(f"{len(failed)} of {len(to_run)} checks FAILED")
    print(f"OK ({len(to_run)} checks)")
