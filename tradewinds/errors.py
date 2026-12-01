"""Shared exceptions. Kept in their own module so `python -m tradewinds.runner` (which loads the runner as
`__main__`) and the agents catch and raise the same class object."""


class HarnessFailure(Exception):
    """Raised by an agent after 5 consecutive unusable responses, persistent transport errors, or a non-retryable
    provider error (decision §2). Not a game loss."""
