# -*- coding: utf-8 -*-

"""
KinoFlux — Local & Trakt Watched Status Store (WAL + Batched Transactions)
"""

import os

from resources.lib.modules import control, db_utils, log_utils, trakt


class LocalWatched:
    """Lightweight SQLite store for local watched flags (WAL-enabled, lazy-loadable)."""

    def __init__(self, preload=True):
        self.db_path = os.path.join(control.dataPath, "watched.db")
        self._movies = {}
        self._tvshows = {}
        self._episodes_by_imdb = {}
        self._episodes_by_tvdb = {}
        if preload:
            self._load()

    def _connect(self):
        conn = db_utils.connect(self.db_path)
        conn.execute(
            "CREATE TABLE IF NOT EXISTS watched_movies "
            "(imdb TEXT PRIMARY KEY, overlay TEXT)"
        )
        conn.execute(
            "CREATE TABLE IF NOT EXISTS watched_tvshows "
            "(tvdb TEXT PRIMARY KEY, overlay TEXT)"
        )
        conn.execute(
            "CREATE TABLE IF NOT EXISTS watched_episodes "
            "(imdb TEXT, tvdb TEXT, season INTEGER, episode INTEGER, overlay TEXT, "
            "PRIMARY KEY (imdb, tvdb, season, episode))"
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_we_imdb ON watched_episodes(imdb, season, episode)"
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_we_tvdb ON watched_episodes(tvdb, season, episode)"
        )
        return conn

    def _load(self):
        if not os.path.isfile(self.db_path):
            return
        conn = None
        try:
            conn = self._connect()
            cur = conn.cursor()
            cur.execute("SELECT imdb, overlay FROM watched_movies")
            for imdb_id, overlay in cur.fetchall():
                if imdb_id:
                    self._movies[str(imdb_id)] = str(overlay)

            cur.execute("SELECT tvdb, overlay FROM watched_tvshows")
            for tvdb_id, overlay in cur.fetchall():
                if tvdb_id:
                    self._tvshows[str(tvdb_id)] = str(overlay)

            cur.execute(
                "SELECT imdb, tvdb, season, episode, overlay FROM watched_episodes"
            )
            for imdb_id, tvdb_id, season, episode, overlay in cur.fetchall():
                s_num, e_num = int(season), int(episode)
                ov = str(overlay)
                if imdb_id and str(imdb_id) != "0":
                    self._episodes_by_imdb[(str(imdb_id), s_num, e_num)] = ov
                if tvdb_id and str(tvdb_id) != "0":
                    self._episodes_by_tvdb[(str(tvdb_id), s_num, e_num)] = ov
        except Exception as e:
            log_utils.log("[LocalWatched] _load error: %s" % e, log_utils.LOGERROR)
        finally:
            if conn:
                try:
                    conn.close()
                except Exception:
                    pass

    def _get_watched(self, media_type, imdb, tmdb="", season=""):
        if media_type == "movie":
            return self._movies.get(str(imdb or "0"), "6")
        return "6"

    def _get_watched_tvshow(self, tvdb):
        return self._tvshows.get(str(tvdb or "0"), "6")

    def _get_watched_episode(self, meta):
        try:
            season = int(meta.get("season", 0))
            episode = int(meta.get("episode", 0))
            imdb_id = str(meta.get("imdb_id") or "0")
            tvdb_id = str(meta.get("tvdb_id") or "0")
            if imdb_id != "0" and (imdb_id, season, episode) in self._episodes_by_imdb:
                return self._episodes_by_imdb[(imdb_id, season, episode)]
            if tvdb_id != "0" and (tvdb_id, season, episode) in self._episodes_by_tvdb:
                return self._episodes_by_tvdb[(tvdb_id, season, episode)]
        except Exception:
            pass
        return "6"

    def set_movie(self, imdb, watched):
        imdb_id = str(imdb or "0")
        if imdb_id == "0":
            return
        ov = "7" if int(watched) == 7 else "6"
        conn = None
        try:
            with db_utils.get_lock(self.db_path):
                conn = self._connect()
                conn.execute(
                    "INSERT OR REPLACE INTO watched_movies (imdb, overlay) VALUES (?, ?)",
                    (imdb_id, ov),
                )
                conn.commit()
            self._movies[imdb_id] = ov
        except Exception as e:
            log_utils.log("[LocalWatched] set_movie error: %s" % e, log_utils.LOGERROR)
        finally:
            if conn:
                try:
                    conn.close()
                except Exception:
                    pass

    def set_tvshow(self, tvdb, watched):
        tvdb_id = str(tvdb or "0")
        if tvdb_id == "0":
            return
        ov = "7" if int(watched) == 7 else "6"
        conn = None
        try:
            with db_utils.get_lock(self.db_path):
                conn = self._connect()
                conn.execute(
                    "INSERT OR REPLACE INTO watched_tvshows (tvdb, overlay) VALUES (?, ?)",
                    (tvdb_id, ov),
                )
                conn.commit()
            self._tvshows[tvdb_id] = ov
        except Exception as e:
            log_utils.log("[LocalWatched] set_tvshow error: %s" % e, log_utils.LOGERROR)
        finally:
            if conn:
                try:
                    conn.close()
                except Exception:
                    pass

    def set_episode(self, imdb, tvdb, season, episode, watched):
        self.set_episodes_batch(imdb, tvdb, [(season, episode)], watched)

    def set_episodes_batch(self, imdb, tvdb, season_episodes, watched):
        imdb_id = str(imdb or "0")
        tvdb_id = str(tvdb or "0")
        if (imdb_id == "0" and tvdb_id == "0") or not season_episodes:
            return
        normalized = []
        for s_raw, e_raw in season_episodes:
            try:
                normalized.append((int(s_raw), int(e_raw)))
            except Exception:
                continue
        if not normalized:
            return

        ov = "7" if int(watched) == 7 else "6"
        conn = None
        try:
            with db_utils.get_lock(self.db_path):
                conn = self._connect()
                cur = conn.cursor()
                for s_num, e_num in normalized:
                    if imdb_id != "0":
                        cur.execute(
                            "DELETE FROM watched_episodes WHERE imdb = ? AND season = ? AND episode = ?",
                            (imdb_id, s_num, e_num),
                        )
                    if tvdb_id != "0":
                        cur.execute(
                            "DELETE FROM watched_episodes WHERE tvdb = ? AND season = ? AND episode = ?",
                            (tvdb_id, s_num, e_num),
                        )
                cur.executemany(
                    "INSERT OR REPLACE INTO watched_episodes "
                    "(imdb, tvdb, season, episode, overlay) VALUES (?, ?, ?, ?, ?)",
                    [(imdb_id, tvdb_id, s_num, e_num, ov) for s_num, e_num in normalized],
                )
                conn.commit()
            for s_num, e_num in normalized:
                if imdb_id != "0":
                    self._episodes_by_imdb[(imdb_id, s_num, e_num)] = ov
                if tvdb_id != "0":
                    self._episodes_by_tvdb[(tvdb_id, s_num, e_num)] = ov
        except Exception as e:
            log_utils.log("[LocalWatched] set_episodes_batch error: %s" % e, log_utils.LOGERROR)
        finally:
            if conn:
                try:
                    conn.close()
                except Exception:
                    pass


