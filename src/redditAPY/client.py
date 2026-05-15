import json as jsonlib
import threading
import time
from typing import Any, Optional
from urllib.parse import urlparse

from curl_cffi.requests import Session
from curl_cffi.requests.exceptions import RequestException

from .auth import Authenticator, OAuthToken
from .cache import ResponseCache
from .exceptions import NotFoundError, RateLimitError, RedditError, TokenError

_OAUTH_BASE = "https://oauth.reddit.com"
_QUARANTINE_COOKIE = '_options={"pref_quarantine_optin": true, "pref_gated_sr_optin": true}'
_REDDIT_HOSTS = {"oauth.reddit.com", "old.reddit.com", "reddit.com", "www.reddit.com"}
_TRANSIENT_STATUS_CODES = {500, 502, 503, 504}
_MAX_RETRY_DELAY_SECONDS = 5.0


class Reddit:
    def __init__(
        self,
        timeout: int = 10,
        proxies: Optional[dict] = None,
        cache_ttl: int = 3600,
        cache_max_entries: int = 512,
        max_retries: int = 2,
        backoff_factor: float = 0.5,
    ):
        self._session = Session(impersonate="chrome124")
        if proxies:
            self._session.proxies.update(proxies)
        self._timeout = timeout
        self._auth = Authenticator(self._session)
        self._cache = ResponseCache(ttl_seconds=cache_ttl, max_entries=cache_max_entries)
        self._rate_limit_remaining: int | None = None
        self._rate_limit_lock = threading.Lock()
        self._max_retries = max(0, max_retries)
        self._backoff_factor = max(0.0, backoff_factor)

    @property
    def rate_limit_remaining(self) -> int | None:
        with self._rate_limit_lock:
            return self._rate_limit_remaining

    def clear_cache(self) -> None:
        self._cache.clear()

    def cache_info(self) -> dict[str, int | bool]:
        return self._cache.info()

    def close(self) -> None:
        self._session.close()

    def __enter__(self) -> "Reddit":
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        self.close()

    def _build_headers(self, token: OAuthToken) -> dict[str, str]:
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
        if remaining is None:
            return
        try:
            value = int(float(remaining))
        except (TypeError, ValueError):
            return
        with self._rate_limit_lock:
            self._rate_limit_remaining = value
        if value < 10:
            try:
                self._auth.force_refresh()
            except TokenError:
                pass

    def _cache_key(self, method: str, path: str, params: dict[str, Any]) -> str:
        return jsonlib.dumps(
            {"method": method, "path": path, "params": params},
            default=str,
            separators=(",", ":"),
            sort_keys=True,
        )

    def _sleep_before_retry(self, attempt: int, retry_after: float | None = None) -> None:
        if retry_after is not None:
            delay = retry_after
        else:
            delay = self._backoff_factor * (2 ** attempt)
        time.sleep(min(delay, _MAX_RETRY_DELAY_SECONDS))

    @staticmethod
    def _parse_retry_after(resp) -> float | None:
        value = resp.headers.get("retry-after")
        if value is None:
            return None
        try:
            return float(value)
        except (TypeError, ValueError):
            return None

    @staticmethod
    def _normalize_permalink(permalink: str) -> str:
        parsed = urlparse(permalink.strip())
        if parsed.scheme or parsed.netloc:
            host = parsed.netloc.lower()
            if host not in _REDDIT_HOSTS:
                raise RedditError(f"Unsupported Reddit permalink host: {parsed.netloc}")
            path = parsed.path
        else:
            path = permalink.strip()
        path = path.rstrip("/")
        if not path:
            raise RedditError("Permalink must not be empty")
        if not path.startswith("/"):
            path = f"/{path}"
        if not path.endswith(".json"):
            path += ".json"
        return path

    def _request(
        self,
        method: str,
        path: str,
        params: Optional[dict] = None,
        data: Optional[dict] = None,
        json: Optional[dict] = None,
    ) -> Any:
        params = dict(params or {})
        params["raw_json"] = 1
        url = f"{_OAUTH_BASE}{path}"
        cache_key = None
        if method.upper() == "GET":
            cache_key = self._cache_key(method.upper(), path, params)
            cached = self._cache.get(cache_key)
            if cached is not None:
                return cached

        for attempt in range(self._max_retries + 1):
            try:
                token = self._auth.get_token()
                headers = self._build_headers(token)
                resp = self._session.request(
                    method,
                    url,
                    headers=headers,
                    params=params,
                    data=data,
                    json=json,
                    timeout=self._timeout,
                    allow_redirects=True,
                    impersonate=token.impersonate,
                )
            except TokenError as exc:
                if attempt >= self._max_retries:
                    raise RedditError(f"Authentication failed for {path}: {exc}") from exc
                self._sleep_before_retry(attempt)
                continue
            except RequestException as exc:
                if attempt >= self._max_retries:
                    raise RedditError(f"Request failed for {path}: {exc}") from exc
                self._sleep_before_retry(attempt)
                continue

            self._handle_rate_limit_headers(resp)

            if resp.status_code == 401:
                if attempt >= self._max_retries:
                    raise RedditError(f"Unauthorized (401): {path}")
                try:
                    self._auth.force_refresh()
                except TokenError:
                    pass
                self._sleep_before_retry(attempt)
                continue

            if resp.status_code == 429:
                retry_after = self._parse_retry_after(resp)
                if attempt < self._max_retries:
                    try:
                        self._auth.force_refresh()
                    except TokenError:
                        pass
                    self._sleep_before_retry(attempt, retry_after)
                    continue
                raise RateLimitError("Rate limited by Reddit", retry_after=retry_after)

            if resp.status_code == 403:
                retry_after = self._parse_retry_after(resp)
                if retry_after is not None:
                    if attempt < self._max_retries:
                        try:
                            self._auth.force_refresh()
                        except TokenError:
                            pass
                        self._sleep_before_retry(attempt, retry_after)
                        continue
                    raise RateLimitError("Rate limited (403)", retry_after=retry_after)
                raise RedditError(f"Forbidden (403): {path}\n{resp.text[:300]}")

            if resp.status_code == 404:
                raise NotFoundError(f"Not found: {path}")

            if resp.status_code in _TRANSIENT_STATUS_CODES and attempt < self._max_retries:
                self._sleep_before_retry(attempt)
                continue

            if resp.status_code != 200:
                raise RedditError(f"HTTP {resp.status_code} for {path}: {resp.text[:300]}")

            try:
                payload = resp.json()
            except ValueError as exc:
                if attempt >= self._max_retries:
                    raise RedditError(f"Invalid JSON for {path}") from exc
                self._sleep_before_retry(attempt)
                continue

            if cache_key is not None:
                self._cache.set(cache_key, payload)
            return payload

        raise RedditError(f"Request failed after retries: {path}")

    def _get(self, path: str, params: Optional[dict] = None) -> Any:
        return self._request("GET", path, params=params)

    def subreddit(self, name: str) -> "SubredditMethods":
        return SubredditMethods(self, name)

    def subreddits(self) -> "SubredditsMethods":
        return SubredditsMethods(self)

    def post(self, permalink: str) -> Any:
        return self._get(self._normalize_permalink(permalink))

    def user(self, username: str) -> "UserMethods":
        return UserMethods(self, username)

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
        limit = kwargs.get("limit", 25)
        include_stickied = kwargs.get("include_stickied", True)
        params: dict[str, Any] = {"limit": limit}
        if kwargs.get("after"):
            params["after"] = kwargs["after"]
        if kwargs.get("before"):
            params["before"] = kwargs["before"]
        if kwargs.get("time_filter") and sort in ("top", "controversial"):
            params["t"] = kwargs["time_filter"]
        if include_stickied or kwargs.get("before"):
            response = self._client._get(f"/r/{self._name}/{sort}.json", params=params)
            if include_stickied:
                return response
            return self._filtered_listing_response(response, limit)

        children: list[dict[str, Any]] = []
        after = params.get("after")
        response = None
        while len(children) < limit:
            page_params = dict(params)
            page_params["limit"] = min(100, max(limit - len(children) + 4, 10))
            if after:
                page_params["after"] = after
            response = self._client._get(f"/r/{self._name}/{sort}.json", params=page_params)
            page_children = response["data"]["children"]
            if not page_children:
                break
            children.extend(
                child for child in page_children if not child["data"].get("stickied")
            )
            after = response["data"].get("after")
            if not after:
                break
        if response is None:
            response = self._client._get(f"/r/{self._name}/{sort}.json", params=params)
        return self._filtered_listing_response(response, limit, children)

    @staticmethod
    def _filtered_listing_response(
        response: dict[str, Any],
        limit: int,
        children: list[dict[str, Any]] | None = None,
    ) -> dict:
        if children is None:
            children = [
                child for child in response["data"]["children"] if not child["data"].get("stickied")
            ]
        data = dict(response["data"])
        data["children"] = children[:limit]
        data["dist"] = len(data["children"])
        return {**response, "data": data}

    def hot(self, **kwargs) -> dict:
        return self._listing("hot", **kwargs)

    def new(self, **kwargs) -> dict:
        return self._listing("new", **kwargs)

    def rising(self, **kwargs) -> dict:
        return self._listing("rising", **kwargs)

    def best(self, **kwargs) -> dict:
        return self._listing("best", **kwargs)

    def top(self, time_filter: str = "day", **kwargs) -> dict:
        return self._listing("top", time_filter=time_filter, **kwargs)

    def controversial(self, time_filter: str = "day", **kwargs) -> dict:
        return self._listing("controversial", time_filter=time_filter, **kwargs)

    def about(self) -> dict:
        return self._client._get(f"/r/{self._name}/about.json")

    def wiki(self, page: str = "index") -> dict:
        return self._client._get(f"/r/{self._name}/wiki/{page}.json")

    def search(
        self,
        query: str,
        sort: str = "relevance",
        time_filter: str = "all",
        limit: int = 25,
    ) -> dict:
        return self._client.search(
            query,
            sort=sort,
            time_filter=time_filter,
            limit=limit,
            subreddit=self._name,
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
