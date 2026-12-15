# -*- coding: utf-8 -*-

"""
KinoFlux — Kodi Video Library (.strm) Integration Tools
"""

import ast
import datetime
import json
import os
import re
import time
import urllib.parse

from resources.lib.modules import cleantitle, control, db_utils, log_utils

_RESERVED_WIN_RE = re.compile(r"^(CON|PRN|AUX|NUL|COM\d|LPT\d)(?=\.|$)", re.I)


class lib_tools:
    @staticmethod
    def create_folder(folder):
        try:
            folder = control.makeLegalFilename(folder)
            control.makeFile(folder)
        except Exception:
            pass

    @staticmethod
    def write_file(path, content):
        try:
            path = control.makeLegalFilename(path)
            if not isinstance(content, str):
                content = str(content)
            fh = control.openFile(path, "w")
            try:
                fh.write(content)
            finally:
                fh.close()
        except Exception:
            pass

    @staticmethod
    def nfo_url(media_string, ids):
        tvdb_url = "https://thetvdb.com/?tab=series&id=%s"
        tmdb_url = "https://www.themoviedb.org/%s/%s"
        imdb_url = "https://www.imdb.com/title/%s/"

        if ids.get("tvdb") and str(ids["tvdb"]) != "0":
            return tvdb_url % str(ids["tvdb"])
        if ids.get("tmdb") and str(ids["tmdb"]) != "0":
            return tmdb_url % (media_string, str(ids["tmdb"]))
        if ids.get("imdb") and str(ids["imdb"]) != "0":
            return imdb_url % str(ids["imdb"])
        return ""

    @staticmethod
    def check_sources(
        title,
        year,
        imdb,
        tvdb=None,
        season=None,
        episode=None,
        tvshowtitle=None,
        premiered=None,
    ):
        try:
            from resources.lib.modules import sources

            src = sources.sources().getSources(
                title, year, imdb, tvdb, season, episode, tvshowtitle, premiered
            )
            return bool(src and len(src) > 5)
        except Exception:
            return False

    @staticmethod
    def legal_filename(filename):
        try:
            filename = str(filename or "").strip()
            filename = re.sub(r"[^\w\-_\. ]", ".", filename)
            filename = re.sub(r"\.+", ".", filename).strip(". ")
            filename = _RESERVED_WIN_RE.sub(r"\1_", filename)
            return control.makeLegalFilename(filename)
        except Exception:
            return str(filename or "")

    @staticmethod
    def make_path(base_path, title, year="", season=""):
        show_folder = re.sub(r"[^\w\-_\. ]", "_", str(title or ""))
        show_folder = "%s (%s)" % (show_folder, year) if year else show_folder
        path = os.path.join(base_path, show_folder)
        if season:
            path = os.path.join(path, "Season %s" % season)
        return path


def _plugin_base():
    return "plugin://%s/" % control.addonId()


def _jsonrpc(method, params):
    payload = json.dumps({"jsonrpc": "2.0", "method": method, "params": params, "id": 1})
    return json.loads(control.jsonrpc(payload) or "{}")


