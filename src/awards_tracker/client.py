"""Throttled, retrying access to stats.nba.com (through nba_api)."""

import logging
import time

import pandas as pd
import requests

log = logging.getLogger(__name__)

MIN_INTERVAL = 0.8  # seconds between requests; NBA.com throttles bursts
TIMEOUT = 45
RETRY_WAITS = (3, 10)

# nba_api surfaces throttling/HTML error pages as JSON or missing-key errors.
RETRYABLE = (requests.RequestException, ValueError, KeyError)

_last_request = 0.0


class FetchError(RuntimeError):
    """NBA.com could not be reached or did not return usable data."""


def fetch(endpoint, **params) -> pd.DataFrame:
    """Call an nba_api endpoint class and return its first table."""
    global _last_request
    for wait in (*RETRY_WAITS, None):
        time.sleep(max(0.0, _last_request + MIN_INTERVAL - time.monotonic()))
        try:
            return endpoint(timeout=TIMEOUT, **params).get_data_frames()[0]
        except RETRYABLE as exc:
            if wait is None:
                raise FetchError(f"{endpoint.__name__} failed: {exc!r}") from exc
            log.warning("%s failed (%r), retrying in %ss", endpoint.__name__, exc, wait)
            time.sleep(wait)
        finally:
            _last_request = time.monotonic()
