#!/usr/bin/env python3
"""gif-finder: search GIPHY and report picker-verifiable keywords.

Stdlib only. See docs/superpowers/specs/2026-09-09-gif-finder-design.md.
"""
from __future__ import annotations

import argparse
import html
import json
import os
import re
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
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
HTTP_TIMEOUT = 10
ATTRIBUTION = "Powered by GIPHY"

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
            payload = json.loads(response.read().decode("utf-8", "replace"))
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
    if not isinstance(payload, dict):
        raise GiphyError("GIPHY returned a JSON body that is not an object", 4)
    return payload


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


def safe_url(url: str | None, fallback: str = "#") -> str:
    """Only http(s) belongs in an href or src.

    GIPHY responses are uploader-influenced, so a javascript: or data: value
    must never become clickable in the preview page. html.escape does not
    allow-list schemes, so this does.
    """
    return url if (url or "").lower().startswith(("http://", "https://")) else fallback


# Plain triple-quoted string, not an f-string: JS is far too brace-dense to
# hand-double, so it is substituted into render_preview_html's f-string as
# one opaque value instead. Every string literal below uses double quotes
# so none of them can prematurely end this Python string.
_PREVIEW_SCRIPT = """
(function () {
  function toast(message) {
    var el = document.getElementById("gf-toast");
    if (!el) {
      el = document.createElement("div");
      el.id = "gf-toast";
      el.className = "toast";
      el.setAttribute("role", "status");
      el.setAttribute("aria-live", "polite");
      document.body.appendChild(el);
    }
    el.textContent = message;
    el.classList.remove("show");
    void el.offsetWidth; // restart the transition even if a toast is already showing
    el.classList.add("show");
    clearTimeout(el._hideTimer);
    el._hideTimer = setTimeout(function () { el.classList.remove("show"); }, 2200);
  }

  function copyKeyword(text) {
    var failMsg = "couldn't copy - select the text and copy it manually";
    if (!navigator.clipboard || !navigator.clipboard.writeText) {
      toast(failMsg);
      return;
    }
    navigator.clipboard.writeText(text).then(
      function () { toast("keywords copied to clipboard"); },
      function () { toast(failMsg); }
    );
  }

  function escapeAttr(s) {
    return s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
  }

  function copyGif(url, btn) {
    if (!url) {
      toast("no GIF link available for this result");
      return;
    }
    if (!navigator.clipboard || !navigator.clipboard.write || typeof ClipboardItem === "undefined") {
      toast("this browser can't copy images - use the direct link instead");
      return;
    }
    // There is no clipboard format that carries animated GIF *bytes* into
    // another application - not even the browser's own right-click "Copy
    // image" gets one, since the OS clipboard has no multi-frame image
    // format. What actually makes a native-copied GIF paste and play is an
    // HTML fragment ("<img src=the-original-url>") that the destination
    // re-fetches live - confirmed by inspecting the real clipboard content
    // a native copy produces, not assumed. text/html is one of the same
    // three safe formats page JS is allowed to write, so this reproduces
    // it: an HTML <img> tag (rich targets embed and re-fetch it, so it
    // plays), a still PNG frame (plain-image-only targets), and the bare
    // URL as text (plain-text-only targets, e.g. Notepad).
    btn.disabled = true;
    fetch(url)
      .then(function (resp) {
        if (!resp.ok) { throw new Error("fetch failed: " + resp.status); }
        return resp.blob();
      })
      .then(function (blob) { return createImageBitmap(blob); })
      .then(function (bitmap) {
        var canvas = document.createElement("canvas");
        canvas.width = bitmap.width;
        canvas.height = bitmap.height;
        canvas.getContext("2d").drawImage(bitmap, 0, 0);
        return new Promise(function (resolve) { canvas.toBlob(resolve, "image/png"); });
      })
      .then(function (pngBlob) {
        if (!pngBlob) { throw new Error("could not encode PNG"); }
        var html = '<img src="' + escapeAttr(url) + '">';
        return navigator.clipboard.write([new ClipboardItem({
          "image/png": pngBlob,
          "text/html": new Blob([html], { type: "text/html" }),
          "text/plain": new Blob([url], { type: "text/plain" }),
        })]);
      })
      .then(function () { toast("image/gif copied to clipboard"); })
      .catch(function () { toast("couldn't copy the GIF - use the direct link instead"); })
      .then(function () { btn.disabled = false; });
  }

  document.addEventListener("click", function (event) {
    var copyBtn = event.target.closest(".copy-btn");
    if (copyBtn) { copyKeyword(copyBtn.dataset.copyText); return; }
    var gifBtn = event.target.closest(".gif-btn");
    if (gifBtn) { copyGif(gifBtn.dataset.gifUrl, gifBtn); }
  });
})();
"""


