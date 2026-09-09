# gif-finder Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a Claude Code plugin that turns a described vibe into a short list of GIFs, each with a keyword that demonstrably surfaces it in a GIPHY-backed chat picker (Teams, Slack) plus its rank under that keyword and a direct link.

**Architecture:** A thin Python script (`gif_finder.py`) owns everything deterministic — HTTP to GIPHY, keyword derivation, rank verification, call budgeting, JSON output, preview HTML. The skill prompt (`SKILL.md`) owns everything requiring judgment — translating a vibe into search queries, and choosing the best results from the script's JSON. Nothing semantic lives in the script; no HTTP lives in the prompt.

**Tech Stack:** Python 3.10+ standard library only (`urllib.request`, `json`, `argparse`, `re`, `pathlib`). No pip install, no third-party packages, no test framework. Verified runtime on this machine: Python 3.13.13.

**Spec:** `docs/superpowers/specs/2026-09-09-gif-finder-design.md`

## Global Constraints

Every task's requirements implicitly include these. Values are copied verbatim from the spec.

- **Stdlib only.** No pip install. No pytest, no requests, no dotenv package.
- **Python 3.10+** (uses `X | None` union syntax).
- **GIPHY is the only provider.** No provider abstraction, no Klipy, no Tenor.
- **API-type key**, not an SDK key. They are serviced separately and are not interchangeable.
- **Key resolution order:** `GIPHY_API_KEY` env var → `<repo root>/.env` → `~/.gif-finder.env`. Never in a tracked file, never in `~/.gif-finder.json`.
- **Call budget:** `MAX_CALLS = 12` per invocation. `DISCOVERY_LIMIT = 10`, `VERIFY_LIMIT = 25`. At most 4 discovery queries. `calls_used` is always reported.
- **Rating** default `g`. Valid: `g`, `pg`, `pg-13`, `r`.
- **Result count precedence**, most to least specific: `--count` flag → `count` in config → mode default. Mode defaults: `table` 5, `preview` 5, `terse` 3.
- **`results` may carry up to `count + 2` rows** so the prompt has a pool to choose from; `count` is the number to render.
- **`Powered by GIPHY`** appears in every output mode, unconditionally. No flag suppresses it. It is rendered by the prompt for `table`/`terse` and by the script inside the `preview` HTML. It is **not** a field in the script's JSON.
- **Config:** `~/.gif-finder.json`, holding `rating`, `output`, `count`. Missing or corrupt config never blocks a search.
- **No silent failures.** Exit `2` no key, `3` HTTP 429, `4` any other HTTP or network failure, `5` could not write the preview file, `0` with `results: []` for a genuine zero-match search.
- **Preview writes a local HTML file**, never a published Artifact (Artifact CSP blocks external images). Path comes from `--out`, defaulting to `tempfile.gettempdir()`. Never into the working project.
- **Tests** are plain `assert` in one file, no framework, no network. Run: `python skills/gif-finder/test_gif_finder.py`, or one check: `python skills/gif-finder/test_gif_finder.py test_name`.

### Correction to the spec, applied by this plan

Spec section 7 specifies a `verified: false` state, but it is unreachable: step 4 falls back to the discovery query's rank, and that rank always exists because the GIF came from that query's results. Every result would be `verified: true`, making the field carry no information.

This plan replaces `verified` with two fields that do carry information:

- `keyword_kind`: `"title"` — the GIF was re-found by searching its own cleaned title, within `VERIFY_LIMIT` (25). The strong claim.
- `keyword_kind`: `"query"` — the title search did not surface it, or the call budget ran out, so the reported keyword is the broad discovery query and the rank is within `DISCOVERY_LIMIT` (10). The weaker claim.
- `rank_within`: `25` or `10`, so a consumer knows which pool the rank is out of. A rank of 3 out of 10 is not the same claim as 3 out of 25.
- `note`: present only when something constrained the result, e.g. `"call budget exhausted; title not verified"`.

Task 6 Step 7 amends the spec document to match.

---

## File Structure

| File | Responsibility |
|---|---|
| `.claude-plugin/plugin.json` | Plugin identity and description |
| `.claude-plugin/marketplace.json` | Single-plugin local marketplace so the repo is installable |
| `skills/gif-finder/SKILL.md` | The prompt: vibe→queries, first-run config, result selection, rendering all three modes |
| `skills/gif-finder/gif_finder.py` | All deterministic logic: HTTP, keyword derivation, ranking, budget, JSON, preview HTML |
| `skills/gif-finder/test_gif_finder.py` | The runnable check for every non-trivial function in `gif_finder.py` |
| `README.md` | What it is, how to install, how to get and store the key, usage, limits |
| `LICENSE` | MIT |
| `.gitignore` | Already committed (`cb4c8fe`) — covers `.env`, `.env.*`, `__pycache__/`, `*.pyc` |

`gif_finder.py` is one file by design. The spec calls for a thin script, and the whole thing is well under 300 lines; splitting it across modules would add import ceremony without adding a boundary anyone benefits from.

---

## Task 1: Plugin scaffold

Makes the repo installable and identifiable. No Python yet.

**Files:**
- Create: `.claude-plugin/plugin.json`
- Create: `.claude-plugin/marketplace.json`
- Create: `README.md`
- Create: `LICENSE`

**Interfaces:**
- Consumes: nothing
- Produces: an installable plugin root. Task 8 relies on `skills/gif-finder/SKILL.md` being discovered under this manifest.

- [ ] **Step 1: Create the plugin manifest**

Create `.claude-plugin/plugin.json`:

```json
{
  "name": "gif-finder",
  "description": "Find GIFs by vibe and get the picker keyword that surfaces them in Teams, Slack, or any GIPHY-backed chat",
  "version": "0.1.0",
  "author": {
    "name": "so0osh",
    "email": "so0osh@users.noreply.github.com"
  }
}
```

