# -*- coding: utf-8 -*-

"""
KinoFlux — Kodi 19–22 Video Player, Subtitles, Bookmarks & Continue Watching
"""

import hashlib
import json
import os
import re
import sys
import urllib.parse
from time import time

import xbmc

try:
    from packaging.version import parse as version
except (ImportError, ModuleNotFoundError):
    def version(v):
        return tuple(int(x) for x in re.findall(r"\d+", str(v)))

from resources.lib.modules import (
    cleantitle,
    client,
    control,
    db_utils,
    log_utils,
    playcount,
)


def _parse_pipe_headers(header_str):
    """Parse Kodi pipe header string ('User-Agent=...&Referer=...') safely even with spaces."""
    result = {}
    if not header_str:
        return result
    for part in str(header_str).split("&"):
        if "=" not in part:
            continue
        k, v = part.split("=", 1)
        k = urllib.parse.unquote_plus(k.strip())
        v = urllib.parse.unquote_plus(v.strip())
        if k:
            result[k] = v
    return result


class player(xbmc.Player):
    def __init__(self):
        super().__init__()
        self._av_started_handled = False
        self.subs = None
        self.totalTime = 0
        self.currentTime = 0
        self.content = "movie"
        self.title = ""
        self.year = "0"
        self.name = ""
        self.season = None
        self.episode = None
        self.DBID = None
        self.imdb = "0"
        self.tvdb = "0"
        self.ids = {}
        self.offset = "0"

    def run(self, title, year, season, episode, imdb, tvdb, url, meta):
        try:
            control.sleep(150)

            self._av_started_handled = False
            self.subs = None
            if isinstance(url, dict):
                self.subs = url.get("subs")
                url = url.get("url", "")

            if not url or url == "close://":
                return

            self.totalTime = 0
            self.currentTime = 0

            self.content = "movie" if season is None or episode is None else "episode"
            self.title = str(title or "")
            self.year = str(year or "0")

            if self.content == "movie":
                self.name = "%s (%s)" % (self.title, self.year)
                self.season = None
                self.episode = None
            else:
                self.season = "%d" % int(season)
                self.episode = "%d" % int(episode)
                self.name = "%s S%02dE%02d" % (self.title, int(season), int(episode))

            self.DBID = None
            self.imdb = str(imdb) if imdb not in (None, "") else "0"
            self.tvdb = str(tvdb) if tvdb not in (None, "") else "0"
            self.ids = {
                k: v for k, v in (("imdb", self.imdb), ("tvdb", self.tvdb)) if v != "0"
            }

            self.offset = bookmarks().get(self.name, self.year)

            poster, thumb, clearart, clearlogo, meta = self.getMeta(meta)

            item = control.item(path=url, offscreen=True)
            art = {}
            if thumb and thumb != "0":
                art["icon"] = thumb
                art["thumb"] = thumb
            if poster and poster != "0":
                art["poster"] = poster
                art["tvshow.poster"] = poster
                art["season.poster"] = poster
            if clearart and clearart != "0":
                art["clearart"] = clearart
            if clearlogo and clearlogo != "0":
                art["clearlogo"] = clearlogo
            if isinstance(meta, dict) and meta.get("fanart") and meta.get("fanart") != "0":
                art["fanart"] = meta["fanart"]
            if art:
                item.setArt(art)

            if isinstance(meta, dict) and "mediatype" not in meta:
                meta = dict(meta)
                meta["mediatype"] = "movie" if self.content == "movie" else "episode"
            control.set_info(item, meta, setUniqueIDs=self.ids or None)

            if url.startswith("http") and control.setting("useisaforhls") == "true":
                self._configure_isa_if_hls(item, url)

            try:
                _handle = int(sys.argv[1]) if len(sys.argv) > 1 else -1
            except Exception:
                _handle = -1

            if _handle < 0 or control.is_plugin_container():
                control.player.play(url, item)
            else:
                control.resolve(_handle, True, item)

            control.window.setProperty("script.trakt.ids", json.dumps(self.ids))

            self.keepPlaybackAlive()

            control.window.clearProperty("script.trakt.ids")
        except Exception as exc:
            log_utils.log("player.run error: %s" % exc, log_utils.LOGWARNING)

    @staticmethod
    def _configure_isa_if_hls(item, url):
        try:
            is_hls = ".m3u8" in url.lower()
            if "|" in url:
                hls_url, stream_headers = url.split("|", 1)
            else:
                hls_url, stream_headers = url, None

            if not is_hls:
                req_headers = _parse_pipe_headers(stream_headers)
                resp_headers = client.request(
                    hls_url,
                    headers=req_headers or None,
                    output="headers",
                    timeout="5",
                    method="HEAD",
                )
                if resp_headers:
                    ctype = (resp_headers.get("Content-Type") or "").lower()
                    is_hls = (
                        "application/vnd.apple.mpegurl" in ctype
                        or "application/x-mpegurl" in ctype
                    )

            if not is_hls:
                return

            has_isa = json.loads(
                control.jsonrpc(
                    json.dumps(
                        {
                            "jsonrpc": "2.0",
                            "method": "Addons.GetAddonDetails",
                            "params": {
                                "addonid": "inputstream.adaptive",
                                "properties": ["enabled", "version"],
                            },
                            "id": 1,
                        }
                    )
                )
            )
            if "error" in has_isa:
                return

            addon_data = has_isa.get("result", {}).get("addon", {})
            if not (
                addon_data.get("enabled", False)
                and version(addon_data.get("version", "0.0.0")) >= version("2.0.10")
            ):
                return

            item.setProperty("inputstream", "inputstream.adaptive")
            if control.getKodiVersion() >= 20:
                item.setContentLookup(False)
                item.setMimeType("application/vnd.apple.mpegurl")
                if stream_headers:
                    item.setProperty(
                        "inputstream.adaptive.manifest_headers",
                        str(stream_headers),
                    )
                    item.setProperty(
                        "inputstream.adaptive.stream_headers",
                        str(stream_headers),
                    )
            else:
                item.setProperty("inputstream.adaptive.manifest_type", "hls")
        except Exception as exc:
            log_utils.log("player._configure_isa_if_hls error: %s" % exc, log_utils.LOGDEBUG)

    def getMeta(self, meta):
        if isinstance(meta, dict) and meta:
            poster = meta.get("poster") or "0"
            if poster == "0":
                poster = control.addonPoster()
            thumb = meta.get("thumb") or "0"
            if thumb == "0":
                thumb = poster
            clearart = meta.get("clearart")
            clearlogo = meta.get("clearlogo")
            return (poster, thumb, clearart, clearlogo, meta)

        return (control.addonPoster(), control.addonPoster(), None, None, {"title": self.name})

    def keepPlaybackAlive(self):
        pname = "%s.player.overlay" % control.addonInfo("id")
        control.window.clearProperty(pname)
        monitor = control.get_monitor()

        if self.content == "movie":
            overlay = playcount.getMovieOverlay(
                playcount.getMovieIndicators(), self.imdb
            )
        elif self.content == "episode":
            overlay = playcount.getEpisodeOverlay(
                playcount.getTVShowIndicators(),
                self.imdb,
                self.tvdb,
                self.season,
                self.episode,
            )
        else:
            overlay = "6"

        for _ in range(120):
            if monitor.abortRequested():
                return
            if self.isPlayingVideo():
                break
            if monitor.waitForAbort(1.0):
                return

        if not self.isPlayingVideo():
            return

        while self.isPlayingVideo() and not monitor.abortRequested():
            try:
                self.totalTime = self.getTotalTime()
                self.currentTime = self.getTime()

                if overlay != "7" and self.totalTime > 0:
                    watcher = (self.currentTime / self.totalTime) >= 0.9
                    prop = control.window.getProperty(pname)
                    if watcher and prop != "7":
                        control.window.setProperty(pname, "7")
                        if self.content == "movie":
                            playcount.markMovieDuringPlayback(self.imdb, "7")
                        elif self.content == "episode":
                            playcount.markEpisodeDuringPlayback(
                                self.imdb, self.tvdb, self.season, self.episode, "7"
                            )
            except Exception:
                pass
            if monitor.waitForAbort(2.0):
                break

        control.window.clearProperty(pname)

    def _apply_start_hooks(self):
        if self._av_started_handled:
            return
        self._av_started_handled = True
        try:
            control.idle()
            if self.offset and str(self.offset) != "0" and self.isPlayingVideo():
                try:
                    self.seekTime(float(self.offset))
                except Exception:
                    pass
            if self.subs:
                subtitles().set_subs_from_dict(self.subs)
        except Exception as exc:
            log_utils.log("player._apply_start_hooks error: %s" % exc, log_utils.LOGDEBUG)

    def onAVStarted(self):
        self._apply_start_hooks()

    def onPlayBackStarted(self):
        # Fallback for Kodi setups where onAVStarted may not trigger on certain streams
        monitor = control.get_monitor()
        for _ in range(30):
            if self._av_started_handled or monitor.abortRequested():
                return
            if self.isPlayingVideo():
                self._apply_start_hooks()
                return
            if monitor.waitForAbort(0.1):
                return

    def onPlayBackStopped(self):
        bookmarks().reset(self.currentTime, self.totalTime, self.name, self.year)
        progress().update(
            self.imdb,
            self.tvdb,
            self.season,
            self.episode,
            self.currentTime,
            self.totalTime,
        )
        if control.setting("crefresh") == "true":
            control.execute("Container.Refresh")
        subtitles().delete_local_subtitles()

    def onPlayBackError(self):
        subtitles().delete_local_subtitles()
        return super().onPlayBackError()

    def onPlayBackEnded(self):
        self.onPlayBackStopped()


