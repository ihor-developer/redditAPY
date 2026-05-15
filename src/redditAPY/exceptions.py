class RedditError(Exception):
    pass


class TokenError(RedditError):
    pass


class RateLimitError(RedditError):
    def __init__(self, message: str, retry_after: float | None = None):
        super().__init__(message)
        self.retry_after = retry_after


class NotFoundError(RedditError):
    pass