class libmovies:
    def __init__(self):
        self.library_folder = os.path.join(
            control.transPath(control.setting("library.movie")), ""
        )
        self.check_setting = control.setting("library.check_movie") == "true"
        self.library_setting = (control.setting("library.update") or "true") == "true"
        self.dupe_setting = (control.setting("library.check") or "true") == "true"
        self.infoDialog = False

    def add(self, name, title, year, imdb, tmdb, range=False):
        if (
            not range
            and not control.condVisibility("Window.IsVisible(infodialog)")
            and not control.condVisibility("Player.HasVideo")
        ):
            control.infoDialog(control.lang(32552), time=5000)
            self.infoDialog = True

        files_added = 0
        try:
            exists = False
            if self.dupe_setting:
                try:
                    ids = {str(imdb)}
                    if tmdb and str(tmdb) != "0":
                        ids.add(str(tmdb))
                    yr = int(year)
                    res = _jsonrpc(
                        "VideoLibrary.GetMovies",
                        {
                            "filter": {
                                "or": [
                                    {"field": "year", "operator": "is", "value": str(yr)},
                                    {"field": "year", "operator": "is", "value": str(yr + 1)},
                                    {"field": "year", "operator": "is", "value": str(yr - 1)},
                                ]
                            },
                            "properties": ["imdbnumber", "originaltitle", "year"],
                        },
                    )
                    for m in res.get("result", {}).get("movies", []):
                        if str(m.get("imdbnumber")) in ids or (
                            m.get("originaltitle") == title and str(m.get("year")) == str(year)
                        ):
                            exists = True
                            break
                except Exception:
                    pass

            if not exists:
                if not self.check_setting or lib_tools.check_sources(
                    title, year, imdb, None, None, None, None, None
                ):
                    self.strmFile(
                        {
                            "name": name,
                            "title": title,
                            "year": year,
                            "imdb": imdb,
                            "tmdb": tmdb,
                        }
                    )
                    files_added += 1
        except Exception:
            pass
        finally:
            if not range and self.infoDialog:
                control.infoDialog(control.lang(32554), time=2000)

        if (
            not range
            and self.library_setting
            and not control.condVisibility("Library.IsScanningVideo")
            and files_added > 0
        ):
            control.execute("UpdateLibrary(video)")

    def range(self, url):
        control.idle()
        if not control.yesnoDialog(control.lang(32555)):
            return

        if not control.condVisibility(
            "Window.IsVisible(infodialog)"
        ) and not control.condVisibility("Player.HasVideo"):
            control.infoDialog(control.lang(32552), time=5000)
            self.infoDialog = True

        try:
            from resources.lib.indexers import movies

            items = movies.movies().get(url, idx=False) or []
            monitor = control.get_monitor()
            for i in items:
                if monitor.abortRequested():
                    return
                try:
                    self.add(
                        "%s (%s)" % (i["title"], i["year"]),
                        i["title"],
                        i["year"],
                        i["imdb"],
                        i["tmdb"],
                        range=True,
                    )
                except Exception:
                    continue
        finally:
            if self.infoDialog:
                control.infoDialog(control.lang(32554), time=2000)

        if self.library_setting and not control.condVisibility("Library.IsScanningVideo"):
            control.execute("UpdateLibrary(video)")

    def strmFile(self, i):
        try:
            name, title, year, imdb, tmdb = (
                i["name"],
                i["title"],
                i["year"],
                i["imdb"],
                i["tmdb"],
            )
            transtitle = cleantitle.normalize(
                str(title).translate(str.maketrans("", "", r'\/:*?"<>|'))
            )
            qs = urllib.parse.urlencode(
                {
                    "action": "play",
                    "name": name,
                    "title": title,
                    "year": year,
                    "imdb": imdb,
                    "tmdb": tmdb,
                }
            )
            content = "%s?%s" % (_plugin_base(), qs)
            folder = lib_tools.make_path(self.library_folder, transtitle, year)
            lib_tools.create_folder(folder)
            lib_tools.write_file(
                os.path.join(folder, lib_tools.legal_filename(transtitle) + ".strm"),
                content,
            )
            lib_tools.write_file(
                os.path.join(folder, "movie.nfo"), lib_tools.nfo_url("movie", i)
            )
        except Exception:
            pass


