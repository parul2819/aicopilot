"""Internal helper: retry-with-exponential-backoff decorator used by embeddings/vector_store."""

import logging
import time
from functools import wraps

logger = logging.getLogger(__name__)


def retry_with_backoff(max_attempts: int = 4, base_delay: float = 1.0):
    """
    Retry a function on any exception, with exponential backoff between attempts.

    Input:
        max_attempts (int): Total number of attempts before giving up and
            re-raising the last exception.
        base_delay (float): Delay in seconds before the first retry; doubles
            after each subsequent attempt.

    Output:
        A decorator that wraps the target function with retry behavior.

    Purpose:
        Shields embedding API calls and Azure AI Search upserts from
        transient failures (rate limits, timeouts, network errors) without
        failing the whole batch/job on the first error.
    """

    def decorator(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            attempt = 0
            while True:
                try:
                    return fn(*args, **kwargs)
                except Exception:
                    attempt += 1
                    if attempt >= max_attempts:
                        raise
                    delay = base_delay * (2 ** (attempt - 1))
                    logger.warning(
                        "%s failed on attempt %d/%d, retrying in %.1fs",
                        fn.__name__,
                        attempt,
                        max_attempts,
                        delay,
                        exc_info=True,
                    )
                    time.sleep(delay)

        return wrapper

    return decorator
