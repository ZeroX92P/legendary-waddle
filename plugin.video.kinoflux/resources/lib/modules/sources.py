# -*- coding: utf-8 -*-

"""
KinoFlux — Source Scraping, Filtering & Resolution Engine (Kodi 19–22)
"""

import ast
import datetime
import json
import random
import re
import sys
import threading
import time
import urllib.parse
from functools import reduce

from resources.lib.modules import (
    cache,
    cleantitle,
    client,
    control,
    db_utils,
    log_utils,
    source_utils,
    thetvdb,
    tmdb,
    trakt,
    workers,
)

try:
    import resolveurl
except Exception:
    resolveurl = None

_SLOW_STRIKES_PROP = "plugin.video.kinoflux.slow_strikes"
_SLOW_STRIKES_THRESHOLD = 2
_SLOW_STRIKES_LOCK = threading.Lock()
_HOSTDICT_CACHE = None
_HOSTDICT_LOCK = threading.Lock()

_VALID_QUALITIES = frozenset(("4K", "1440p", "1080p", "720p", "SD", "SCR", "CAM"))


def _parse_pipe_headers(header_str):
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


def _cached_host_dict():
    """Build and cache ResolveURL host domains once per interpreter."""
    global _HOSTDICT_CACHE
    if _HOSTDICT_CACHE is not None:
        return list(_HOSTDICT_CACHE)
    if resolveurl is None:
        return []
    with _HOSTDICT_LOCK:
        if _HOSTDICT_CACHE is not None:
            return list(_HOSTDICT_CACHE)
        try:
            resolvers = resolveurl.relevant_resolvers(
                order_matters=True, include_external=True
            )
            domains = [i.domains for i in resolvers if "*" not in i.domains]
            flat = (
                [i.lower() for i in reduce(lambda x, y: x + y, domains)]
                if domains
                else []
            )
            host_dict = list(dict.fromkeys(flat))
            if host_dict:
                _HOSTDICT_CACHE = host_dict
            return list(host_dict)
        except Exception:
            return []


def _loads_cached(raw):
    if not isinstance(raw, str):
        return raw
    try:
        return json.loads(raw)
    except Exception:
        return ast.literal_eval(raw)


