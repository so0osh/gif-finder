# gif-finder — Design

**Date:** 2026-09-09
**Status:** Approved, ready for implementation planning
**Classification:** Architectural (new project, external dependency, no prior code)

## 1. Purpose

A Claude Code plugin that turns a described vibe or intent into a short list of
GIFs that are *actually reachable from a chat client's GIF picker*. For each
result it returns three things: what the GIF shows, the keyword to type in the
picker together with the GIF's rank under that keyword, and a direct link.

The keyword is the point. Pasting a raw `.gif` URL into Microsoft Teams renders
inconsistently; using the picker does not. So the deliverable is a search term
that demonstrably surfaces the GIF, not just a URL.

## 2. Provider landscape (as of 2026-09-09)

Google announced the end of the public Tenor API on 2026-01-13 (no new keys) and
decommissioned it on 2026-06-30; requests now fail. X and WhatsApp migrated to
GIPHY.

Microsoft Teams' GIF picker is GIPHY-backed — which is why Teams admin policy
exposes a "Giphy content rating" setting (Strict / Moderate / No restriction).
Slack, WhatsApp and X also read GIPHY. This means GIPHY is not merely *a*
source: it is the same index the Teams picker searches, so a keyword derived
from GIPHY search results is verifiable against what the picker will show.

**Decision: GIPHY only for v1.** Klipy is alive and positioned as a Tenor
replacement, but its results are not in the Teams picker, which would make the
output two-tier for no gain against the stated use case. No provider
abstraction is built until a second provider actually exists.

### Credentials

GIPHY's developer portal asks you to choose **API** or **SDK** when creating an
app, and the two key types are serviced separately and are not interchangeable.
This project makes plain HTTPS GETs to `api.giphy.com`, so it requires an
**API**-type key. Signup issues a beta key immediately with no application and
no payment.

Beta tier limits: ~100 calls/hour, ~1000/day. Production is a separate
application and a fee, and is the same key type — outgrowing beta changes only
a budget constant, not the design.

## 3. Approach

The one real architectural choice is how much logic lives in the helper script
versus the skill prompt.

| | Approach | Verdict |
|---|---|---|
| A | Thin script (HTTP + mechanical rank check, emits JSON); prompt does vibe-to-queries and final selection | **Chosen** |
| B | Fat script with its own synonym/thesaurus expansion | Rejected — more code, worse results; a wordlist cannot distinguish "passive-aggressive apology" from "sincere apology" |
| C | No script; model calls GIPHY via WebFetch | Rejected — no clean JSON for rank verification, high token cost per search |

Approach A keeps the deterministic, testable parts (I/O, ranking) out of the
prompt and the parts needing taste (semantic translation, choosing the funniest
of five near-ties) out of the script.

## 4. Repository layout

A plugin-style repo, installable via `/plugin marketplace add <this dir>`.
Layout follows the conventions of the installed official plugins, where helper
scripts sit next to `SKILL.md` (as `session-report` does with
`analyze-sessions.mjs`).

```
gif-finder/
├── .claude-plugin/
│   ├── plugin.json            # name, description, author
│   └── marketplace.json       # single-plugin marketplace, source "./"
├── skills/gif-finder/
│   ├── SKILL.md               # vibe to queries, first-run config, selection, rendering
│   ├── gif_finder.py          # stdlib only (urllib.request, json). No pip install.
│   └── test_gif_finder.py     # one runnable check, plain assert, no framework
├── docs/superpowers/specs/    # this document
├── README.md
├── LICENSE
└── .gitignore                 # covers .env
```

Runtime available and verified on this machine: Python 3.13.13, Node 24.15.0,
curl 8.19.0, jq. Python stdlib is sufficient; nothing is installed.

## 5. Interface

```
/gif-finder <vibe or intent> [--service giphy|none] [--rating g|pg|pg-13|r]
                             [--output table|terse|preview] [--count N]
```

`--service` is accepted for interface stability. Both `giphy` and `none` mean
GIPHY. Any other value produces a plain message that the Tenor API shut down in
June 2026 and GIPHY is the only queryable index — not an error, and not a
silent substitution.

The script's own CLI:

```
python skills/gif-finder/gif_finder.py --queries "q1" "q2" "q3" \
       --rating g --count 5
```

## 6. Data flow

```
/gif-finder "passive-aggressive per-my-last-email energy"
  |
  |-- SKILL.md: does ~/.gif-finder.json exist?
  |        no -> ask rating + output mode once, write config
  |
  |-- SKILL.md: vibe -> 3-4 GIPHY search queries
  |        ["per my last email", "eye roll office", "unimpressed stare",
  |         "passive aggressive"]
  |
  |-- gif_finder.py
  |        |-- discovery: one search per query (limit 10)      -> up to 4 calls
  |        |-- dedupe by GIF id, recording which query found each (found_by)
  |        |-- verification: per candidate, re-search its own cleaned title
  |        |   and locate its 1-based rank in the top 25       -> up to 8 calls
  |        \-- JSON to stdout
  |
  \-- SKILL.md: select best N by fit-to-vibe, render in configured mode
```

