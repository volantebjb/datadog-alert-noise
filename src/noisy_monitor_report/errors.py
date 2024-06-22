"""Errors that the CLI prints as one line, without a stack trace."""


class SourceError(RuntimeError):
    """A call to Datadog or Slack failed: bad key, missing scope, rate limit after retries."""
