# redditAPY Hardening Summary

Date: 2026-05-15

## What changed

- Hardened authentication fallback:
  - Android auth now treats transport failures as real fallback conditions.
  - Android auth tries a mobile TLS profile first and falls back to the previously working profile if needed.
  - Web auth is still available as a fallback path.
  - A failed web fallback no longer permanently disables Android auth for future attempts.

- Made request execution more reliable:
  - Added bounded retries for transient transport failures.
  - Added bounded retries for transient Reddit 5xx responses.
  - Added token refresh and retry behavior for 401 and rate-limit responses.
  - Stopped mutating caller-supplied `params` dictionaries inside `_request`.

- Fixed token consistency in the hot path:
  - Each request now resolves the token once per attempt and uses the same token for both headers and impersonation.

- Added 1-hour response caching:
  - Successful GET responses are cached for 3600 seconds by default.
  - Cache entries are deep-copied on read/write so caller mutation cannot poison cached data.
  - Cache is bounded by entry count to keep memory predictable.
  - Added `clear_cache()` and `cache_info()` helpers.

- Made rate-limit tracking honest:
  - Removed the fake reset to `100`.
  - `rate_limit_remaining` starts as `None` until Reddit actually returns a header.
  - Low remaining quota still triggers a proactive token refresh, but refresh failures do not break a successful response.

- Fixed permalink handling:
  - `Reddit.post()` now accepts both relative permalinks and full Reddit URLs.

- Removed unsupported read paths from the public user surface:
  - `upvoted()`, `downvoted()`, and `saved()` were removed because anonymous app auth cannot satisfy them reliably.
  - The library is now aligned with the intended read/search/data-only contract.

- Small quality improvements:
  - Added `close()` and context-manager support.
  - Added a `py.typed` marker.
  - Removed dead code and unused imports as part of the cleanup.

## Public constructor defaults

`Reddit(timeout=10, proxies=None, cache_ttl=3600, cache_max_entries=512, max_retries=2, backoff_factor=0.5)`

These defaults keep the client simple to use while making it more stable under normal transient failures.

## Validation performed

### Unit tests

Ran:

```bash
.venv\Scripts\python.exe -m unittest discover -s tests -v
```

Coverage added for:

- Android transport failure fallback
- Single-token request consistency
- GET cache behavior and mutation safety
- Full-URL permalink handling
- Transport retry behavior
- Honest low-rate-limit handling
- Removal of unsupported private user methods

### Live probes

Verified against Reddit:

- token acquisition
- `subreddit("Python").about()`
- `search("python", limit=2)`
- `post()` using a full Reddit permalink URL
- cache population via `cache_info()`

## Result

The library is still intentionally small, but the core path is now tighter:

- more resilient auth
- safer request behavior
- bounded retries
- 1-hour caching
- cleaner public surface
- better runtime predictability

## Remaining limits

- This is still a read/search/data client only.
- It does not support logged-in user OAuth flows.
- It does not implement broad pagination helpers or background refresh workers.
- It still depends on Reddit continuing to accept the current unofficial auth path.