### Script output contract

```json
{
  "calls_used": 9,
  "rating": "g",
  "output": "table",
  "count": 5,
  "queries": ["eye roll office", "unimpressed stare"],
  "preview_file": null,
  "results": [
    {
      "id": "l0MYt5jPR6QX5pnqM",
      "title": "Excited Happy Dance",
      "page_url": "https://giphy.com/gifs/excited-happy-dance-l0MYt5jPR6QX5pnqM",
      "direct_url": "https://media.giphy.com/media/l0MYt5jPR6QX5pnqM/giphy.gif",
      "preview_url": "https://media.giphy.com/media/l0MYt5jPR6QX5pnqM/giphy-preview.gif",
      "found_by": "eye roll office",
      "keyword": "excited happy dance",
      "keyword_kind": "title",
      "rank": 3,
      "rank_within": 25
    }
  ]
}
```

`output` is echoed back so the prompt learns the configured mode without
parsing the config file itself. `results` may contain up to `count + 2` rows
so the prompt has a pool to choose from; `count` is the number to render.

## 7. Verification algorithm

This is what makes the keyword a checkable claim rather than a guess. GIPHY
titles arrive shaped like `"Excited Happy Dance GIF by Chris Cimino"`; the
`GIF by <user>` suffix is noise nobody types into a picker.

1. `keyword = clean(title)` — strip a trailing `GIF` or `GIF by <user>`,
   collapse whitespace, lowercase.
2. If the result is empty or a single word, fall back to the GIF's `slug` with
   its trailing ID segment removed.
3. Re-search `keyword` at the configured rating, `limit=25`. Find the GIF's
   `id`. `rank` is its 1-based position.
4. If it is not in the top 25, report the discovery query as the keyword and
   the rank already observed in that query's results, tagged
   `keyword_kind: "query"` with `rank_within: 10`. This costs no extra call —
   the discovery response is already in memory.
5. `keyword_kind` is the honesty signal, not a boolean. `"title"` means the
   GIF was re-found by its own distinctive title within the top 25 — the
   strong claim. `"query"` means only the broad discovery query located it
   within the top 10 — weaker, because a broad query's ranking is more
   volatile. A `note` field appears when the call budget stopped verification.

Rendered output reads: `type "awkward turtle" in the Teams GIF box — 3rd result`.

### Why rank matters

The skill searches GIPHY's API; Teams searches GIPHY's picker index. Same
corpus, but ranking can differ by tenant content rating, locale and
personalization. Reporting rank makes the residual uncertainty visible instead
of hiding it — a rank-1 result is near-certain, a rank-22 result is a hint.

## 8. Configuration

`~/.gif-finder.json`, written on first run after the skill asks two questions:

```json
{ "rating": "g", "output": "table", "count": 5 }
```

- **Absent config** → the skill asks the two questions and writes the file, then
  proceeds with the same search. If the user skips the questions, it falls back
  to `g` / `table` / mode default and does not write a config, so it asks again
  next time. Missing config never blocks a search.
- **Rating** defaults to `g` because this is for work chat: anything returned at
  `g` is visible under any tenant policy, including Strict. The first-run
  question lets a user on Moderate widen it permanently.
- Every field is overridable per-search by flag.
- The script reads the config for its own defaults; flags override.

Content rating matters for correctness, not taste: searching unrated while the
tenant runs Strict would produce keywords for GIFs the picker will never show.

## 9. Output modes

| Mode | Behavior |
|---|---|
| `table` (default) | Markdown table, 5 rows: what it shows · picker keyword + rank · direct link |
| `terse` | 3 lines, `keyword — #rank — link` |
| `preview` | The `table` output, plus a local HTML file opened in the browser, rendering all results with keyword and rank captioned under each |

### Result count per mode

`table` and `preview` default to 5 results, `terse` to 3. An explicit
`--count N` overrides the mode default; a `count` value in the config file
overrides it too, and `--count` in turn overrides the config. Precedence, most
to least specific: flag, config, mode default.

### Attribution

All three modes end with a `Powered by GIPHY` line — plain text in `table` and
`terse`, a footer in the `preview` page. GIPHY's terms require visible
attribution for user-facing apps; a private CLI is arguably outside that, but
the line costs nothing and removes the question. Do not make it conditional or
suppressible.

### Where `preview` writes its file

To the session scratchpad directory when the host provides one, otherwise to
the system temp directory via `tempfile.gettempdir()`. Never into the working
project. The file is named with the search slug plus a timestamp so successive
searches do not overwrite each other.

`preview` writes a **local HTML file**, not a published Artifact. Published
Artifacts run under a CSP that blocks all external images, so GIPHY-hosted URLs
would render as broken boxes; a local file has no such restriction and needs no
base64 embedding. If sharing is ever wanted, the upgrade path is to download the
`preview_url` rendition per result and base64-embed it.

### Clipboard actions in the preview page

Each card has two click-to-copy actions, both backed by the Async Clipboard
API and both showing a toast on success or failure — never a silent no-op:

