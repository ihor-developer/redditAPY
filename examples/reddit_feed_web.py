import argparse
import html
import json
from datetime import datetime, timezone
from email.utils import format_datetime
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import parse_qs, urlencode, urlparse
from xml.sax.saxutils import escape as xml_escape

from redditAPY import NotFoundError, RateLimitError, Reddit, RedditError


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Local web app for subreddit JSON and RSS feeds.")
    parser.add_argument("--host", default="127.0.0.1", help="Bind host.")
    parser.add_argument("--port", type=int, default=8000, help="Bind port.")
    parser.add_argument("--timeout", type=int, default=10, help="redditAPY request timeout.")
    parser.add_argument("--cache-ttl", type=int, default=3600, help="redditAPY cache TTL.")
    return parser


class FeedApp:
    def __init__(self, timeout: int, cache_ttl: int):
        self.reddit = Reddit(timeout=timeout, cache_ttl=cache_ttl)

    def close(self) -> None:
        self.reddit.close()

    def subreddit_payload(
        self,
        subreddit: str,
        sort: str,
        limit: int,
        include_stickied: bool = True,
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        normalized = normalize_subreddit(subreddit)
        if not normalized:
            raise RedditError("Subreddit is required.")
        limit = min(max(limit, 1), 100)
        about = self.reddit.subreddit(normalized).about()
        methods = self.reddit.subreddit(normalized)
        listing_map = {
            "best": methods.best,
            "hot": methods.hot,
            "new": methods.new,
            "rising": methods.rising,
            "top": methods.top,
        }
        if sort not in listing_map:
            raise RedditError(f"Unsupported sort: {sort}")
        listing = listing_map[sort](limit=limit, include_stickied=include_stickied)
        return about, listing


class FeedHandler(BaseHTTPRequestHandler):
    server_version = "redditAPYFeedApp/0.1"

    @property
    def app(self) -> FeedApp:
        return self.server.app

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path == "/":
            self.handle_index(parsed)
            return
        if parsed.path == "/feed.json":
            self.handle_json(parsed)
            return
        if parsed.path == "/feed.rss":
            self.handle_rss(parsed)
            return
        if parsed.path == "/health":
            self.write_response(HTTPStatus.OK, b"ok\n", "text/plain; charset=utf-8")
            return
        self.write_response(HTTPStatus.NOT_FOUND, b"Not found\n", "text/plain; charset=utf-8")

    def handle_index(self, parsed) -> None:
        query = parse_qs(parsed.query)
        subreddit = first_value(query, "subreddit", "")
        sort = first_value(query, "sort", "hot")
        limit = int_value(query, "limit", 10)
        include_stickied = bool_value(query, "include_stickied", True)
        about = None
        listing = None
        error = None
        if subreddit:
            try:
                about, listing = self.app.subreddit_payload(
                    subreddit,
                    sort,
                    limit,
                    include_stickied=include_stickied,
                )
            except (NotFoundError, RateLimitError, RedditError) as exc:
                error = str(exc)

        body = render_index_html(
            subreddit,
            sort,
            limit,
            include_stickied,
            about,
            listing,
            error,
        )
        self.write_response(HTTPStatus.OK, body.encode("utf-8"), "text/html; charset=utf-8")

    def handle_json(self, parsed) -> None:
        try:
            query = parse_qs(parsed.query)
            subreddit, sort, limit = request_params(parsed.query)
            include_stickied = bool_value(query, "include_stickied", True)
            about, listing = self.app.subreddit_payload(
                subreddit,
                sort,
                limit,
                include_stickied=include_stickied,
            )
            payload = {
                "subreddit": about["data"]["display_name"],
                "sort": sort,
                "limit": limit,
                "include_stickied": include_stickied,
                "about": about["data"],
                "listing": listing["data"],
            }
            body = json.dumps(payload, indent=2).encode("utf-8")
            self.write_response(HTTPStatus.OK, body, "application/json; charset=utf-8")
        except (NotFoundError, RateLimitError, RedditError) as exc:
            self.write_json_error(exc)

    def handle_rss(self, parsed) -> None:
        try:
            query = parse_qs(parsed.query)
            subreddit, sort, limit = request_params(parsed.query)
            include_stickied = bool_value(query, "include_stickied", True)
            about, listing = self.app.subreddit_payload(
                subreddit,
                sort,
                limit,
                include_stickied=include_stickied,
            )
            body = build_rss(about, listing, sort).encode("utf-8")
            self.write_response(HTTPStatus.OK, body, "application/rss+xml; charset=utf-8")
        except (NotFoundError, RateLimitError, RedditError) as exc:
            self.write_xml_error(exc)

    def write_json_error(self, exc: Exception) -> None:
        status = error_status(exc)
        body = json.dumps({"error": type(exc).__name__, "message": str(exc)}, indent=2).encode("utf-8")
        self.write_response(status, body, "application/json; charset=utf-8")

    def write_xml_error(self, exc: Exception) -> None:
        status = error_status(exc)
        message = xml_escape(str(exc))
        body = (
            '<?xml version="1.0" encoding="UTF-8"?>\n'
            "<error>"
            f"<type>{xml_escape(type(exc).__name__)}</type>"
            f"<message>{message}</message>"
            "</error>\n"
        ).encode("utf-8")
        self.write_response(status, body, "application/xml; charset=utf-8")

    def write_response(self, status: HTTPStatus, body: bytes, content_type: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, fmt: str, *args: Any) -> None:
        return


def first_value(query: dict[str, list[str]], key: str, default: str) -> str:
    values = query.get(key)
    if not values:
        return default
    return values[0]


def int_value(query: dict[str, list[str]], key: str, default: int) -> int:
    value = first_value(query, key, str(default))
    try:
        return int(value)
    except ValueError:
        return default


def bool_value(query: dict[str, list[str]], key: str, default: bool) -> bool:
    values = query.get(key)
    value = (values[-1] if values else ("1" if default else "0")).strip().lower()
    return value not in {"0", "false", "no", "off"}


def request_params(raw_query: str) -> tuple[str, str, int]:
    query = parse_qs(raw_query)
    subreddit = first_value(query, "subreddit", "")
    sort = first_value(query, "sort", "hot")
    limit = int_value(query, "limit", 10)
    return subreddit, sort, limit


def normalize_subreddit(value: str) -> str:
    normalized = value.strip()
    if normalized.lower().startswith("r/"):
        normalized = normalized[2:]
    return normalized.strip("/")


def error_status(exc: Exception) -> HTTPStatus:
    if isinstance(exc, NotFoundError):
        return HTTPStatus.NOT_FOUND
    if isinstance(exc, RateLimitError):
        return HTTPStatus.TOO_MANY_REQUESTS
    return HTTPStatus.BAD_GATEWAY


def build_rss(about: dict[str, Any], listing: dict[str, Any], sort: str) -> str:
    subreddit = about["data"]
    items = []
    for child in listing["data"]["children"]:
        data = child["data"]
        permalink = f"https://www.reddit.com{data.get('permalink', '')}"
        title = xml_escape(data.get("title", "Untitled"))
        description = xml_escape(data.get("selftext") or data.get("url_overridden_by_dest") or "")
        pub_date = format_datetime(datetime.fromtimestamp(data["created_utc"], tz=timezone.utc))
        guid = xml_escape(permalink)
        items.append(
            "<item>"
            f"<title>{title}</title>"
            f"<link>{xml_escape(permalink)}</link>"
            f"<guid>{guid}</guid>"
            f"<description>{description}</description>"
            f"<pubDate>{xml_escape(pub_date)}</pubDate>"
            "</item>"
        )
    channel_title = xml_escape(f"r/{subreddit['display_name']} - {sort}")
    channel_link = xml_escape(f"https://www.reddit.com/r/{subreddit['display_name']}/")
    channel_description = xml_escape(subreddit.get("public_description") or subreddit.get("title") or "")
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        "<rss version=\"2.0\">"
        "<channel>"
        f"<title>{channel_title}</title>"
        f"<link>{channel_link}</link>"
        f"<description>{channel_description}</description>"
        f"{''.join(items)}"
        "</channel>"
        "</rss>\n"
    )