- [ ] **Step 2: Create the local marketplace manifest**

Create `.claude-plugin/marketplace.json`. This is what makes `/plugin marketplace add <this dir>` work.

```json
{
  "name": "gif-finder-local",
  "description": "Local marketplace hosting the gif-finder plugin",
  "owner": {
    "name": "so0osh",
    "email": "so0osh@users.noreply.github.com"
  },
  "plugins": [
    {
      "name": "gif-finder",
      "description": "Find GIFs by vibe and get the picker keyword that surfaces them in Teams, Slack, or any GIPHY-backed chat",
      "version": "0.1.0",
      "source": "./"
    }
  ]
}
```

- [ ] **Step 3: Verify both manifests parse**

Run:

```bash
python -c "import json;[print(f,'ok') for f in ['.claude-plugin/plugin.json','.claude-plugin/marketplace.json'] if json.load(open(f))]"
```

Expected: two `ok` lines. A `JSONDecodeError` here means a trailing comma or smart quote.

- [ ] **Step 4: Write the README**

Create `README.md`:

```markdown
# gif-finder

A Claude Code plugin. Describe a vibe, get GIFs you can actually find again in
your chat client's GIF picker.

For each result you get the keyword to type in the picker, that GIF's rank under
that keyword, and a direct link.

## Why the keyword matters

Pasting a raw `.gif` URL into Microsoft Teams renders inconsistently; using the
picker does not. Teams', Slack's, WhatsApp's and X's pickers all read GIPHY, so a
keyword derived from GIPHY search results is checkable against what the picker
will actually show you. The plugin re-searches each GIF by its own title to
confirm the keyword works, and reports the rank so you know how confident to be.

Tenor is not supported: Google stopped issuing Tenor API keys on 2026-01-13 and
decommissioned the API on 2026-06-30.

## Install

    /plugin marketplace add C:\path\to\gif-finder
    /plugin install gif-finder

## Get an API key

1. Go to https://developers.giphy.com and create an app.
2. Choose **API**, not SDK. The two key types are serviced separately and are
   not interchangeable — an SDK key will not authenticate these calls.
3. You get a beta key immediately: ~100 calls/hour, ~1000/day, no payment.

Store it in whichever of these suits you. They are checked in this order:

    GIPHY_API_KEY=...        # environment variable — portable, works anywhere
    <repo>/.env              # local development from a clone of this repo
    ~/.gif-finder.env        # portable file, survives plugin install

Note that `.env` is gitignored, so it does **not** travel into an installed copy
of the plugin. If you install the plugin and searches fail with exit code 2, use
the environment variable or `~/.gif-finder.env`.

## Usage

    /gif-finder passive-aggressive per-my-last-email energy
    /gif-finder celebrating a deploy that actually worked --output preview
    /gif-finder mild panic --rating pg-13 --count 3

On first use it asks two questions — your Teams content rating and your
preferred output mode — and remembers them in `~/.gif-finder.json`. Flags
override the stored values for a single search.

### Output modes

- `table` (default) — 5 rows: what it shows, picker keyword and rank, direct link
- `terse` — 3 lines, `keyword — link`
- `preview` — the table, plus a local HTML page opened in your browser that
  actually renders the GIFs

## Content rating

Your Teams tenant's Giphy content rating (Strict / Moderate / No restriction)
filters what the picker will show. The default here is `g`, which is visible
under any tenant policy including Strict. If your tenant runs Moderate, widen it
to `pg-13` so results match what you can actually see.

## Budget

Each search costs at most 12 GIPHY calls: up to 4 discovery searches plus one
verification search per candidate. That is roughly 8 searches per hour on a beta
key. Every result reports `calls_used`.

## Development

    python skills/gif-finder/test_gif_finder.py

No dependencies, no test framework, no network in the tests.

Powered by GIPHY.
```

- [ ] **Step 5: Write the LICENSE**

Create `LICENSE` with the standard MIT license text verbatim from
https://choosealicense.com/licenses/mit/, with the copyright line reading
`Copyright (c) 2026 so0osh`.

- [ ] **Step 6: Commit**

```bash
git add .claude-plugin README.md LICENSE
git commit -m "Add plugin scaffold, README and license"
```

---

## Task 2: Keyword derivation

The functions that turn a GIPHY title into something a human would type into a picker. Pure, no I/O.

**Files:**
- Create: `skills/gif-finder/gif_finder.py`
- Create: `skills/gif-finder/test_gif_finder.py`

**Interfaces:**
- Consumes: nothing
- Produces:
  - `clean_title(title: str) -> str`
  - `slug_words(slug: str) -> str`
  - `keyword_for(gif: dict) -> str`
  - Module constants `API_ROOT`, `MAX_CALLS`, `DISCOVERY_LIMIT`, `VERIFY_LIMIT`, `MODE_COUNTS`, `CONFIG_PATH`, `DEFAULTS`, `REPO_ROOT`

- [ ] **Step 1: Write the failing tests**

Create `skills/gif-finder/test_gif_finder.py`:

```python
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


if __name__ == "__main__":
    wanted = sys.argv[1:]
    to_run = [f for f in CHECKS if not wanted or f.__name__ in wanted]
    if wanted and not to_run:
        sys.exit(f"no such check: {', '.join(wanted)}")
    for fn in to_run:
        fn()
        print(f"  ok  {fn.__name__}")
    print(f"OK ({len(to_run)} checks)")
```

- [ ] **Step 2: Run the tests to verify they fail**

```bash
python skills/gif-finder/test_gif_finder.py
```

Expected: `ModuleNotFoundError: No module named 'gif_finder'`.

- [ ] **Step 3: Write the minimal implementation**

Create `skills/gif-finder/gif_finder.py`:

```python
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
```

- [ ] **Step 4: Run the tests to verify they pass**

