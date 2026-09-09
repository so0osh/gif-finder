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
   (`g`), `pg`, Moderate (`pg-13`, the Teams default), or No restriction (`r`)?"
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
preview`, do not pass `--out` — the script names the file itself, placing it
in the system temp directory with the search slug plus a timestamp so
successive searches do not overwrite each other. Only pass `--out` if the
user explicitly asks for a particular location.

### Exit codes

| Code | Meaning | What to tell the user |
|---|---|---|
| 0 | Success. `results` may be `[]` | If empty: no matches, suggest broader or more literal phrasing, and offer to retry with different queries |
| 2 | No API key, or a malformed command | Two different causes share this code. If stderr begins with `usage:`, the command itself was malformed (a bad flag, a non-integer `--count`) — fix the command and retry, the key is fine. Otherwise no key resolved: go back to Step 1's walkthrough and check which of the three locations they used |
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

The script deliberately returns up to two more results than the requested
count so there is something to choose between. Render exactly `count` of
them — the `count` field in the JSON is the number to render, not the number
of rows returned.

## Step 6: Render

Read `output` from the script's JSON, not from your own memory of the config.

`keyword_kind` tells you how strong the claim is:

- `"title"` — re-verified by searching the GIF's own title. Say `type "<keyword>"
  — #<rank> result`.
- `"query"` — only the broad discovery query found it, within the top 10. Say
  `type "<keyword>" — #<rank>, broad search` so the user knows it is softer.

A `note` field means something constrained the result. Surface it.

Field guidance for the table and rendering below:

- The first column comes from `title` only — GIPHY's own words, lightly
  tidied. If a `title` is uninformative, say so plainly rather than inventing
  what the GIF depicts; you have not seen it.
- The link is `direct_url` (the raw GIF, what pastes into a chat); `page_url`
  is the GIPHY page, only for a "view on GIPHY" style link.
- Report the rank as `rank` out of `rank_within`, reading both from the JSON
  rather than assuming 25 or 10.

### `table`

| What it shows | Type this in the picker | Link |
|---|---|---|
| Cat knocks mug | `cat knocks mug` — #2 result | [link](...) |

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
