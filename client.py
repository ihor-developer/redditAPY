import threading
from typing import Any, Optional

from curl_cffi.requests import Session

from .auth import Authenticator
from .exceptions import RedditError, RateLimitError, NotFoundError

_OAUTH_BASE = "https://oauth.reddit.com"

_QUARANTINE_COOKIE = '_options={"pref_quarantine_optin": true, "pref_gated_sr_optin": true}'

_BUILTIN_IMPERSONATIONS = ["chrome124", "chrome123", "chrome120", "firefox125", "firefox124"]


class Reddit:
    def __init__(
        self,
        timeout: int = 10,
        proxies: Optional[dict] = None,
    ):
        self._session = Session(impersonate="chrome124")
        if proxies:
            self._session.proxies.update(proxies)
        self._timeout = timeout
        self._auth = Authenticator(self._session)
        self._rate_limit_remaining = 100
        self._rate_limit_lock = threading.Lock()

    def _build_headers(self) -> dict[str, str]:
        token = self._auth.get_token()
        headers = {
            "Authorization": f"Bearer {token.access_token}",
            "Host": "oauth.reddit.com",
            "Accept": "application/json",
            "Accept-Language": "en-US,en;q=0.5",
            "Connection": "keep-alive",
            "Cookie": _QUARANTINE_COOKIE,
        }
        headers.update(token.request_headers)
        return headers

    def _handle_rate_limit_headers(self, resp) -> None:
        remaining = resp.headers.get("x-ratelimit-remaining")
        if remaining:
            with self._rate_limit_lock:
                self._rate_limit_remaining = int(float(remaining))
                if self._rate_limit_remaining < 10:
                    self._auth.force_refresh()
                    self._rate_limit_remaining = 100

    def _request(
        self,
        method: str,
        path: str,
        params: Optional[dict] = None,
        data: Optional[dict] = None,
        json: Optional[dict] = None,
    ) -> dict[str, Any]:
        url = f"{_OAUTH_BASE}{path}"
        params = params or {}
        params["raw_json"] = 1
        headers = self._build_headers()

        token = self._auth.get_token()

        resp = self._session.request(
            method,
            url,
            headers=headers,
            params=params,
            data=data,
            json=json,
            timeout=self._timeout,
            allow_redirects=True,
            impersonate=getattr(token, "impersonate", "chrome124"),
        )

        self._handle_rate_limit_headers(resp)

        if resp.status_code == 429:
            retry_after = resp.headers.get("retry-after")
            retry_secs = float(retry_after) if retry_after else None
            self._auth.force_refresh()
            raise RateLimitError(
                f"Rate limited by Reddit", retry_after=retry_secs
            )

        if resp.status_code == 403:
            retry_after = resp.headers.get("retry-after")
            if retry_after:
                raise RateLimitError(
                    f"Rate limited (403)", retry_after=float(retry_after)
                )
            raise RedditError(f"Forbidden (403): {path}\n{resp.text[:300]}")

        if resp.status_code == 404:
            raise NotFoundError(f"Not found: {path}")

        if resp.status_code != 200:
            raise RedditError(
                f"HTTP {resp.status_code} for {path}: {resp.text[:300]}"
            )

        return resp.json()

    def _get(self, path: str, params: Optional[dict] = None) -> dict:
        return self._request("GET", path, params=params)

    def _post(
        self,
        path: str,
        data: Optional[dict] = None,
        json: Optional[dict] = None,
        params: Optional[dict] = None,
    ) -> dict:
        return self._request("POST", path, data=data, json=json, params=params)

    # ── Subreddit ──────────────────────────────────────────────────────

    def subreddit(self, name: str) -> "SubredditMethods":
        return SubredditMethods(self, name)

    def subreddits(self) -> "SubredditsMethods":
        return SubredditsMethods(self)

    # ── Post ───────────────────────────────────────────────────────────

    def post(self, permalink: str) -> dict:
        path = permalink.rstrip("/")
        if not path.endswith(".json"):
            path += ".json"
        return self._get(path)

    # ── User ───────────────────────────────────────────────────────────

    def user(self, username: str) -> "UserMethods":
        return UserMethods(self, username)

    # ── Search ─────────────────────────────────────────────────────────

    def search(
        self,
        query: str,
        sort: str = "relevance",
        time_filter: str = "all",
        limit: int = 25,
        after: Optional[str] = None,
        before: Optional[str] = None,
        subreddit: Optional[str] = None,
    ) -> dict:
        params: dict[str, Any] = {
            "q": query,
            "sort": sort,
            "t": time_filter,
            "limit": limit,
        }
        if after:
            params["after"] = after
        if before:
            params["before"] = before
        if subreddit:
            params["restrict_sr"] = "on"
            return self._get(f"/r/{subreddit}/search.json", params=params)
        return self._get("/search.json", params=params)