```bash
python skills/gif-finder/test_gif_finder.py
```

Expected: 9 `ok` lines then `OK (9 checks)`.

- [ ] **Step 5: Commit**

```bash
git add skills/gif-finder/gif_finder.py skills/gif-finder/test_gif_finder.py
git commit -m "Add keyword derivation from GIPHY titles and slugs"
```

---

## Task 3: Ranking and deduplication

Turns raw search responses into an ordered, unique candidate list. Pure, no I/O.

**Files:**
- Modify: `skills/gif-finder/gif_finder.py`
- Modify: `skills/gif-finder/test_gif_finder.py`

**Interfaces:**
- Consumes: nothing from Task 2 at runtime
- Produces:
  - `rank_of(gif_id: str, results: list) -> int | None` — 1-based position, `None` on miss
  - `merge_candidates(per_query: list[tuple[str, list]]) -> list[dict]` — each item is `{"gif": dict, "found_by": str, "found_rank": int}`, sorted by `found_rank` ascending

- [ ] **Step 1: Write the failing tests**

Append to `test_gif_finder.py`, before the `if __name__ == "__main__":` block:

```python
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
```

Note on `test_merge_candidates_sorts_by_found_rank`: `w` is rank 1 of its own query so it sorts ahead of `y` (rank 2) and `z` (rank 3). Ties keep insertion order, which is why `x` precedes `w`.

- [ ] **Step 2: Run the new tests to verify they fail**

```bash
python skills/gif-finder/test_gif_finder.py test_rank_of_is_one_based
```

Expected: `AttributeError: module 'gif_finder' has no attribute 'rank_of'`.

- [ ] **Step 3: Write the minimal implementation**

Append to `gif_finder.py`:

```python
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
```

`sorted` is stable, so equal `found_rank` values keep insertion order.

- [ ] **Step 4: Run the tests to verify they pass**

```bash
python skills/gif-finder/test_gif_finder.py
```

Expected: 14 `ok` lines then `OK (14 checks)`.

- [ ] **Step 5: Commit**

```bash
git add skills/gif-finder/gif_finder.py skills/gif-finder/test_gif_finder.py
git commit -m "Add rank lookup and candidate deduplication"
```

---

## Task 4: Credentials, config and count resolution

Everything that reads settings off disk. Trust-boundary code, so it is explicit about where a key may come from and never writes one anywhere.

**Files:**
- Modify: `skills/gif-finder/gif_finder.py`
- Modify: `skills/gif-finder/test_gif_finder.py`

**Interfaces:**
- Consumes: `CONFIG_PATH`, `DEFAULTS`, `MODE_COUNTS`, `REPO_ROOT` from Task 2
- Produces:
  - `key_from_env_file(path: Path) -> str | None`
  - `api_key() -> str | None`
  - `load_config() -> dict` — always has `rating` and `output`
  - `resolve_count(flag: int | None, config: dict, output: str) -> int`

- [ ] **Step 1: Write the failing tests**

Append to `test_gif_finder.py`:

```python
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
```

- [ ] **Step 2: Run the new tests to verify they fail**

```bash
python skills/gif-finder/test_gif_finder.py test_api_key_prefers_environment
```

Expected: `AttributeError: module 'gif_finder' has no attribute 'api_key'`.

- [ ] **Step 3: Write the minimal implementation**

Add `import json`, `import os` and `import sys` to the import block, then append:

```python
MAX_COUNT = 10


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
```

- [ ] **Step 4: Run the tests to verify they pass**

```bash
python skills/gif-finder/test_gif_finder.py
```

Expected: 23 `ok` lines then `OK (23 checks)`.

- [ ] **Step 5: Verify the real key resolves from your .env**

```bash
python -c "import sys;sys.path.insert(0,'skills/gif-finder');import gif_finder as g;k=g.api_key();print('resolved' if k else 'NOT FOUND', len(k or ''), 'chars')"
```

Expected: `resolved 32 chars` (or whatever the length is). This proves the `.env` path works without printing the key.

- [ ] **Step 6: Commit**

```bash
git add skills/gif-finder/gif_finder.py skills/gif-finder/test_gif_finder.py
git commit -m "Add key resolution, config loading and count precedence"
```

---

## Task 5: GIPHY client

The only network code in the project, plus the response-shaping helpers. Every failure mode maps to a documented exit code.

**Files:**
- Modify: `skills/gif-finder/gif_finder.py`
- Modify: `skills/gif-finder/test_gif_finder.py`

**Interfaces:**
- Consumes: `API_ROOT` from Task 2
- Produces:
  - `class GiphyError(Exception)` with attribute `code: int`
  - `get_json(params: dict) -> dict` — the single network call, stubbed in tests
  - `search(query: str, rating: str, limit: int, key: str) -> list`
  - `rendition(gif: dict, *names: str) -> str`
  - `base_row(gif: dict, candidate: dict) -> dict` — keys `id`, `title`, `page_url`, `direct_url`, `preview_url`, `found_by`

- [ ] **Step 1: Write the failing tests**

Append to `test_gif_finder.py`:

```python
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
```

- [ ] **Step 2: Run the new tests to verify they fail**

```bash
python skills/gif-finder/test_gif_finder.py test_giphy_error_carries_an_exit_code
```

Expected: `AttributeError: module 'gif_finder' has no attribute 'GiphyError'`.

- [ ] **Step 3: Write the minimal implementation**

Add `import urllib.error`, `import urllib.parse` and `import urllib.request` to the imports, then append:

```python
HTTP_TIMEOUT = 10


class GiphyError(Exception):
    """A GIPHY call failed. `code` is the process exit code to use."""

    def __init__(self, message: str, code: int):
        super().__init__(message)
        self.code = code


def get_json(params: dict) -> dict:
    """GET the GIPHY search endpoint. The only network call in this file.

    Tests replace this function wholesale, which is why nothing else here
    touches urllib.
    """
    url = f"{API_ROOT}?{urllib.parse.urlencode(params)}"
    try:
        with urllib.request.urlopen(url, timeout=HTTP_TIMEOUT) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        if exc.code == 429:
            raise GiphyError(
                "GIPHY rate limit reached. Beta keys allow about 100 calls/hour "
                "and 1000/day.",
                3,
            ) from exc
        detail = exc.read(200).decode("utf-8", "replace").strip()
        raise GiphyError(f"GIPHY returned HTTP {exc.code}: {detail}", 4) from exc
    except urllib.error.URLError as exc:
        raise GiphyError(f"Could not reach GIPHY: {exc.reason}", 4) from exc
    except json.JSONDecodeError as exc:
        raise GiphyError(f"GIPHY returned a non-JSON body: {exc}", 4) from exc


def search(query: str, rating: str, limit: int, key: str) -> list:
    """One GIPHY search. Returns the `data` list, possibly empty."""
    payload = get_json(
        {"api_key": key, "q": query, "limit": limit, "rating": rating, "lang": "en"}
    )
    data = payload.get("data")
    return data if isinstance(data, list) else []


def rendition(gif: dict, *names: str) -> str:
    """First available rendition URL among `names`, else an empty string."""
    images = gif.get("images") or {}
    for name in names:
        url = (images.get(name) or {}).get("url")
        if url:
            return url
    return ""


def base_row(gif: dict, candidate: dict) -> dict:
    """The fields the prompt needs, independent of verification outcome."""
    gif_id = gif.get("id", "")
    fallback = f"https://media.giphy.com/media/{gif_id}/giphy.gif"
    direct = rendition(gif, "original", "downsized_large") or fallback
    return {
        "id": gif_id,
        "title": gif.get("title", ""),
        "page_url": gif.get("url", f"https://giphy.com/gifs/{gif_id}"),
        "direct_url": direct,
        "preview_url": rendition(
            gif, "preview_gif", "fixed_width_small", "downsized_small"
        )
        or direct,
        "found_by": candidate["found_by"],
    }
```

- [ ] **Step 4: Run the tests to verify they pass**

```bash
python skills/gif-finder/test_gif_finder.py
```

Expected: 29 `ok` lines then `OK (29 checks)`.

- [ ] **Step 5: Prove one real call works**

```bash
python -c "
import sys;sys.path.insert(0,'skills/gif-finder');import gif_finder as g
r=g.search('awkward turtle','g',3,g.api_key())
print(len(r),'results'); print(r[0]['title'] if r else 'none')"
```

Expected: `3 results` and a title. This spends one of your ~100 hourly calls and confirms the key, the URL and the response shape together.

- [ ] **Step 6: Commit**

```bash
git add skills/gif-finder/gif_finder.py skills/gif-finder/test_gif_finder.py
git commit -m "Add GIPHY client with explicit exit codes for every failure"
```

---

## Task 6: Search pipeline

Discovery, verification and the call budget — the part that makes the keyword a checkable claim. Also amends the spec to drop the unreachable `verified` field.

**Files:**
- Modify: `skills/gif-finder/gif_finder.py`
- Modify: `skills/gif-finder/test_gif_finder.py`
- Modify: `docs/superpowers/specs/2026-09-09-gif-finder-design.md`

**Interfaces:**
- Consumes: `search`, `base_row` (Task 5); `keyword_for` (Task 2); `merge_candidates`, `rank_of` (Task 3); `MAX_CALLS`, `MAX_QUERIES`, `DISCOVERY_LIMIT`, `VERIFY_LIMIT` (Task 2)
- Produces:
  - `class Budget` with `__init__(self, total: int = MAX_CALLS)`, `spend() -> bool`, attributes `used: int`, `remaining: int`
  - `discover(queries: list[str], rating: str, key: str, budget: Budget) -> list[dict]`
  - `verify_one(candidate: dict, rating: str, key: str, budget: Budget) -> dict`
  - `verify(candidates: list[dict], rating: str, key: str, budget: Budget, want: int) -> list[dict]`

  A verified row is `base_row(...)` plus `keyword: str`, `keyword_kind: "title" | "query"`, `rank: int`, `rank_within: int`, and optionally `note: str`.

- [ ] **Step 1: Write the failing tests**

Append to `test_gif_finder.py`:

```python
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
```

- [ ] **Step 2: Run the new tests to verify they fail**

```bash
python skills/gif-finder/test_gif_finder.py test_budget_spends_down_and_counts
```

Expected: `AttributeError: module 'gif_finder' has no attribute 'Budget'`.

- [ ] **Step 3: Write the minimal implementation**

Append to `gif_finder.py`:

```python
class Budget:
    """Hard cap on GIPHY calls for a single invocation."""

    def __init__(self, total: int = MAX_CALLS):
        self.remaining = max(0, total)
        self.used = 0

    def spend(self) -> bool:
        """Claim one call. False means the budget is gone; do not call out."""
        if self.remaining <= 0:
            return False
        self.remaining -= 1
        self.used += 1
        return True


def discover(queries: list[str], rating: str, key: str, budget: Budget) -> list[dict]:
    """Run up to MAX_QUERIES searches and merge them into unique candidates."""
    per_query = []
    for query in queries[:MAX_QUERIES]:
        if not budget.spend():
            break
        per_query.append((query, search(query, rating, DISCOVERY_LIMIT, key)))
    return merge_candidates(per_query)


def verify_one(candidate: dict, rating: str, key: str, budget: Budget) -> dict:
    """Confirm a candidate is findable by keyword and report its rank.

    Preferred: re-search the GIF's own cleaned title, which is distinctive
    enough to be a near-unique picker query, and report its rank out of
    VERIFY_LIMIT. Failing that, report the discovery query and the rank we
    already observed there — that costs no extra call, but it is a weaker
    claim because a broad query's ranking is more volatile, so keyword_kind
    records which of the two the caller is looking at.
    """
    gif = candidate["gif"]
    row = base_row(gif, candidate)
    keyword = keyword_for(gif)
    note = None

    if keyword:
        if budget.spend():
            rank = rank_of(gif.get("id", ""), search(keyword, rating, VERIFY_LIMIT, key))
            if rank:
                return {
                    **row,
                    "keyword": keyword,
                    "keyword_kind": "title",
                    "rank": rank,
                    "rank_within": VERIFY_LIMIT,
                }
        else:
            note = "call budget exhausted; title not verified"

    row.update(
        {
            "keyword": candidate["found_by"],
            "keyword_kind": "query",
            "rank": candidate["found_rank"],
            "rank_within": DISCOVERY_LIMIT,
        }
    )
    if note:
        row["note"] = note
    return row


def verify(
    candidates: list[dict], rating: str, key: str, budget: Budget, want: int
) -> list[dict]:
    """Verify candidates in discovery-rank order until `want` rows exist."""
    rows = []
    for candidate in candidates:
        if len(rows) >= want:
            break
        rows.append(verify_one(candidate, rating, key, budget))
    return rows
```

- [ ] **Step 4: Run the tests to verify they pass**

```bash
python skills/gif-finder/test_gif_finder.py
```

Expected: 37 `ok` lines then `OK (37 checks)`.

- [ ] **Step 5: Commit the pipeline**

```bash
git add skills/gif-finder/gif_finder.py skills/gif-finder/test_gif_finder.py
git commit -m "Add discovery, keyword verification and call budgeting"
```

- [ ] **Step 6: Amend the spec's result contract**

In `docs/superpowers/specs/2026-09-09-gif-finder-design.md`, replace the `verified` field in the section 6 JSON example with the real contract:

```json
      "found_by": "eye roll office",
      "keyword": "excited happy dance",
      "keyword_kind": "title",
      "rank": 3,
      "rank_within": 25
```

Then replace section 7 steps 4 and 5 with:

```markdown
4. If it is not in the top 25, report the discovery query as the keyword and
   the rank already observed in that query's results, tagged
   `keyword_kind: "query"` with `rank_within: 10`. This costs no extra call —
   the discovery response is already in memory.
5. `keyword_kind` is the honesty signal, not a boolean. `"title"` means the
   GIF was re-found by its own distinctive title within the top 25 — the
   strong claim. `"query"` means only the broad discovery query located it
   within the top 10 — weaker, because a broad query's ranking is more
   volatile. A `note` field appears when the call budget stopped verification.
```

Also delete the phrase "emit `verified: false`" wherever it appears, and update section 10's budget row to read: `Remaining candidates fall back to keyword_kind "query" with a note`.

- [ ] **Step 7: Commit the spec amendment**

```bash
git add docs/superpowers/specs/2026-09-09-gif-finder-design.md
git commit -m "Replace unreachable verified flag with keyword_kind in spec"
```

---

## Task 7: CLI, JSON output and preview HTML

Wires everything into a runnable command and renders the preview page.

**Files:**
- Modify: `skills/gif-finder/gif_finder.py`
- Modify: `skills/gif-finder/test_gif_finder.py`

**Interfaces:**
- Consumes: everything from Tasks 2-6
- Produces:
  - `render_preview_html(vibe: str, rows: list[dict]) -> str`
  - `preview_path(vibe: str, out: str | None) -> Path`
  - `build_parser() -> argparse.ArgumentParser`
  - `NO_KEY_MESSAGE: str` — the full get-a-key walkthrough, reused by `--check-key` and by a normal run with no key
  - `main(argv: list[str] | None = None) -> int` — supports `--check-key`, which reports key presence without printing the key
  - The stdout JSON contract: `{"calls_used": int, "rating": str, "output": str, "count": int, "queries": list[str], "preview_file": str | None, "results": list[dict]}`

- [ ] **Step 1: Write the failing tests**

Append to `test_gif_finder.py`:

```python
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
```

- [ ] **Step 2: Run the new tests to verify they fail**

```bash
python skills/gif-finder/test_gif_finder.py test_preview_path_uses_out_when_given
```

Expected: `AttributeError: module 'gif_finder' has no attribute 'preview_path'`.

- [ ] **Step 3: Write the minimal implementation**

Add `import argparse`, `import html`, `import tempfile` and `import time` to the imports, then append:

```python
ATTRIBUTION = "Powered by GIPHY"


def render_preview_html(vibe: str, rows: list[dict]) -> str:
    """A standalone page rendering each GIF with its picker keyword.

    Written to a local file rather than published as an Artifact: the Artifact
    CSP blocks external images, so GIPHY-hosted URLs would render as broken
    boxes there. Titles and keywords come from GIPHY, so they are escaped.
    """
    cards = []
    for row in rows:
        pool = "top 25" if row["keyword_kind"] == "title" else "top 10"
        cards.append(
            f"""  <figure>
    <a href="{html.escape(row['page_url'], quote=True)}" target="_blank" rel="noreferrer">
      <img src="{html.escape(row['preview_url'], quote=True)}" alt="{html.escape(row['title'])}" loading="lazy">
    </a>
    <figcaption>
      <code>{html.escape(row['keyword'])}</code>
      <span>#{row['rank']} of {pool}</span>
      <a href="{html.escape(row['direct_url'], quote=True)}">direct link</a>
    </figcaption>
  </figure>"""
        )
    return f"""<!doctype html>
<meta charset="utf-8">
<title>gif-finder — {html.escape(vibe)}</title>
<style>
  :root {{ color-scheme: light dark; }}
  body {{ font: 15px/1.5 system-ui, sans-serif; margin: 2rem auto; max-width: 60rem; padding: 0 1rem; }}
  h1 {{ font-size: 1.1rem; font-weight: 600; }}
  h1 span {{ font-weight: 400; opacity: .7; }}
  .grid {{ display: grid; gap: 1.5rem; grid-template-columns: repeat(auto-fill, minmax(15rem, 1fr)); }}
  figure {{ margin: 0; }}
  img {{ width: 100%; border-radius: .5rem; background: #8883; }}
  figcaption {{ display: flex; flex-wrap: wrap; gap: .5rem; align-items: baseline; margin-top: .5rem; }}
  code {{ background: #8882; padding: .1rem .4rem; border-radius: .25rem; }}
  figcaption span {{ opacity: .7; font-size: .85em; }}
  footer {{ margin-top: 2.5rem; opacity: .6; font-size: .85em; }}
</style>
<h1>gif-finder <span>— {html.escape(vibe)}</span></h1>
<p>Type the keyword into your chat client's GIF picker.</p>
<div class="grid">
{chr(10).join(cards)}
</div>
<footer>{ATTRIBUTION}</footer>
"""


def preview_path(vibe: str, out: str | None) -> Path:
    """Where the preview HTML goes. Never inside the working project."""
    if out:
        return Path(out)
    slug = re.sub(r"[^a-z0-9]+", "-", vibe.lower()).strip("-")[:40] or "gifs"
    return Path(tempfile.gettempdir()) / f"gif-finder-{slug}-{int(time.time())}.html"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="gif_finder.py",
        description="Search GIPHY and report picker-verifiable keywords.",
    )
    parser.add_argument("--queries", nargs="+",
                        help="search queries, best first (max 4 are used)")
    parser.add_argument("--check-key", action="store_true",
                        help="report whether a key resolves, without printing it")
    parser.add_argument("--vibe", default="",
                        help="the original request, used to title the preview page")
    parser.add_argument("--service", default="giphy",
                        help="giphy or none; anything else warns and uses GIPHY")
    parser.add_argument("--rating", choices=list(RATINGS))
    parser.add_argument("--output", choices=sorted(MODE_COUNTS))
    parser.add_argument("--count", type=int)
    parser.add_argument("--out", help="path for the preview HTML file")
    return parser


NO_KEY_MESSAGE = (
    "gif-finder: no GIPHY API key found.\n"
    "  1. Go to https://developers.giphy.com and create an app.\n"
    "  2. Choose API, not SDK - the two key types are serviced separately and\n"
    "     an SDK key will not authenticate these calls.\n"
    "  3. Copy the beta key it issues (~100 calls/hour, no payment).\n"
    "  4. Store it in any one of these, checked in this order:\n"
    "       GIPHY_API_KEY env var   - portable, works anywhere\n"
    "       <repo>/.env             - local dev only, gitignored, does NOT\n"
    "                                 survive plugin install\n"
    "       ~/.gif-finder.env       - portable file, survives plugin install\n"
    "     Each file wants one line: GIPHY_API_KEY=your_key_here"
)


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.check_key:
        if api_key():
            print("ok")
            return 0
        print(NO_KEY_MESSAGE, file=sys.stderr)
        return 2

    if not args.queries:
        parser.error("--queries is required (or use --check-key)")

    if args.service.lower() not in ("giphy", "none"):
        print(
            f"gif-finder: '{args.service}' is not queryable. Google decommissioned "
            "the Tenor API on 2026-06-30, and GIPHY is the only searchable index. "
            "Using GIPHY.",
            file=sys.stderr,
        )

    key = api_key()
    if not key:
        print(NO_KEY_MESSAGE, file=sys.stderr)
        return 2

    config = load_config()
    rating = args.rating or config.get("rating", DEFAULTS["rating"])
    output = args.output or config.get("output", DEFAULTS["output"])
    if rating not in RATINGS:
        print(f"gif-finder: unknown rating '{rating}', using g", file=sys.stderr)
        rating = "g"
    if output not in MODE_COUNTS:
        print(f"gif-finder: unknown output '{output}', using table", file=sys.stderr)
        output = "table"
    count = resolve_count(args.count, config, output)

    budget = Budget()
    try:
        candidates = discover(args.queries, rating, key, budget)
        rows = verify(candidates, rating, key, budget, count)
    except GiphyError as exc:
        print(f"gif-finder: {exc} (calls used: {budget.used})", file=sys.stderr)
        return exc.code

    preview_file = None
    if output == "preview" and rows:
        path = preview_path(args.vibe or " ".join(args.queries), args.out)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            render_preview_html(args.vibe or " ".join(args.queries), rows),
            encoding="utf-8",
        )
        preview_file = str(path)

    json.dump(
        {
            "calls_used": budget.used,
            "rating": rating,
            "output": output,
            "count": count,
            "queries": args.queries[:MAX_QUERIES],
            "preview_file": preview_file,
            "results": rows,
        },
        sys.stdout,
        indent=2,
    )
    print()
    return 0


if __name__ == "__main__":
    sys.exit(main())
```

- [ ] **Step 4: Run the tests to verify they pass**

```bash
python skills/gif-finder/test_gif_finder.py
```

Expected: 46 `ok` lines then `OK (46 checks)`.

- [ ] **Step 5: Run it for real, end to end**

```bash
python skills/gif-finder/gif_finder.py --queries "awkward turtle" "awkward moment" --count 3
```

Expected: JSON with 3 results, `calls_used` of 5, and every result carrying `keyword`, `keyword_kind`, `rank` and `rank_within`.

Then the preview mode:

```bash
python skills/gif-finder/gif_finder.py --queries "celebrating a deploy" --vibe "deploy worked" --output preview --count 4
```

Expected: JSON with a `preview_file` path. Open that file — four GIFs should render with keywords beneath them and `Powered by GIPHY` in the footer. If the images are broken, check that `preview_url` is populated in the JSON.

