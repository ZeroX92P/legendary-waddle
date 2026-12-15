# -*- coding: utf-8 -*-

"""
KinoFlux — Indexed Metadata Cache (WAL, batched IN queries, parameterized SQL)
"""

import ast
import json
import os
import sqlite3
import time

from resources.lib.modules import control, db_utils

_META_TTL_HOURS = 720
_SQL_CHUNK = 400


def _loads_meta_item(raw):
    if not isinstance(raw, str):
        return raw
    try:
        return json.loads(raw)
    except Exception:
        return ast.literal_eval(raw)


def _dumps_meta_item(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def _ensure_schema(cursor):
    cursor.execute(
        "CREATE TABLE IF NOT EXISTS meta ("
        "imdb TEXT, "
        "tvdb TEXT, "
        "lang TEXT, "
        "user TEXT, "
        "item TEXT, "
        "time INTEGER, "
        "UNIQUE(imdb, tvdb, lang, user)"
        ");"
    )
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_meta_imdb ON meta(imdb, lang, user)"
    )
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_meta_tvdb ON meta(tvdb, lang, user)"
    )


def fetch(items, lang="en", user=""):
    if not items or not os.path.isfile(control.metacacheFile):
        return items

    dbcon = None
    try:
        t2 = int(time.time())
        dbcon = db_utils.connect(control.metacacheFile)
        dbcur = dbcon.cursor()

        imdb_ids = list(
            {
                str(it.get("imdb"))
                for it in items
                if it.get("imdb") and str(it.get("imdb")) != "0"
            }
        )
        tvdb_ids = list(
            {
                str(it.get("tvdb"))
                for it in items
                if it.get("tvdb") and str(it.get("tvdb")) != "0"
            }
        )

        by_imdb = {}
        by_tvdb = {}

        for start in range(0, len(imdb_ids), _SQL_CHUNK):
            chunk = imdb_ids[start : start + _SQL_CHUNK]
            ph = ",".join("?" for _ in chunk)
            dbcur.execute(
                "SELECT imdb, tvdb, item, time FROM meta "
                "WHERE lang = ? AND user = ? AND imdb IN (%s)" % ph,
                [lang, user] + chunk,
            )
            for row in dbcur.fetchall():
                by_imdb[str(row[0])] = row

        for start in range(0, len(tvdb_ids), _SQL_CHUNK):
            chunk = tvdb_ids[start : start + _SQL_CHUNK]
            ph = ",".join("?" for _ in chunk)
            dbcur.execute(
                "SELECT imdb, tvdb, item, time FROM meta "
                "WHERE lang = ? AND user = ? AND tvdb IN (%s)" % ph,
                [lang, user] + chunk,
            )
            for row in dbcur.fetchall():
                by_tvdb[str(row[1])] = row

        for item_dict in items:
            try:
                imdb_val = str(item_dict.get("imdb") or "0")
                tvdb_val = str(item_dict.get("tvdb") or "0")
                match = None
                if imdb_val != "0":
                    match = by_imdb.get(imdb_val)
                if match is None and tvdb_val != "0":
                    match = by_tvdb.get(tvdb_val)
                if match is None:
                    continue

                t1 = int(match[3])
                if (abs(t2 - t1) / 3600.0) >= _META_TTL_HOURS:
                    continue

                cached = _loads_meta_item(match[2])
                if not isinstance(cached, dict):
                    continue
                filtered = {k: v for k, v in cached.items() if v != "0"}
                item_dict.update(filtered)
                item_dict["metacache"] = True
            except Exception:
                continue
    except sqlite3.Error:
        return items
    finally:
        if dbcon:
            try:
                dbcon.close()
            except Exception:
                pass

    return items


def insert(meta):
    if not meta:
        return
    with db_utils.get_lock(control.metacacheFile):
        dbcon = None
        try:
            control.makeFile(control.dataPath)
            dbcon = db_utils.connect(control.metacacheFile)
            dbcur = dbcon.cursor()
            _ensure_schema(dbcur)
            t = int(time.time())
            for m in meta:
                try:
                    imdb_val = str(m.get("imdb") or "0")
                    tvdb_val = str(m.get("tvdb") or "0")
                    if imdb_val == "0" and tvdb_val == "0":
                        continue
                    user_val = m.get("user", "")
                    lang_val = m.get("lang", "en")
                    payload = _dumps_meta_item(m["item"])
                    dbcur.execute(
                        "DELETE FROM meta WHERE (imdb = ? AND lang = ? AND user = ? AND imdb != '0') "
                        "OR (tvdb = ? AND lang = ? AND user = ? AND tvdb != '0')",
                        (imdb_val, lang_val, user_val, tvdb_val, lang_val, user_val),
                    )
                    dbcur.execute(
                        "INSERT OR REPLACE INTO meta (imdb, tvdb, lang, user, item, time) "
                        "VALUES (?, ?, ?, ?, ?, ?)",
                        (imdb_val, tvdb_val, lang_val, user_val, payload, t),
                    )
                except Exception:
                    continue
            dbcon.commit()
        except sqlite3.Error:
            return
        finally:
            if dbcon:
                try:
                    dbcon.close()
                except Exception:
                    pass


def local(items, link, poster, fanart):
    meta_path = control.metaFile()
    if not items or not meta_path or not os.path.isfile(meta_path):
        return items

    args = list(
        {
            str(i.get("imdb"))
            for i in items
            if i.get("imdb") and str(i.get("imdb")) != "0"
        }
    )
    if not args:
        return items

    dbcon = None
    by_imdb = {}
    try:
        dbcon = db_utils.connect(meta_path, wal=False)
        dbcur = dbcon.cursor()
        for start in range(0, len(args), _SQL_CHUNK):
            chunk = args[start : start + _SQL_CHUNK]
            ph = ",".join("?" for _ in chunk)
            dbcur.execute("SELECT * FROM mv WHERE imdb IN (%s)" % ph, chunk)
            for row in dbcur.fetchall():
                by_imdb[str(row[1])] = row
    except sqlite3.Error:
        return items
    finally:
        if dbcon:
            try:
                dbcon.close()
            except Exception:
                pass

    for item_dict in items:
        try:
            imdb_val = str(item_dict.get("imdb") or "0")
            match = by_imdb.get(imdb_val)
            if not match:
                continue
            if (poster not in item_dict or item_dict[poster] == "0") and match[2] != "0":
                item_dict[poster] = link % ("300", "/%s.jpg" % match[2])
            if (fanart not in item_dict or item_dict[fanart] == "0") and match[3] != "0":
                item_dict[fanart] = link % ("1280", "/%s.jpg" % match[3])
        except Exception:
            continue

    return items