class subtitles:
    @staticmethod
    def _decode_subtitle_bytes(raw_bytes):
        if isinstance(raw_bytes, str):
            return raw_bytes
        for enc in ("utf-8-sig", "utf-8", "cp1250", "iso-8859-2", "cp1252"):
            try:
                return raw_bytes.decode(enc)
            except UnicodeDecodeError:
                continue
        return raw_bytes.decode("utf-8", errors="replace")

    @staticmethod
    def _detect_ext(url_base, content_text):
        lower = url_base.lower().split("?", 1)[0]
        for ext in (".vtt", ".ass", ".ssa", ".sub", ".srt"):
            if lower.endswith(ext):
                return ext
        if content_text.lstrip().startswith("WEBVTT"):
            return ".vtt"
        return ".srt"

    def delete_local_subtitles(self):
        try:
            subtitle_path = control.transPath("special://temp/kinoflux/")
            if control.existsFile(subtitle_path):
                for fname in control.listDir(subtitle_path)[1]:
                    control.deleteFile(os.path.join(subtitle_path, fname))
        except Exception:
            pass

    def set_subs_from_dict(self, subs):
        try:
            if not subs or not isinstance(subs, dict):
                return
            subtitle_path = control.transPath("special://temp/kinoflux/")
            if not control.existsFile(subtitle_path):
                control.makeFile(subtitle_path)
            for index, (language, url) in enumerate(subs.items()):
                if not url:
                    continue
                try:
                    lang_code = xbmc.convertLanguage(str(language), xbmc.ISO_639_1) or ""
                except Exception:
                    lang_code = ""
                if not lang_code:
                    lang_code = "und"

                if "|" in url:
                    base_url, header_str = url.split("|", 1)
                    req_headers = _parse_pipe_headers(header_str)
                else:
                    base_url, req_headers = url, None

                raw = client.request(
                    base_url,
                    headers=req_headers or None,
                    output="bytes",
                    timeout="15",
                )
                if not raw:
                    continue

                text = self._decode_subtitle_bytes(raw)
                ext = self._detect_ext(base_url, text)
                subtitle_file = os.path.join(
                    subtitle_path, "TemporarySubs.%d.%s%s" % (index, lang_code, ext)
                )
                fh = control.openFile(subtitle_file, "w")
                try:
                    fh.write(text.encode("utf-8"))
                finally:
                    fh.close()
                control.player.setSubtitles(subtitle_file)
        except Exception as exc:
            log_utils.log("subtitles.set_subs_from_dict error: %s" % exc, log_utils.LOGDEBUG)


