# redditAPY CLI Guide

This guide covers the standalone CLI in `reddit_cli.py`.

It is a consumer of `redditAPY`. It does not modify or extend the library package itself.

## What the CLI does

The CLI gives you readable terminal output for common read-only Reddit tasks:

- inspect a subreddit
- list subreddit posts
- search posts
- search subreddits
- inspect a user
- list a user's posts or comments
- inspect a single post from a permalink or full Reddit URL

The CLI is intentionally text-first and human-readable. It is not designed as a JSON output tool.

## Requirements

- Python 3.10+
- project dependencies installed into the local virtual environment

In this repo, use the existing `.venv`.

## Installation

### Windows PowerShell

```powershell
.venv\Scripts\pip.exe install -e .
```

### Linux shell

```bash
.venv/bin/pip install -e .
```

If the virtual environment does not exist on Linux yet, create it first:

```bash
python3 -m venv .venv
.venv/bin/pip install -e .
```

## Running the CLI

### Windows PowerShell

```powershell
.venv\Scripts\python.exe reddit_cli.py --help
```

### Linux shell

```bash
.venv/bin/python reddit_cli.py --help
```

You can also use system Python directly:

### Windows

```powershell
python reddit_cli.py --help
```

### Linux

```bash
python3 reddit_cli.py --help
```

Using the virtual environment is preferred because it guarantees the right dependency versions.

## Command structure

The CLI uses a nested command layout:

```text
reddit_cli.py [global options] <command> <subcommand> [arguments]
```

Top-level commands:

- `subreddit`
- `search`
- `user`
- `post`

Examples:

- `subreddit about Python`
- `subreddit posts Python --sort top --time week`
- `search posts "python scraping"`
- `search subreddits "web scraping"`
- `user about spez`
- `user comments spez`
- `post /r/Python/comments/abc123/example_post/`

## Global options

These can be used before the main command:

- `--timeout <seconds>`: request timeout, default `10`
- `--cache-ttl <seconds>`: in-memory GET cache TTL, default `3600`
- `--cache-max-entries <count>`: cache size limit, default `512`
- `--max-retries <count>`: retries for transient failures, default `2`
- `--backoff-factor <float>`: retry delay base, default `0.5`
- `--no-cache-warning`: suppress the cache warning message

Example:

### Windows

```powershell
.venv\Scripts\python.exe reddit_cli.py --cache-ttl 0 --timeout 20 subreddit about Python
```

### Linux

```bash
.venv/bin/python reddit_cli.py --cache-ttl 0 --timeout 20 subreddit about Python
```

## Cache behavior

By default, the underlying library caches successful GET responses in memory for one hour.

That means:

- repeated reads in the same CLI process may return cached data
- the CLI prints a warning to `stderr` when caching is enabled
- this is useful for lower request volume, but not ideal if you need the freshest possible read every time

To disable caching:

### Windows

```powershell
.venv\Scripts\python.exe reddit_cli.py --cache-ttl 0 subreddit about Python
```

### Linux

```bash
.venv/bin/python reddit_cli.py --cache-ttl 0 subreddit about Python
```

If you want caching but do not want the warning printed:

```text
--no-cache-warning
```

## Subreddit commands

### Show subreddit details

```text
subreddit about <name>
```

Example:

```bash
python3 reddit_cli.py subreddit about Python
```

Typical output includes:

- subreddit name
- title
- subscriber count
- active user count
- created time
- NSFW and quarantine flags
- Reddit URL
- description

### List subreddit posts

```text
subreddit posts <name> [--sort ...] [--time ...] [--limit ...] [--after ...] [--before ...] [--exclude-stickied]
```

Supported `--sort` values:

- `best`
- `hot`
- `new`
- `rising`
- `top`
- `controversial`

Supported `--time` values:

- `hour`
- `day`
- `week`
- `month`
- `year`
- `all`

Examples:

```bash
python3 reddit_cli.py subreddit posts Python
python3 reddit_cli.py subreddit posts Python --sort new --limit 5
python3 reddit_cli.py subreddit posts Python --sort top --time month --limit 10
python3 reddit_cli.py subreddit posts Python --sort controversial --time week
python3 reddit_cli.py subreddit posts Python --exclude-stickied
```

