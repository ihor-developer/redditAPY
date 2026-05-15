import unittest

from curl_cffi.requests.exceptions import RequestException

from redditAPY.client import Reddit, SubredditMethods, UserMethods
from redditAPY.exceptions import TokenError


class FakeResponse:
    def __init__(self, status_code, payload, headers=None, text=""):
        self.status_code = status_code
        self._payload = payload
        self.headers = headers or {}
        self.text = text

    def json(self):
        return self._payload


class FakeSession:
    def __init__(self, responses):
        self._responses = list(responses)
        self.calls = []
        self.closed = False

    def request(self, method, url, **kwargs):
        self.calls.append({"method": method, "url": url, **kwargs})
        response = self._responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return response

    def close(self):
        self.closed = True


class FakeToken:
    def __init__(self, access_token="token", impersonate="chrome124", request_headers=None):
        self.access_token = access_token
        self.impersonate = impersonate
        self.request_headers = request_headers or {"User-Agent": "test-agent"}


class FakeAuth:
    def __init__(self, tokens=None, force_refresh_error=None):
        self._tokens = list(tokens or [FakeToken()])
        self.force_refresh_error = force_refresh_error
        self.get_token_calls = 0
        self.force_refresh_calls = 0

    def get_token(self):
        self.get_token_calls += 1
        if len(self._tokens) > 1:
            return self._tokens.pop(0)
        return self._tokens[0]

    def force_refresh(self):
        self.force_refresh_calls += 1
        if self.force_refresh_error is not None:
            raise self.force_refresh_error
        return self.get_token()


class RedditClientTests(unittest.TestCase):
    def test_request_uses_single_token_instance_per_attempt(self):
        reddit = Reddit(cache_ttl=0, max_retries=0)
        reddit._session = FakeSession([FakeResponse(200, {"ok": True})])
        reddit._auth = FakeAuth(
            tokens=[
                FakeToken(access_token="first-token", impersonate="chrome_android"),
                FakeToken(access_token="second-token", impersonate="chrome124"),
            ]
        )

        reddit._get("/r/python/about.json")

        self.assertEqual(reddit._auth.get_token_calls, 1)
        self.assertEqual(
            reddit._session.calls[0]["headers"]["Authorization"],
            "Bearer first-token",
        )
        self.assertEqual(reddit._session.calls[0]["impersonate"], "chrome_android")

    def test_get_cache_returns_copy_and_avoids_second_request(self):
        reddit = Reddit(max_retries=0)
        reddit._session = FakeSession([FakeResponse(200, {"data": {"value": 1}})])
        reddit._auth = FakeAuth()

        first = reddit._get("/r/python/about.json")
        first["data"]["value"] = 99
        second = reddit._get("/r/python/about.json")

        self.assertEqual(len(reddit._session.calls), 1)
        self.assertEqual(second["data"]["value"], 1)

    def test_post_accepts_full_permalink_url(self):
        reddit = Reddit(cache_ttl=0, max_retries=0)
        reddit._session = FakeSession([FakeResponse(200, [{"data": {}}])])
        reddit._auth = FakeAuth()

        reddit.post("https://www.reddit.com/r/Python/comments/test/example_post/")

        self.assertEqual(
            reddit._session.calls[0]["url"],
            "https://oauth.reddit.com/r/Python/comments/test/example_post.json",
        )

    def test_request_retries_transport_errors(self):
        reddit = Reddit(cache_ttl=0, max_retries=1, backoff_factor=0)
        reddit._session = FakeSession(
            [RequestException("temporary failure"), FakeResponse(200, {"ok": True})]
        )
        reddit._auth = FakeAuth()

        payload = reddit._get("/r/python/about.json")

        self.assertEqual(payload, {"ok": True})
        self.assertEqual(len(reddit._session.calls), 2)

    def test_low_rate_limit_keeps_real_value_if_refresh_fails(self):
        reddit = Reddit(cache_ttl=0, max_retries=0)
        reddit._auth = FakeAuth(force_refresh_error=TokenError("refresh failed"))

        reddit._handle_rate_limit_headers(FakeResponse(200, {}, headers={"x-ratelimit-remaining": "5"}))

        self.assertEqual(reddit.rate_limit_remaining, 5)
        self.assertEqual(reddit._auth.force_refresh_calls, 1)

    def test_private_user_methods_are_not_exposed(self):
        self.assertFalse(hasattr(UserMethods, "upvoted"))
        self.assertFalse(hasattr(UserMethods, "downvoted"))
        self.assertFalse(hasattr(UserMethods, "saved"))

    def test_best_listing_is_exposed(self):
        self.assertTrue(hasattr(SubredditMethods, "best"))

    def test_listing_can_exclude_stickied_and_fill_limit(self):
        reddit = Reddit(cache_ttl=0, max_retries=0)
        reddit._auth = FakeAuth()
        reddit._session = FakeSession(
            [
                FakeResponse(
                    200,
                    {
                        "data": {
                            "after": "page-2",
                            "children": [
                                {"data": {"id": "a", "stickied": True}},
                                {"data": {"id": "b", "stickied": True}},
                                {"data": {"id": "c", "stickied": False}},
                            ],
                        }
                    },
                ),
                FakeResponse(
                    200,
                    {
                        "data": {
                            "after": None,
                            "children": [
                                {"data": {"id": "d", "stickied": False}},
                                {"data": {"id": "e", "stickied": False}},
                            ],
                        }
                    },
                ),
            ]
        )

        payload = reddit.subreddit("python").best(limit=2, include_stickied=False)

        self.assertEqual([child["data"]["id"] for child in payload["data"]["children"]], ["c", "d"])
        self.assertEqual(len(reddit._session.calls), 2)


if __name__ == "__main__":
    unittest.main()
