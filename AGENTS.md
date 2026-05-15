# AGENTS.md

## Project Overview

redditAPY is an unofficial Reddit API library that bypasses official API registration by impersonating the Reddit Android app and web client to obtain OAuth tokens. It uses `curl_cffi` for TLS fingerprint emulation to avoid bot detection.

## Project Structure

```
src/redditAPY/
├── __init__.py       # Public API exports: Reddit, RedditError, RateLimitError, TokenError, NotFoundError
├── auth.py           # OAuth token management (Android spoof + web fallback)
├── client.py         # Reddit client, SubredditMethods, UserMethods, SubredditsMethods
└── exceptions.py     # RedditError, TokenError, RateLimitError, NotFoundError
```

## Environment

- Python >=3.10
- A `.venv` is present in the project root. **Always use it** (`pip install -e .` into it, run scripts with `.venv\Scripts\python.exe`).
- The package is installed in editable mode via hatchling.

## Commands

```bash
# Install / reinstall (always use the venv)
.venv\Scripts\pip.exe install -e .

# Run a quick smoke test
.venv\Scripts\python.exe -c "from redditAPY import Reddit; r = Reddit(); print(r.subreddit('Python').about()['data']['display_name'])"
```

## Dependencies

- `curl_cffi>=0.7.0` — HTTP client with TLS fingerprint impersonation. This is the only runtime dependency.

## Architecture Notes

- **Auth flow** (`auth.py`): Primary strategy spoofs the Reddit Android app (`ohXpoqrZYub1kg` client ID). Falls back to web client auth (`M1hmQkpXbGlIdnFBQ25YcmZJWWxMdzo=`) on failure. Tokens auto-refresh 120s before expiry.
- **Client** (`client.py`): All API requests go to `https://oauth.reddit.com` with `raw_json=1`. Rate limit is tracked via `x-ratelimit-remaining` headers; proactive token refresh triggers when remaining < 10.
- **No retries, no caching** in the current version. Keep this in mind when adding features.

## Code Style

- No inline comments unless explicitly requested.
- Use `__slots__` on data-heavy classes (see `OAuthToken`).
- Type hints on all public method signatures.
- Thread-safe: auth token access is guarded by `threading.Lock`.

## Known Issues (from REVIEW.md)

- Rate limit counter hardcodes reset to 100 after refresh.
- No retry logic on transient failures.
- No response caching.
- Thread safety gap: `get_token()` called twice in `_request` (headers build + impersonate).
- Android auth uses Chrome TLS fingerprint (`impersonate="chrome124"`) — inconsistent with Android UA.
- `_BUILTIN_IMPERSONATIONS` list in `client.py` is unused dead code.