When Reddit returns pagination tokens, the CLI shows a hint like:

```text
Pagination:
  next page: --after t3_xxxxx
```

Use that token in the next command:

```bash
python3 reddit_cli.py subreddit posts Python --after t3_xxxxx
```

## Search commands

### Search posts

```text
search posts <query> [--subreddit ...] [--sort ...] [--time ...] [--limit ...] [--after ...] [--before ...]
```

Supported post search sorts:

- `relevance`
- `hot`
- `top`
- `new`
- `comments`

Examples:

```bash
python3 reddit_cli.py search posts "python web scraping"
python3 reddit_cli.py search posts "python web scraping" --subreddit Python
python3 reddit_cli.py search posts "open source proxy" --sort new --time week --limit 8
```

### Search subreddits

```text
search subreddits <query> [--limit ...]
```

Examples:

```bash
python3 reddit_cli.py search subreddits python
python3 reddit_cli.py search subreddits scraping --limit 15
```

## User commands

### Show user details

```text
user about <username>
```

Example:

```bash
python3 reddit_cli.py user about spez
```

### Show mixed user activity

```text
user overview <username> [--limit ...] [--after ...] [--before ...] [--sort ...] [--time ...]
```

Example:

```bash
python3 reddit_cli.py user overview spez --limit 10
```

### Show submitted posts

```text
user posts <username> [--limit ...] [--after ...] [--before ...] [--sort ...] [--time ...]
```

Alias:

- `user submitted <username>`

Examples:

```bash
python3 reddit_cli.py user posts spez --limit 5
python3 reddit_cli.py user submitted spez --sort top --time year
```

### Show comments

```text
user comments <username> [--limit ...] [--after ...] [--before ...] [--sort ...] [--time ...]
```

Examples:

```bash
python3 reddit_cli.py user comments spez --limit 5
python3 reddit_cli.py user comments spez --sort controversial --time month
```

## Post command

### Show one post from a permalink or full Reddit URL

```text
post <permalink-or-url>
```

Examples:

```bash
python3 reddit_cli.py post /r/Python/comments/abc123/example_post/
python3 reddit_cli.py post https://www.reddit.com/r/Python/comments/abc123/example_post/
```

Typical output includes:

- title
- subreddit
- author
- score
- comment count
- created time
- Reddit URL
- outbound URL when present
- selftext body when present

## Useful command recipes

### Quickly inspect a subreddit

```bash
python3 reddit_cli.py subreddit about Python
python3 reddit_cli.py subreddit posts Python --limit 5
```

### Fresh read with caching disabled

```bash
python3 reddit_cli.py --cache-ttl 0 subreddit about Python
```

### Search inside one subreddit only

```bash
python3 reddit_cli.py search posts "asyncio tutorial" --subreddit Python --limit 10
```

### Look at a user's latest comments

```bash
python3 reddit_cli.py user comments spez --sort new --limit 10
```

### Review top posts this month

```bash
python3 reddit_cli.py subreddit posts Python --sort top --time month --limit 10
```

## Error handling

The CLI reports readable errors to `stderr`.

Common cases:

- not found
- rate limited
- generic Reddit or request errors

For rate limiting, it will also show `Retry after: ... seconds` when Reddit provides that value.

## Exit codes

- `0`: success
- `2`: not found
- `3`: rate limited
- `4`: other Reddit or request error

## Notes and limits

- This is a read-only CLI.
- It does not support logged-in account actions.
- It depends on the unofficial auth path used by `redditAPY`.
- Behavior can break if Reddit changes that auth path.
- Output is designed for people reading terminals, not for machine parsing.

## Quick start

### Windows PowerShell

```powershell
.venv\Scripts\pip.exe install -e .
.venv\Scripts\python.exe reddit_cli.py subreddit about Python
.venv\Scripts\python.exe reddit_cli.py subreddit posts Python --sort top --time week --limit 5
```

### Linux shell

```bash
.venv/bin/pip install -e .
.venv/bin/python reddit_cli.py subreddit about Python
.venv/bin/python reddit_cli.py subreddit posts Python --sort top --time week --limit 5
```