- [ ] **Step 6: Commit**

```bash
git add skills/gif-finder/gif_finder.py skills/gif-finder/test_gif_finder.py
git commit -m "Add CLI, JSON output contract and preview page rendering"
```

---

## Task 8: The skill prompt

The half of the system that needs judgment: turning a vibe into queries, running first-run setup, and rendering results.

**Files:**
- Create: `skills/gif-finder/SKILL.md`

**Interfaces:**
- Consumes: the `main()` JSON contract from Task 7
- Produces: the `/gif-finder` command

- [ ] **Step 1: Write SKILL.md**

Create `skills/gif-finder/SKILL.md`. The `description` field is a retrieval key, not a summary — it must contain the words someone would actually use.

````markdown
---
name: gif-finder
description: Find a GIF by vibe, mood, intent or reaction and get the keyword that surfaces it in a chat GIF picker. Use when the user wants a GIF, meme or reaction image to send in Microsoft Teams, Slack, Discord or WhatsApp, asks "find me a gif of/for...", describes a feeling they want to react with, or invokes /gif-finder. Searches GIPHY and reports each GIF's picker keyword, its rank under that keyword, and a direct link.
---

# gif-finder

Turn a described vibe into GIFs the user can actually find again in their chat
client's GIF picker.

## Why this exists

Pasting a raw `.gif` URL into Microsoft Teams renders inconsistently; using the
picker does not. Teams, Slack, WhatsApp and X all read GIPHY, so a keyword taken
from GIPHY search results can be checked against what the picker will show. The
helper script does that check and reports a rank.

Tenor is not available: Google stopped issuing keys 2026-01-13 and shut the API
down 2026-06-30. If the user asks for Tenor, say that plainly and use GIPHY.

## Usage

```
/gif-finder <vibe or intent> [--service giphy|none] [--rating g|pg|pg-13|r]
                             [--output table|terse|preview] [--count N]
```

## Step 1: First use — make sure there is an API key

Do this before anything else, every time. It is one cheap local check and it
turns the most common failure into a two-minute setup instead of a stack trace.

```bash
python <skill dir>/gif_finder.py --check-key
```

`ok` on stdout means a key resolved — go to Step 2. Exit code 2 means there is
none, and the user needs to create one. **Walk them through it, do not just
paste the error.** Tell them:

> You need a free GIPHY API key — it takes about two minutes and no payment
> details.
>
> 1. Go to **https://developers.giphy.com** and sign in (or create an account).
> 2. Click **Create an App**.
> 3. When it asks, choose **API** — *not* SDK. This matters: the two key types
>    are serviced separately and are not interchangeable, so an SDK key will
>    not work here. The SDK is for embedding GIPHY's own picker UI in an app;
>    we just read JSON.
> 4. Fill in the form. App name can be anything (`gif-finder` is fine),
>    Platform is **Other** (this is a command-line tool, not iOS/Android/Web),
>    and the description is capped at 255 characters — something like *"Personal
>    command-line tool that searches GIPHY and reports each GIF's search rank so
>    I can find it in the Teams GIF picker. Read-only, single developer, low
>    volume."*
> 5. Copy the **beta key** it issues. Beta is all you need: ~100 calls/hour and
>    1000/day, which is roughly 8 searches an hour.

Then ask **where they want it stored**. The script checks these three
locations in exactly this order and the first one holding a key wins:

| Where | Best for | Caveat |
|---|---|---|
| `GIPHY_API_KEY` env var | Anywhere; the portable option | On Windows: `setx GIPHY_API_KEY "the_key"`, then open a new shell |
| `<repo>/.env` | Working from a clone of the repo | Gitignored, so it does **not** travel into an installed copy of the plugin |
| `~/.gif-finder.env` | Set once, keeps working after `/plugin install` | One line: `GIPHY_API_KEY=the_key` |

If a user has a key in more than one place and the wrong one seems to be in
use, that order is why.

If they are running an installed plugin rather than a clone, steer them to the
env var or `~/.gif-finder.env` — a repo `.env` will not be found.

Offer to write `~/.gif-finder.env` for them if they paste the key. If you do:
write only that one line, confirm the file is created without echoing its
contents, and re-run `--check-key` to prove it resolved. **Never print the key,
never put it in `~/.gif-finder.json`, and never write it into the repo outside
the gitignored `.env`.**

Then re-run `--check-key` and continue.

## Step 2: First-run preferences

Check whether `~/.gif-finder.json` exists. If it does, skip to Step 3.

If it does not, ask the user these two questions together, then write the file:

1. **Content rating** — "What's your Teams tenant's Giphy content rating? Strict
   (`g`), Moderate (`pg-13`, the Teams default), or No restriction (`r`)?"
   Explain briefly that results outside the tenant's rating will not appear in
   their picker, which is why it matters.
2. **Output mode** — "Default output: `table` (5 results with keyword, rank and
   link), `terse` (3 lines), or `preview` (the table plus a browser page that
   renders the GIFs)?"

Write their answers:

```json
{ "rating": "g", "output": "table" }
```

If the user does not answer or wants to skip, do not write the file. Use
`rating: g` and `output: table` for this search and ask again next time. Never
block a search on setup.

## Step 3: Turn the vibe into search queries

This is the part only you can do. Produce **3 to 4** queries, ordered
best-first. The script uses at most 4.

Cover different angles rather than rephrasing one idea:

- **The literal phrase**, if the user gave one worth searching — `"per my last email"`
- **The emotion underneath** — `"unimpressed stare"`, `"quiet rage"`
- **The physical gesture** — `"eye roll"`, `"slow blink"`, `"facepalm"`
- **A situational or pop-culture angle** — `"office awkward"`, `"corporate meeting"`

Keep each query 1-4 words. GIPHY's index responds badly to sentences. Do not
include the word "gif" — every result is one.

