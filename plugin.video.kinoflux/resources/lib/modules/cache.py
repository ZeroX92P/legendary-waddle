# -*- coding: utf-8 -*-

"""
KinoFlux — Safe JSON+zlib SQLite Cache Module (WAL, no pickle)
"""

import hashlib
import json
import os
import sqlite3
import time
import zlib

from resources.lib.modules import control, db_utils

cache_table = "cache"


def _encode_value(value):
    raw = json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return sqlite3.Binary(zlib.compress(raw))


def _decode_value(blob):
    if blob is None:
        return None
    try:
        raw = zlib.decompress(bytes(blob))
        return json.loads(raw.decode("utf-8"))
    except Exception:
        return None


def get(function, duration, *args, **kwargs):
    """
    Gets cached value for provided function with optional arguments, or executes and stores the result.
    :param function: Callable to execute
    :param duration: Duration of cache validity in hours (<= 0 forces refresh)
    """
    try:
        key = _hash_function(function, args, kwargs)
        cache_result = cache_get(key)
        cached_val = None
        if cache_result:
            cached_val = _decode_value(cache_result["value"])
            if cached_val is not None and _is_cache_valid(cache_result["date"], duration):
                return cached_val

        fresh_result = function(*args, **kwargs)
        if not fresh_result:
            if duration > 0 and cached_val is not None:
                return cached_val
            return fresh_result if fresh_result in ([], {}) else None

        try:
            cache_insert(key, _encode_value(fresh_result))
        except Exception:
            pass
        return fresh_result
    except Exception as exc:
        try:
            from resources.lib.modules import log_utils

            log_utils.log("cache.get error: %s" % exc, log_utils.LOGDEBUG)
        except Exception:
            pass
        return None


def timeout(function, *args, **kwargs):
    try:
        key = _hash_function(function, args, kwargs)
        result = cache_get(key)
        if result and result.get("date") is not None:
            return int(result["date"])
        return 0
    except Exception:
        return 0


def set(function, value, *args, **kwargs):
    """Sets a cached value for the provided function with optional arguments."""
    try:
        key = _hash_function(function, args, kwargs)
        cache_insert(key, _encode_value(value))
    except Exception as exc:
        try:
            from resources.lib.modules import log_utils

            log_utils.log("cache.set error: %s" % exc, log_utils.LOGDEBUG)
        except Exception:
            pass


def cache_get(key):
    if not os.path.isfile(control.cacheFile):
        return None
    conn = None
    try:
        conn = _get_connection()
        cursor = conn.cursor()
        cursor.execute("SELECT key, value, date FROM %s WHERE key = ?" % cache_table, (key,))
        return cursor.fetchone()
    except sqlite3.OperationalError:
        return None
    finally:
        if conn:
            try:
                conn.close()
            except Exception:
                pass


def cache_insert(key, value):
    with db_utils.get_lock(control.cacheFile):
        conn = None
        try:
            conn = _get_connection()
            cursor = conn.cursor()
            now = int(time.time())
            cursor.execute(
                "CREATE TABLE IF NOT EXISTS %s (key TEXT PRIMARY KEY, value BLOB, date INTEGER)"
                % cache_table
            )
            cursor.execute(
                "INSERT OR REPLACE INTO %s (key, value, date) VALUES (?, ?, ?)"
                % cache_table,
                (key, value, now),
            )
            conn.commit()
        finally:
            if conn:
                try:
                    conn.close()
                except Exception:
                    pass


def _drop_tables(db_path, tables):
    if not os.path.isfile(db_path):
        return
    with db_utils.get_lock(db_path):
        conn = None
        try:
            conn = db_utils.connect(db_path)
            cursor = conn.cursor()
            for t in tables:
                try:
                    cursor.execute("DROP TABLE IF EXISTS %s" % t)
                except sqlite3.Error:
                    pass
            conn.commit()
        except sqlite3.Error:
            pass
        finally:
            if conn:
                try:
                    conn.close()
                except Exception:
                    pass
    db_utils.vacuum(db_path)


def cache_clear():
    _drop_tables(control.cacheFile, (cache_table, "rel_list", "rel_lib"))


def cache_clear_meta():
    _drop_tables(control.metacacheFile, ("meta",))


def cache_clear_providers():
    _drop_tables(control.providercacheFile, ("rel_src", "rel_url"))


def cache_clear_search(media=None):
    if not media:
        _drop_tables(control.searchFile, ("tvshow", "movies", "searchterms"))
        return
    if not os.path.isfile(control.searchFile):
        return
    with db_utils.get_lock(control.searchFile):
        conn = None
        try:
            conn = _get_connection_search()
            cursor = conn.cursor()
            _search_history_table(cursor)
            cursor.execute("DELETE FROM searchterms WHERE media = ?", (media,))
            conn.commit()
        except sqlite3.Error:
            pass
        finally:
            if conn:
                try:
                    conn.close()
                except Exception:
                    pass


