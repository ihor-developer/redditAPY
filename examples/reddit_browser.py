import argparse
from typing import Any

from redditAPY import NotFoundError, RateLimitError, Reddit, RedditError


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Small CLI app built on redditAPY.",
    )
    parser.add_argument("--timeout", type=int, default=10, help="Request timeout in seconds.")
    parser.add_argument(
        "--cache-ttl",
        type=int,
        default=3600,
        help="GET cache TTL in seconds.",
    )

    subparsers = parser.add_subparsers(dest="command", required=True)

    about_parser = subparsers.add_parser("about", help="Show basic subreddit info.")
    about_parser.add_argument("subreddit", help="Subreddit name, for example Python.")

    search_parser = subparsers.add_parser("search", help="Search Reddit posts.")
    search_parser.add_argument("query", help="Search query.")
    search_parser.add_argument("--subreddit", help="Restrict search to a subreddit.")
    search_parser.add_argument("--sort", default="relevance", help="Search sort.")
    search_parser.add_argument("--time", default="all", help="Time filter.")
    search_parser.add_argument("--limit", type=int, default=5, help="Number of results to show.")

    user_parser = subparsers.add_parser("user", help="Show basic user info.")
    user_parser.add_argument("username", help="Reddit username.")

    post_parser = subparsers.add_parser("post", help="Show a post from a permalink or full URL.")
    post_parser.add_argument("permalink", help="Relative permalink or full Reddit URL.")

    return parser


def print_subreddit_about(payload: dict[str, Any]) -> None:
    data = payload["data"]
    print(f"r/{data['display_name']}")
    print(f"Title: {data.get('title', '')}")
    print(f"Subscribers: {data.get('subscribers', 0):,}")
    print(f"Active users: {data.get('active_user_count', 0):,}")
    if data.get("public_description"):
        print(f"Description: {data['public_description']}")


def print_search_results(payload: dict[str, Any]) -> None:
    children = payload["data"]["children"]
    if not children:
        print("No results.")
        return
    for index, child in enumerate(children, start=1):
        data = child["data"]
        print(f"{index}. {data.get('title', '<no title>')}")
        print(f"   r/{data.get('subreddit')} | score {data.get('score', 0)} | by u/{data.get('author')}")
        print(f"   https://www.reddit.com{data.get('permalink', '')}")


def print_user_about(payload: dict[str, Any]) -> None:
    data = payload["data"]
    print(f"u/{data['name']}")
    print(f"Link karma: {data.get('link_karma', 0):,}")
    print(f"Comment karma: {data.get('comment_karma', 0):,}")
    print(f"Created UTC: {data.get('created_utc')}")
    print(f"Verified email: {data.get('has_verified_email')}")


def print_post(payload: list[dict[str, Any]]) -> None:
    listing = payload[0]["data"]["children"]
    if not listing:
        print("Post not found.")
        return
    data = listing[0]["data"]
    print(data.get("title", "<no title>"))
    print(f"r/{data.get('subreddit')} | by u/{data.get('author')}")
    print(f"Score: {data.get('score', 0)} | Comments: {data.get('num_comments', 0)}")
    print(f"https://www.reddit.com{data.get('permalink', '')}")
    if data.get("selftext"):
        print()
        print(data["selftext"][:800])


def run_command(args: argparse.Namespace) -> int:
    with Reddit(timeout=args.timeout, cache_ttl=args.cache_ttl) as reddit:
        if args.command == "about":
            print_subreddit_about(reddit.subreddit(args.subreddit).about())
            return 0
        if args.command == "search":
            payload = reddit.search(
                args.query,
                sort=args.sort,
                time_filter=args.time,
                limit=args.limit,
                subreddit=args.subreddit,
            )
            print_search_results(payload)
            return 0
        if args.command == "user":
            print_user_about(reddit.user(args.username).about())
            return 0
        if args.command == "post":
            print_post(reddit.post(args.permalink))
            return 0
    return 1


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    try:
        return run_command(args)
    except NotFoundError as exc:
        print(f"Not found: {exc}")
        return 2
    except RateLimitError as exc:
        print(f"Rate limited: {exc}")
        if exc.retry_after is not None:
            print(f"Retry after: {exc.retry_after} seconds")
        return 3
    except RedditError as exc:
        print(f"Reddit error: {exc}")
        return 4


if __name__ == "__main__":
    raise SystemExit(main())