class bookmarks:
    @staticmethod
    def _make_id(name, year):
        h = hashlib.md5()
        h.update(str(name or "").encode("utf-8"))
        h.update(str(year or "0").encode("utf-8"))
        return h.hexdigest()

    def get(self, name, year="0"):
        dbcon = None
        try:
            if control.setting("bookmarks") != "true":
                return "0"
            if not os.path.isfile(control.bookmarksFile):
                return "0"

            idFile = self._make_id(name, year)
            dbcon = db_utils.connect(control.bookmarksFile)
            dbcur = dbcon.cursor()
            dbcur.execute("SELECT timeInSeconds FROM bookmark WHERE idFile = ?", (idFile,))
            match = dbcur.fetchone()
            if not match:
                return "0"

            offset = str(match[0])
            if not offset or offset == "0":
                return "0"

            minutes, seconds = divmod(float(offset), 60)
            hours, minutes = divmod(minutes, 60)
            label = control.lang(32502) % ("%02d:%02d:%02d" % (hours, minutes, seconds))

            try:
                choice = control.dialog.contextmenu([label, control.lang(32501)])
                if choice == 1:
                    return "0"
                return offset
            except Exception:
                yes = control.yesnoDialog(
                    label,
                    "",
                    "",
                    str(name),
                    control.lang(32503),
                    control.lang(32501),
                )
                return "0" if yes else offset
        except Exception:
            return "0"
        finally:
            if dbcon:
                try:
                    dbcon.close()
                except Exception:
                    pass

    def reset(self, currentTime, totalTime, name, year="0"):
        if control.setting("bookmarks") != "true":
            return
        dbcon = None
        try:
            ok = (
                totalTime > 0
                and int(currentTime) > 180
                and (currentTime / totalTime) <= 0.92
            )
            idFile = self._make_id(name, year)

            with db_utils.get_lock(control.bookmarksFile):
                dbcon = db_utils.connect(control.bookmarksFile)
                dbcur = dbcon.cursor()
                dbcur.execute(
                    "CREATE TABLE IF NOT EXISTS bookmark ("
                    "idFile TEXT PRIMARY KEY, "
                    "timeInSeconds TEXT"
                    ");"
                )
                if ok:
                    dbcur.execute(
                        "INSERT OR REPLACE INTO bookmark (idFile, timeInSeconds) VALUES (?, ?)",
                        (idFile, str(currentTime)),
                    )
                else:
                    dbcur.execute("DELETE FROM bookmark WHERE idFile = ?", (idFile,))
                dbcon.commit()
        except Exception:
            pass
        finally:
            if dbcon:
                try:
                    dbcon.close()
                except Exception:
                    pass