def _search_history_table(cursor):
    cursor.execute(
        "CREATE TABLE IF NOT EXISTS searchterms "
        "(ID INTEGER PRIMARY KEY AUTOINCREMENT, term TEXT, media TEXT, source TEXT)"
    )
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_searchterms_media ON searchterms(media, ID DESC)"
    )


def search_history_add(media, source, term, limit=50):
    if not term:
        return
    term = str(term).strip()
    if not term:
        return
    with db_utils.get_lock(control.searchFile):
        conn = None
        try:
            conn = _get_connection_search()
            cursor = conn.cursor()
            _search_history_table(cursor)
            cursor.execute(
                "DELETE FROM searchterms WHERE term = ? AND media = ?",
                (term, media),
            )
            cursor.execute(
                "INSERT INTO searchterms (term, media, source) VALUES (?, ?, ?)",
                (term, media, "all"),
            )
            cursor.execute(
                "DELETE FROM searchterms WHERE media = ? AND ID NOT IN "
                "(SELECT ID FROM searchterms WHERE media = ? ORDER BY ID DESC LIMIT ?)",
                (media, media, int(limit)),
            )
            conn.commit()
        except sqlite3.Error:
            pass
        finally:
            if conn:
                try:
                    conn.close()
                except Exception:
                    pass


def search_history_list(media, source=None, limit=50):
    if not os.path.isfile(control.searchFile):
        return []
    conn = None
    try:
        conn = _get_connection_search()
        cursor = conn.cursor()
        _search_history_table(cursor)
        cursor.execute(
            "SELECT term FROM searchterms WHERE media = ? ORDER BY ID DESC LIMIT ?",
            (media, int(limit)),
        )
        rows = cursor.fetchall()
        out = []
        seen = {}
        for r in rows:
            term = r["term"] if isinstance(r, dict) else r[0]
            if term and term not in seen:
                seen[term] = True
                out.append(term)
        return out
    except sqlite3.Error:
        return []
    finally:
        if conn:
            try:
                conn.close()
            except Exception:
                pass


def cache_clear_all():
    cache_clear()
    cache_clear_meta()
    cache_clear_providers()


def _get_connection():
    conn = db_utils.connect(control.cacheFile)
    conn.row_factory = _dict_factory
    return conn


def _get_connection_search():
    conn = db_utils.connect(control.searchFile)
    conn.row_factory = _dict_factory
    return conn


def _dict_factory(cursor, row):
    return {col[0]: row[idx] for idx, col in enumerate(cursor.description)}


def _get_function_name(fn):
    mod = getattr(fn, "__module__", "") or ""
    qual = getattr(fn, "__qualname__", None) or getattr(fn, "__name__", repr(fn))
    return "%s.%s" % (mod, qual) if mod else str(qual)


def _canonical_arg(val):
    try:
        return json.dumps(val, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    except TypeError:
        return repr(val)


def _hash_function(function_instance, args, kwargs):
    fn_name = _get_function_name(function_instance)
    h = hashlib.md5()
    h.update(_canonical_arg(args).encode("utf-8"))
    h.update(b"|")
    h.update(_canonical_arg(sorted(kwargs.items()) if kwargs else ()).encode("utf-8"))
    return fn_name + ":" + h.hexdigest()


def _is_cache_valid(cached_time, cache_timeout):
    if cache_timeout <= 0:
        return False
    now = int(time.time())
    return (cache_timeout * 3600) > (now - int(cached_time))


def cache_version_check():
    changed, was_first_run = _find_cache_version()
    if changed:
        cache_clear()
        cache_clear_meta()
        cache_clear_providers()
        if not was_first_run:
            control.infoDialog(control.lang(32057), sound=True, icon="INFO")


def _find_cache_version():
    versionFile = os.path.join(control.dataPath, "cache.v")
    oldVersion = ""
    fh = None
    try:
        if os.path.isfile(versionFile):
            fh = control.openFile(versionFile)
            oldVersion = (fh.read() or "").strip()
    except Exception:
        oldVersion = ""
    finally:
        if fh is not None:
            try:
                fh.close()
            except Exception:
                pass

    try:
        curVersion = control.addonInfo("version")
        if oldVersion != curVersion:
            control.makeFile(control.dataPath)
            wf = control.openFile(versionFile, "w")
            try:
                wf.write(curVersion)
            finally:
                wf.close()
            return True, (oldVersion == "")
        return False, False
    except Exception:
        return False, False