class libtvshows:
    def __init__(self):
        self.library_folder = os.path.join(
            control.transPath(control.setting("library.tv")), ""
        )
        self.check_setting = control.setting("library.check_episode") == "true"
        self.include_unknown = (
            control.setting("library.include_unknown") or "true"
        ) == "true"
        self.library_setting = (control.setting("library.update") or "true") == "true"
        self.dupe_setting = (control.setting("library.check") or "true") == "true"

        self.datetime = datetime.datetime.now(
            datetime.timezone.utc
        ) - datetime.timedelta(hours=5)
        self.date = (self.datetime - datetime.timedelta(hours=24)).strftime("%Y%m%d")
        self.infoDialog = False
        self.block = False

    def add(self, tvshowtitle, year, imdb, tvdb, range=False):
        self.block = False
        if (
            not range
            and not control.condVisibility("Window.IsVisible(infodialog)")
            and not control.condVisibility("Player.HasVideo")
        ):
            control.infoDialog(control.lang(32552), time=5000)
            self.infoDialog = True

        files_added = 0
        try:
            from resources.lib.indexers import episodes

            raw_items = (
                episodes.episodes().get(tvshowtitle, year, imdb, tvdb, idx=False) or []
            )
            items = [
                {
                    "title": i["title"],
                    "year": i["year"],
                    "imdb": i["imdb"],
                    "tvdb": i["tvdb"],
                    "season": i["season"],
                    "episode": i["episode"],
                    "tvshowtitle": i["tvshowtitle"],
                    "premiered": i["premiered"],
                }
                for i in raw_items
            ]

            if self.dupe_setting and items:
                try:
                    ids = {str(items[0]["imdb"]), str(items[0]["tvdb"])}
                    res = _jsonrpc(
                        "VideoLibrary.GetTVShows",
                        {"properties": ["imdbnumber", "title", "year"]},
                    )
                    matched_title = None
                    for show in res.get("result", {}).get("tvshows", []):
                        if str(show.get("imdbnumber")) in ids or (
                            show.get("title") == items[0]["tvshowtitle"]
                            and str(show.get("year")) == str(items[0]["year"])
                        ):
                            matched_title = show.get("title")
                            break
                    if matched_title:
                        ep_res = _jsonrpc(
                            "VideoLibrary.GetEpisodes",
                            {
                                "filter": {
                                    "and": [
                                        {
                                            "field": "tvshow",
                                            "operator": "is",
                                            "value": matched_title,
                                        }
                                    ]
                                },
                                "properties": ["season", "episode"],
                            },
                        )
                        existing = {
                            "S%02dE%02d" % (int(ep["season"]), int(ep["episode"]))
                            for ep in ep_res.get("result", {}).get("episodes", [])
                        }
                        items = [
                            i
                            for i in items
                            if ("S%02dE%02d" % (int(i["season"]), int(i["episode"])))
                            not in existing
                        ]
                except Exception:
                    pass

            monitor = control.get_monitor()
            for i in items:
                if monitor.abortRequested():
                    return
                try:
                    if self.check_setting:
                        if str(i["episode"]) == "1":
                            self.block = not lib_tools.check_sources(
                                i["title"],
                                i["year"],
                                i["imdb"],
                                i["tvdb"],
                                i["season"],
                                i["episode"],
                                i["tvshowtitle"],
                                i["premiered"],
                            )
                        if self.block:
                            continue

                    premiered = str(i.get("premiered") or "0")
                    digits = re.sub(r"[^0-9]", "", premiered)
                    if (digits and digits != "0" and int(digits) > int(self.date)) or (
                        (not digits or premiered == "0") and not self.include_unknown
                    ):
                        continue

                    self.strmFile(i)
                    files_added += 1
                except Exception:
                    continue
        finally:
            if not range and self.infoDialog:
                control.infoDialog(control.lang(32554), time=2000)

        if (
            not range
            and self.library_setting
            and not control.condVisibility("Library.IsScanningVideo")
            and files_added > 0
        ):
            control.execute("UpdateLibrary(video)")

    def range(self, url):
        control.idle()
        if not control.yesnoDialog(control.lang(32555)):
            return

        if not control.condVisibility(
            "Window.IsVisible(infodialog)"
        ) and not control.condVisibility("Player.HasVideo"):
            control.infoDialog(control.lang(32552), time=5000)
            self.infoDialog = True

        try:
            from resources.lib.indexers import tvshows

            items = tvshows.tvshows().get(url, idx=False) or []
            monitor = control.get_monitor()
            for i in items:
                if monitor.abortRequested():
                    return
                try:
                    self.add(i["title"], i["year"], i["imdb"], i["tvdb"], range=True)
                except Exception:
                    continue
        finally:
            if self.infoDialog:
                control.infoDialog(control.lang(32554), time=2000)

        if self.library_setting and not control.condVisibility("Library.IsScanningVideo"):
            control.execute("UpdateLibrary(video)")

    def strmFile(self, i):
        try:
            title, year, imdb, tvdb, season, episode, tvshowtitle, premiered = (
                i["title"],
                i["year"],
                i["imdb"],
                i["tvdb"],
                i["season"],
                i["episode"],
                i["tvshowtitle"],
                i["premiered"],
            )
            transtitle = cleantitle.normalize(
                str(tvshowtitle).translate(str.maketrans("", "", r'\/:*?"<>|'))
            )
            qs = urllib.parse.urlencode(
                {
                    "action": "play",
                    "title": title,
                    "year": year,
                    "imdb": imdb,
                    "tvdb": tvdb,
                    "season": season,
                    "episode": episode,
                    "tvshowtitle": tvshowtitle,
                    "premiered": premiered,
                }
            )
            content = "%s?%s" % (_plugin_base(), qs)

            folder = lib_tools.make_path(self.library_folder, transtitle, year)
            nfo_path = os.path.join(folder, "tvshow.nfo")
            if not control.existsFile(nfo_path):
                lib_tools.create_folder(folder)
                lib_tools.write_file(nfo_path, lib_tools.nfo_url("tv", i))

            season_folder = lib_tools.make_path(
                self.library_folder, transtitle, year, season
            )
            lib_tools.create_folder(season_folder)
            lib_tools.write_file(
                os.path.join(
                    season_folder,
                    lib_tools.legal_filename(
                        "%s S%02dE%02d" % (transtitle, int(season), int(episode))
                    )
                    + ".strm",
                ),
                content,
            )
        except Exception:
            pass