Read the register carefully. "Passive-aggressive apology" and "sincere apology"
want completely different queries, and getting that distinction right is the
whole reason a model is doing this step instead of a synonym list.

## Step 4: Call the script

```bash
python <skill dir>/gif_finder.py --queries "q1" "q2" "q3" --vibe "<user's words>" [flags]
```

Pass `--rating`, `--output` or `--count` only when the user asked for them on
this search; otherwise the script reads the stored config. For `--output
preview`, pass `--out <scratchpad>/gif-finder.html` so the page lands in the
session scratchpad rather than the system temp directory.

### Exit codes

| Code | Meaning | What to tell the user |
|---|---|---|
| 0 | Success. `results` may be `[]` | If empty: no matches, suggest broader or more literal phrasing, and offer to retry with different queries |
| 2 | No API key | Should not happen if Step 1 ran. If it does, the key was removed or the storage location is not being read — go back to Step 1's walkthrough and check which of the three locations they used |
| 3 | Rate limited | Beta keys allow ~100 calls/hour. Say how many calls the run used and suggest waiting |
| 4 | HTTP or network failure | Show the message. Do not retry more than once |
| 5 | Preview file could not be written | Only reachable in `preview` mode. The message names the path and the OS error — usually a bad `--out`. Retry without `--out` to fall back to the temp directory |

Never present an error as an empty result set, and never present an empty result
set as an error.

## Step 5: Pick the best results

The script returns candidates ranked by GIPHY relevance, which is not the same
as fitness for the user's vibe. Choose from what came back, reordering when a
lower-ranked result is the better fit. Drop anything that does not match the
register the user asked for — returning four good results beats five with a dud.

## Step 6: Render

Read `output` from the script's JSON, not from your own memory of the config.

`keyword_kind` tells you how strong the claim is:

- `"title"` — re-verified by searching the GIF's own title. Say `type "<keyword>"
  — #<rank> result`.
- `"query"` — only the broad discovery query found it, within the top 10. Say
  `type "<keyword>" — #<rank>, broad search` so the user knows it is softer.

A `note` field means something constrained the result. Surface it.

### `table`

| What it shows | Type this in the picker | Link |
|---|---|---|
| Cat knocking a mug off a desk | `cat knocks mug` — #2 result | [link](...) |

Then, on its own line: `Powered by GIPHY`

### `terse`

```
cat knocks mug — #2 — https://media.giphy.com/...
awkward turtle — #1 — https://media.giphy.com/...
slow blink cat — #4 — https://media.giphy.com/...
Powered by GIPHY
```

### `preview`

Render the `table` output, then tell the user the page is open and give the
`preview_file` path. Open it with `start "" "<path>"` on Windows.

The `Powered by GIPHY` line is not optional in any mode. Do not omit it, and do
not offer to.

## Notes

- Each search costs up to 12 GIPHY calls; a beta key allows ~100/hour. If the
  user runs several searches in a row, mention `calls_used`.
- Never print the API key, and never echo the contents of `.env`.
````

- [ ] **Step 2: Verify the frontmatter parses and the skill is discoverable**

```bash
python -c "
import sys
p='skills/gif-finder/SKILL.md'
t=open(p,encoding='utf-8').read()
assert t.startswith('---'), 'missing frontmatter'
fm=t.split('---')[1]
assert 'name: gif-finder' in fm, 'missing name'
assert 'description:' in fm, 'missing description'
print('frontmatter ok,', len(fm.split('description:')[1].strip()), 'char description')"
```

Expected: `frontmatter ok, <n> char description`.

- [ ] **Step 3: Install the plugin and confirm the skill appears**

In Claude Code:

```
/plugin marketplace add C:\path\to\gif-finder
/plugin install gif-finder
```

Then restart the session and check that `gif-finder` is in the skills list.

- [ ] **Step 4: Run the whole thing end to end through the skill**

```
/gif-finder passive-aggressive per-my-last-email energy
```

Expected: the key check passes silently, then the first-run preference questions
(unless `~/.gif-finder.json` already exists), then a table of 5 results, each
with a keyword and rank, ending in `Powered by GIPHY`.

Then test the no-key path, since that is the first thing a new user hits.
Temporarily move the key aside:

```bash
mv .env .env.bak && python skills/gif-finder/gif_finder.py --check-key; mv .env.bak .env
```

Expected: exit 2 and the full numbered walkthrough on stderr — create an app,
choose API not SDK, and the three storage locations. If that output would not
get a stranger to a working key, fix the message.

This only proves the point if `.env` is the *only* place your key lives. If
`GIPHY_API_KEY` is set in the environment or `~/.gif-finder.env` exists, the
check will still pass — unset or move those too. (`.env.bak` is already covered
by the `.env.*` line in `.gitignore`, so the backup cannot be committed.)

Then verify the promise the whole project rests on: take the top result's
keyword, type it into the Teams GIF picker, and confirm the GIF appears at
roughly the reported rank. If it does not, the likely cause is a rating
mismatch — check `~/.gif-finder.json` against the tenant's actual policy.

- [ ] **Step 5: Run the full test suite one more time**

```bash
python skills/gif-finder/test_gif_finder.py
```

Expected: `OK (49 checks)`.

- [ ] **Step 6: Commit**

```bash
git add skills/gif-finder/SKILL.md
git commit -m "Add gif-finder skill prompt"
```

---

## Done when

- `python skills/gif-finder/test_gif_finder.py` reports `OK (49 checks)`
- `/gif-finder <a vibe>` returns a table with keywords and ranks
- A reported keyword actually surfaces its GIF in the Teams picker at about the reported rank
- `--output preview` opens a page where the GIFs render
- Removing the key produces exit 2 with usable instructions, not a stack trace
- `git status` is clean and `git check-ignore .env` still reports `.env`
