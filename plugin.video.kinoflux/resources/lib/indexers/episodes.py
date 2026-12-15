# -*- coding: utf-8 -*-

"""
KinoFlux Add-on

This program is free software: you can redistribute it and/or modify
it under the terms of the GNU General Public License as published by
the Free Software Foundation, either version 3 of the License, or
(at your option) any later version.

This program is distributed in the hope that it will be useful,
but WITHOUT ANY WARRANTY; without even the implied warranty of
MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
GNU General Public License for more details.

You should have received a copy of the GNU General Public License
along with this program.  If not, see <http://www.gnu.org/licenses/>.
"""


import datetime
import json
import os
import re
import sys
import urllib.parse

from resources.lib.modules import (
    cache,
    cleangenre,
    cleantitle,
    client,
    control,
    keystore,
    log_utils,
    playcount,
    thetvdb,
    trakt,
    utils,
    views,
    workers,
)
from resources.lib.modules.imdb import resolve_imdb_from_title

params = (
    dict(urllib.parse.parse_qsl(sys.argv[2].lstrip("?")))
    if len(sys.argv) > 2
    else dict()
)

action = params.get("action")


class seasons:
    def __init__(self):
        self.list = []

        api_langs = control.apiLanguage()
        self.tvdb_lang = api_langs["tvdb"]
        self.lang = api_langs["imdb"]
        self.showunaired = control.setting("showunaired") or "true"
        self.datetime = datetime.datetime.now(
            datetime.timezone.utc
        ) - datetime.timedelta(hours=5)
        self.today_date = (self.datetime).strftime("%Y-%m-%d")
        self.fanart_tv_art_link = "https://webservice.fanart.tv/v3/tv/%s"
        self.fanart_tv_headers = {
            "api-key": keystore.get_key("fanart")
        }
        self.tvdb_image = "https://artworks.thetvdb.com"

    def _close_empty(self):
        try:
            control.directory(int(sys.argv[1]), succeeded=False)
        except Exception:
            pass

    def get(self, tvshowtitle, year, imdb, tvdb, idx=True, create_directory=True):
        if control.window.getProperty("PseudoTVRunning") == "True":
            return episodes().get(tvshowtitle, year, imdb, tvdb)

        if idx:
            self.list = (
                cache.get(
                    self.tvdb_list, 24, tvshowtitle, year, imdb, tvdb, self.tvdb_lang
                )
                or []
            )
            if create_directory:
                self.seasonDirectory(self.list)
            return self.list
        else:
            self.list = self.tvdb_list(tvshowtitle, year, imdb, tvdb, "eng") or []
            return self.list

    def fanart_tv_clearlogos(self, tvdb):
        if control.setting("fanart") != "true":
            return "0", "0"
        try:
            art = client.request(
                self.fanart_tv_art_link % tvdb,
                headers=self.fanart_tv_headers,
                timeout="10",
                error=True,
                decode=True,
            )
            if not art:
                return "0", "0"
            art = json.loads(art)
            try:
                if "hdtvlogo" in art:
                    clearlogo = art["hdtvlogo"]
                else:
                    clearlogo = art["clearlogo"]
                clearlogo = (
                    [x for x in clearlogo if x.get("lang") == self.lang][::-1]
                    + [x for x in clearlogo if x.get("lang") == "en"][::-1]
                    + [x for x in clearlogo if x.get("lang") in ["00", ""]][::-1]
                )
                clearlogo = clearlogo[0]["url"]
            except Exception:
                clearlogo = "0"
            try:
                if "hdclearart" in art:
                    clearart = art["hdclearart"]
                else:
                    clearart = art["clearart"]
                clearart = (
                    [x for x in clearart if x.get("lang") == self.lang][::-1]
                    + [x for x in clearart if x.get("lang") == "en"][::-1]
                    + [x for x in clearart if x.get("lang") in ["00", ""]][::-1]
                )
                clearart = clearart[0]["url"]
            except Exception:
                clearart = "0"
            return clearlogo, clearart
        except Exception:
            return "0", "0"

    def tvdb_list(self, tvshowtitle, year, imdb, tvdb, lang, limit=""):
        seasons_items = []
        episodes_items = []
        locals_list = []
        artworks = []
        item = {}
        poster = banner = fanart = "0"
        status = "Ended"
        studio = genre = duration = rating = votes = mpaa = cast = label = plot = "0"

        try:
            if not imdb or imdb == "0":
                imdb = resolve_imdb_from_title(
                    tvshowtitle, year, "tv", control.apiLanguage()["imdb"]
                )

            if (not tvdb or tvdb == "0") and imdb and imdb != "0":
                result = thetvdb.tvdb_by_imdb(imdb) or []

                try:
                    result = result[0]["series"] or {}
                except Exception:
                    result = {}

                tvdb = str(result.get("id") or "0")
                name = result.get("name") or "0"

                dupe = re.findall(r"(?i)duplicate(?:d)?\s+?(?:of|by)?\s*(\d+)", str(name))
                if dupe:
                    tvdb = dupe[0]

                if not tvdb:
                    tvdb = "0"

            if not tvdb or tvdb == "0":
                m_yr = re.search(r"\d{4}", str(year or ""))
                if m_yr:
                    y_int = int(m_yr.group(0))
                    years = [str(y_int), str(y_int + 1), str(y_int - 1)]
                else:
                    years = []

                q_results = thetvdb.tvdb_by_query(tvshowtitle) or []
                clean_target = cleantitle.get(tvshowtitle)
                matched = [
                    x["tvdb_id"]
                    for x in q_results
                    if isinstance(x, dict)
                    and x.get("tvdb_id")
                    and (
                        (
                            x.get("name")
                            and clean_target == cleantitle.get(x["name"])
                        )
                        or (
                            x.get("aliases")
                            and any(
                                clean_target == cleantitle.get(y)
                                for y in (x.get("aliases") or [])
                                if y
                            )
                        )
                    )
                    and (
                        not years
                        or any(y in str(x.get("first_air_time") or "") for y in years)
                    )
                ]
                tvdb = str(matched[0]) if matched else "0"
        except Exception:
            return []

        try:
            if not tvdb or tvdb == "0":
                return []

            item = thetvdb.tvdb_series_extended(tvdb, meta="translations", short=False)
            if not isinstance(item, dict):
                return []

            dupe = re.findall(
                r"(?i)duplicate(?:d)?\s+?(?:of|by)?\s*(\d+)", str(item.get("name") or "0")
            )

            if dupe:
                tvdb = dupe[0]
                item = thetvdb.tvdb_series_extended(
                    tvdb, meta="translations", short=False
                )
                if not isinstance(item, dict):
                    return []

            result = thetvdb.tvdb_episode_info(tvdb, language="eng") or {}
            all_eng_episodes = list(result.get("episodes") or [])
            page = 1
            while result.get("hasNextPage", False) and page < 20:
                temp = thetvdb.tvdb_episode_info(tvdb, language="eng", page=page) or {}
                all_eng_episodes += temp.get("episodes") or []
                result["hasNextPage"] = temp.get("hasNextPage", False)
                page += 1

            # Skip localized episode pagination when only seasons are requested
            if limit != "" and lang != "eng":
                result2 = thetvdb.tvdb_episode_info(tvdb, language=lang) or {}
                all_loc_episodes = list(result2.get("episodes") or [])
                page = 1
                while result2.get("hasNextPage", False) and page < 20:
                    temp = thetvdb.tvdb_episode_info(tvdb, language=lang, page=page) or {}
                    all_loc_episodes += temp.get("episodes") or []
                    result2["hasNextPage"] = temp.get("hasNextPage", False)
                    page += 1
            else:
                all_loc_episodes = all_eng_episodes

            episodes_items = [
                i
                for i in all_eng_episodes
                if isinstance(i, dict)
                and i.get("seasonNumber")
                and i["seasonNumber"] != 0
                and i.get("number", 0) != 0
            ]

            seasons_items = [i for i in episodes_items if i["number"] == 1]

            locals_list = [
                i
                for i in all_loc_episodes
                if isinstance(i, dict) and i.get("number", 0) != 0
            ]

            if limit == "":
                episodes_items = []
            elif limit == "-1":
                seasons_items = []
            else:
                episodes_items = [
                    i for i in episodes_items if i["seasonNumber"] == int(limit)
                ]
                seasons_items = []

            artworks = item.get("artworks") or []
            artworks = sorted(
                artworks,
                key=lambda x: (
                    x.get("language") != lang,
                    x.get("language") != "eng",
                    -(x.get("score") or 0),
                ),
            )

            poster = next(
                (x.get("image") for x in artworks if x.get("type") == 2),
                "0",
            ) or "0"

            banner = next(
                (x.get("image") for x in artworks if x.get("type") == 1),
                "0",
            ) or "0"

            fanart = next(
                (x.get("image") for x in artworks if x.get("type") == 3),
                "0",
            ) or "0"

            if poster == "0":
                if fanart != "0":
                    poster = fanart
                elif banner != "0":
                    poster = banner

            if banner == "0":
                if fanart != "0":
                    banner = fanart
                elif poster != "0":
                    banner = poster

            status = (item.get("status") or {}).get("name") or "Ended"

            studio = (item.get("originalNetwork") or {}).get("name") or "0"

            genre = " / ".join(
                [x["name"] for x in (item.get("genres") or []) if isinstance(x, dict) and x.get("name")]
            ) or "0"

            avg_rt = item.get("averageRuntime")
            duration = str(avg_rt) if avg_rt not in (None, "") else "0"

            rating = "0"
            votes = "0"

            mpaa = next(
                (
                    x.get("name")
                    for x in (item.get("contentRatings") or [])
                    if isinstance(x, dict) and x.get("country") == "usa"
                ),
                "0",
            ) or "0"

            cast = [
                x
                for x in (item.get("characters") or [])
                if isinstance(x, dict) and x.get("type") == 3
            ]
            cast = sorted(cast, key=lambda x: x.get("sort") or 100)
            cast = [
                (
                    x["personName"],
                    x.get("name") or "",
                    x.get("image") or x.get("personImgURL") or "",
                )
                for x in cast
                if x.get("personName")
            ]
            if not cast:
                cast = "0"

            translations = item.get("translations") or {}
            name_translations = translations.get("nameTranslations") or []
            overview_translations = translations.get("overviewTranslations") or []

            label = next(
                (
                    x.get("name")
                    for x in name_translations
                    if x.get("language") == lang and not x.get("isAlias", False)
                ),
                next(
                    (
                        x.get("name")
                        for x in name_translations
                        if x.get("language") == "eng" and not x.get("isAlias", False)
                    ),
                    item.get("name"),
                ),
            ) or "0"

            plot = next(
                (
                    x.get("overview")
                    for x in overview_translations
                    if x.get("language") == lang
                ),
                next(
                    (
                        x.get("overview")
                        for x in overview_translations
                        if x.get("language") == "eng"
                    ),
                    item.get("overview"),
                ),
            ) or "0"
        except Exception as e:
            log_utils.log("seasons.tvdb_list error: %s" % e, log_utils.LOGWARNING)

        for season in seasons_items:
            try:
                unaired = ""
                premiered = season.get("aired") or ""
                if not premiered or "-00" in premiered:
                    premiered = "0"

                if status == "Ended":
                    pass
                elif premiered == "0":
                    continue
                elif int(re.sub(r"[^0-9]", "", str(premiered))) > int(
                    re.sub(r"[^0-9]", "", str(self.today_date))
                ):
                    unaired = "true"
                    if self.showunaired != "true":
                        continue

                season_num = str(season["seasonNumber"])

                season_id = next(
                    (
                        x.get("id")
                        for x in (item.get("seasons") or [])
                        if isinstance(x, dict) and str(x.get("number")) == season_num
                    ),
                    0,
                )

                thumb = next(
                    (
                        x.get("image")
                        for x in artworks
                        if x.get("type") == 7
                        and x.get("seasonId", 0) == season_id
                    ),
                    "0",
                )

                if not thumb or thumb == "0":
                    thumb = poster

                self.list.append(
                    {
                        "season": season_num,
                        "tvshowtitle": tvshowtitle,
                        "label": label,
                        "year": year,
                        "premiered": premiered,
                        "status": status,
                        "studio": studio,
                        "genre": genre,
                        "duration": duration,
                        "rating": rating,
                        "votes": votes,
                        "mpaa": mpaa,
                        "cast": cast,
                        "plot": plot,
                        "imdb": imdb,
                        "tvdb": tvdb,
                        "poster": poster,
                        "banner": banner,
                        "fanart": fanart,
                        "thumb": thumb,
                        "unaired": unaired,
                    }
                )
            except Exception:
                pass

        clearlogo, clearart = ("0", "0")
        if episodes_items:
            res_logos = cache.get(self.fanart_tv_clearlogos, 24, tvdb)
            if isinstance(res_logos, (list, tuple)) and len(res_logos) == 2:
                clearlogo, clearart = res_logos

        for episode in episodes_items:
            try:
                unaired = ""
                premiered = episode.get("aired") or ""
                if not premiered or "-00" in premiered:
                    premiered = "0"

                if status == "Ended":
                    pass
                elif premiered == "0":
                    continue
                elif int(re.sub(r"[^0-9]", "", str(premiered))) > int(
                    re.sub(r"[^0-9]", "", str(self.today_date))
                ):
                    unaired = "true"
                    if self.showunaired != "true":
                        continue

                season_num = str(episode["seasonNumber"])
                episode_num = str(episode["number"])

                title = episode.get("name") or "0"

                raw_img = episode.get("image")
                if raw_img:
                    ep_thumb = (
                        str(raw_img)
                        if str(raw_img).startswith("http")
                        else self.tvdb_image + str(raw_img)
                    )
                else:
                    ep_thumb = "0"

                ep_poster = poster
                if ep_thumb != "0":
                    ep_poster = ep_thumb
                elif poster != "0":
                    ep_thumb = poster

                rating = "0"
                director = "0"
                writer = "0"

                local = [x for x in locals_list if x.get("id") == episode.get("id")]

                if local:
                    ep_label = local[0].get("name") or title
                    episodeplot = local[0].get("overview") or episode.get("overview") or "0"
                else:
                    ep_label = title
                    episodeplot = episode.get("overview") or "0"

                ep_duration = (
                    str(episode["runtime"]) if episode.get("runtime") else duration
                )

                self.list.append(
                    {
                        "title": title,
                        "label": ep_label,
                        "season": season_num,
                        "episode": episode_num,
                        "tvshowtitle": tvshowtitle,
                        "year": year,
                        "premiered": premiered,
                        "status": status,
                        "studio": studio,
                        "genre": genre,
                        "duration": ep_duration,
                        "rating": rating,
                        "votes": votes,
                        "mpaa": mpaa,
                        "director": director,
                        "writer": writer,
                        "cast": cast,
                        "plot": episodeplot,
                        "imdb": imdb,
                        "tvdb": tvdb,
                        "poster": ep_poster,
                        "banner": banner,
                        "fanart": fanart,
                        "thumb": ep_thumb,
                        "clearlogo": clearlogo,
                        "clearart": clearart,
                        "unaired": unaired,
                    }
                )
            except Exception:
                pass

        return self.list

    def seasonDirectory(self, items):
        if items is None or len(items) == 0:
            control.idle()
            self._close_empty()
            return

        sysaddon = sys.argv[0]

        syshandle = int(sys.argv[1])

        addonPoster, addonBanner = control.addonPoster(), control.addonBanner()

        addonFanart, settingFanart = control.addonFanart(), control.setting("fanart")

        traktCredentials = trakt.getTraktCredentialsInfo()

        try:
            isOld = False
            control.item(offscreen=True).getArt("type")
        except Exception:
            isOld = True

        indicators = []
        try:
            indicators = playcount.getSeasonIndicators(items[0]["imdb"]) or []
        except Exception:
            indicators = []

        watchedMenu = (
            control.lang(32068)
            if trakt.getTraktIndicatorsInfo()
            else control.lang(32066)
        )

        unwatchedMenu = (
            control.lang(32069)
            if trakt.getTraktIndicatorsInfo()
            else control.lang(32067)
        )

        queueMenu = control.lang(32065)

        traktManagerMenu = control.lang(32070)

        labelMenu = control.lang(32055)

        playRandom = control.lang(32535)

        addToLibrary = control.lang(32551)

        for i in items:
            try:
                label = "%s %s" % (labelMenu, i["season"])
                try:
                    if i.get("unaired") == "true":
                        label = "[COLOR darkred][I]%s[/I][/COLOR]" % label
                except Exception:
                    pass
                systitle = sysname = urllib.parse.quote_plus(i["tvshowtitle"])

                imdb, tvdb, year, season = i["imdb"], i["tvdb"], i["year"], i["season"]

                meta = dict((k, v) for k, v in i.items() if not v == "0")
                meta.update({"code": imdb, "imdbnumber": imdb, "imdb_id": imdb})
                meta.update({"tvdb_id": tvdb})
                meta.update({"mediatype": "season"})
                meta.update(
                    {"trailer": "%s?action=trailer&name=%s&imdb=%s" % (sysaddon, sysname, imdb)}
                )
                if "duration" not in i or i["duration"] == "0":
                    meta.update({"duration": "60"})
                try:
                    meta.update({"duration": str(int(meta["duration"]) * 60)})
                except Exception:
                    pass
                try:
                    meta.update({"genre": cleangenre.lang(meta["genre"], self.lang)})
                except Exception:
                    pass
                try:
                    meta.update({"tvshowtitle": i["label"]})
                except Exception:
                    pass

                try:
                    if season in indicators:
                        meta.update({"playcount": 1, "overlay": 7})
                    else:
                        meta.update({"playcount": 0, "overlay": 6})
                except Exception:
                    pass

                url = (
                    "%s?action=episodes&tvshowtitle=%s&year=%s&imdb=%s&tvdb=%s&season=%s"
                    % (sysaddon, systitle, year, imdb, tvdb, season)
                )

                cm = []

                cm.append(
                    (
                        playRandom,
                        "RunPlugin(%s?action=random&rtype=episode&tvshowtitle=%s&year=%s&imdb=%s&tvdb=%s&season=%s)"
                        % (
                            sysaddon,
                            systitle,
                            urllib.parse.quote_plus(str(year)),
                            urllib.parse.quote_plus(str(imdb)),
                            urllib.parse.quote_plus(str(tvdb)),
                            urllib.parse.quote_plus(str(season)),
                        ),
                    )
                )

                cm.append((queueMenu, "RunPlugin(%s?action=queueItem)" % sysaddon))

                cm.append(
                    (
                        watchedMenu,
                        "RunPlugin(%s?action=tvPlaycount&name=%s&imdb=%s&tvdb=%s&season=%s&query=7)"
                        % (sysaddon, systitle, imdb, tvdb, season),
                    )
                )

                cm.append(
                    (
                        unwatchedMenu,
                        "RunPlugin(%s?action=tvPlaycount&name=%s&imdb=%s&tvdb=%s&season=%s&query=6)"
                        % (sysaddon, systitle, imdb, tvdb, season),
                    )
                )

                if traktCredentials:
                    cm.append(
                        (
                            traktManagerMenu,
                            "RunPlugin(%s?action=traktManager&name=%s&tvdb=%s&content=tvshow)"
                            % (sysaddon, sysname, tvdb),
                        )
                    )

                if isOld:
                    cm.append((control.lang2(19033), "Action(Info)"))

                cm.append(
                    (
                        addToLibrary,
                        "RunPlugin(%s?action=tvshowToLibrary&tvshowtitle=%s&year=%s&imdb=%s&tvdb=%s)"
                        % (sysaddon, systitle, year, imdb, tvdb),
                    )
                )

                item = control.item(label=label, offscreen=True)

                art = {}

                if "thumb" in i and not i["thumb"] == "0":
                    art.update(
                        {"icon": i["thumb"], "thumb": i["thumb"], "poster": i["thumb"]}
                    )
                elif "poster" in i and not i["poster"] == "0":
                    art.update(
                        {
                            "icon": i["poster"],
                            "thumb": i["poster"],
                            "poster": i["poster"],
                        }
                    )
                else:
                    art.update(
                        {
                            "icon": addonPoster,
                            "thumb": addonPoster,
                            "poster": addonPoster,
                        }
                    )

                if "banner" in i and not i["banner"] == "0":
                    art.update({"banner": i["banner"]})
                elif "fanart" in i and not i["fanart"] == "0":
                    art.update({"banner": i["fanart"]})
                else:
                    art.update({"banner": addonBanner})

                if "clearlogo" in i and not i["clearlogo"] == "0":
                    art.update({"clearlogo": i["clearlogo"]})
                if "clearart" in i and not i["clearart"] == "0":
                    art.update({"clearart": i["clearart"]})

                if settingFanart == "true" and "fanart" in i and not i["fanart"] == "0":
                    art.update({"fanart": i["fanart"]})
                elif addonFanart:
                    art.update({"fanart": addonFanart})
                if art.get("fanart"):
                    art.setdefault("landscape", art["fanart"])

                item.setArt(art)
                item.addContextMenuItems(cm)
                control.set_info(
                    item, meta, setUniqueIDs={"imdb": imdb, "tvdb": tvdb}
                )

                control.addItem(handle=syshandle, url=url, listitem=item, isFolder=True)
            except Exception as e:
                log_utils.log(
                    "seasons.seasonDirectory item error: %s" % e, log_utils.LOGWARNING
                )
                continue

        try:
            control.property(syshandle, "showplot", items[0]["plot"])
        except Exception:
            pass

        control.content(syshandle, "seasons")
        control.directory(syshandle, cacheToDisc=True)
        views.setView("seasons", {"skin.estuary": 55, "skin.confluence": 500})


