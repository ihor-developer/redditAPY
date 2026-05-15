# redditAPY Code Review

**Date:** 2025-05-15  
**Version:** 0.1.0  
**Status:** All core endpoints tested and working

---

## Test Results

All endpoints return real data successfully:

| Test | Endpoint | Result |
|---|---|---|
| Subreddit hot | `r/Python` hot listing | 3 posts fetched |
| Subreddit about | `r/Python` about | 1,478,942 subscribers |
| User about | `spez` profile | 937,988 karma |
| Search | "python web scraping" | 3 results across subreddits |

---

## Issues & Suggestions

### 1. Missing package configuration

No `pyproject.toml` or `setup.py` exists. The project root doubles as the package (has `__init__.py`), so users cannot `pip install` it and must manually manipulate `sys.path`. 

**Fix:** Create a proper layout (`src/redditAPY/` + `pyproject.toml`) or add a minimal `pyproject.toml` for `pip install -e .`.

---

### 2. Rate limit counter reset is wrong

**File:** `client.py:48-50`

When `x-ratelimit-remaining` drops below 10, `force_refresh()` is called but then `_rate_limit_remaining` is unconditionally set to 100. The new token may have a different rate limit allocation.

**Fix:** Only reset the counter after verifying the new token's actual rate limit from subsequent response headers, or remove the hardcoded `100` and let the next response update it naturally.

---

### 3. No retry logic

The `_request` method has no retries. Transient network errors or Reddit 500s immediately raise `RedditError`. Given that the 429 case is already handled, adding configurable retries with exponential backoff would improve reliability significantly.

---

### 4. No caching

Redlib caches JSON results for 30 seconds (up to 100 entries). Without any caching, repeated calls to the same endpoint waste rate limit budget. A simple TTL-based LRU cache on `_request` would help.

---

### 5. Thread safety gap in `_request`

**File:** `client.py:63-77`

`get_token()` is called at line 63 (via `_build_headers`) and again at line 65. Between these two calls, the token could expire and be refreshed by another thread, resulting in a mismatched `Authorization` header and `impersonate` value.

**Fix:** Cache the token once at the start of `_request`:

```python
def _request(self, method, path, params=None, data=None, json=None):
    token = self._auth.get_token()
    headers = self._build_headers_from(token)
    # use token.impersonate directly
```

---

### 6. Dead code: `_BUILTIN_IMPERSONATIONS`

**File:** `client.py:13`

The list `_BUILTIN_IMPERSONATIONS` is defined but never referenced anywhere in the codebase. Should be removed or used.

---

### 7. No pagination helpers

Listings return raw dicts with `after`/`before` keys but there's no iterator or `next_page()` helper. Users must manually extract `after` and pass it back. A generator-based paginator would be much more ergonomic:

```python
for post in r.subreddit("Python").hot_iter(limit=100):
    ...
```

---

### 8. Python 3.10+ union syntax

**File:** `exceptions.py:10`

Uses `float | None` syntax which requires Python 3.10+. Fine if that's the minimum target, but should be documented in `pyproject.toml` `requires-python`.

---

### 9. Android auth TLS fingerprint inconsistency

**File:** `auth.py:134`

The Android token request uses `impersonate="chrome124"` (Chrome TLS fingerprint) but sends an Android `User-Agent` (`Reddit/{version}/Android {os_version}`). This mismatch between TLS fingerprint and claimed client could be flagged by Reddit's bot detection. Redlib uses separate TLS profiles for mobile vs web auth.

**Fix:** Use a mobile-appropriate TLS fingerprint for Android auth, or at minimum avoid a desktop browser fingerprint.

---

### 10. No `py.typed` marker

For type-checker support (PEP 561), add an empty `py.typed` file next to `__init__.py`.

---

## Summary

The core works well: auth succeeds, API calls return correct data, rate limit handling is proactive. The main gaps are:

- Missing packaging (`pyproject.toml`)
- No retries or caching
- No pagination helpers
- Android auth TLS fingerprint inconsistency
- Minor thread safety issue in `_request`

For a v0.1.0 it's a strong, functional start.