def getMovieIndicators(refresh=False):
    if not trakt.getTraktIndicatorsInfo():
        return LocalWatched()
    try:
        if not refresh:
            timeout = 720
        elif (trakt.getWatchedActivity() or 0) < (trakt.timeoutsyncMovies() or 0):
            timeout = 720
        else:
            timeout = 0
        return trakt.cachesyncMovies(timeout=timeout)
    except Exception:
        return LocalWatched()


def getTVShowIndicators(refresh=False):
    if not trakt.getTraktIndicatorsInfo():
        return LocalWatched()
    try:
        if not refresh:
            timeout = 720
        elif (trakt.getWatchedActivity() or 0) < (trakt.timeoutsyncTVShows() or 0):
            timeout = 720
        else:
            timeout = 0
        return trakt.cachesyncTVShows(timeout=timeout)
    except Exception:
        return LocalWatched()


def getSeasonIndicators(imdb):
    if not trakt.getTraktIndicatorsInfo():
        return None
    try:
        return trakt.syncSeason(imdb)
    except Exception:
        return None


def getMovieOverlay(indicators, imdb):
    try:
        if hasattr(indicators, "_get_watched"):
            return str(indicators._get_watched("movie", imdb, "", ""))
        if indicators and imdb in indicators:
            return "7"
        return "6"
    except Exception:
        return "6"


def getTVShowOverlay(indicators, tvdb):
    try:
        if hasattr(indicators, "_get_watched_tvshow"):
            return str(indicators._get_watched_tvshow(tvdb))
        if indicators and any(
            i[0] == tvdb and len(i[2]) >= int(i[1]) for i in indicators
        ):
            return "7"
        return "6"
    except Exception:
        return "6"


