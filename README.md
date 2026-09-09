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
    setx GIPHY_API_KEY "the_key"   # Windows equivalent; open a new shell after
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
- `terse` — 3 lines, `keyword — #rank — link`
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
