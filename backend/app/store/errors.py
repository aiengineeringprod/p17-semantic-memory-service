class CommitOutcomeUnknown(Exception):
    """COMMIT was sent but its result was not received. The write may or may not exist."""


class DatabaseUnavailable(Exception):
    """Failed before COMMIT. Nothing was stored."""


class IdempotencyConflict(Exception):
    """The Idempotency-Key was already used for a different request body."""


class ConcurrentWrite(Exception):
    """Another writer took the same fact slot or content first. Safe to retry."""