def render_index_html(
    subreddit: str,
    sort: str,
    limit: int,
    include_stickied: bool,
    about: dict[str, Any] | None,
    listing: dict[str, Any] | None,
    error: str | None,
) -> str:
    escaped_subreddit = html.escape(subreddit)
    query = urlencode(
        {
            "subreddit": subreddit,
            "sort": sort,
            "limit": limit,
            "include_stickied": "1" if include_stickied else "0",
        }
    )
    content = ""
    if error:
        content = f'<div class="error">{html.escape(error)}</div>'
    elif about and listing:
        data = about["data"]
        rows = []
        for child in listing["data"]["children"]:
            post = child["data"]
            rows.append(
                "<li>"
                f"<a href=\"https://www.reddit.com{html.escape(post.get('permalink', ''))}\">{html.escape(post.get('title', 'Untitled'))}</a>"
                f"<span> score {post.get('score', 0)} by u/{html.escape(post.get('author', 'unknown'))}</span>"
                "</li>"
            )
        content = (
            f"<h2>r/{html.escape(data['display_name'])}</h2>"
            f"<p>{html.escape(data.get('public_description') or data.get('title') or '')}</p>"
            f"<p><strong>Subscribers:</strong> {data.get('subscribers', 0):,}</p>"
            "<div class=\"links\">"
            f"<a href=\"/feed.json?{query}\">JSON</a>"
            f"<a href=\"/feed.rss?{query}\">RSS</a>"
            "</div>"
            "<ol>"
            f"{''.join(rows)}"
            "</ol>"
        )

    sort_options = "".join(
        f'<option value="{value}"{" selected" if value == sort else ""}>{value}</option>'
        for value in ("best", "hot", "new", "rising", "top")
    )
    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>redditAPY Feed App</title>
  <style>
    body {{ font-family: Arial, sans-serif; margin: 0; background: #f5f5f5; color: #111; }}
    main {{ max-width: 860px; margin: 40px auto; padding: 24px; background: #fff; border: 1px solid #ddd; }}
    form {{ display: grid; grid-template-columns: 1.8fr 1fr 0.7fr auto auto; gap: 12px; margin-bottom: 24px; }}
    input, select, button {{ padding: 10px 12px; font: inherit; border: 1px solid #bbb; }}
    button {{ background: #111; color: #fff; cursor: pointer; }}
    label.toggle {{ display: flex; align-items: center; gap: 8px; font-size: 14px; white-space: nowrap; }}
    label.toggle input {{ padding: 0; }}
    .links {{ display: flex; gap: 12px; margin: 16px 0; }}
    .error {{ padding: 12px; background: #fff3f3; border: 1px solid #d99; }}
    ol {{ padding-left: 20px; }}
    li {{ margin-bottom: 10px; }}
    li span {{ display: block; color: #555; margin-top: 4px; }}
    @media (max-width: 720px) {{
      form {{ grid-template-columns: 1fr; }}
    }}
  </style>
</head>
<body>
  <main>
    <h1>redditAPY Feed App</h1>
    <form method="get" action="/">
      <input type="text" name="subreddit" placeholder="Subreddit, for example Python" value="{escaped_subreddit}">
      <select name="sort">{sort_options}</select>
      <input type="number" name="limit" min="1" max="100" value="{limit}">
      <input type="hidden" name="include_stickied" value="0">
      <label class="toggle"><input type="checkbox" name="include_stickied" value="1"{" checked" if include_stickied else ""}>Include stickied</label>
      <button type="submit">Load</button>
    </form>
    <p>Enter a subreddit, then open the generated JSON or RSS feed.</p>
    {content}
  </main>
</body>
</html>
"""


def main() -> int:
    args = build_parser().parse_args()
    app = FeedApp(timeout=args.timeout, cache_ttl=args.cache_ttl)
    server = ThreadingHTTPServer((args.host, args.port), FeedHandler)
    server.app = app
    try:
        print(f"Serving on http://{args.host}:{args.port}")
        server.serve_forever()
    except KeyboardInterrupt:
        return 0
    finally:
        server.server_close()
        app.close()


if __name__ == "__main__":
    raise SystemExit(main())