class SubredditMethods:
    def __init__(self, client: Reddit, name: str):
        self._client = client
        self._name = name.lower()

    def _listing(self, sort: str, **kwargs) -> dict:
        params: dict[str, Any] = {"limit": kwargs.get("limit", 25)}
        if kwargs.get("after"):
            params["after"] = kwargs["after"]
        if kwargs.get("before"):
            params["before"] = kwargs["before"]
        if kwargs.get("time_filter") and sort in ("top", "controversial"):
            params["t"] = kwargs["time_filter"]
        return self._client._get(f"/r/{self._name}/{sort}.json", params=params)

    def hot(self, **kwargs) -> dict:
        return self._listing("hot", **kwargs)

    def new(self, **kwargs) -> dict:
        return self._listing("new", **kwargs)

    def rising(self, **kwargs) -> dict:
        return self._listing("rising", **kwargs)

    def top(self, time_filter: str = "day", **kwargs) -> dict:
        return self._listing("top", time_filter=time_filter, **kwargs)

    def controversial(self, time_filter: str = "day", **kwargs) -> dict:
        return self._listing("controversial", time_filter=time_filter, **kwargs)

    def about(self) -> dict:
        return self._client._get(f"/r/{self._name}/about.json")

    def wiki(self, page: str = "index") -> dict:
        return self._client._get(f"/r/{self._name}/wiki/{page}.json")

    def search(self, query: str, sort: str = "relevance", time_filter: str = "all", limit: int = 25) -> dict:
        return self._client.search(
            query, sort=sort, time_filter=time_filter, limit=limit, subreddit=self._name
        )


class SubredditsMethods:
    def __init__(self, client: Reddit):
        self._client = client

    def search(self, query: str, limit: int = 25) -> dict:
        params = {"q": query, "limit": limit}
        return self._client._get("/subreddits/search.json", params=params)


class UserMethods:
    def __init__(self, client: Reddit, username: str):
        self._client = client
        self._username = username

    def about(self) -> dict:
        return self._client._get(f"/user/{self._username}/about.json")

    def _listing(self, listing: str, **kwargs) -> dict:
        params: dict[str, Any] = {"limit": kwargs.get("limit", 25)}
        if kwargs.get("after"):
            params["after"] = kwargs["after"]
        if kwargs.get("before"):
            params["before"] = kwargs["before"]
        if kwargs.get("time_filter") and listing in ("top", "controversial"):
            params["t"] = kwargs["time_filter"]
        if kwargs.get("sort"):
            params["sort"] = kwargs["sort"]
        return self._client._get(f"/user/{self._username}/{listing}.json", params=params)

    def overview(self, **kwargs) -> dict:
        return self._listing("overview", **kwargs)

    def submitted(self, **kwargs) -> dict:
        return self._listing("submitted", **kwargs)

    def comments(self, **kwargs) -> dict:
        return self._listing("comments", **kwargs)

    def upvoted(self, **kwargs) -> dict:
        return self._listing("upvoted", **kwargs)

    def downvoted(self, **kwargs) -> dict:
        return self._listing("downvoted", **kwargs)

    def saved(self, **kwargs) -> dict:
        return self._listing("saved", **kwargs)