class progress:
    @staticmethod
    def _ensure_table(dbcur):
        dbcur.execute(
            "CREATE TABLE IF NOT EXISTS progress ("
            "imdb TEXT, "
            "tvdb TEXT, "
            "season TEXT, "
            "episode TEXT, "
            "lastAccessed INTEGER"
            ");"
        )
        dbcur.execute(
            "CREATE INDEX IF NOT EXISTS idx_progress_ids "
            "ON progress(imdb, tvdb, season, episode)"
        )
        dbcur.execute(
            "CREATE INDEX IF NOT EXISTS idx_progress_last "
            "ON progress(lastAccessed DESC)"
        )

    def list(self, is_series=False):
        if control.setting("progress") != "true":
            return []
        if not os.path.isfile(control.progressFile):
            return []
        dbcon = None
        try:
            dbcon = db_utils.connect(control.progressFile)
            dbcur = dbcon.cursor()
            if is_series:
                dbcur.execute(
                    "SELECT imdb, tvdb, season, episode FROM progress "
                    "WHERE season IS NOT NULL AND episode IS NOT NULL "
                    "ORDER BY lastAccessed DESC;"
                )
            else:
                dbcur.execute(
                    "SELECT imdb, tvdb, season, episode FROM progress "
                    "WHERE season IS NULL OR episode IS NULL "
                    "ORDER BY lastAccessed DESC;"
                )
            return dbcur.fetchall()
        except Exception:
            return []
        finally:
            if dbcon:
                try:
                    dbcon.close()
                except Exception:
                    pass

    def update(self, imdb, tvdb, season, episode, current_time, total_time):
        if control.setting("progress") != "true":
            return
        imdb_val = str(imdb or "0")
        tvdb_val = str(tvdb or "0")
        if imdb_val == "0" and tvdb_val == "0":
            return
        dbcon = None
        try:
            ok = (
                total_time > 0
                and int(current_time) > 180
                and (current_time / total_time) <= 0.92
            )
            with db_utils.get_lock(control.progressFile):
                dbcon = db_utils.connect(control.progressFile)
                dbcur = dbcon.cursor()
                self._ensure_table(dbcur)
                if ok:
                    dbcur.execute(
                        "UPDATE progress SET lastAccessed = ? "
                        "WHERE imdb = ? AND tvdb = ? "
                        "AND ifnull(season, 'NULLVALUE') = ifnull(?, 'NULLVALUE') "
                        "AND ifnull(episode, 'NULLVALUE') = ifnull(?, 'NULLVALUE')",
                        (int(time()), imdb_val, tvdb_val, season, episode),
                    )
                    if dbcur.rowcount == 0:
                        dbcur.execute(
                            "INSERT INTO progress (imdb, tvdb, season, episode, lastAccessed) "
                            "VALUES (?, ?, ?, ?, ?)",
                            (imdb_val, tvdb_val, season, episode, int(time())),
                        )
                else:
                    dbcur.execute(
                        "DELETE FROM progress WHERE imdb = ? AND tvdb = ? "
                        "AND ifnull(season, 'NULLVALUE') = ifnull(?, 'NULLVALUE') "
                        "AND ifnull(episode, 'NULLVALUE') = ifnull(?, 'NULLVALUE')",
                        (imdb_val, tvdb_val, season, episode),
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

    def clear(self):
        if not os.path.isfile(control.progressFile):
            return
        dbcon = None
        try:
            with db_utils.get_lock(control.progressFile):
                dbcon = db_utils.connect(control.progressFile)
                dbcur = dbcon.cursor()
                dbcur.execute("DELETE FROM progress")
                dbcon.commit()
        except Exception:
            pass
        finally:
            if dbcon:
                try:
                    dbcon.close()
                except Exception:
                    pass

    def remove(self, imdb, tvdb, season, episode):
        if control.setting("progress") != "true":
            return
        if not os.path.isfile(control.progressFile):
            return
        dbcon = None
        try:
            with db_utils.get_lock(control.progressFile):
                dbcon = db_utils.connect(control.progressFile)
                dbcur = dbcon.cursor()
                if season and episode:
                    if imdb and str(imdb) != "0":
                        dbcur.execute(
                            "DELETE FROM progress WHERE imdb = ? AND season = ? AND episode = ?",
                            (str(imdb), str(season), str(episode)),
                        )
                    elif tvdb and str(tvdb) != "0":
                        dbcur.execute(
                            "DELETE FROM progress WHERE tvdb = ? AND season = ? AND episode = ?",
                            (str(tvdb), str(season), str(episode)),
                        )
                else:
                    if imdb and str(imdb) != "0":
                        dbcur.execute("DELETE FROM progress WHERE imdb = ?", (str(imdb),))
                    elif tvdb and str(tvdb) != "0":
                        dbcur.execute("DELETE FROM progress WHERE tvdb = ?", (str(tvdb),))
                dbcon.commit()
        except Exception:
            pass
        finally:
            if dbcon:
                try:
                    dbcon.close()
                except Exception:
                    pass
