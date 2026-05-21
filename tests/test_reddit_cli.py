import io
import unittest

from redditAPY import RateLimitError

import reddit_cli


class FakeSubredditMethods:
    def __init__(self, about_payload=None, listing_payload=None):
        self._about_payload = about_payload
        self._listing_payload = listing_payload
        self.last_call = None

    def about(self):
        if isinstance(self._about_payload, Exception):
            raise self._about_payload
        return self._about_payload

    def hot(self, **kwargs):
        self.last_call = ("hot", kwargs)
        return self._listing_payload

    def top(self, **kwargs):
        self.last_call = ("top", kwargs)
        return self._listing_payload

    def controversial(self, **kwargs):
        self.last_call = ("controversial", kwargs)
        return self._listing_payload


class FakeUserMethods:
    def __init__(self, about_payload=None, comments_payload=None):
        self._about_payload = about_payload
        self._comments_payload = comments_payload
        self.last_call = None

    def about(self):
        return self._about_payload

    def comments(self, **kwargs):
        self.last_call = ("comments", kwargs)
        return self._comments_payload

    def overview(self, **kwargs):
        self.last_call = ("overview", kwargs)
        return self._comments_payload

    def submitted(self, **kwargs):
        self.last_call = ("submitted", kwargs)
        return self._comments_payload


class FakeSubredditsMethods:
    def __init__(self, payload):
        self.payload = payload
        self.last_call = None

    def search(self, query, limit=10):
        self.last_call = (query, limit)
        return self.payload


class FakeReddit:
    last_init = None
    instance = None

    def __init__(self, **kwargs):
        type(self).last_init = kwargs
        type(self).instance = self
        self.subreddit_methods = FakeSubredditMethods()
        self.user_methods = FakeUserMethods()
        self.subreddits_methods = FakeSubredditsMethods({"data": {"children": [], "after": None, "before": None}})
        self.search_payload = {"data": {"children": [], "after": None, "before": None}}
        self.post_payload = [{"data": {"children": []}}]
        self.search_calls = []
        self.post_calls = []
        self.subreddit_name = None
        self.user_name = None

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        return None

    def subreddit(self, name):
        self.subreddit_name = name
        return self.subreddit_methods

    def user(self, username):
        self.user_name = username
        return self.user_methods

    def subreddits(self):
        return self.subreddits_methods

    def search(self, query, **kwargs):
        self.search_calls.append((query, kwargs))
        if isinstance(self.search_payload, Exception):
            raise self.search_payload
        return self.search_payload

    def post(self, permalink):
        self.post_calls.append(permalink)
        return self.post_payload


class RedditCliTests(unittest.TestCase):
    def test_subreddit_about_is_human_readable_and_warns_about_cache(self):
        FakeReddit.instance = None
        about_payload = {
            "data": {
                "display_name_prefixed": "r/Python",
                "display_name": "Python",
                "title": "News about the Python language",
                "subscribers": 1234567,
                "active_user_count": 12034,
                "created_utc": 1715000000,
                "over18": False,
                "quarantine": False,
                "url": "/r/Python/",
                "public_description": "A place for Python news and discussions.",
            }
        }
        fake = FakeReddit()
        fake.subreddit_methods = FakeSubredditMethods(about_payload=about_payload)

        stdout = io.StringIO()
        stderr = io.StringIO()
        rc = reddit_cli.main(
            ["subreddit", "about", "Python"],
            stdout=stdout,
            stderr=stderr,
            reddit_factory=lambda **kwargs: fake,
        )

        self.assertEqual(rc, 0)
        self.assertIn("r/Python", stdout.getvalue())
        self.assertIn("Subscribers  : 1,234,567", stdout.getvalue())
        self.assertIn("https://www.reddit.com/r/Python/", stdout.getvalue())
        self.assertIn("Warning: redditAPY caches GET responses", stderr.getvalue())

    def test_cache_warning_can_be_disabled_with_zero_ttl(self):
        about_payload = {"data": {"display_name_prefixed": "r/Python", "display_name": "Python"}}
        fake = FakeReddit()
        fake.subreddit_methods = FakeSubredditMethods(about_payload=about_payload)

        stdout = io.StringIO()
        stderr = io.StringIO()
        rc = reddit_cli.main(
            ["--cache-ttl", "0", "subreddit", "about", "Python"],
            stdout=stdout,
            stderr=stderr,
            reddit_factory=lambda **kwargs: fake,
        )

        self.assertEqual(rc, 0)
        self.assertEqual(stderr.getvalue(), "")

    def test_search_posts_uses_intuitive_flags(self):
        fake = FakeReddit()
        fake.search_payload = {
            "data": {
                "children": [
                    {
                        "data": {
                            "title": "Practical scraping tips",
                            "subreddit": "Python",
                            "author": "alice",
                            "score": 321,
                            "num_comments": 17,
                            "created_utc": 1715000000,
                            "permalink": "/r/Python/comments/abc123/practical_scraping_tips/",
                            "selftext": "Useful notes for reliable scraping jobs.",
                        }
                    }
                ],
                "after": "t3_next",
                "before": None,
            }
        }

        stdout = io.StringIO()
        stderr = io.StringIO()
        rc = reddit_cli.main(
            [
                "search",
                "posts",
                "python web scraping",
                "--subreddit",
                "Python",
                "--sort",
                "new",
                "--time",
                "week",
                "--limit",
                "1",
            ],
            stdout=stdout,
            stderr=stderr,
            reddit_factory=lambda **kwargs: fake,
        )

        self.assertEqual(rc, 0)
        self.assertEqual(
            fake.search_calls[0],
            (
                "python web scraping",
                {
                    "sort": "new",
                    "time_filter": "week",
                    "limit": 1,
                    "after": None,
                    "before": None,
                    "subreddit": "Python",
                },
            ),
        )
        self.assertIn("Search results in r/Python", stdout.getvalue())
        self.assertIn("Practical scraping tips", stdout.getvalue())
        self.assertIn("next page: --after t3_next", stdout.getvalue())
        self.assertIn("Warning: redditAPY caches GET responses", stderr.getvalue())

    def test_rate_limit_error_is_reported_cleanly(self):
        fake = FakeReddit()
        fake.search_payload = RateLimitError("Rate limited by Reddit", retry_after=12.0)

        stdout = io.StringIO()
        stderr = io.StringIO()
        rc = reddit_cli.main(
            ["search", "posts", "python"],
            stdout=stdout,
            stderr=stderr,
            reddit_factory=lambda **kwargs: fake,
        )

        self.assertEqual(rc, 3)
        self.assertIn("Rate limited: Rate limited by Reddit", stderr.getvalue())
        self.assertIn("Retry after: 12.0 seconds", stderr.getvalue())


if __name__ == "__main__":
    unittest.main()