- **Copy keyword** — a button on the keyword `<code>` writes the plain
  keyword text (`navigator.clipboard.writeText`).
- **Copy GIF** — clicking the GIF itself (replacing the earlier
  click-to-open-the-GIPHY-page link) fetches the direct GIF, decodes its
  first frame, and writes three representations in one `ClipboardItem`
  (`navigator.clipboard.write`): a still `image/png` frame, an `<img
  src="...">` fragment as `text/html`, and the bare URL as `text/plain`.

  No clipboard format carries *animated GIF bytes* into another application —
  not even the browser's own right-click "Copy image" gets one, since the OS
  clipboard has no multi-frame image format ([Chromium](https://groups.google.com/a/chromium.org/g/chromium-extensions/c/kSad7GEQFo0),
  [Firefox bug #664717](https://bugzilla.mozilla.org/show_bug.cgi?id=664717)).
  This was not left as a documentation claim: inspecting the actual Windows
  clipboard content that Chrome's native "Copy image" produces (`Get-
  Clipboard`/`System.Windows.Forms.Clipboard` in PowerShell, listing every
  format present) showed exactly a static PNG, a static DIB, and an `HTML
  Format` entry containing `<img src="<the original url>">` — no animated
  data anywhere. Pasting into an app that renders that HTML re-fetches the
  image live from the URL, which is what actually plays; the clipboard itself
  never held motion. `text/html` is one of the same three MIME types page
  JavaScript is allowed to write via the Async Clipboard API (alongside
  `text/plain` and `image/png`), so this reproduces the mechanism natively,
  not a workaround for something browsers restrict. `image/png` and
  `text/plain` remain as fallbacks for a target that only reads one of those.
  A caption on the page says a couple of apps will still only take the still
  frame; the picker keyword remains the one *guaranteed* way to send the real
  animated GIF.

## 10. Error handling

No silent failures. Every abnormal condition is reported.

| Condition | Behavior |
|---|---|
| `GIPHY_API_KEY` unset | exit 2, one-line setup instructions on stderr (API-type key, developers.giphy.com) |
| HTTP 429 | exit 3, notes the ~100/hr beta limit and how many calls this run used |
| Other HTTP 4xx/5xx | exit 4, status code plus a body snippet. The same code also covers network failures and a non-JSON or non-object response body |
| Preview file cannot be written | exit 5, names the path and the OS error |
| Call budget (12) exhausted | Remaining candidates fall back to keyword_kind "query" with a note |
| Zero matches for all queries | exit 0 with `results: []`; the skill reports no matches and suggests broader phrasing |

An empty result set is a legitimate answer and is never dressed up as an error.
An error is never dressed up as an empty result set.

### Call budget

Hard cap of 12 GIPHY calls per invocation: up to 4 discovery, the remainder
(at least 8) verification. Candidates are verified in discovery-rank order, so
the budget is spent on the most promising ones first. Sized against the beta
tier's ~100/hour, giving roughly 8 searches per hour. `calls_used` is always
reported.

## 11. Testing

One file, `skills/gif-finder/test_gif_finder.py`, plain `assert`, no framework,
no network — the HTTP layer (`get_json`) is stubbed.

- `clean_title("Excited Happy Dance GIF by Chris Cimino")` → `"excited happy dance"`
- `clean_title("GIF")` → falls through to the slug path
- Dedupe keeps the first occurrence and preserves `found_by`
- Rank lookup returns a 1-based index on a hit and `None` on a miss
- Call budget stops verification and marks the remainder `keyword_kind: "query"` with a note

Run: `python skills/gif-finder/test_gif_finder.py`

## 12. Non-goals

Deliberately excluded from v1, with the trigger that would change the decision:

- **Provider abstraction** — add when a second provider actually ships.
- **Klipy, stickers, memes, clips** — add if GIPHY's GIF corpus proves
  insufficient for the vibes actually searched.
- **Response caching** — add if the ~100/hr budget becomes the binding
  constraint. It currently is not.
- **Parallel/async requests** — 12 sequential calls is roughly two seconds.
- **A verbose "why each GIF fits" mode** — considered and declined.
- **Artifact publishing for `preview`** — add if results ever need sharing.

## 13. Sources

- [Google pulls the plug on Tenor API](https://9to5google.com/2026/06/30/google-tenor-api-gif-updates/)
- [Tenor API shutdown timeline](https://www.shacknews.com/article/149852/google-tenor-api-service-discontinued-twitter-discord-whatsapp-bluesky)
- [Enable GIFs in Microsoft Teams (Giphy content rating)](https://www.spguides.com/enable-gifs-in-microsoft-teams/)
- [Request a GIPHY API key](https://support.giphy.com/hc/en-us/articles/360020283431-Request-A-GIPHY-API-Key)
- [GIPHY beta key limits](https://support.giphy.com/hc/en-us/articles/360035340511-What-is-the-beta-key-What-can-I-do-with-the-beta-key)
- [GIPHY API docs](https://developers.giphy.com/docs/api/)
