# -*- coding: utf-8 -*-

"""
KinoFlux — Threading & Worker Pool Helpers
"""

import threading
from concurrent.futures import ThreadPoolExecutor


class Thread(threading.Thread):
    def __init__(self, target, *args, **kwargs):
        daemon = kwargs.pop("daemon", True)
        name = kwargs.pop("name", None)
        super().__init__(
            target=self._wrapped_target,
            args=(target, args, kwargs),
            name=name,
            daemon=daemon,
        )

    @staticmethod
    def _wrapped_target(target, args, kwargs):
        try:
            target(*args, **kwargs)
        except Exception as exc:
            try:
                from resources.lib.modules import log_utils

                log_utils.log(
                    "Worker thread error in %s: %s"
                    % (getattr(target, "__name__", repr(target)), exc),
                    log_utils.LOGDEBUG,
                )
            except Exception:
                pass


def run_pool(fn, items, max_workers=12):
    """Execute fn(item) across items using a bounded daemon thread pool, preserving order."""
    items = list(items)
    if not items:
        return []
    workers = max(1, min(int(max_workers), len(items)))
    with ThreadPoolExecutor(max_workers=workers) as pool:
        return list(pool.map(fn, items))