class episodes:
    def __init__(self):
        self.list = []
        self.blist = []

        self.trakt_link = "https://api.trakt.tv"
        self.tvmaze_link = "https://api.tvmaze.com"
        self.datetime = datetime.datetime.now(
            datetime.timezone.utc
        ) - datetime.timedelta(hours=5)
        self.systime = (self.datetime).strftime("%Y%m%d%H%M%S%f")
        self.today_date = (self.datetime).strftime("%Y-%m-%d")
        self.trakt_user = control.setting("trakt.user").strip()
        api_langs = control.apiLanguage()
        self.tvdb_lang = api_langs["tvdb"]
        self.lang = api_langs["imdb"]
        self.showunaired = control.setting("showunaired") or "true"
        self.tvdb_image = "https://artworks.thetvdb.com"

        self.added_link = "https://api.tvmaze.com/schedule"
        self.mycalendar_link = "https://api.trakt.tv/calendars/my/shows/date[30]/31/"  # go back 30 and show all shows aired until tomorrow
        self.trakthistory_link = "https://api.trakt.tv/users/me/history/shows?limit=300"
        self.progress_link = "https://api.trakt.tv/users/me/watched/shows"
        self.hiddenprogress_link = (
            "https://api.trakt.tv/users/hidden/progress_watched?limit=1000&type=show"
        )
        self.calendar_link = "https://api.tvmaze.com/schedule?date=%s"

        self.traktlists_link = "https://api.trakt.tv/users/me/lists"
        self.traktlikedlists_link = (
            "https://api.trakt.tv/users/likes/lists?limit=1000000"
        )
        self.traktlist_link = "https://api.trakt.tv/users/%s/lists/%s/items"

    def _close_empty(self):
        try:
            control.directory(int(sys.argv[1]), succeeded=False)
        except Exception:
            pass

    def get(
        self,
        tvshowtitle,
        year,
        imdb,
        tvdb,
        season=None,
        episode=None,
        idx=True,
        create_directory=True,
    ):
        try:
            if idx:
                if season is None and episode is None:
                    self.list = (
                        cache.get(
                            seasons().tvdb_list,
                            1,
                            tvshowtitle,
                            year,
                            imdb,
                            tvdb,
                            self.tvdb_lang,
                            "-1",
                        )
                        or []
                    )
                elif episode is None:
                    self.list = (
                        cache.get(
                            seasons().tvdb_list,
                            1,
                            tvshowtitle,
                            year,
                            imdb,
                            tvdb,
                            self.tvdb_lang,
                            season,
                        )
                        or []
                    )
                else:
                    self.list = (
                        cache.get(
                            seasons().tvdb_list,
                            1,
                            tvshowtitle,
                            year,
                            imdb,
                            tvdb,
                            self.tvdb_lang,
                            "-1",
                        )
                        or []
                    )
                    matches = [
                        x
                        for x, y in enumerate(self.list)
                        if y["season"] == str(season) and y["episode"] == str(episode)
                    ]
                    if matches:
                        num = matches[-1]
                        self.list = [y for x, y in enumerate(self.list) if x >= num]

                if create_directory:
                    self.episodeDirectory(self.list)
                return self.list
            else:
                self.list = (
                    seasons().tvdb_list(tvshowtitle, year, imdb, tvdb, "eng", "-1") or []
                )
                return self.list
        except Exception:
            if idx and create_directory:
                self._close_empty()
            return []

    def calendar(self, url):
        try:
            try:
                url = getattr(self, url + "_link")
            except Exception:
                pass

            if self.trakt_link in url and not trakt.hasApiKey():
                trakt.apiKeyNotice()
                self._close_empty()
                return []

            if self.trakt_link in url and url == self.progress_link:
                if (
                    cache.timeout(
                        self.trakt_progress_list, url, self.trakt_user, self.tvdb_lang
                    )
                    > 0
                ):
                    self.blist = (
                        cache.get(
                            self.trakt_progress_list,
                            720,
                            url,
                            self.trakt_user,
                            self.tvdb_lang,
                        )
                        or []
                    )
                else:
                    self.blist = []
                self.list = []
                self.list = (
                    cache.get(
                        self.trakt_progress_list,
                        0,
                        url,
                        self.trakt_user,
                        self.tvdb_lang,
                    )
                    or []
                )

            elif self.trakt_link in url and url == self.mycalendar_link:
                if (
                    cache.timeout(
                        self.trakt_episodes_list, url, self.trakt_user, self.tvdb_lang
                    )
                    > 0
                ):
                    self.blist = (
                        cache.get(
                            self.trakt_episodes_list,
                            720,
                            url,
                            self.trakt_user,
                            self.tvdb_lang,
                        )
                        or []
                    )
                else:
                    self.blist = []
                self.list = []
                self.list = (
                    cache.get(
                        self.trakt_episodes_list,
                        0,
                        url,
                        self.trakt_user,
                        self.tvdb_lang,
                    )
                    or []
                )

            elif self.trakt_link in url and "/users/" in url:
                self.list = cache.get(self.trakt_list, 0, url, self.trakt_user) or []
                self.list = self.list[::-1]

            elif self.trakt_link in url:
                self.list = cache.get(self.trakt_list, 1, url, self.trakt_user) or []

            elif self.tvmaze_link in url and url == self.added_link:
                urls = [i["url"] for i in self.calendars(idx=False)][:5]
                self.list = []
                for u in urls:
                    self.list += cache.get(self.tvmaze_list, 720, u, True) or []

            elif self.tvmaze_link in url:
                self.list = cache.get(self.tvmaze_list, 1, url, False) or []

            self.episodeDirectory(self.list)
            return self.list
        except Exception as e:
            log_utils.log("episodes.calendar error: %s" % e, log_utils.LOGWARNING)
            self._close_empty()
            return []

    def widget(self):
        if trakt.getTraktIndicatorsInfo() == True:
            setting = control.setting("tv.widget.alt")
        else:
            setting = control.setting("tv.widget")

        if setting == "2":
            self.calendar(self.progress_link)
        elif setting == "3":
            self.calendar(self.mycalendar_link)
        else:
            self.calendar(self.added_link)

    def calendars(self, idx=True):
        m = control.lang(32060).split("|")
        try:
            months = [
                (m[0], "January"),
                (m[1], "February"),
                (m[2], "March"),
                (m[3], "April"),
                (m[4], "May"),
                (m[5], "June"),
                (m[6], "July"),
                (m[7], "August"),
                (m[8], "September"),
                (m[9], "October"),
                (m[10], "November"),
                (m[11], "December"),
            ]
        except Exception:
            months = []

        d = control.lang(32061).split("|")
        try:
            days = [
                (d[0], "Monday"),
                (d[1], "Tuesday"),
                (d[2], "Wednesday"),
                (d[3], "Thursday"),
                (d[4], "Friday"),
                (d[5], "Saturday"),
                (d[6], "Sunday"),
            ]
        except Exception:
            days = []

        for i in range(0, 30):
            try:
                name = self.datetime - datetime.timedelta(days=i)
                name = control.lang(32062) % (
                    name.strftime("%A"),
                    name.strftime("%d %B"),
                )
                for m in months:
                    name = name.replace(m[1], m[0])
                for d in days:
                    name = name.replace(d[1], d[0])

                url = self.calendar_link % (
                    self.datetime - datetime.timedelta(days=i)
                ).strftime("%Y-%m-%d")

                self.list.append(
                    {
                        "name": name,
                        "url": url,
                        "image": "calendar.png",
                        "action": "calendar",
                    }
                )
            except Exception:
                pass
        if idx == True:
            self.addDirectory(self.list)
        return self.list

    def userlists(self):
        userlists = []
        activity = 0
        try:
            if trakt.getTraktCredentialsInfo():
                activity = trakt.getActivity() or 0
        except Exception:
            activity = 0

        try:
            if not trakt.getTraktCredentialsInfo():
                raise Exception()
            try:
                if activity > cache.timeout(
                    self.trakt_user_list, self.traktlists_link, self.trakt_user
                ):
                    raise Exception()
                userlists += (
                    cache.get(
                        self.trakt_user_list, 720, self.traktlists_link, self.trakt_user
                    )
                    or []
                )
            except Exception:
                userlists += (
                    cache.get(
                        self.trakt_user_list, 0, self.traktlists_link, self.trakt_user
                    )
                    or []
                )
        except Exception:
            pass
        try:
            self.list = []
            if not trakt.getTraktCredentialsInfo():
                raise Exception()
            try:
                if activity > cache.timeout(
                    self.trakt_user_list, self.traktlikedlists_link, self.trakt_user
                ):
                    raise Exception()
                userlists += (
                    cache.get(
                        self.trakt_user_list,
                        720,
                        self.traktlikedlists_link,
                        self.trakt_user,
                    )
                    or []
                )
            except Exception:
                userlists += (
                    cache.get(
                        self.trakt_user_list,
                        0,
                        self.traktlikedlists_link,
                        self.trakt_user,
                    )
                    or []
                )
        except Exception:
            pass

        self.list = userlists
        for i in range(0, len(self.list)):
            self.list[i].update({"image": "userlists.png", "action": "calendar"})
        self.addDirectory(self.list, queue=True)
        return self.list

    def trakt_list(self, url, user):
        try:
            for i in re.findall(r"date\[(\d+)\]", url):
                url = url.replace(
                    "date[%s]" % i,
                    (self.datetime - datetime.timedelta(days=int(i))).strftime(
                        "%Y-%m-%d"
                    ),
                )

            q = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(url).query))
            q.update({"extended": "full"})
            q = (urllib.parse.urlencode(q)).replace("%2C", ",")
            u = url.replace("?" + urllib.parse.urlparse(url).query, "") + "?" + q

            itemlist = []
            items = trakt.getTraktAsJson(u)
            if not isinstance(items, list):
                return []
        except Exception:
            return []

        for item in items:
            try:
                ep = item.get("episode") or {}
                sh = item.get("show") or {}

                title = ep.get("title")
                if not title:
                    continue
                title = client.replaceHTMLCodes(title)

                season = ep.get("season")
                if season is None:
                    continue
                season = re.sub(r"[^0-9]", "", "%01d" % int(season))
                if not season or season == "0":
                    continue

                episode = ep.get("number")
                if episode is None:
                    continue
                episode = re.sub(r"[^0-9]", "", "%01d" % int(episode))
                if not episode or episode == "0":
                    continue

                tvshowtitle = sh.get("title")
                if not tvshowtitle:
                    continue
                tvshowtitle = client.replaceHTMLCodes(tvshowtitle)

                year_raw = sh.get("year")
                year = re.sub(r"[^0-9]", "", str(year_raw or ""))

                sh_ids = sh.get("ids") or {}
                imdb_raw = sh_ids.get("imdb")
                if not imdb_raw:
                    imdb_id = "0"
                else:
                    imdb_id = "tt" + re.sub(r"[^0-9]", "", str(imdb_raw))

                tvdb_raw = sh_ids.get("tvdb")
                if not tvdb_raw:
                    continue
                tvdb_id = re.sub(r"[^0-9]", "", str(tvdb_raw))
                if not tvdb_id:
                    continue

                premiered = ep.get("first_aired") or "0"
                try:
                    premiered = re.compile(r"(\d{4}-\d{2}-\d{2})").findall(str(premiered))[0]
                except Exception:
                    premiered = "0"

                studio = sh.get("network") or "0"

                genres_raw = sh.get("genres") or []
                genre = " / ".join([g.title() for g in genres_raw if isinstance(g, str) and g]) or "0"

                rt_raw = sh.get("runtime")
                duration = str(rt_raw) if rt_raw not in (None, "") else "0"

                rating_raw = ep.get("rating")
                rating = str(rating_raw) if rating_raw not in (None, "", 0, 0.0, "0.0") else "0"

                votes_raw = sh.get("votes")
                if votes_raw in (None, ""):
                    votes = "0"
                else:
                    try:
                        votes = str(format(int(votes_raw), ",d"))
                    except Exception:
                        votes = str(votes_raw)

                mpaa = sh.get("certification") or "0"

                plot = ep.get("overview") or sh.get("overview") or "0"
                plot = client.replaceHTMLCodes(plot)

                try:
                    if self.lang == "en" or not trakt.hasApiKey():
                        raise Exception()

                    trans_ep = trakt.getTVShowTranslation(
                        imdb_id, lang=self.lang, season=season, episode=episode, full=True
                    )
                    if isinstance(trans_ep, dict):
                        title = trans_ep.get("title") or title
                        plot = trans_ep.get("overview") or plot

                    tvshowtitle = (
                        trakt.getTVShowTranslation(imdb_id, lang=self.lang)
                        or tvshowtitle
                    )
                except Exception:
                    pass

                itemlist.append(
                    {
                        "title": title,
                        "season": season,
                        "episode": episode,
                        "tvshowtitle": tvshowtitle,
                        "year": year,
                        "premiered": premiered,
                        "status": "Continuing",
                        "studio": studio,
                        "genre": genre,
                        "duration": duration,
                        "rating": rating,
                        "votes": votes,
                        "mpaa": mpaa,
                        "plot": plot,
                        "imdb": imdb_id,
                        "tvdb": tvdb_id,
                        "poster": "0",
                        "thumb": "0",
                    }
                )
            except Exception:
                pass

        itemlist = itemlist[::-1]

        return itemlist

    def trakt_progress_list(self, url, user, lang):
        try:
            url += "?extended=full"
            result = trakt.getTraktAsJson(url)
            if not isinstance(result, list):
                return []
            items = []
        except Exception:
            return []

        sortorder = control.setting("prgr.sortorder")
        for item in result:
            try:
                seasons_list = item.get("seasons") or []
                if not seasons_list:
                    continue
                num_1 = 0
                for s in seasons_list:
                    if (s.get("number") or 0) > 0:
                        num_1 += len(s.get("episodes") or [])
                show = item.get("show") or {}
                num_2 = int(show.get("aired_episodes") or 0)
                if num_1 >= num_2:
                    continue

                non_specials = [s for s in seasons_list if (s.get("number") or 0) > 0]
                if not non_specials:
                    continue
                last_season = non_specials[-1]
                season = str(last_season["number"])

                eps = [x for x in (last_season.get("episodes") or []) if "number" in x]
                if not eps:
                    continue
                eps = sorted(eps, key=lambda x: x["number"])
                episode = str(eps[-1]["number"])

                tvshowtitle = show.get("title")
                if not tvshowtitle:
                    continue
                tvshowtitle = client.replaceHTMLCodes(tvshowtitle)

                year_raw = show.get("year")
                year = re.sub(r"[^0-9]", "", str(year_raw or ""))
                if year and int(year) > int(self.datetime.strftime("%Y")):
                    continue

                sh_ids = show.get("ids") or {}
                imdb_id = sh_ids.get("imdb") or "0"
                tvdb_raw = sh_ids.get("tvdb")
                if not tvdb_raw:
                    continue
                tvdb_id = re.sub(r"[^0-9]", "", str(tvdb_raw))
                if not tvdb_id:
                    continue

                last_watched = item.get("last_watched_at") or "0"
                items.append(
                    {
                        "imdb": imdb_id,
                        "tvdb": tvdb_id,
                        "tvshowtitle": tvshowtitle,
                        "year": year,
                        "snum": season,
                        "enum": episode,
                        "_last_watched": last_watched,
                    }
                )
            except Exception:
                pass

        try:
            hidden = trakt.getTraktAsJson(self.hiddenprogress_link) or []
            hidden_ids = {
                str((i.get("show") or {}).get("ids", {}).get("tvdb"))
                for i in hidden
                if isinstance(i, dict)
            }
            items = [i for i in items if i["tvdb"] not in hidden_ids]
        except Exception:
            pass

        def items_list(i):
            try:
                cached_item = next(
                    (
                        x
                        for x in (self.blist or [])
                        if x.get("tvdb") == i["tvdb"]
                        and x.get("snum") == i["snum"]
                        and x.get("enum") == i["enum"]
                    ),
                    None,
                )
                if cached_item is not None:
                    cached_copy = dict(cached_item)
                    cached_copy["action"] = "episodes"
                    return cached_copy
            except Exception:
                pass

            try:
                tvdb_id = i["tvdb"]
                imdb_id = i["imdb"]
                data = thetvdb.tvdb_series_extended(tvdb_id, meta="", short=False)
                if not isinstance(data, dict):
                    return None

                data3 = thetvdb.tvdb_episode_info(tvdb_id, language="eng") or {}
                eng_eps = list(data3.get("episodes") or [])
                page = 1
                while data3.get("hasNextPage", False) and page < 20:
                    temp = (
                        thetvdb.tvdb_episode_info(tvdb_id, language="eng", page=page)
                        or {}
                    )
                    eng_eps += temp.get("episodes") or []
                    data3["hasNextPage"] = temp.get("hasNextPage", False)
                    page += 1

                if lang != "eng":
                    data2 = thetvdb.tvdb_episode_info(tvdb_id, language=lang) or {}
                    loc_eps = list(data2.get("episodes") or [])
                    page = 1
                    while data2.get("hasNextPage", False) and page < 20:
                        temp = (
                            thetvdb.tvdb_episode_info(tvdb_id, language=lang, page=page)
                            or {}
                        )
                        loc_eps += temp.get("episodes") or []
                        data2["hasNextPage"] = temp.get("hasNextPage", False)
                        page += 1
                else:
                    loc_eps = eng_eps

                snum_int = int(i["snum"])
                enum_int = int(i["enum"])

                next_eps = [
                    x
                    for x in eng_eps
                    if (
                        x.get("seasonNumber", 0) == snum_int
                        and x.get("number", 0) > enum_int
                    )
                    or (
                        x.get("seasonNumber", 0) == snum_int + 1
                        and x.get("number", 0) == 1
                    )
                ]
                if not next_eps:
                    return None
                episode = next_eps[0]

                loc_matches = [
                    x
                    for x in loc_eps
                    if x.get("seasonNumber", 0) == episode.get("seasonNumber", 0)
                    and x.get("number", 0) == episode.get("number", 0)
                ]
                episode_localized = loc_matches[0] if loc_matches else {}

                premiered = episode.get("aired") or ""
                if not premiered or "-00" in premiered:
                    premiered = "0"

                status = (data.get("status") or {}).get("name") or "Ended"
                unaired = ""

                if status == "Ended":
                    pass
                elif premiered == "0":
                    return None
                elif int(re.sub(r"[^0-9]", "", str(premiered))) > int(
                    re.sub(r"[^0-9]", "", str(self.today_date))
                ):
                    unaired = "true"
                    if self.showunaired != "true":
                        return None

                title = episode_localized.get("name") or episode.get("name") or "0"
                season_num = str(episode.get("seasonNumber", 0))
                episode_num = str(episode.get("number", 0))
                tvshowtitle = i["tvshowtitle"]
                year = i["year"]

                artworks = data.get("artworks") or []
                artworks = sorted(
                    artworks,
                    key=lambda x: (
                        x.get("language") != lang,
                        x.get("language") != "eng",
                        -(x.get("score") or 0),
                    ),
                )

                poster = next(
                    (x.get("image") for x in artworks if x.get("type") == 2), "0"
                ) or "0"
                banner = next(
                    (x.get("image") for x in artworks if x.get("type") == 1), "0"
                ) or "0"
                fanart = next(
                    (x.get("image") for x in artworks if x.get("type") == 3), "0"
                ) or "0"

                raw_img = episode.get("image")
                if raw_img:
                    thumb = (
                        str(raw_img)
                        if str(raw_img).startswith("http")
                        else self.tvdb_image + str(raw_img)
                    )
                else:
                    thumb = "0"

                if poster == "0":
                    if fanart != "0":
                        poster = fanart
                    elif banner != "0":
                        poster = banner

                if banner == "0":
                    if fanart != "0":
                        banner = fanart
                    elif poster != "0":
                        banner = poster

                if thumb != "0":
                    poster = thumb
                elif poster != "0":
                    thumb = poster

                studio = (data.get("originalNetwork") or {}).get("name") or "0"
                genre = " / ".join(
                    [x["name"] for x in (data.get("genres") or []) if isinstance(x, dict) and x.get("name")]
                ) or "0"

                dur_val = episode.get("runtime") or data.get("averageRuntime")
                duration = str(dur_val) if dur_val not in (None, "") else "0"

                rating = "0"
                votes = "0"
                mpaa = next(
                    (
                        x.get("name")
                        for x in (data.get("contentRatings") or [])
                        if isinstance(x, dict) and x.get("country") == "usa"
                    ),
                    "0",
                ) or "0"

                director = "0"
                writer = "0"

                cast = [
                    x
                    for x in (data.get("characters") or [])
                    if isinstance(x, dict) and x.get("type") == 3
                ]
                cast = sorted(cast, key=lambda x: x.get("sort") or 100)
                cast = [
                    (
                        x["personName"],
                        x.get("name") or "",
                        x.get("image") or x.get("personImgURL") or "",
                    )
                    for x in cast
                    if x.get("personName")
                ]
                if not cast:
                    cast = "0"

                plot = (
                    episode_localized.get("overview")
                    or episode.get("overview")
                    or "0"
                )

                return {
                    "title": title,
                    "season": season_num,
                    "episode": episode_num,
                    "tvshowtitle": tvshowtitle,
                    "year": year,
                    "premiered": premiered,
                    "status": status,
                    "studio": studio,
                    "genre": genre,
                    "duration": duration,
                    "rating": rating,
                    "votes": votes,
                    "mpaa": mpaa,
                    "director": director,
                    "writer": writer,
                    "cast": cast,
                    "plot": plot,
                    "imdb": imdb_id,
                    "tvdb": tvdb_id,
                    "poster": poster,
                    "banner": banner,
                    "fanart": fanart,
                    "thumb": thumb,
                    "snum": i["snum"],
                    "enum": i["enum"],
                    "action": "episodes",
                    "unaired": unaired,
                    "_last_watched": i["_last_watched"],
                    "_sort_key": max(i["_last_watched"], premiered),
                }
            except Exception:
                return None

        items = items[:100]
        results = workers.run_pool(items_list, items, max_workers=12)
        self.list = [r for r in results if r]

        try:
            if sortorder == "0":
                self.list = sorted(
                    self.list, key=lambda k: k["premiered"], reverse=True
                )
            else:
                self.list = sorted(
                    self.list, key=lambda k: k["_sort_key"], reverse=True
                )
        except Exception:
            pass

        return self.list

    def continue_listing(self):
        def item_list(imdb, tvdb, snum, enum, tvdb_lang):
            try:
                data = thetvdb.tvdb_series_extended(
                    tvdb, meta="translations", short=False
                )
                if not isinstance(data, dict):
                    return None

                data3 = thetvdb.tvdb_episode_info(tvdb, language="eng") or {}
                eng_eps = list(data3.get("episodes") or [])
                page = 1
                while data3.get("hasNextPage", False) and page < 20:
                    temp = (
                        thetvdb.tvdb_episode_info(tvdb, language="eng", page=page) or {}
                    )
                    eng_eps += temp.get("episodes") or []
                    data3["hasNextPage"] = temp.get("hasNextPage", False)
                    page += 1

                if tvdb_lang != "eng":
                    data2 = thetvdb.tvdb_episode_info(tvdb, language=tvdb_lang) or {}
                    loc_eps = list(data2.get("episodes") or [])
                    page = 1
                    while data2.get("hasNextPage", False) and page < 20:
                        temp = (
                            thetvdb.tvdb_episode_info(
                                tvdb, language=tvdb_lang, page=page
                            )
                            or {}
                        )
                        loc_eps += temp.get("episodes") or []
                        data2["hasNextPage"] = temp.get("hasNextPage", False)
                        page += 1
                else:
                    loc_eps = eng_eps

                snum_int = int(snum)
                enum_int = int(enum)

                ep_matches = [
                    x
                    for x in eng_eps
                    if x.get("seasonNumber", 0) == snum_int
                    and x.get("number", 0) == enum_int
                ]
                if not ep_matches:
                    return None
                episode = ep_matches[0]

                loc_matches = [
                    x
                    for x in loc_eps
                    if x.get("seasonNumber", 0) == snum_int
                    and x.get("number", 0) == enum_int
                ]
                episode_localized = loc_matches[0] if loc_matches else {}

                premiered = episode.get("aired") or ""
                if not premiered or "-00" in premiered:
                    premiered = "0"

                status = (data.get("status") or {}).get("name") or "Ended"
                unaired = ""

                if status == "Ended":
                    pass
                elif premiered == "0":
                    return None
                elif int(re.sub(r"[^0-9]", "", str(premiered))) > int(
                    re.sub(r"[^0-9]", "", str(self.today_date))
                ):
                    unaired = "true"
                    if self.showunaired != "true":
                        return None

                title = episode_localized.get("name") or episode.get("name") or "0"
                season_num = str(episode.get("seasonNumber", 0))
                episode_num = str(episode.get("number", 0))

                translations = data.get("translations") or {}
                name_translations = translations.get("nameTranslations") or []

                tvshowtitle = next(
                    (
                        x.get("name")
                        for x in name_translations
                        if x.get("language") == tvdb_lang
                        and not x.get("isAlias", False)
                    ),
                    next(
                        (
                            x.get("name")
                            for x in name_translations
                            if x.get("language") == "eng"
                            and not x.get("isAlias", False)
                        ),
                        data.get("name"),
                    ),
                ) or "0"

                # Use show's premiere year, not the individual episode's air year
                show_first_aired = str(data.get("firstAired") or "")
                yr_matches = re.findall(r"(\d{4})", show_first_aired) or re.findall(
                    r"(\d{4})", str(premiered)
                )
                year = yr_matches[0] if yr_matches else "0"

                artworks = data.get("artworks") or []
                artworks = sorted(
                    artworks,
                    key=lambda x: (
                        x.get("language") != tvdb_lang,
                        x.get("language") != "eng",
                        -(x.get("score") or 0),
                    ),
                )

                poster = next(
                    (x.get("image") for x in artworks if x.get("type") == 2), "0"
                ) or "0"
                banner = next(
                    (x.get("image") for x in artworks if x.get("type") == 1), "0"
                ) or "0"
                fanart = next(
                    (x.get("image") for x in artworks if x.get("type") == 3), "0"
                ) or "0"

                raw_img = episode.get("image")
                if raw_img:
                    thumb = (
                        str(raw_img)
                        if str(raw_img).startswith("http")
                        else self.tvdb_image + str(raw_img)
                    )
                else:
                    thumb = "0"

                if poster == "0":
                    if fanart != "0":
                        poster = fanart
                    elif banner != "0":
                        poster = banner

                if banner == "0":
                    if fanart != "0":
                        banner = fanart
                    elif poster != "0":
                        banner = poster

                if thumb != "0":
                    poster = thumb
                elif poster != "0":
                    thumb = poster

                studio = (data.get("originalNetwork") or {}).get("name") or "0"
                genre = " / ".join(
                    [x["name"] for x in (data.get("genres") or []) if isinstance(x, dict) and x.get("name")]
                ) or "0"

                dur_val = episode.get("runtime") or data.get("averageRuntime")
                duration = str(dur_val) if dur_val not in (None, "") else "0"

                rating = "0"
                votes = "0"
                mpaa = next(
                    (
                        x.get("name")
                        for x in (data.get("contentRatings") or [])
                        if isinstance(x, dict) and x.get("country") == "usa"
                    ),
                    "0",
                ) or "0"

                director = "0"
                writer = "0"

                cast = [
                    x
                    for x in (data.get("characters") or [])
                    if isinstance(x, dict) and x.get("type") == 3
                ]
                cast = sorted(cast, key=lambda x: x.get("sort") or 100)
                cast = [
                    (
                        x["personName"],
                        x.get("name") or "",
                        x.get("image") or x.get("personImgURL") or "",
                    )
                    for x in cast
                    if x.get("personName")
                ]
                if not cast:
                    cast = "0"

                plot = (
                    episode_localized.get("overview")
                    or episode.get("overview")
                    or "0"
                )

                return {
                    "title": title,
                    "season": season_num,
                    "episode": episode_num,
                    "tvshowtitle": tvshowtitle,
                    "year": year,
                    "premiered": premiered,
                    "status": status,
                    "studio": studio,
                    "genre": genre,
                    "duration": duration,
                    "rating": rating,
                    "votes": votes,
                    "mpaa": mpaa,
                    "director": director,
                    "writer": writer,
                    "cast": cast,
                    "plot": plot,
                    "imdb": imdb,
                    "tvdb": tvdb,
                    "poster": poster,
                    "banner": banner,
                    "fanart": fanart,
                    "thumb": thumb,
                    "snum": snum,
                    "enum": enum,
                    "action": "episodes",
                    "unaired": unaired,
                }
            except Exception:
                return None

        def items_list(i):
            imdb_id, tvdb_id, snum, enum = i
            return cache.get(
                item_list, 720, imdb_id, tvdb_id, snum, enum, self.tvdb_lang
            )

        from resources.lib.modules import player

        try:
            items = player.progress().list(is_series=True)
            if not items:
                syshandle = int(sys.argv[1])
                control.content(syshandle, "episodes")
                control.directory(syshandle)
                views.setView("episodes", {"skin.estuary": 55, "skin.confluence": 504})
                return []

            items = items[:100]
            results = workers.run_pool(items_list, items, max_workers=12)
            self.list = [r for r in results if r]

            self.episodeDirectory(self.list)
            return self.list
        except Exception as e:
            log_utils.log(
                "episodes.continue_listing error: %s" % e, log_utils.LOGWARNING
            )
            self._close_empty()
            return []

    def continue_listing_delete(self, imdb, tvdb, snum, enum):
        from resources.lib.modules import player

        try:
            player.progress().remove(imdb, tvdb, snum, enum)
            control.refresh()
        except Exception:
            pass

    def trakt_episodes_list(self, url, user, lang):
        items = self.trakt_list(url, user) or []

        def items_list(i):
            try:
                cached_item = next(
                    (
                        x
                        for x in (self.blist or [])
                        if x.get("tvdb") == i["tvdb"]
                        and x.get("season") == i["season"]
                        and x.get("episode") == i["episode"]
                    ),
                    None,
                )
                if cached_item is not None and cached_item.get("poster", "0") != "0":
                    return dict(cached_item)
            except Exception:
                pass

            try:
                imdb, tvdb = i["imdb"], i["tvdb"]
                tvshowtitle = i["tvshowtitle"]
                year = i["year"]
                target_season = int(i["season"])
                target_episode = int(i["episode"])

                data = thetvdb.tvdb_series_extended(tvdb, meta="", short=False)
                if not isinstance(data, dict):
                    return None

                data3 = thetvdb.tvdb_episode_info(tvdb, language="eng") or {}
                eng_eps = list(data3.get("episodes") or [])
                page = 1
                while data3.get("hasNextPage", False) and page < 20:
                    temp = (
                        thetvdb.tvdb_episode_info(tvdb, language="eng", page=page) or {}
                    )
                    eng_eps += temp.get("episodes") or []
                    data3["hasNextPage"] = temp.get("hasNextPage", False)
                    page += 1

                if lang != "eng":
                    data2 = thetvdb.tvdb_episode_info(tvdb, language=lang) or {}
                    loc_eps = list(data2.get("episodes") or [])
                    page = 1
                    while data2.get("hasNextPage", False) and page < 20:
                        temp = (
                            thetvdb.tvdb_episode_info(tvdb, language=lang, page=page)
                            or {}
                        )
                        loc_eps += temp.get("episodes") or []
                        data2["hasNextPage"] = temp.get("hasNextPage", False)
                        page += 1
                else:
                    loc_eps = eng_eps

                matched_eps = [
                    x
                    for x in eng_eps
                    if x.get("seasonNumber", 0) == target_season
                    and x.get("number", 0) == target_episode
                ]
                if not matched_eps:
                    return None
                episode = matched_eps[0]

                loc_matches = [
                    x
                    for x in loc_eps
                    if x.get("seasonNumber", 0) == target_season
                    and x.get("number", 0) == target_episode
                ]
                episode_localized = loc_matches[0] if loc_matches else {}

                premiered = episode.get("aired") or i.get("premiered") or ""
                if not premiered or "-00" in premiered:
                    premiered = "0"

                status = (data.get("status") or {}).get("name") or "Ended"

                title = (
                    episode_localized.get("name")
                    or episode.get("name")
                    or i.get("title")
                    or "0"
                )

                season_num = str(episode.get("seasonNumber", target_season))
                episode_num = str(episode.get("number", target_episode))

                artworks = data.get("artworks") or []
                artworks = sorted(
                    artworks,
                    key=lambda x: (
                        x.get("language") != lang,
                        x.get("language") != "eng",
                        -(x.get("score") or 0),
                    ),
                )

                poster = next(
                    (x.get("image") for x in artworks if x.get("type") == 2), "0"
                ) or "0"
                banner = next(
                    (x.get("image") for x in artworks if x.get("type") == 1), "0"
                ) or "0"
                fanart = next(
                    (x.get("image") for x in artworks if x.get("type") == 3), "0"
                ) or "0"

                raw_img = episode.get("image")
                if raw_img:
                    thumb = (
                        str(raw_img)
                        if str(raw_img).startswith("http")
                        else self.tvdb_image + str(raw_img)
                    )
                else:
                    thumb = "0"

                if poster == "0":
                    if fanart != "0":
                        poster = fanart
                    elif banner != "0":
                        poster = banner

                if banner == "0":
                    if fanart != "0":
                        banner = fanart
                    elif poster != "0":
                        banner = poster

                if thumb != "0":
                    poster = thumb
                elif poster != "0":
                    thumb = poster

                studio = (data.get("originalNetwork") or {}).get("name") or "0"
                genre = " / ".join(
                    [x["name"] for x in (data.get("genres") or []) if isinstance(x, dict) and x.get("name")]
                ) or "0"

                dur_val = episode.get("runtime") or data.get("averageRuntime")
                duration = str(dur_val) if dur_val not in (None, "") else "0"

                rating = "0"
                votes = "0"
                mpaa = next(
                    (
                        x.get("name")
                        for x in (data.get("contentRatings") or [])
                        if isinstance(x, dict) and x.get("country") == "usa"
                    ),
                    "0",
                ) or "0"

                director = "0"
                writer = "0"

                cast = [
                    x
                    for x in (data.get("characters") or [])
                    if isinstance(x, dict) and x.get("type") == 3
                ]
                cast = sorted(cast, key=lambda x: x.get("sort") or 100)
                cast = [
                    (
                        x["personName"],
                        x.get("name") or "",
                        x.get("image") or x.get("personImgURL") or "",
                    )
                    for x in cast
                    if x.get("personName")
                ]
                if not cast:
                    cast = "0"

                plot = (
                    episode_localized.get("overview")
                    or episode.get("overview")
                    or i.get("plot")
                    or "0"
                )

                return {
                    "title": title,
                    "season": season_num,
                    "episode": episode_num,
                    "tvshowtitle": tvshowtitle,
                    "year": year,
                    "premiered": premiered,
                    "status": status,
                    "studio": studio,
                    "genre": genre,
                    "duration": duration,
                    "rating": rating,
                    "votes": votes,
                    "mpaa": mpaa,
                    "director": director,
                    "writer": writer,
                    "cast": cast,
                    "plot": plot,
                    "imdb": imdb,
                    "tvdb": tvdb,
                    "poster": poster,
                    "banner": banner,
                    "fanart": fanart,
                    "thumb": thumb,
                }
            except Exception:
                return None

        items = items[:100]
        results = workers.run_pool(items_list, items, max_workers=12)
        self.list = [r for r in results if r]

        return self.list

    def trakt_user_list(self, url, user):
        items = []
        try:
            items = trakt.getTraktAsJson(url) or []
        except Exception:
            items = []

        for item in items:
            try:
                try:
                    name = item["list"]["name"]
                except Exception:
                    name = item["name"]
                name = client.replaceHTMLCodes(name)

                try:
                    list_url = (
                        trakt.slug(item["list"]["user"]["username"]),
                        item["list"]["ids"]["slug"],
                    )
                except Exception:
                    list_url = ("me", item["ids"]["slug"])
                list_url = self.traktlist_link % list_url

                self.list.append({"name": name, "url": list_url, "context": list_url})
            except Exception:
                pass

        self.list = sorted(self.list, key=lambda k: utils.title_key(k["name"]))
        return self.list

    def tvmaze_list(self, url, limit):
        try:
            result = client.request(url, decode=True)
            if not result:
                return []

            itemlist = []
            items = json.loads(result)
            if not isinstance(items, list):
                return []
        except Exception:
            return []

        for item in items:
            try:
                show = item.get("show") or {}
                if "english" not in (show.get("language") or "").lower():
                    continue

                if limit and "scripted" not in (show.get("type") or "").lower():
                    continue

                title = item.get("name")
                if not title:
                    continue
                title = client.replaceHTMLCodes(title)

                season = item.get("season")
                if season is None:
                    continue
                season = re.sub(r"[^0-9]", "", "%01d" % int(season))
                if not season or season == "0":
                    continue

                episode = item.get("number")
                if episode is None:
                    continue
                episode = re.sub(r"[^0-9]", "", "%01d" % int(episode))
                if not episode or episode == "0":
                    continue

                tvshowtitle = show.get("name")
                if not tvshowtitle:
                    continue
                tvshowtitle = client.replaceHTMLCodes(tvshowtitle)

                show_premiered = show.get("premiered") or ""
                yr_matches = re.findall(r"(\d{4})", str(show_premiered))
                if not yr_matches:
                    continue
                year = yr_matches[0]

                externals = show.get("externals") or {}
                imdb_raw = externals.get("imdb")
                if not imdb_raw:
                    imdb_id = "0"
                else:
                    imdb_id = "tt" + re.sub(r"[^0-9]", "", str(imdb_raw))

                tvdb_raw = externals.get("thetvdb")
                if not tvdb_raw:
                    continue
                tvdb_id = re.sub(r"[^0-9]", "", str(tvdb_raw))
                if not tvdb_id:
                    continue

                poster = (show.get("image") or {}).get("original") or "0"
                thumb1 = poster
                thumb2 = (item.get("image") or {}).get("original") or "0"
                thumb = thumb2 if thumb2 != "0" else thumb1

                premiered = item.get("airdate") or "0"
                try:
                    premiered = re.findall(r"(\d{4}-\d{2}-\d{2})", str(premiered))[0]
                except Exception:
                    premiered = "0"

                studio = (
                    (show.get("network") or show.get("webChannel") or {}).get("name")
                    or "0"
                )

                genres_raw = show.get("genres") or []
                genre = " / ".join([g.title() for g in genres_raw if isinstance(g, str) and g]) or "0"

                rt_raw = show.get("runtime")
                duration = str(rt_raw) if rt_raw not in (None, "") else "0"

                rating_raw = (show.get("rating") or {}).get("average")
                rating = str(rating_raw) if rating_raw not in (None, "", 0, 0.0, "0.0") else "0"

                plot = show.get("summary") or "0"
                plot = re.sub(r"<.+?>|</.+?>|\n", "", plot)
                plot = client.replaceHTMLCodes(plot)

                itemlist.append(
                    {
                        "title": title,
                        "season": season,
                        "episode": episode,
                        "tvshowtitle": tvshowtitle,
                        "year": year,
                        "premiered": premiered,
                        "status": "Continuing",
                        "studio": studio,
                        "genre": genre,
                        "duration": duration,
                        "rating": rating,
                        "plot": plot,
                        "imdb": imdb_id,
                        "tvdb": tvdb_id,
                        "poster": poster,
                        "thumb": thumb,
                    }
                )
            except Exception:
                pass

        itemlist = itemlist[::-1]

        return itemlist

    def episodeDirectory(self, items):
        if items is None or len(items) == 0:
            control.idle()
            self._close_empty()
            return

        sysaddon = sys.argv[0]

        syshandle = int(sys.argv[1])

        addonPoster, addonBanner = control.addonPoster(), control.addonBanner()

        addonFanart, settingFanart = control.addonFanart(), control.setting("fanart")

        traktCredentials = trakt.getTraktCredentialsInfo()

        try:
            isOld = False
            control.item(offscreen=True).getArt("type")
        except Exception:
            isOld = True

        isPlayable = (
            "true"
            if not control.is_plugin_container()
            else "false"
        )

        indicators = playcount.getTVShowIndicators(refresh=True)

        try:
            multi = [i["tvshowtitle"] for i in items]
        except Exception:
            multi = []
        multi = len([x for y, x in enumerate(multi) if x not in multi[:y]])
        multi = multi > 1

        try:
            sysaction = items[0].get("action", "")
        except Exception:
            sysaction = ""

        isFolder = sysaction == "episodes"

        playbackMenu = (
            control.lang(32063)
            if control.setting("hosts.mode") == "2"
            else control.lang(32064)
        )

        watchedMenu = (
            control.lang(32068)
            if trakt.getTraktIndicatorsInfo()
            else control.lang(32066)
        )

        unwatchedMenu = (
            control.lang(32069)
            if trakt.getTraktIndicatorsInfo()
            else control.lang(32067)
        )

        queueMenu = control.lang(32065)

        traktManagerMenu = control.lang(32070)

        tvshowBrowserMenu = control.lang(32071)

        addToLibrary = control.lang(32551)

        for i in items:
            try:
                if "label" not in i:
                    i["label"] = i["title"]

                if i["label"] == "0":
                    label = "%sx%02d . %s %s" % (
                        i["season"],
                        int(i["episode"]),
                        "Episode",
                        i["episode"],
                    )
                else:
                    label = "%sx%02d . %s" % (
                        i["season"],
                        int(i["episode"]),
                        i["label"],
                    )
                if multi:
                    label = "%s - %s" % (i["tvshowtitle"], label)

                try:
                    if i.get("unaired") == "true":
                        label = "[COLOR darkred][I]%s[/I][/COLOR]" % label
                except Exception:
                    pass

                imdb, tvdb, year, season, episode = (
                    i["imdb"],
                    i["tvdb"],
                    i["year"],
                    i["season"],
                    i["episode"],
                )

                systitle = urllib.parse.quote_plus(i["title"])
                systvshowtitle = urllib.parse.quote_plus(i["tvshowtitle"])
                syspremiered = urllib.parse.quote_plus(i["premiered"])

                meta = dict((k, v) for k, v in i.items() if not v == "0")
                meta.update({"mediatype": "episode"})
                meta.update(
                    {
                        "trailer": "%s?action=trailer&name=%s&imdb=%s"
                        % (sysaddon, systvshowtitle, imdb)
                    }
                )
                if "duration" not in i or i["duration"] == "0":
                    meta.update({"duration": "60"})
                try:
                    meta.update({"duration": str(int(meta["duration"]) * 60)})
                except Exception:
                    pass
                try:
                    meta.update({"genre": cleangenre.lang(meta["genre"], self.lang)})
                except Exception:
                    pass
                try:
                    meta.update({"year": re.findall(r"(\d{4})", i["premiered"])[0]})
                except Exception:
                    pass
                try:
                    meta.update({"title": i["label"]})
                except Exception:
                    pass

                sysmeta = urllib.parse.quote_plus(json.dumps(meta))

                url = (
                    "%s?action=play&title=%s&year=%s&imdb=%s&tvdb=%s&season=%s&episode=%s&tvshowtitle=%s&premiered=%s&meta=%s&t=%s"
                    % (
                        sysaddon,
                        systitle,
                        year,
                        imdb,
                        tvdb,
                        season,
                        episode,
                        systvshowtitle,
                        syspremiered,
                        sysmeta,
                        self.systime,
                    )
                )
                sysurl = urllib.parse.quote_plus(url)

                if isFolder:
                    url = (
                        "%s?action=episodes&tvshowtitle=%s&year=%s&imdb=%s&tvdb=%s&season=%s&episode=%s"
                        % (sysaddon, systvshowtitle, year, imdb, tvdb, season, episode)
                    )
                elif isPlayable == "true" and control.setting("hosts.mode") == "1":
                    url += "&select=2"

                cm = []

                cm.append((queueMenu, "RunPlugin(%s?action=queueItem)" % sysaddon))

                if multi:
                    cm.append(
                        (
                            tvshowBrowserMenu,
                            "Container.Update(%s?action=seasons&tvshowtitle=%s&year=%s&imdb=%s&tvdb=%s,return)"
                            % (sysaddon, systvshowtitle, year, imdb, tvdb),
                        )
                    )

                try:
                    if action == "tvContinue":
                        cm.append(
                            (
                                control.lang(32625),
                                "RunPlugin(%s?action=tvContinueDelete&imdb=%s&tvdb=%s&season=%s&episode=%s)"
                                % (sysaddon, imdb, tvdb, season, episode),
                            )
                        )
                except Exception:
                    pass

                try:
                    overlay = int(
                        playcount.getEpisodeOverlay(
                            indicators, imdb, tvdb, season, episode
                        )
                    )
                    if overlay == 7:
                        cm.append(
                            (
                                unwatchedMenu,
                                "RunPlugin(%s?action=episodePlaycount&imdb=%s&tvdb=%s&season=%s&episode=%s&query=6)"
                                % (sysaddon, imdb, tvdb, season, episode),
                            )
                        )
                        meta.update({"playcount": 1, "overlay": 7})
                    else:
                        cm.append(
                            (
                                watchedMenu,
                                "RunPlugin(%s?action=episodePlaycount&imdb=%s&tvdb=%s&season=%s&episode=%s&query=7)"
                                % (sysaddon, imdb, tvdb, season, episode),
                            )
                        )
                        meta.update({"playcount": 0, "overlay": 6})
                except Exception:
                    pass

                if traktCredentials:
                    cm.append(
                        (
                            traktManagerMenu,
                            "RunPlugin(%s?action=traktManager&name=%s&tvdb=%s&content=tvshow)"
                            % (sysaddon, systvshowtitle, tvdb),
                        )
                    )

                if not isFolder:
                    cm.append(
                        (
                            playbackMenu,
                            "RunPlugin(%s?action=alterSources&url=%s&meta=%s)"
                            % (sysaddon, sysurl, sysmeta),
                        )
                    )

                if isOld:
                    cm.append((control.lang2(19033), "Action(Info)"))

                cm.append(
                    (
                        addToLibrary,
                        "RunPlugin(%s?action=tvshowToLibrary&tvshowtitle=%s&year=%s&imdb=%s&tvdb=%s)"
                        % (sysaddon, systvshowtitle, year, imdb, tvdb),
                    )
                )

                item = control.item(label=label, offscreen=True)

                art = {}

                if "poster" in i and not i["poster"] == "0":
                    art.update(
                        {
                            "poster": i["poster"],
                            "tvshow.poster": i["poster"],
                            "season.poster": i["poster"],
                        }
                    )
                else:
                    art.update({"poster": addonPoster})

                if "thumb" in i and not i["thumb"] == "0":
                    art.update({"icon": i["thumb"], "thumb": i["thumb"]})
                elif "fanart" in i and not i["fanart"] == "0":
                    art.update({"icon": i["fanart"], "thumb": i["fanart"]})
                elif "poster" in i and not i["poster"] == "0":
                    art.update({"icon": i["poster"], "thumb": i["poster"]})
                else:
                    art.update({"icon": addonFanart, "thumb": addonFanart})

                if "banner" in i and not i["banner"] == "0":
                    art.update({"banner": i["banner"]})
                elif "fanart" in i and not i["fanart"] == "0":
                    art.update({"banner": i["fanart"]})
                else:
                    art.update({"banner": addonBanner})

                if "clearart" in i and not i["clearart"] == "0":
                    art.update({"clearart": i["clearart"]})
                if "clearlogo" in i and not i["clearlogo"] == "0":
                    art.update({"clearlogo": i["clearlogo"]})

                if settingFanart == "true" and "fanart" in i and not i["fanart"] == "0":
                    art.update({"fanart": i["fanart"]})
                elif addonFanart:
                    art.update({"fanart": addonFanart})
                if art.get("fanart"):
                    art.setdefault("landscape", art["fanart"])

                item.setArt(art)
                item.addContextMenuItems(cm)
                if not isFolder:
                    item.setProperty("IsPlayable", isPlayable)
                control.set_info(
                    item, meta, setUniqueIDs={"imdb": imdb, "tvdb": tvdb}
                )

                control.addItem(
                    handle=syshandle, url=url, listitem=item, isFolder=isFolder
                )
            except Exception as e:
                log_utils.log(
                    "episodes.episodeDirectory item error: %s" % e, log_utils.LOGWARNING
                )
                continue

        control.content(syshandle, "episodes")
        control.directory(syshandle, cacheToDisc=True)
        views.setView("episodes", {"skin.estuary": 55, "skin.confluence": 504})

    def addDirectory(self, items, queue=False):
        if items is None or len(items) == 0:
            control.idle()
            self._close_empty()
            return

        sysaddon = sys.argv[0]

        syshandle = int(sys.argv[1])

        addonFanart, addonThumb, artPath = (
            control.addonFanart(),
            control.addonThumb(),
            control.artPath(),
        )

        queueMenu = control.lang(32065)

        for i in items:
            try:
                name = i["name"]

                if i["image"].startswith("http"):
                    thumb = i["image"]
                elif artPath is not None:
                    thumb = os.path.join(artPath, i["image"])
                else:
                    thumb = addonThumb

                url = "%s?action=%s" % (sysaddon, i["action"])
                try:
                    url += "&url=%s" % urllib.parse.quote_plus(i["url"])
                except Exception:
                    pass

                cm = []

                if queue:
                    cm.append((queueMenu, "RunPlugin(%s?action=queueItem)" % sysaddon))

                item = control.item(label=name, offscreen=True)

                dir_art = {"icon": thumb, "thumb": thumb}
                if addonFanart:
                    dir_art["fanart"] = addonFanart
                item.setArt(dir_art)

                item.addContextMenuItems(cm)

                control.addItem(handle=syshandle, url=url, listitem=item, isFolder=True)
            except Exception:
                pass

        control.content(syshandle, "addons")
        control.directory(syshandle, cacheToDisc=True)
