"""Bound one GEFS field read, including the initial Herbie source probes."""
import contextlib
import logging
import signal
import threading
import time

import requests
from urllib3.exceptions import ReadTimeoutError

logger = logging.getLogger(__name__)

# A slice normally fetches in about a second. Herbie's source probe and .idx
# requests carry no timeout, so one stalled connection used to block its worker
# until the pool watchdog in run_gefs_clyfar.py discarded the whole run. Retry the same
# field once before passing the failure to the existing missing-data path.
FETCH_DEADLINE_S = 120


@contextlib.contextmanager
def _fetch_deadline(seconds, refire_s=5):
    """Raise TimeoutError in the block once it has run for ``seconds``.

    SIGALRM interrupts a blocking socket read; socket.setdefaulttimeout() does
    not, because requests passes timeout=None explicitly. The alarm re-fires
    every ``refire_s`` because Herbie swallows exceptions while probing sources
    and would otherwise carry on without a deadline. Signals reach only the main
    thread, so off it (or without SIGALRM) this is a no-op.
    """
    if (not hasattr(signal, "setitimer")
            or threading.current_thread() is not threading.main_thread()):
        yield
        return

    def _expire(signum, frame):
        raise TimeoutError(f"fetch exceeded {seconds}s")

    # Never cancel a caller's own timeout.
    if signal.getitimer(signal.ITIMER_REAL)[0] > 0:
        yield
        return
    previous = signal.signal(signal.SIGALRM, _expire)
    signal.setitimer(signal.ITIMER_REAL, seconds, refire_s)
    try:
        yield
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, previous)


def _transient(exc):
    # Herbie can wrap a failed HTTP byte-range request in RuntimeError.
    if isinstance(exc, RuntimeError):
        exc = exc.__cause__
    if isinstance(exc, requests.HTTPError) and exc.response is not None:
        code = exc.response.status_code
        return code in (404, 408, 429) or code >= 500
    if isinstance(exc, KeyError):
        return exc.args[:1] in (("href",), ("range",))
    if isinstance(exc, AttributeError):
        # Observed while parsing a partially available inventory with pandas.
        return "Can only use .str accessor with string values" in str(exc)
    if isinstance(exc, ValueError):
        return any(text in str(exc) for text in (
            "No index file", "GRIB2 file not found", "Index file not found", "Cant open index file",
        ))
    return isinstance(exc, (OSError, EOFError, ReadTimeoutError))


def fetch_field(read, *, member, fxx, product, query):
    """Retry transient failures on this field only, rebuilding Herbie each time."""
    for attempt in range(2):
        try:
            with _fetch_deadline(FETCH_DEADLINE_S):
                return read()
        except Exception as exc:
            if attempt or not _transient(exc):
                raise
            logger.warning("Retrying GEFS %s f%03d member=%s product=%s after %s",
                           query, fxx, member, product, type(exc).__name__)
            time.sleep(1)
