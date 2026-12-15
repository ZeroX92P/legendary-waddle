# -*- coding: utf-8 -*-

"""
KinoFlux — Shared SQLite Helper
Provides WAL mode, busy_timeout, safe context-managed connections and safe VACUUM.
"""

import os
import sqlite3
import threading

_DB_LOCKS = {}
_LOCKS_GUARD = threading.Lock()


def get_lock(db_path):
    """Return a per-database reentrant lock for serializing writes."""
    key = os.path.normcase(os.path.abspath(str(db_path)))
    with _LOCKS_GUARD:
        lock = _DB_LOCKS.get(key)
        if lock is None:
            lock = threading.RLock()
            _DB_LOCKS[key] = lock
        return lock


def connect(db_path, timeout=30.0, wal=True):
    """Open an SQLite connection configured for safe concurrent Kodi access."""
    parent = os.path.dirname(db_path)
    if parent and not os.path.isdir(parent):
        try:
            os.makedirs(parent, exist_ok=True)
        except OSError:
            pass
    conn = sqlite3.connect(db_path, timeout=timeout)
    try:
        conn.execute("PRAGMA busy_timeout = %d" % int(timeout * 1000))
        if wal:
            conn.execute("PRAGMA journal_mode = WAL")
            conn.execute("PRAGMA synchronous = NORMAL")
    except sqlite3.Error:
        pass
    return conn


def vacuum(db_path, timeout=30.0):
    """Safely run VACUUM outside any transaction."""
    if not db_path or not os.path.isfile(db_path):
        return
    with get_lock(db_path):
        conn = None
        try:
            conn = sqlite3.connect(db_path, timeout=timeout, isolation_level=None)
            conn.execute("PRAGMA busy_timeout = %d" % int(timeout * 1000))
            conn.execute("VACUUM")
        except sqlite3.Error:
            pass
        finally:
            if conn:
                try:
                    conn.close()
                except Exception:
                    pass