def getEpisodeOverlay(indicators, imdb, tvdb, season, episode):
    try:
        if hasattr(indicators, "_get_watched_episode"):
            return str(
                indicators._get_watched_episode(
                    {
                        "imdb_id": imdb,
                        "tvdb_id": tvdb,
                        "season": season,
                        "episode": episode,
                        "premiered": "",
                    }
                )
            )
        if not indicators:
            return "6"
        s_int, e_int = int(season), int(episode)
        for row in indicators:
            if row[0] == tvdb:
                for ep in row[2]:
                    if int(ep[0]) == s_int and int(ep[1]) == e_int:
                        return "7"
                break
        return "6"
    except Exception:
        return "6"


def markMovieDuringPlayback(imdb, watched):
    w = int(watched)
    if trakt.getTraktIndicatorsInfo():
        try:
            if w == 7:
                trakt.markMovieAsWatched(imdb)
            else:
                trakt.markMovieAsNotWatched(imdb)
            trakt.cachesyncMovies()
            if w == 7 and trakt.getTraktAddonMovieInfo():
                trakt.markMovieAsNotWatched(imdb)
        except Exception:
            pass

    try:
        LocalWatched(preload=False).set_movie(imdb, w)
    except Exception:
        pass


def markEpisodeDuringPlayback(imdb, tvdb, season, episode, watched):
    w = int(watched)
    if trakt.getTraktIndicatorsInfo():
        try:
            if w == 7:
                trakt.markEpisodeAsWatched(tvdb, season, episode)
            else:
                trakt.markEpisodeAsNotWatched(tvdb, season, episode)
            trakt.cachesyncTVShows()
            if w == 7 and trakt.getTraktAddonEpisodeInfo():
                trakt.markEpisodeAsNotWatched(tvdb, season, episode)
        except Exception:
            pass

    try:
        LocalWatched(preload=False).set_episode(imdb, tvdb, season, episode, w)
    except Exception:
        pass


def movies(imdb, watched):
    control.busy(message=control.lang(32072))
    try:
        w = int(watched)
        if trakt.getTraktIndicatorsInfo():
            try:
                if w == 7:
                    trakt.markMovieAsWatched(imdb)
                else:
                    trakt.markMovieAsNotWatched(imdb)
                trakt.cachesyncMovies()
            except Exception as exc:
                log_utils.log("playcount.movies trakt error: %s" % exc, log_utils.LOGWARNING)

        LocalWatched(preload=False).set_movie(imdb, w)
        control.refresh()
    finally:
        control.idle()


def episodes(imdb, tvdb, season, episode, watched):
    control.busy(message=control.lang(32072))
    try:
        w = int(watched)
        if trakt.getTraktIndicatorsInfo():
            try:
                if w == 7:
                    trakt.markEpisodeAsWatched(tvdb, season, episode)
                else:
                    trakt.markEpisodeAsNotWatched(tvdb, season, episode)
                trakt.cachesyncTVShows()
            except Exception as exc:
                log_utils.log("playcount.episodes trakt error: %s" % exc, log_utils.LOGWARNING)

        LocalWatched(preload=False).set_episode(imdb, tvdb, season, episode, w)
        control.refresh()
    finally:
        control.idle()


def tvshows(tvshowtitle, imdb, tvdb, season, watched):
    control.busy(message=str(tvshowtitle))
    try:
        w = int(watched)
        store = LocalWatched(preload=False)
        if not season:
            store.set_tvshow(tvdb, w)

        try:
            from resources.lib.indexers import episodes as ep_indexer

            raw_items = (
                ep_indexer.episodes().get(
                    tvshowtitle, "0", imdb, tvdb, season or "0", idx=False
                )
                or []
            )
            season_eps = []
            target_s = int(season) if season else None
            for i in raw_items:
                try:
                    s_num = int(i["season"])
                    e_num = int(i["episode"])
                    if target_s is None or s_num == target_s:
                        season_eps.append((s_num, e_num))
                except Exception:
                    continue
            if season_eps:
                store.set_episodes_batch(imdb, tvdb, season_eps, w)
        except Exception as exc:
            log_utils.log("playcount.tvshows local error: %s" % exc, log_utils.LOGWARNING)

        if trakt.getTraktIndicatorsInfo():
            try:
                if season:
                    for s_num, e_num in season_eps:
                        if w == 7:
                            trakt.markEpisodeAsWatched(tvdb, s_num, e_num)
                        else:
                            trakt.markEpisodeAsNotWatched(tvdb, s_num, e_num)
                else:
                    if w == 7:
                        trakt.markTVShowAsWatched(tvdb)
                    else:
                        trakt.markTVShowAsNotWatched(tvdb)
                trakt.cachesyncTVShows()
            except Exception as exc:
                log_utils.log("playcount.tvshows trakt error: %s" % exc, log_utils.LOGWARNING)

        control.refresh()
    finally:
        control.idle()