class libepisodes:
    def __init__(self):
        self.library_folder = os.path.join(
            control.transPath(control.setting("library.tv")), ""
        )
        self.library_setting = (control.setting("library.update") or "true") == "true"
        self.include_unknown = (
            control.setting("library.include_unknown") or "true"
        ) == "true"
        self.property = "%s.service.last_run" % control.addonId()
        self.datetime = datetime.datetime.now(
            datetime.timezone.utc
        ) - datetime.timedelta(hours=5)
        self.date = (self.datetime - datetime.timedelta(hours=24)).strftime("%Y%m%d")
        self.infoDialog = False

    def update(self, query=None, info="true"):
        if query is not None:
            control.idle()

        items = []
        plugin_prefix = _plugin_base()
        try:
            shows = [
                os.path.join(self.library_folder, i)
                for i in control.listDir(self.library_folder)[0]
            ]
            seasons = []
            for s in shows:
                try:
                    seasons.extend(os.path.join(s, i) for i in control.listDir(s)[0])
                except Exception:
                    continue
            strm_files = []
            for s in seasons:
                try:
                    strms = [
                        os.path.join(s, i)
                        for i in control.listDir(s)[1]
                        if i.lower().endswith(".strm")
                    ]
                    if strms:
                        strm_files.append(strms[-1])
                except Exception:
                    continue

            for fpath in strm_files:
                try:
                    fh = control.openFile(fpath)
                    try:
                        read = fh.read() or ""
                    finally:
                        fh.close()
                    if not read.startswith(plugin_prefix):
                        continue
                    params = dict(urllib.parse.parse_qsl(urllib.parse.urlparse(read).query))
                    tvshowtitle = params.get("tvshowtitle") or params.get("show")
                    if not tvshowtitle:
                        continue
                    imdb_digits = re.sub(r"[^0-9]", "", str(params.get("imdb") or ""))
                    imdb = ("tt" + imdb_digits) if imdb_digits and imdb_digits != "0" else "0"
                    items.append(
                        {
                            "tvshowtitle": tvshowtitle,
                            "year": params.get("year", "0"),
                            "imdb": imdb,
                            "tmdb": params.get("tmdb", "0"),
                            "tvdb": params.get("tvdb", "0"),
                        }
                    )
                except Exception:
                    continue
        except Exception:
            return

        # Deduplicate preserving order
        seen = set()
        unique_items = []
        for it in items:
            key = (it["imdb"], it["tvdb"], it["tvshowtitle"])
            if key not in seen:
                seen.add(key)
                unique_items.append(it)
        if not unique_items:
            return

        try:
            lib = (
                _jsonrpc(
                    "VideoLibrary.GetTVShows",
                    {"properties": ["imdbnumber", "title", "year"]},
                )
                .get("result", {})
                .get("tvshows", [])
            )
        except Exception:
            return

        if (
            info == "true"
            and not control.condVisibility("Window.IsVisible(infodialog)")
            and not control.condVisibility("Player.HasVideo")
        ):
            control.infoDialog(control.lang(32553), time=5000)
            self.infoDialog = True

        dbcon = None
        files_added = 0
        try:
            from resources.lib.indexers import episodes

            dbcon = db_utils.connect(control.libcacheFile)
            dbcur = dbcon.cursor()
            dbcur.execute(
                "CREATE TABLE IF NOT EXISTS tvshows (id TEXT PRIMARY KEY, items TEXT);"
            )

            self.datetime = datetime.datetime.now(
                datetime.timezone.utc
            ) - datetime.timedelta(hours=5)
            self.date = (self.datetime - datetime.timedelta(hours=24)).strftime("%Y%m%d")
            monitor = control.get_monitor()

            for item in unique_items:
                if monitor.abortRequested():
                    return

                it = None
                try:
                    dbcur.execute("SELECT items FROM tvshows WHERE id = ?", (item["tvdb"],))
                    fetch = dbcur.fetchone()
                    if fetch:
                        try:
                            it = json.loads(fetch[0])
                        except Exception:
                            it = ast.literal_eval(fetch[0])
                except Exception:
                    it = None

                if it is None:
                    try:
                        fetched = (
                            episodes.episodes().get(
                                item["tvshowtitle"],
                                item["year"],
                                item["imdb"],
                                item["tvdb"],
                                idx=False,
                            )
                            or []
                        )
                        if not fetched:
                            continue
                        status = str(fetched[0].get("status") or "").lower()
                        it = [
                            {
                                "title": i["title"],
                                "year": i["year"],
                                "imdb": i["imdb"],
                                "tvdb": i["tvdb"],
                                "season": i["season"],
                                "episode": i["episode"],
                                "tvshowtitle": i["tvshowtitle"],
                                "premiered": i["premiered"],
                            }
                            for i in fetched
                        ]
                        if status not in ("continuing", "returning series", "in production"):
                            dbcur.execute(
                                "INSERT OR REPLACE INTO tvshows (id, items) VALUES (?, ?)",
                                (item["tvdb"], json.dumps(it)),
                            )
                            dbcon.commit()
                    except Exception:
                        continue

                try:
                    ids = {str(item["imdb"]), str(item["tvdb"])}
                    if item["tmdb"] != "0":
                        ids.add(str(item["tmdb"]))
                    matched_show = next(
                        (
                            x["title"]
                            for x in lib
                            if str(x.get("imdbnumber")) in ids
                            or (
                                x.get("title") == item["tvshowtitle"]
                                and str(x.get("year")) == str(item["year"])
                            )
                        ),
                        None,
                    )
                    if not matched_show:
                        continue
                    ep_res = _jsonrpc(
                        "VideoLibrary.GetEpisodes",
                        {
                            "filter": {
                                "and": [
                                    {
                                        "field": "tvshow",
                                        "operator": "is",
                                        "value": matched_show,
                                    }
                                ]
                            },
                            "properties": ["season", "episode"],
                        },
                    )
                    existing_eps = [
                        {"season": int(e["season"]), "episode": int(e["episode"])}
                        for e in ep_res.get("result", {}).get("episodes", [])
                    ]
                    if existing_eps:
                        last_ep = max(existing_eps, key=lambda x: (x["season"], x["episode"]))
                        idx_matches = [
                            idx
                            for idx, y in enumerate(it)
                            if int(y["season"]) == last_ep["season"]
                            and int(y["episode"]) == last_ep["episode"]
                        ]
                        if idx_matches:
                            it = it[idx_matches[-1] + 1 :]
                    if not it:
                        continue
                except Exception:
                    continue

                writer = libtvshows()
                for ep_item in it:
                    if monitor.abortRequested():
                        return
                    try:
                        premiered = str(ep_item.get("premiered") or "0")
                        digits = re.sub(r"[^0-9]", "", premiered)
                        if (digits and digits != "0" and int(digits) > int(self.date)) or (
                            (not digits or premiered == "0") and not self.include_unknown
                        ):
                            continue
                        writer.strmFile(ep_item)
                        files_added += 1
                    except Exception:
                        continue
        except Exception as exc:
            log_utils.log("libepisodes.update error: %s" % exc, log_utils.LOGDEBUG)
        finally:
            if dbcon:
                try:
                    dbcon.close()
                except Exception:
                    pass
            if self.infoDialog:
                control.infoDialog(control.lang(32554), time=2000)

        if (
            self.library_setting
            and not control.condVisibility("Library.IsScanningVideo")
            and files_added > 0
        ):
            control.execute("UpdateLibrary(video)")

    def _read_last_run(self):
        dbcon = None
        try:
            dbcon = db_utils.connect(control.libcacheFile)
            dbcur = dbcon.cursor()
            dbcur.execute(
                "CREATE TABLE IF NOT EXISTS service (setting TEXT PRIMARY KEY, value TEXT);"
            )
            dbcur.execute("SELECT value FROM service WHERE setting = 'last_run'")
            row = dbcur.fetchone()
            if row and row[0]:
                try:
                    return float(row[0])
                except ValueError:
                    return 0.0
            return 0.0
        except Exception:
            return 0.0
        finally:
            if dbcon:
                try:
                    dbcon.close()
                except Exception:
                    pass

    def _write_last_run(self, ts):
        dbcon = None
        try:
            with db_utils.get_lock(control.libcacheFile):
                dbcon = db_utils.connect(control.libcacheFile)
                dbcon.execute(
                    "CREATE TABLE IF NOT EXISTS service (setting TEXT PRIMARY KEY, value TEXT);"
                )
                dbcon.execute(
                    "INSERT OR REPLACE INTO service (setting, value) VALUES ('last_run', ?)",
                    (str(float(ts)),),
                )
                dbcon.commit()
        except Exception:
            pass
        finally:
            if dbcon:
                try:
                    dbcon.close()
                except Exception:
                    pass

    def service(self):
        """Background service loop executed directly inside service.py using monitor.waitForAbort."""
        monitor = control.get_monitor()
        last_run = self._read_last_run()

        while not monitor.abortRequested():
            try:
                if control.setting("library.service.update") == "true":
                    now = time.time()
                    if (now - last_run) >= 6 * 3600:
                        if not control.player.isPlaying() and not control.condVisibility(
                            "Library.IsScanningVideo"
                        ):
                            last_run = now
                            self._write_last_run(last_run)
                            info = control.setting("library.service.notification") or "true"
                            self.update(info=info)
            except Exception as exc:
                log_utils.log("libepisodes.service error: %s" % exc, log_utils.LOGDEBUG)

            if monitor.waitForAbort(10.0):
                break