def render_preview_html(vibe: str, rows: list[dict]) -> str:
    """A standalone page rendering each GIF with its picker keyword.

    Written to a local file rather than published as an Artifact: the Artifact
    CSP blocks external images, so GIPHY-hosted URLs would render as broken
    boxes there. Titles and keywords come from GIPHY, so they are escaped.

    Each card offers two clipboard actions: a copy button on the keyword
    (navigator.clipboard.writeText) and, replacing the old click-to-open-GIPHY
    link, clicking the GIF itself copies a still image (navigator.clipboard.
    write) — no browser clipboard format carries an animated GIF into another
    application, so a still frame is the closest a paste into Teams/Slack can
    get. The picker keyword above it is still the only way to send the real
    animated GIF, which is why the hint paragraph says so.
    """
    cards = []
    for row in rows:
        pool = f"top {row['rank_within']}"
        gif_url = html.escape(safe_url(row["direct_url"], ""), quote=True)
        keyword = html.escape(row["keyword"], quote=True)
        title = html.escape(row["title"], quote=True)
        cards.append(
            f"""  <figure>
    <button type="button" class="gif-btn" data-gif-url="{gif_url}" aria-label="Copy GIF to clipboard: {title}">
      <img src="{html.escape(safe_url(row['preview_url'], ''), quote=True)}" alt="{title}" loading="lazy">
    </button>
    <figcaption>
      <button type="button" class="copy-btn" data-copy-text="{keyword}" aria-label="Copy keyword: {title}">
        <code>{keyword}</code>
        <svg viewBox="0 0 16 16" aria-hidden="true" focusable="false">
          <rect x="5.5" y="5.5" width="8" height="8" rx="1.5"/>
          <rect x="2.5" y="2.5" width="8" height="8" rx="1.5"/>
        </svg>
      </button>
      <span>#{row['rank']} of {pool}</span>
      <a href="{html.escape(safe_url(row['direct_url']), quote=True)}">direct link</a>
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
  .hint {{ opacity: .65; font-size: .85em; }}
  .grid {{ display: grid; gap: 1.5rem; grid-template-columns: repeat(auto-fill, minmax(15rem, 1fr)); }}
  figure {{ margin: 0; }}
  img {{ width: 100%; border-radius: .5rem; background: #8883; display: block; }}
  .gif-btn {{ all: unset; display: block; width: 100%; position: relative; cursor: pointer; }}
  .gif-btn:focus-visible {{ outline: 2px solid currentColor; outline-offset: 2px; border-radius: .5rem; }}
  .gif-btn:disabled {{ cursor: wait; opacity: .6; }}
  .gif-btn::after {{
    content: "Click to copy"; position: absolute; inset: auto 0 0 0;
    padding: .3rem .5rem; font-size: .75em; text-align: center;
    background: #000000b3; color: #fff; border-radius: 0 0 .5rem .5rem;
    opacity: 0; transition: opacity .15s;
  }}
  .gif-btn:hover::after, .gif-btn:focus-visible::after {{ opacity: 1; }}
  figcaption {{ display: flex; flex-wrap: wrap; gap: .5rem; align-items: center; margin-top: .5rem; }}
  .copy-btn {{ all: unset; display: inline-flex; align-items: center; cursor: pointer; }}
  .copy-btn code {{ background: #8882; padding: .1rem .4rem; border-radius: .25rem 0 0 .25rem; }}
  .copy-btn svg {{
    width: .9em; height: .9em; padding: .15rem .3rem; background: #8882;
    border-radius: 0 .25rem .25rem 0; opacity: .75;
    stroke: currentColor; stroke-width: 1.3; fill: none;
  }}
  .copy-btn:hover code, .copy-btn:hover svg,
  .copy-btn:focus-visible code, .copy-btn:focus-visible svg {{ background: #8884; }}
  figcaption span {{ opacity: .7; font-size: .85em; }}
  footer {{ margin-top: 2.5rem; opacity: .6; font-size: .85em; }}
  .toast {{
    position: fixed; left: 50%; bottom: 1.5rem; transform: translate(-50%, .5rem);
    background: #222; color: #fff; padding: .6rem 1.1rem; border-radius: .5rem;
    font-size: .9em; text-align: center; max-width: 90vw;
    opacity: 0; pointer-events: none; transition: opacity .2s, transform .2s;
  }}
  .toast.show {{ opacity: 1; transform: translate(-50%, 0); }}
</style>
<h1>gif-finder <span>— {html.escape(vibe)}</span></h1>
<p>Type the keyword into your chat client's GIF picker.</p>
<p class="hint">Clicking a GIF copies it the same way the browser's own right-click
   "Copy image" does — most apps that accept a pasted image will fetch and
   play the real animation from there. A couple only take a still frame. The
   picker keyword above is still the one guaranteed way to send the real
   animated GIF.</p>
<div class="grid">
{chr(10).join(cards)}
</div>
<footer>{ATTRIBUTION}</footer>
<script>{_PREVIEW_SCRIPT}</script>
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
        rows = verify(candidates, rating, key, budget, min(count + 2, len(candidates)))
    except GiphyError as exc:
        print(f"gif-finder: {exc} (calls used: {budget.used})", file=sys.stderr)
        return exc.code

    preview_file = None
    if output == "preview" and rows:
        path = preview_path(args.vibe or " ".join(args.queries), args.out)
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(
                render_preview_html(args.vibe or " ".join(args.queries), rows),
                encoding="utf-8",
            )
        except OSError as exc:
            print(f"gif-finder: could not write the preview file {path}: {exc}",
                  file=sys.stderr)
            return 5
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