def _dumps_cached(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def _parse_added_epoch(raw_added):
    """Parse stored Unix epoch (int/float string) or legacy 'YYYY-MM-DD HH:MM'."""
    if raw_added is None:
        return 0
    s = str(raw_added).strip()
    if s.isdigit():
        val = int(s)
        if val > 1000000000:
            return val
    try:
        dt = datetime.datetime.strptime(s, "%Y-%m-%d %H:%M")
        return int(dt.timestamp())
    except Exception:
        return 0


def _get_slow_strikes():
    with _SLOW_STRIKES_LOCK:
        try:
            raw = control.window.getProperty(_SLOW_STRIKES_PROP)
            if not raw:
                return {}
            data = json.loads(raw)
            return data if isinstance(data, dict) else {}
        except Exception as e:
            log_utils.log(
                "[Sources] _get_slow_strikes error: %s" % e, log_utils.LOGWARNING
            )
            return {}


def _save_slow_strikes(strikes):
    with _SLOW_STRIKES_LOCK:
        try:
            cleaned = {k: int(v) for k, v in strikes.items() if int(v) > 0}
            if cleaned:
                control.window.setProperty(_SLOW_STRIKES_PROP, json.dumps(cleaned))
            else:
                control.window.clearProperty(_SLOW_STRIKES_PROP)
        except Exception as e:
            log_utils.log(
                "[Sources] _save_slow_strikes error: %s" % e, log_utils.LOGWARNING
            )


def _clear_slow_strikes():
    with _SLOW_STRIKES_LOCK:
        try:
            control.window.clearProperty(_SLOW_STRIKES_PROP)
        except Exception as e:
            log_utils.log(
                "[Sources] _clear_slow_strikes error: %s" % e, log_utils.LOGWARNING
            )


class sources:
    def __init__(self):
        self.getConstants()
        self.sources = []
        self._sources_lock = threading.Lock()
        self.url = None
        self.selectedSource = None

    def _fail_playable_handle(self, arg_handle):
        if arg_handle >= 0 and not control.is_plugin_container():
            try:
                control.resolve(arg_handle, False, control.item(offscreen=True))
            except Exception:
                pass

    def play(
        self,
        title,
        year,
        imdb,
        tvdb,
        season,
        episode,
        tvshowtitle,
        premiered,
        meta,
        select,
    ):
        try:
            _arg_handle = int(sys.argv[1]) if len(sys.argv) > 1 else -1
        except Exception:
            _arg_handle = -1

        try:
            url = None
            items = self.getSources(
                title, year, imdb, tvdb, season, episode, tvshowtitle, premiered
            )

            select = control.setting("hosts.mode") if select is None else select
            title = tvshowtitle if tvshowtitle is not None else title

            if select == "1" and not control.is_plugin_container():
                folder = (control.infoLabel("Container.FolderPath") or "").lower()
                lipath = (
                    control.infoLabel("ListItem.FileNameAndPath")
                    or control.infoLabel("ListItem.FilenameAndPath")
                    or ""
                ).lower()
                is_library = (
                    folder.startswith(("videodb://", "library://"))
                    or ".strm" in folder
                    or lipath.endswith(".strm")
                )
                is_widget = bool(
                    control.condVisibility("Window.IsActive(home)")
                    or _arg_handle >= 0
                )
                if is_library or is_widget:
                    select = "2"

            if control.window.getProperty("PseudoTVRunning") == "True":
                direct_url = self.sourcesDirect(items)
                if direct_url and direct_url != "close://":
                    raw_path = (
                        direct_url.get("url", "")
                        if isinstance(direct_url, dict)
                        else str(direct_url)
                    )
                    return control.resolve(
                        _arg_handle,
                        True,
                        control.item(path=raw_path, offscreen=True),
                    )
                return self._fail_playable_handle(_arg_handle)

            if items:
                if select == "1":
                    control.window.clearProperty(self.itemProperty)
                    control.window.setProperty(self.itemProperty, json.dumps(items))

                    control.window.clearProperty(self.metaProperty)
                    control.window.setProperty(
                        self.metaProperty,
                        meta if isinstance(meta, str) else json.dumps(meta or {}),
                    )

                    control.sleep(150)

                    return control.execute(
                        "Container.Update(%s?action=addItem&title=%s)"
                        % (sys.argv[0], urllib.parse.quote_plus(str(title or "")))
                    )
                elif select == "0":
                    url = self.sourcesDialog(items)
                else:
                    url = self.sourcesDirect(items)

            if url == "close://":
                return self._fail_playable_handle(_arg_handle)

            if not url:
                self._fail_playable_handle(_arg_handle)
                return self.errorForSources()

            if isinstance(meta, str):
                try:
                    meta = json.loads(meta)
                except Exception:
                    meta = {}

            from resources.lib.modules.player import player

            player().run(title, year, season, episode, imdb, tvdb, url, meta)
        except Exception as exc:
            log_utils.log("sources.play error: %s" % exc, log_utils.LOGWARNING)
            self._fail_playable_handle(_arg_handle)

    def addItem(self, title):
        control.playlist.clear()

        sysaddon = sys.argv[0]
        syshandle = int(sys.argv[1]) if len(sys.argv) > 1 else -1

        try:
            raw_items = control.window.getProperty(self.itemProperty)
            items = json.loads(raw_items) if raw_items else []
        except Exception:
            items = []

        if not items:
            control.idle()
            if syshandle >= 0:
                control.directory(syshandle, succeeded=False, cacheToDisc=False)
            return

        try:
            raw_meta = control.window.getProperty(self.metaProperty)
            meta = json.loads(raw_meta) if raw_meta else {}
        except Exception:
            meta = {}
        if not isinstance(meta, dict):
            meta = {}

        systitle = urllib.parse.quote_plus(str(title or ""))

        poster = meta.get("poster3") or "0"
        if poster == "0":
            poster = meta.get("poster") or "0"
        fanart = meta.get("fanart2") or "0"
        if fanart == "0":
            fanart = meta.get("fanart") or "0"
        thumb = meta.get("thumb") or "0"
        if thumb == "0":
            thumb = poster
        if thumb == "0":
            thumb = fanart
        banner = meta.get("banner") or "0"
        if banner == "0":
            banner = poster

        if poster == "0":
            poster = control.addonPoster()
        if banner == "0":
            banner = control.addonBanner()
        if control.setting("fanart") != "true":
            fanart = "0"
        if fanart == "0":
            fanart = control.addonFanart()
        if thumb == "0":
            thumb = fanart

        unique_ids = {
            k: str(meta[k])
            for k in ("imdb", "tmdb", "tvdb")
            if meta.get(k) and str(meta[k]) != "0"
        }

        for src in items:
            try:
                label = src["label"]
                syssource = urllib.parse.quote_plus(json.dumps([src]))
                sysurl = "%s?action=playItem&title=%s&source=%s" % (
                    sysaddon,
                    systitle,
                    syssource,
                )

                list_item = control.item(label=label, offscreen=True)
                art_dict = {
                    "icon": thumb,
                    "thumb": thumb,
                    "poster": poster,
                    "banner": banner,
                    "fanart": fanart,
                    "landscape": fanart,
                }
                if meta.get("clearlogo") and str(meta.get("clearlogo")) != "0":
                    art_dict["clearlogo"] = meta["clearlogo"]
                list_item.setArt(art_dict)
                control.set_info(list_item, meta, setUniqueIDs=unique_ids or None)

                control.addItem(
                    handle=syshandle, url=sysurl, listitem=list_item, isFolder=False
                )
            except Exception:
                continue

        control.content(syshandle, "files")
        control.directory(syshandle, cacheToDisc=True)

    def _resolve_with_timeout(self, item, progressDialog, progress_pct, cap_offset=0):
        """Resolve a single source in a daemon thread with per-call result isolation (no self.url race)."""
        holder = {"url": None}

        def _worker():
            holder["url"] = self.sourcesResolve(item)

        w = workers.Thread(_worker)
        w.start()

        try:
            progressDialog.update(progress_pct, str(item["label"]))
        except Exception:
            pass

        monitor = control.get_monitor()
        had_prompt = False
        max_ticks = 30 + cap_offset

        for x in range(3600):
            if monitor.abortRequested():
                return "abort", True
            try:
                if hasattr(progressDialog, "iscanceled") and progressDialog.iscanceled():
                    return "cancel", False
            except Exception:
                pass

            prompt_open = bool(
                control.condVisibility("Window.IsActive(virtualkeyboard)")
                or control.condVisibility("Window.IsActive(yesnoDialog)")
            )
            if prompt_open:
                had_prompt = True

            if (not w.is_alive() or x > max_ticks) and not prompt_open:
                break
            if monitor.waitForAbort(0.5):
                return "abort", True

        if had_prompt and w.is_alive():
            for _ in range(30):
                if monitor.abortRequested():
                    return "abort", True
                try:
                    if hasattr(progressDialog, "iscanceled") and progressDialog.iscanceled():
                        return "cancel", False
                except Exception:
                    pass
                if not w.is_alive():
                    break
                if monitor.waitForAbort(0.5):
                    return "abort", True

        return holder["url"], w.is_alive()

    def playItem(self, title, source):
        progressDialog = None
        try:
            raw_meta = control.window.getProperty(self.metaProperty)
            meta = json.loads(raw_meta) if raw_meta else {}
            if not isinstance(meta, dict):
                meta = {}

            year = meta.get("year")
            season = meta.get("season")
            episode = meta.get("episode")
            imdb = meta.get("imdb")
            tvdb = meta.get("tvdb")

            next_items = []
            prev_items = []
            seen_paths = set()

            for step_range, target in ((range(1, 200), next_items), (range(-1, -200, -1), prev_items)):
                for idx in step_range:
                    u = control.infoLabel("ListItem(%d).FolderPath" % idx)
                    if not u or u in seen_paths:
                        break
                    seen_paths.add(u)
                    try:
                        qs = dict(urllib.parse.parse_qsl(urllib.parse.urlparse(u).query))
                        if "source" in qs:
                            target.append(json.loads(qs["source"])[0])
                    except Exception:
                        break

            items = json.loads(source)
            items = (items + next_items + prev_items)[:40]

            header = control.addonInfo("name")
            progressDialog = (
                control.new_progress_dialog()
                if control.setting("progress.dialog") == "0"
                else control.new_progress_dialog_bg()
            )
            progressDialog.create(header, "")
            progressDialog.update(0)

            block = None
            canceled = False
            resolved_url = None

            for i, candidate in enumerate(items):
                if candidate.get("source") == block:
                    continue
                pct = int((100.0 / max(1, len(items))) * i)
                cap_offset = 120 if candidate.get("source") in self.hostcapDict else 0
                result, still_alive = self._resolve_with_timeout(
                    candidate, progressDialog, pct, cap_offset=cap_offset
                )
                if result == "abort":
                    return None
                if result == "cancel":
                    canceled = True
                    break
                if still_alive:
                    block = candidate.get("source")
                if result:
                    resolved_url = result
                    break

            try:
                progressDialog.close()
            except Exception:
                pass
            progressDialog = None

            if canceled:
                return None

            if not resolved_url:
                self.errorForSources()
                return None

            control.sleep(150)
            control.execute("Dialog.Close(virtualkeyboard)")
            control.execute("Dialog.Close(yesnoDialog)")

            from resources.lib.modules.player import player

            player().run(title, year, season, episode, imdb, tvdb, resolved_url, meta)
            return resolved_url
        except Exception as exc:
            log_utils.log("sources.playItem error: %s" % exc, log_utils.LOGWARNING)
            return None
        finally:
            if progressDialog is not None:
                try:
                    progressDialog.close()
                except Exception:
                    pass

    def getSources(
        self,
        title,
        year,
        imdb,
        tvdb,
        season,
        episode,
        tvshowtitle,
        premiered,
        quality="HD",
        timeout=40,
    ):
        progressDialog = (
            control.new_progress_dialog()
            if control.setting("progress.dialog") == "0"
            else control.new_progress_dialog_bg()
        )
        progressDialog.create(control.addonInfo("name"), "")
        progressDialog.update(0)

        try:
            self.prepareSources()
            sourceDict = list(self.sourceDict)
            progressDialog.update(0, control.lang(32600))

            content = "movie" if tvshowtitle is None else "episode"
            if content == "movie":
                sourceDict = [
                    (i[0], i[1], getattr(i[1], "movie", None)) for i in sourceDict
                ]
            else:
                sourceDict = [
                    (i[0], i[1], getattr(i[1], "tvshow", None)) for i in sourceDict
                ]

            if any(getattr(i[1], "genre_filter", None) for i in sourceDict):
                if content == "movie":
                    genres = (
                        trakt.getGenre("movie", "imdb", imdb)
                        if trakt.hasApiKey()
                        else tmdb.movie_genres(imdb)
                    ) or []
                else:
                    genres = (
                        trakt.getGenre("show", "tvdb", tvdb)
                        if trakt.hasApiKey()
                        else tmdb.tv_genres_by_tvdb(tvdb)
                    ) or []
                sourceDict = [
                    (i[0], i[1], i[2])
                    for i in sourceDict
                    if not getattr(i[1], "genre_filter", None)
                    or any(x in i[1].genre_filter for x in genres)
                ]

            sourceDict = [(i[0], i[1]) for i in sourceDict if i[2] is not None]

            language = self.getLanguage()
            sourceDict = [
                (i[0], i[1])
                for i in sourceDict
                if any(x in getattr(i[1], "language", ["hu"]) for x in language)
            ]

            filtered_enabled = []
            for name, prov in sourceDict:
                try:
                    if control.setting("provider." + name) != "false":
                        filtered_enabled.append((name, prov, getattr(prov, "priority", 1)))
                except Exception:
                    filtered_enabled.append((name, prov, getattr(prov, "priority", 1)))
            sourceDict = filtered_enabled

            strikes = _get_slow_strikes()
            if strikes and sourceDict:
                active_sources = [
                    i
                    for i in sourceDict
                    if strikes.get(i[0], 0) < _SLOW_STRIKES_THRESHOLD
                ]
                skipped_sources = [
                    i[0]
                    for i in sourceDict
                    if strikes.get(i[0], 0) >= _SLOW_STRIKES_THRESHOLD
                ]
                if active_sources:
                    if skipped_sources:
                        log_utils.log(
                            "[Sources] Skipping slow scrapers (%d strikes+): %s"
                            % (_SLOW_STRIKES_THRESHOLD, ", ".join(skipped_sources)),
                            log_utils.LOGINFO,
                        )
                    sourceDict = active_sources
                else:
                    _clear_slow_strikes()

            if sourceDict:
                _ = self.hostDict

            random.shuffle(sourceDict)
            sourceDict = sorted(sourceDict, key=lambda i: i[2])

            threads = []
            if content == "movie":
                title = self.getTitle(title)
                localtitle = self.getLocalTitle(title, imdb, tvdb, content)
                aliases = self.getAliasTitles(imdb, localtitle, content)
                for i in sourceDict:
                    threads.append(
                        workers.Thread(
                            self.getMovieSource,
                            title,
                            localtitle,
                            aliases,
                            year,
                            imdb,
                            i[0],
                            i[1],
                        )
                    )
            else:
                tvshowtitle = self.getTitle(tvshowtitle)
                localtvshowtitle = self.getLocalTitle(tvshowtitle, imdb, tvdb, content)
                aliases = self.getAliasTitles(imdb, localtvshowtitle, content, tvdb=tvdb)
                for i in sourceDict:
                    threads.append(
                        workers.Thread(
                            self.getEpisodeSource,
                            title,
                            year,
                            imdb,
                            tvdb,
                            season,
                            episode,
                            tvshowtitle,
                            localtvshowtitle,
                            aliases,
                            premiered,
                            i[0],
                            i[1],
                        )
                    )

            self._scrape_stats = {}
            self._scrape_start = time.monotonic()

            zipped = [i[0] + (i[1],) for i in zip(sourceDict, threads)]
            thread_sources = [(i[3].name, i[0], i[3]) for i in zipped]
            mainsourceDict = {i[3].name for i in zipped if i[2] == 0}
            sourcelabelDict = {i[3].name: i[0].upper() for i in zipped}

            for th in threads:
                th.start()

            string3 = control.lang(32406)
            string4 = control.lang(32601)

            try:
                timeout = int(control.setting("scrapers.timeout.1") or timeout)
            except Exception:
                pass

            quality_setting = control.setting("hosts.quality") or "0"
            total_format = "[COLOR %s][B]%s[/B][/COLOR]"
            pdiag_format = " 4K: %s | 1080p: %s | 720p: %s | SD: %s | %s: %s".split("|")

            monitor = control.get_monitor()
            user_canceled = False
            timed_out = False
            line1 = ""

            for i in range(0, 4 * timeout):
                if monitor.abortRequested():
                    user_canceled = True
                    break
                try:
                    if hasattr(progressDialog, "iscanceled") and progressDialog.iscanceled():
                        user_canceled = True
                        break
                except Exception:
                    pass

                # Single-pass thread-safe quality count
                with self._sources_lock:
                    snap = list(self.sources)

                c_4k = c_1080 = c_720 = c_sd = 0
                for e in snap:
                    if e.get("debridonly"):
                        continue
                    q = e.get("quality", "SD")
                    if q == "4K" and quality_setting == "0":
                        c_4k += 1
                    elif q == "1440p" and quality_setting in ("0", "1"):
                        c_1080 += 1
                    elif q == "1080p" and quality_setting in ("0", "1", "2"):
                        c_1080 += 1
                    elif q in ("720p", "HD") and quality_setting in ("0", "1", "2", "3"):
                        c_720 += 1
                    elif q == "SD":
                        c_sd += 1
                total = c_4k + c_1080 + c_720 + c_sd

                lbl_4k = total_format % ("FF38BDF8" if c_4k else "FF64748B", c_4k)
                lbl_1080 = total_format % ("FF38BDF8" if c_1080 else "FF64748B", c_1080)
                lbl_720 = total_format % ("FF7DD3FC" if c_720 else "FF64748B", c_720)
                lbl_sd = total_format % ("FF94A3B8" if c_sd else "FF64748B", c_sd)
                lbl_tot = total_format % ("FF38BDF8" if total else "FF64748B", total)

                if quality_setting == "0":
                    line1 = "|".join(pdiag_format) % (lbl_4k, lbl_1080, lbl_720, lbl_sd, string4, lbl_tot)
                elif quality_setting in ("1", "2"):
                    line1 = "|".join(pdiag_format[1:]) % (lbl_1080, lbl_720, lbl_sd, string4, lbl_tot)
                elif quality_setting == "3":
                    line1 = "|".join(pdiag_format[2:]) % (lbl_720, lbl_sd, string4, lbl_tot)
                else:
                    line1 = "|".join(pdiag_format[3:]) % (lbl_sd, string4, lbl_tot)

                alive_all = [sourcelabelDict[x.name] for x in threads if x.is_alive()]
                alive_main = [
                    sourcelabelDict[x.name]
                    for x in threads
                    if x.is_alive() and x.name in mainsourceDict
                ]

                if (i / 2.0) < timeout:
                    if not alive_all:
                        break
                    if i >= timeout and not alive_main and len(snap) >= 100 * len(alive_all):
                        break
                    line2 = (
                        string3 % str(len(alive_all))
                        if len(alive_all) > 6
                        else string3 % ", ".join(alive_all)
                    )
                    percent = int(100 * float(i) / (2 * timeout) + 0.5)
                    try:
                        progressDialog.update(max(1, min(99, percent)), "%s[CR]%s" % (line1, line2))
                    except Exception:
                        pass
                else:
                    timed_out = True
                    if not alive_main:
                        break
                    line2 = (
                        "Waiting for: %s" % str(len(alive_main))
                        if len(alive_main) > 6
                        else "Waiting for: %s" % ", ".join(alive_main)
                    )
                    percent = int(100 * float(i) / (2 * timeout) + 0.5) % 100
                    try:
                        progressDialog.update(max(1, percent), "%s[CR]%s" % (line1, line2))
                    except Exception:
                        pass

                if monitor.waitForAbort(0.5):
                    user_canceled = True
                    break
        finally:
            try:
                progressDialog.close()
            except Exception:
                pass

        try:
            self._update_slow_strikes(
                thread_sources,
                timeout=timeout,
                timed_out=timed_out and not user_canceled,
                user_canceled=user_canceled,
            )
        except Exception as e:
            log_utils.log(
                "[Sources] _update_slow_strikes error: %s" % e, log_utils.LOGWARNING
            )

        self.sourcesFilter()
        return self.sources

    def _update_slow_strikes(
        self, thread_sources, timeout=40, timed_out=False, user_canceled=False
    ):
        if user_canceled or not thread_sources:
            return
        strikes = _get_slow_strikes()
        stats = getattr(self, "_scrape_stats", {}) or {}
        slow_sec = min(20.0, max(12.0, float(timeout) * 0.5))
        changed = False
        for _, src_name, th in thread_sources:
            if th.is_alive():
                if timed_out:
                    strikes[src_name] = strikes.get(src_name, 0) + 1
                    changed = True
                    log_utils.log(
                        "[Sources] Slow/dead scraper strike %s (%d/%d, >%ss timeout)"
                        % (src_name, strikes[src_name], _SLOW_STRIKES_THRESHOLD, timeout),
                        log_utils.LOGINFO,
                    )
                continue

            elapsed, found, failed = stats.get(src_name, (0.0, 0, False))
            if found == 0 and elapsed >= slow_sec:
                strikes[src_name] = strikes.get(src_name, 0) + 1
                changed = True
                log_utils.log(
                    "[Sources] Slow/dead scraper strike %s (%d/%d, %.1fs, 0 sources)"
                    % (src_name, strikes[src_name], _SLOW_STRIKES_THRESHOLD, elapsed),
                    log_utils.LOGINFO,
                )
            elif not failed and strikes.get(src_name, 0) != 0 and (found > 0 or elapsed < slow_sec):
                strikes.pop(src_name, None)
                changed = True
        if changed:
            _save_slow_strikes(strikes)

    def prepareSources(self):
        dbcon = None
        try:
            control.makeFile(control.dataPath)
            self.sourceFile = control.providercacheFile
            with db_utils.get_lock(self.sourceFile):
                dbcon = db_utils.connect(self.sourceFile)
                dbcur = dbcon.cursor()
                dbcur.execute(
                    "CREATE TABLE IF NOT EXISTS rel_url ("
                    "source TEXT, "
                    "imdb_id TEXT, "
                    "season TEXT, "
                    "episode TEXT, "
                    "rel_url TEXT, "
                    "UNIQUE(source, imdb_id, season, episode)"
                    ");"
                )
                dbcur.execute(
                    "CREATE TABLE IF NOT EXISTS rel_src ("
                    "source TEXT, "
                    "imdb_id TEXT, "
                    "season TEXT, "
                    "episode TEXT, "
                    "hosts TEXT, "
                    "added TEXT, "
                    "UNIQUE(source, imdb_id, season, episode)"
                    ");"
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

    def _read_rel_src(self, source, imdb, season, episode, cache_ttl):
        if cache_ttl <= 0:
            return None
        dbcon = None
        try:
            dbcon = db_utils.connect(self.sourceFile)
            dbcur = dbcon.cursor()
            dbcur.execute(
                "SELECT hosts, added FROM rel_src "
                "WHERE source = ? AND imdb_id = ? AND season = ? AND episode = ?",
                (source, imdb, season, episode),
            )
            match = dbcur.fetchone()
            if not match:
                return None
            added_epoch = _parse_added_epoch(match[1])
            if added_epoch and (time.time() - added_epoch) < (cache_ttl * 60):
                return _loads_cached(match[0])
        except Exception:
            return None
        finally:
            if dbcon:
                try:
                    dbcon.close()
                except Exception:
                    pass
        return None

    def _read_rel_url(self, source, imdb, season, episode):
        dbcon = None
        try:
            dbcon = db_utils.connect(self.sourceFile)
            dbcur = dbcon.cursor()
            dbcur.execute(
                "SELECT rel_url FROM rel_url "
                "WHERE source = ? AND imdb_id = ? AND season = ? AND episode = ?",
                (source, imdb, season, episode),
            )
            row = dbcur.fetchone()
            if row:
                return _loads_cached(row[0])
        except Exception:
            return None
        finally:
            if dbcon:
                try:
                    dbcon.close()
                except Exception:
                    pass
        return None

    def _write_rel_url(self, source, imdb, season, episode, val):
        dbcon = None
        try:
            with db_utils.get_lock(self.sourceFile):
                dbcon = db_utils.connect(self.sourceFile)
                dbcon.execute(
                    "INSERT OR REPLACE INTO rel_url (source, imdb_id, season, episode, rel_url) "
                    "VALUES (?, ?, ?, ?, ?)",
                    (source, imdb, season, episode, _dumps_cached(val)),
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

    def _write_rel_src(self, source, imdb, season, episode, srcs):
        dbcon = None
        try:
            with db_utils.get_lock(self.sourceFile):
                dbcon = db_utils.connect(self.sourceFile)
                dbcon.execute(
                    "INSERT OR REPLACE INTO rel_src (source, imdb_id, season, episode, hosts, added) "
                    "VALUES (?, ?, ?, ?, ?, ?)",
                    (source, imdb, season, episode, _dumps_cached(srcs), str(int(time.time()))),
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

    def _clear_zero_imdb(self, source, season, episode):
        dbcon = None
        try:
            with db_utils.get_lock(self.sourceFile):
                dbcon = db_utils.connect(self.sourceFile)
                dbcon.execute(
                    "DELETE FROM rel_src WHERE source = ? AND imdb_id = '0' AND season = ? AND episode = ?",
                    (source, season, episode),
                )
                dbcon.execute(
                    "DELETE FROM rel_url WHERE source = ? AND imdb_id = '0' AND season = ? AND episode = ?",
                    (source, season, episode),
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

    def getMovieSource(self, title, localtitle, aliases, year, imdb, source, call):
        t0 = time.monotonic()
        found_count = 0
        failed = False
        imdb_key = str(imdb or "0")
        try:
            if imdb_key == "0":
                self._clear_zero_imdb(source, "", "")

            cache_ttl = getattr(call, "cache_ttl", 60)
            cached_srcs = self._read_rel_src(source, imdb_key, "", "", cache_ttl)
            if cached_srcs:
                found_count = len(cached_srcs)
                with self._sources_lock:
                    self.sources.extend(cached_srcs)
                return

            url = self._read_rel_url(source, imdb_key, "", "")
            if url is None:
                url = call.movie(imdb, title, localtitle, aliases, year)
                if url is not None and imdb_key != "0":
                    self._write_rel_url(source, imdb_key, "", "", url)

            if url is None:
                return

            srcs = call.sources(url, self.hostDict, self.hostprDict)
            if not srcs:
                return

            deduped = [
                json.loads(t)
                for t in {json.dumps(d, sort_keys=True) for d in srcs}
            ]
            for item in deduped:
                item["provider"] = source
            found_count = len(deduped)
            with self._sources_lock:
                self.sources.extend(deduped)
            if cache_ttl > 0 and imdb_key != "0":
                self._write_rel_src(source, imdb_key, "", "", deduped)
        except Exception as exc:
            failed = True
            log_utils.log("[Sources] %s movie error: %s" % (source, exc), log_utils.LOGDEBUG)
        finally:
            stats = getattr(self, "_scrape_stats", None)
            if stats is not None:
                stats[source] = (time.monotonic() - t0, found_count, failed)

    def getEpisodeSource(
        self,
        title,
        year,
        imdb,
        tvdb,
        season,
        episode,
        tvshowtitle,
        localtvshowtitle,
        aliases,
        premiered,
        source,
        call,
    ):
        t0 = time.monotonic()
        found_count = 0
        failed = False
        imdb_key = str(imdb or "0")
        s_key = str(season or "")
        e_key = str(episode or "")
        try:
            if imdb_key == "0":
                self._clear_zero_imdb(source, s_key, e_key)
                self._clear_zero_imdb(source, "", "")

            cache_ttl = getattr(call, "cache_ttl", 60)
            cached_srcs = self._read_rel_src(source, imdb_key, s_key, e_key, cache_ttl)
            if cached_srcs:
                found_count = len(cached_srcs)
                with self._sources_lock:
                    self.sources.extend(cached_srcs)
                return

            show_url = self._read_rel_url(source, imdb_key, "", "")
            if show_url is None:
                show_url = call.tvshow(
                    imdb, tvdb, tvshowtitle, localtvshowtitle, aliases, year
                )
                if show_url is not None and imdb_key != "0":
                    self._write_rel_url(source, imdb_key, "", "", show_url)

            if show_url is None:
                return

            ep_url = self._read_rel_url(source, imdb_key, s_key, e_key)
            if ep_url is None:
                ep_url = call.episode(
                    show_url, imdb, tvdb, title, premiered, season, episode
                )
                if ep_url is not None and imdb_key != "0":
                    self._write_rel_url(source, imdb_key, s_key, e_key, ep_url)

            if ep_url is None:
                return

            srcs = call.sources(ep_url, self.hostDict, self.hostprDict)
            if not srcs:
                return

            deduped = [
                json.loads(t)
                for t in {json.dumps(d, sort_keys=True) for d in srcs}
            ]
            for item in deduped:
                item["provider"] = source
            found_count = len(deduped)
            with self._sources_lock:
                self.sources.extend(deduped)
            if cache_ttl > 0 and imdb_key != "0":
                self._write_rel_src(source, imdb_key, s_key, e_key, deduped)
        except Exception as exc:
            failed = True
            log_utils.log("[Sources] %s episode error: %s" % (source, exc), log_utils.LOGWARNING)
        finally:
            stats = getattr(self, "_scrape_stats", None)
            if stats is not None:
                stats[source] = (time.monotonic() - t0, found_count, failed)

    def alterSources(self, url, meta):
        try:
            if control.setting("hosts.mode") == "2":
                url += "&select=1"
            else:
                url += "&select=2"
            control.execute("RunPlugin(%s)" % url)
        except Exception:
            pass

    def clearSources(self):
        try:
            control.idle()
            yes = control.yesnoDialog(control.lang(32407))
            if not yes:
                return
            cache.cache_clear_providers()
            _clear_slow_strikes()
            control.infoDialog(control.lang(32408), sound=True, icon="INFO")
        except Exception as exc:
            log_utils.log("sources.clearSources error: %s" % exc, log_utils.LOGWARNING)

    def sourcesFilter(self):
        provider_sort = control.setting("hosts.sort.provider") == "true"
        quality_limit = control.setting("hosts.quality") or "0"
        captcha_ok = (control.setting("hosts.captcha") or "true") == "true"
        hevc_ok = (control.setting("HEVC") or "true") == "true"
        extra_info = control.setting("sources.extrainfo") == "true"

        with self._sources_lock:
            items = list(self.sources)

        random.shuffle(items)
        if provider_sort:
            items.sort(key=lambda k: k.get("provider", ""))

        # Filter out debrid-only, premium-only, blocked, and (optionally) captcha hosters
        filtered = []
        for item in items:
            src_lower = str(item.get("source") or "").lower()
            if item.get("debridonly"):
                continue
            if src_lower in self.hostprDict:
                continue
            if src_lower in self.hostblockDict:
                continue
            if not captcha_ok and src_lower in self.hostcapDict:
                continue

            q = item.get("quality", "SD")
            if q == "HD":
                q = "720p"
            elif q not in _VALID_QUALITIES:
                q = source_utils.label_to_quality(q)

            if item.get("checkquality") and src_lower not in self.hosthqDict and q not in ("SD", "SCR", "CAM"):
                q = "SD"
            item["quality"] = q
            item["debrid"] = ""

            url_str = str(item.get("url") or "")
            file_type = source_utils.getFileType(url_str) if extra_info else ""
            if not hevc_ok:
                info_check = (str(item.get("info") or "") + " " + file_type + " " + url_str).lower()
                if any(k in info_check for k in ("hevc", "h265", "h.265", "x265")):
                    continue

            item["_file_type"] = file_type
            filtered.append(item)

        # Order: direct first within each quality tier
        allowed_by_setting = {
            "0": ("4K", "1440p", "1080p", "720p", "SD", "SCR", "CAM"),
            "1": ("1440p", "1080p", "720p", "SD", "SCR", "CAM"),
            "2": ("1080p", "720p", "SD", "SCR", "CAM"),
            "3": ("720p", "SD", "SCR", "CAM"),
        }.get(quality_limit, ("SD", "SCR", "CAM"))

        tier_order = {q: idx for idx, q in enumerate(allowed_by_setting)}
        filtered = [i for i in filtered if i["quality"] in tier_order]
        filtered.sort(
            key=lambda i: (
                tier_order[i["quality"]],
                0 if i.get("memberonly") else 1,
                0 if i.get("direct") else 1,
            )
        )

        langs = {i.get("language", "hu") for i in filtered}
        multi = len(langs) > 1
        if multi:
            filtered = [i for i in filtered if i.get("language") != "en"] + [
                i for i in filtered if i.get("language") == "en"
            ]

        filtered = filtered[:2000]

        for idx, item in enumerate(filtered, 1):
            t = item.pop("_file_type", "")
            p = str(item.get("provider", "")).upper()
            q = str(item.get("quality", "SD")).upper()
            s = str(item.get("source", "")).rsplit(".", 1)[0].upper()
            l = str(item.get("language", "hu")).upper()

            raw_info = str(item.get("info") or "")
            info_parts = [p_txt.strip() for p_txt in raw_info.split("|") if p_txt.strip() and p_txt.strip() != "0"]
            f = " · ".join("[I]%s[/I]" % part.upper() for part in info_parts)

            if q in ("4K", "2160P", "UHD"):
                q_tag = "[COLOR FF38BDF8][B]%s[/B][/COLOR]" % q
            elif q in ("1440P", "1080P", "FHD"):
                q_tag = "[COLOR FF7DD3FC][B]%s[/B][/COLOR]" % q
            elif q in ("720P", "HD"):
                q_tag = "[COLOR FFE2E8F0][B]%s[/B][/COLOR]" % q
            else:
                q_tag = "[COLOR FF94A3B8]%s[/COLOR]" % q

            t_upper = str(t or "").upper()
            if "SZINKRON" in t_upper or t_upper in ("HU", "HUN", "MAGYAR"):
                t_tag = "[COLOR FF34D399][B]%s[/B][/COLOR]" % t_upper
            elif t_upper:
                t_tag = "[COLOR FFCBD5E1]%s[/COLOR]" % t_upper
            else:
                t_tag = ""

            parts = [
                "[COLOR FF64748B]%02d[/COLOR]" % idx,
                "[B]%s[/B]" % p,
            ]
            if multi and l != "EN":
                parts.append("[COLOR FF94A3B8]%s[/COLOR]" % l)
            parts.append(q_tag)
            if t_tag:
                parts.append(t_tag)
            parts.append(s)
            if f:
                parts.append("[COLOR FF94A3B8]%s[/COLOR]" % f)

            label = "  |  ".join(x for x in parts if x)
            label = re.sub(r"\s+\|\s+\|\s+", "  |  ", label)
            item["label"] = label

        with self._sources_lock:
            self.sources = filtered
        return self.sources

    def sourcesResolve(self, item, info=False):
        try:
            is_sub_enabled = control.setting("subtitles.resolveurl") == "true"
            self.url = None

            url = item["url"]
            direct = bool(item.get("direct"))
            provider = item.get("provider")

            from resources.lib.sources import get_source

            call = get_source(provider)
            if call is None:
                matches = [i[1] for i in self.sourceDict if i[0] == provider]
                call = matches[0] if matches else None
            if call is None:
                return None

            url = call.resolve(url)
            if not url or "://" not in str(url):
                return None

            url = url[8:] if str(url).startswith("stack:") else url
            urls = []
            for part in str(url).split(" , "):
                resolved_part = part
                if not direct:
                    if resolveurl is None:
                        return None
                    try:
                        hmf = resolveurl.HostedMediaFile(
                            url=part,
                            include_disabled=True,
                            include_universal=False,
                            subs=is_sub_enabled,
                        )
                        if hmf.valid_url():
                            resolved_part = hmf.resolve()
                        else:
                            return None
                    except Exception as exc:
                        log_utils.log(
                            "[Sources] ResolveURL failed (%s): %s" % (provider, exc),
                            log_utils.LOGDEBUG,
                        )
                        return None
                if not resolved_part:
                    return None
                urls.append(resolved_part)

            if len(urls) > 1:
                str_urls = [u.get("url", "") if isinstance(u, dict) else str(u) for u in urls]
                url = "stack://" + " , ".join(str_urls)
            else:
                url = urls[0]

            if not url:
                return None

            only_url = url.get("url") if isinstance(url, dict) else str(url)
            if not only_url:
                return None

            ext = (
                only_url.split("?", 1)[0]
                .split("&", 1)[0]
                .split("|", 1)[0]
                .rsplit(".", 1)[-1]
                .replace("/", "")
                .lower()
            )
            if ext == "rar":
                return None

            req_headers = _parse_pipe_headers(only_url.rsplit("|", 1)[1]) if "|" in only_url else {}
            base_url = only_url.split("|", 1)[0]

            if only_url.startswith("http") and ".m3u8" in only_url.lower():
                check = client.request(
                    base_url, headers=req_headers or None, output="geturl", timeout="15"
                )
                if not check:
                    return None
            elif direct and only_url.startswith("http"):
                check = client.request(
                    base_url, headers=req_headers or None, output="chunk", timeout="15"
                )
                if not check:
                    return None

            self.url = url
            return url
        except Exception as exc:
            log_utils.log("[Sources] sourcesResolve error: %s" % exc, log_utils.LOGDEBUG)
            if info:
                self.errorForSources()
            return None

    def sourcesDialog(self, items):
        progressDialog = None
        try:
            labels = [i["label"] for i in items]
            select = control.selectDialog(labels)
            if select == -1:
                return "close://"

            next_items = items[select + 1 :]
            prev_items = items[:select][::-1]
            ordered = ([items[select]] + next_items + prev_items)[:40]

            progressDialog = (
                control.new_progress_dialog()
                if control.setting("progress.dialog") == "0"
                else control.new_progress_dialog_bg()
            )
            progressDialog.create(control.addonInfo("name"), "")
            progressDialog.update(0)

            block = None
            for i, candidate in enumerate(ordered):
                if candidate.get("source") == block:
                    continue
                pct = int((100.0 / max(1, len(ordered))) * i)
                cap_offset = 120 if candidate.get("source") in self.hostcapDict else 0
                result, still_alive = self._resolve_with_timeout(
                    candidate, progressDialog, pct, cap_offset=cap_offset
                )
                if result in ("abort", "cancel"):
                    return "close://"
                if still_alive:
                    block = candidate.get("source")
                if result:
                    self.selectedSource = candidate["label"]
                    control.execute("Dialog.Close(virtualkeyboard)")
                    control.execute("Dialog.Close(yesnoDialog)")
                    return result
            return None
        except Exception as e:
            log_utils.log("sourcesDialog error: %s" % e, log_utils.LOGWARNING)
            return None
        finally:
            if progressDialog is not None:
                try:
                    progressDialog.close()
                except Exception:
                    pass

    def sourcesDirect(self, items):
        items = [
            i
            for i in items
            if str(i.get("source") or "").lower() not in self.hostcapDict
            and str(i.get("source") or "").lower() not in self.hostblockDict
            and i.get("autoplay", True)
        ]

        if control.setting("autoplay.sd") == "true":
            items = [
                i
                for i in items
                if i.get("quality") not in ("4K", "1440p", "1080p", "720p", "HD")
            ]

        if not items:
            return None

        progressDialog = None
        try:
            progressDialog = (
                control.new_progress_dialog()
                if control.setting("progress.dialog") == "0"
                else control.new_progress_dialog_bg()
            )
            progressDialog.create(control.addonInfo("name"), "")
            progressDialog.update(0)

            for i, candidate in enumerate(items[:40]):
                pct = int((100.0 / max(1, min(40, len(items)))) * i)
                result, _ = self._resolve_with_timeout(candidate, progressDialog, pct)
                if result in ("abort", "cancel"):
                    return "close://"
                if result:
                    return result
            return None
        except Exception as exc:
            log_utils.log("sourcesDirect error: %s" % exc, log_utils.LOGWARNING)
            return None
        finally:
            if progressDialog is not None:
                try:
                    progressDialog.close()
                except Exception:
                    pass

    def errorForSources(self):
        control.infoDialog(control.lang(32401), sound=False, icon="INFO")

    def getLanguage(self):
        return ["hu"]

    def getLocalTitle(self, title, imdb, tvdb, content):
        lang = self._getPrimaryLang()
        if not lang:
            return title

        t = None
        try:
            if content == "movie":
                if trakt.hasApiKey():
                    t = trakt.getMovieTranslation(imdb, lang)
                else:
                    t = tmdb.movie_translation(imdb, lang)
            else:
                three_lang = "hun" if lang == "hu" else control.apiLanguage().get("tvdb", "hun")
                t = thetvdb.tvdb_series_translation(tvdb, three_lang)
        except Exception:
            t = None

        return t or title

    def getAliasTitles(self, imdb, localtitle, content, tvdb=None):
        lang = self._getPrimaryLang()
        try:
            if content == "movie":
                t = (
                    trakt.getMovieAliases(imdb)
                    if trakt.hasApiKey()
                    else tmdb.movie_aliases(imdb)
                ) or []
            else:
                if trakt.hasApiKey():
                    t = trakt.getTVShowAliases(imdb) or []
                elif tvdb and str(tvdb) != "0":
                    data = (
                        cache.get(thetvdb.tvdb_series_extended, 168, tvdb, None, True)
                        or {}
                    )
                    three_lang = control.apiLanguage().get("tvdb", "hun")
                    allowed = {lang or "", "", "us", "en", "eng", "hu", "hun", three_lang}
                    return [
                        {
                            "title": a.get("name", ""),
                            "country": a.get("language", ""),
                        }
                        for a in (data.get("aliases") or [])
                        if isinstance(a, dict)
                        and a.get("name")
                        and (a.get("language") or "").lower() in allowed
                        and a.get("name", "").lower() != (localtitle or "").lower()
                    ]
                else:
                    t = []

            return [
                i
                for i in t
                if isinstance(i, dict)
                and (i.get("country") or "").lower() in (lang, "", "us", "hu")
                and (i.get("title") or "").lower() != (localtitle or "").lower()
            ]
        except Exception:
            return []

    def _getPrimaryLang(self):
        return "hu"

    def getTitle(self, title):
        return cleantitle.normalize(title)

    @property
    def sourceDict(self):
        if self._sourceDict is None:
            from resources.lib.sources import sources as _load_sources

            self._sourceDict = _load_sources()
        return self._sourceDict

    @sourceDict.setter
    def sourceDict(self, value):
        self._sourceDict = value

    @property
    def hostDict(self):
        if self._hostDict is None:
            self._hostDict = _cached_host_dict()
        return self._hostDict

    @hostDict.setter
    def hostDict(self, value):
        self._hostDict = value

    def getConstants(self):
        self.itemProperty = "plugin.video.kinoflux.container.items"
        self.metaProperty = "plugin.video.kinoflux.container.meta"

        self._sourceDict = None
        self._hostDict = None

        self.hostprDict = frozenset(
            (
                "1fichier.com",
                "rapidgator.net",
                "rg.to",
                "filefactory.com",
                "nitroflare.com",
                "turbobit.net",
                "katfile.com",
                "ddownload.com",
            )
        )
        self.hostcapDict = frozenset()
        self.hosthqDict = frozenset(
            (
                "gvideo",
                "videa.hu",
                "ok.ru",
                "voe.sx",
                "filemoon.sx",
                "streamwish.to",
                "vidguard.to",
                "doodstream.com",
                "streamtape.com",
                "mixdrop.co",
                "rumble.com",
            )
        )
        self.hostblockDict = frozenset()
