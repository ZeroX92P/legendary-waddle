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


import json
import os
import re
import sys
import traceback
import urllib.parse
from datetime import datetime, timedelta, timezone

from resources.lib.indexers import navigator
from resources.lib.modules import (
    cache,
    cleangenre,
    cleantitle,
    client,
    control,
    imdb,
    keystore,
    log_utils,
    metacache,
    playcount,
    thetvdb,
    tmdb,
    trakt,
    utils,
    views,
    workers,
)
from resources.lib.modules.imdb import resolve_imdb_from_title  # noqa: E402,F401

params = (
    dict(urllib.parse.parse_qsl(sys.argv[2].lstrip("?")))
    if len(sys.argv) > 2
    else dict()
)

action = params.get("action")


class tvshows:
    def __init__(self):
        self.list = []

        self.imdb_link = "https://www.imdb.com"
        self.trakt_link = "https://api.trakt.tv"
        self.tvmaze_link = "https://www.tvmaze.com"
        self.logo_link = "https://i.imgur.com/"
        self.datetime = datetime.now(timezone.utc) - timedelta(hours=5)
        self.trakt_user = control.setting("trakt.user").strip()
        self.imdb_user = control.setting("imdb.user").replace("ur", "")
        self.fanart_tv_user = control.setting("fanart.tv.user")
        self.user = control.setting("fanart.tv.user") + str("")
        api_langs = control.apiLanguage()
        self.tvdb_lang = api_langs["tvdb"]
        self.lang = api_langs["imdb"]
        self.imdb_lang = self.lang

        self.search_link = "https://api.trakt.tv/search/show?limit=20&page=1&query="
        self.search_by_imdb_link = "https://api.trakt.tv/search/imdb/%s?type=show"
        self.tmdb_link = "https://api.themoviedb.org"
        self.imdbsearch_link = (
            "https://www.imdb.com/pseudoimdb_search/?action=search&data=%s"
        )
        self.tmdbsearch_link = (
            "https://api.themoviedb.org/pseudotmdb_search/?action=search&data=%s"
        )
        self.tvmaze_info_link = "https://api.tvmaze.com/shows/%s"
        self.fanart_tv_art_link = "https://webservice.fanart.tv/v3/tv/%s"
        self.fanart_tv_level_link = "https://webservice.fanart.tv/v3/level"

        self.persons_link = (
            "https://www.imdb.com/pseudoimdb_persons/?action=search&name="
        )
        self.personlist_link = "https://www.imdb.com/pseudoimdb_persons/?action=list"
        self.popular_link = "https://www.imdb.com/pseudoimdb_search/?action=popular"
        self.airing_link = "https://www.imdb.com/pseudoimdb_search/?action=airing"
        self.active_link = "https://www.imdb.com/search/title?title_type=tv_series,mini_series&num_votes=10,&production_status=active&sort=moviemeter,asc&count=40&start=1"
        self.premiere_link = "https://www.imdb.com/pseudoimdb_search/?action=premiere"
        self.rating_link = "https://www.imdb.com/pseudoimdb_search/?action=rating"
        self.views_link = "https://www.imdb.com/pseudoimdb_search/?action=views"
        self.person_link = (
            "https://www.imdb.com/pseudoimdb_search/?action=person&data=%s"
        )
        self.genre_link = "https://www.imdb.com/pseudoimdb_search/?action=genre&data=%s"
        self.keyword_link = (
            "https://www.imdb.com/pseudoimdb_search/?action=keyword&data=%s"
        )
        self.language_link = (
            "https://www.imdb.com/pseudoimdb_search/?action=language&data=%s"
        )
        self.certification_link = (
            "https://www.imdb.com/pseudoimdb_search/?action=certification&data=%s"
        )
        self.trending_link = "https://api.trakt.tv/shows/trending?limit=40&page=1"

        self.traktlists_link = "https://api.trakt.tv/users/me/lists"
        self.traktlikedlists_link = (
            "https://api.trakt.tv/users/likes/lists?limit=1000000"
        )
        self.traktlist_link = "https://api.trakt.tv/users/%s/lists/%s/items"
        self.traktcollection_link = "https://api.trakt.tv/users/me/collection/shows"
        self.traktwatchlist_link = "https://api.trakt.tv/users/me/watchlist/shows"
        self.traktfeatured_link = "https://api.trakt.tv/recommendations/shows?limit=40"
        self.imdblists_link = (
            "https://www.imdb.com/user/ur%s/lists?tab=all&sort=mdfd&order=desc&filter=titles"
            % self.imdb_user
        )
        self.imdblist_link = "https://www.imdb.com/list/%s/?view=detail&sort=alpha,asc&title_type=tvSeries,miniSeries&start=1"
        self.imdblist2_link = "https://www.imdb.com/list/%s/?view=detail&sort=date_added,desc&title_type=tvSeries,miniSeries&start=1"
        self.imdbwatchlist_link = (
            "https://www.imdb.com/user/ur%s/watchlist?sort=alpha,asc" % self.imdb_user
        )
        self.imdbwatchlist2_link = (
            "https://www.imdb.com/user/ur%s/watchlist?sort=date_added,desc"
            % self.imdb_user
        )

    def get(self, url, idx=True, create_directory=True):
        try:
            try:
                url = getattr(self, url + "_link")
            except Exception:
                pass

            u = ""
            try:
                u = urllib.parse.urlparse(url).netloc.lower()
            except Exception:
                u = ""

            if u and u in self.trakt_link and not trakt.hasApiKey():
                trakt.apiKeyNotice()
                self.list = []
                if idx and create_directory:
                    self.tvshowDirectory(self.list)
                return self.list

            if u and u in self.tmdb_link and "/pseudotmdb_search" in url:
                self.list = cache.get(self.tmdb_search, 1, url) or []
                if idx:
                    self.worker(level=0)

            elif u and u in self.trakt_link and "/users/" in url:
                try:
                    if "/users/me/" not in url:
                        raise Exception()
                    if (trakt.getActivity() or 0) > cache.timeout(
                        self.trakt_list, url, self.trakt_user
                    ):
                        raise Exception()
                    self.list = cache.get(self.trakt_list, 720, url, self.trakt_user) or []
                except Exception:
                    self.list = cache.get(self.trakt_list, 0, url, self.trakt_user) or []

                if "/users/me/" in url and "/collection/" in url:
                    self.list = sorted(
                        self.list, key=lambda k: utils.title_key(k["title"])
                    )

                if idx:
                    self.worker()

            elif u and u in self.trakt_link and "/search/" in url:
                self.list = cache.get(self.trakt_list, 1, url, self.trakt_user) or []
                if idx:
                    self.worker(level=0)

            elif u and u in self.trakt_link:
                self.list = cache.get(self.trakt_list, 24, url, self.trakt_user) or []
                if idx:
                    self.worker()

            elif u and u in self.imdb_link and ("/user/" in url or "/list/" in url):
                self.list = cache.get(self.imdb_list, 0, url) or []
                if idx:
                    self.worker()

            elif u and u in self.imdb_link and "/pseudoimdb_search" in url:
                self.list = cache.get(self.imdb_search, 24, url) or []
                if idx:
                    self.worker()

            elif u and u in self.tvmaze_link:
                self.list = cache.get(self.tvmaze_list, 168, url) or []
                if idx:
                    self.worker()

            if idx and create_directory:
                self.tvshowDirectory(self.list)
            return self.list
        except Exception:
            log_utils.log(
                "tvshows.get error (%s): %s" % (url, traceback.format_exc()),
                log_utils.LOGWARNING,
            )
            if idx and create_directory:
                self._close_empty()
            return self.list

    def search(self, source=None):
        nav = navigator.navigator()
        if not source:
            nav.addDirectoryItem(
                32628, "tvSearch&source=imdb", "search.png", "DefaultTVShows.png"
            )
            nav.addDirectoryItem(
                32629, "tvSearch&source=tmdb", "search.png", "DefaultTVShows.png"
            )
            nav.addDirectoryItem(
                32630, "tvSearch&source=trakt", "search.png", "DefaultTVShows.png"
            )
            nav.endDirectory()
            return

        nav.addDirectoryItem(
            32603,
            "tvSearchnew&source=%s" % source,
            "search.png",
            "DefaultTVShows.png",
        )
        terms = cache.search_history_list("tvshow", source)
        for term in terms:
            nav.addDirectoryItem(
                term,
                "tvSearchterm&name=%s&source=%s"
                % (urllib.parse.quote_plus(term), source),
                "search.png",
                "DefaultTVShows.png",
            )
        if terms:
            nav.addDirectoryItem(
                32605,
                "clearCacheSearch&content=tvshow&source=%s" % source,
                "tools.png",
                "DefaultAddonProgram.png",
            )
        nav.endDirectory()

    def _search_url(self, q, source):
        q = q.strip()
        if source == "imdb":
            return self.imdbsearch_link % urllib.parse.quote_plus(q)
        if source == "tmdb":
            return self.tmdbsearch_link % urllib.parse.quote_plus(q)
        if re.match(r"tt\d+", q):
            return self.search_by_imdb_link % urllib.parse.quote_plus(q)
        return self.search_link + urllib.parse.quote_plus(q)

    def _close_empty(self):
        try:
            control.directory(int(sys.argv[1]), succeeded=False)
        except Exception:
            pass

    def search_new(self, source="trakt"):
        control.idle()

        if source == "trakt" and not trakt.hasApiKey():
            trakt.apiKeyNotice()
            return self._close_empty()

        t = control.lang(32010)
        k = control.keyboard("", t)
        k.doModal()
        q = k.getText() if k.isConfirmed() else None

        if q == None or q == "":
            return self._close_empty()

        cache.search_history_add("tvshow", source, q)
        control.busy(message="%s: %s" % (control.lang(32010), q))
        try:
            self.get(self._search_url(q, source))
        finally:
            control.idle()

    def search_term(self, name, source="trakt"):
        control.idle()

        if source == "trakt" and not trakt.hasApiKey():
            trakt.apiKeyNotice()
            return self._close_empty()

        term = urllib.parse.unquote_plus(name)
        control.busy(message="%s: %s" % (control.lang(32010), term))
        try:
            self.get(self._search_url(term, source))
        finally:
            control.idle()

    def person(self):
        try:
            control.idle()

            t = control.lang(32010)
            k = control.keyboard("", t)
            k.doModal()
            q = k.getText() if k.isConfirmed() else None

            if not q:
                self._close_empty()
                return

            control.busy(message="%s: %s" % (control.lang(32010), q))
            try:
                self.persons(self.persons_link + urllib.parse.quote_plus(q))
            finally:
                control.idle()
        except Exception:
            self._close_empty()
            return

    def genres(self):
        genres = [
            ("Action", "Action", True),
            ("Adventure", "Adventure", True),
            ("Animation", "Animation", True),
            ("Anime", "anime", False),
            ("Biography", "Biography", True),
            ("Comedy", "Comedy", True),
            ("Crime", "Crime", True),
            ("Drama", "Drama", True),
            ("Family", "Family", True),
            ("Fantasy", "Fantasy", True),
            ("Game-Show", "Game-Show", True),
            ("History", "History", True),
            ("Horror", "Horror", True),
            ("Music", "Music", True),
            ("Musical", "Musical", True),
            ("Mystery", "Mystery", True),
            ("News", "News", True),
            ("Reality-TV", "Reality-TV", True),
            ("Romance", "Romance", True),
            ("Science Fiction", "Sci-Fi", True),
            ("Sport", "Sport", True),
            ("Talk-Show", "Talk-Show", True),
            ("Thriller", "Thriller", True),
            ("War", "War", True),
            ("Western", "Western", True),
        ]

        for i in genres:
            self.list.append(
                {
                    "name": cleangenre.lang(i[0], self.lang),
                    "url": self.genre_link % i[1] if i[2] else self.keyword_link % i[1],
                    "image": "genres.png",
                    "action": "tvshows",
                }
            )

        self.addDirectory(self.list)
        return self.list

    def networks(self):
        networks = [
            ("A&E", "/networks/29/ae", "https://i.imgur.com/xLDfHjH.png"),
            ("ABC", "/networks/3/abc", "https://i.imgur.com/qePLxos.png"),
            ("AMC", "/networks/20/amc", "https://i.imgur.com/ndorJxi.png"),
            ("AT-X", "/networks/167/at-x", "https://i.imgur.com/JshJYGN.png"),
            (
                "Adult Swim",
                "/networks/10/adult-swim",
                "https://i.imgur.com/jCqbRcS.png",
            ),
            ("Amazon", "/webchannels/3/amazon", "https://i.imgur.com/ru9DDlL.png"),
            (
                "Animal Planet",
                "/networks/92/animal-planet",
                "https://i.imgur.com/olKc4RP.png",
            ),
            (
                "Audience",
                "/networks/31/audience-network",
                "https://i.imgur.com/5Q3mo5A.png",
            ),
            (
                "BBC America",
                "/networks/15/bbc-america",
                "https://i.imgur.com/TUHDjfl.png",
            ),
            ("BBC Four", "/networks/51/bbc-four", "https://i.imgur.com/PNDalgw.png"),
            ("BBC One", "/networks/12/bbc-one", "https://i.imgur.com/u8x26te.png"),
            (
                "BBC Three",
                "/webchannels/71/bbc-three",
                "https://i.imgur.com/SDLeLcn.png",
            ),
            ("BBC Two", "/networks/37/bbc-two", "https://i.imgur.com/SKeGH1a.png"),
            ("BET", "/networks/56/bet", "https://i.imgur.com/ZpGJ5UQ.png"),
            ("Bravo", "/networks/52/bravo", "https://i.imgur.com/TmEO3Tn.png"),
            ("CBC", "/networks/36/cbc", "https://i.imgur.com/unQ7WCZ.png"),
            ("CBS", "/networks/2/cbs", "https://i.imgur.com/8OT8igR.png"),
            ("CTV", "/networks/48/ctv", "https://i.imgur.com/qUlyVHz.png"),
            ("CW", "/networks/5/the-cw", "https://i.imgur.com/Q8tooeM.png"),
            ("CW Seed", "/webchannels/13/cw-seed", "https://i.imgur.com/nOdKoEy.png"),
            (
                "Cartoon Network",
                "/networks/11/cartoon-network",
                "https://i.imgur.com/zmOLbbI.png",
            ),
            ("Channel 4", "/networks/45/channel-4", "https://i.imgur.com/6ZA9UHR.png"),
            ("Channel 5", "/networks/135/channel-5", "https://i.imgur.com/5ubnvOh.png"),
            ("Cinemax", "/networks/19/cinemax", "https://i.imgur.com/zWypFNI.png"),
            (
                "Comedy Central",
                "/networks/23/comedy-central",
                "https://i.imgur.com/ko6XN77.png",
            ),
            ("Crackle", "/webchannels/4/crackle", "https://i.imgur.com/53kqZSY.png"),
            (
                "Discovery Channel",
                "/networks/66/discovery-channel",
                "https://i.imgur.com/8UrXnAB.png",
            ),
            (
                "Discovery ID",
                "/networks/89/investigation-discovery",
                "https://i.imgur.com/07w7BER.png",
            ),
            (
                "Disney Channel",
                "/networks/78/disney-channel",
                "https://i.imgur.com/ZCgEkp6.png",
            ),
            ("Disney XD", "/networks/25/disney-xd", "https://i.imgur.com/PAJJoqQ.png"),
            ("E! Entertainment", "/networks/43/e", "https://i.imgur.com/3Delf9f.png"),
            ("E4", "/networks/41/e4", "https://i.imgur.com/frpunK8.png"),
            ("FOX", "/networks/4/fox", "https://i.imgur.com/6vc0Iov.png"),
            ("FX", "/networks/13/fx", "https://i.imgur.com/aQc1AIZ.png"),
            ("Freeform", "/networks/26/freeform", "https://i.imgur.com/f9AqoHE.png"),
            ("HBO", "/networks/8/hbo", "https://i.imgur.com/Hyu8ZGq.png"),
            ("HGTV", "/networks/192/hgtv", "https://i.imgur.com/INnmgLT.png"),
            (
                "Hallmark",
                "/networks/50/hallmark-channel",
                "https://i.imgur.com/zXS64I8.png",
            ),
            (
                "History Channel",
                "/networks/53/history",
                "https://i.imgur.com/LEMgy6n.png",
            ),
            ("ITV", "/networks/35/itv", "https://i.imgur.com/5Hxp5eA.png"),
            ("Lifetime", "/networks/18/lifetime", "https://i.imgur.com/tvYbhen.png"),
            ("MTV", "/networks/22/mtv", "https://i.imgur.com/QM6DpNW.png"),
            ("NBC", "/networks/1/nbc", "https://i.imgur.com/yPRirQZ.png"),
            (
                "National Geographic",
                "/networks/42/national-geographic-channel",
                "https://i.imgur.com/XCGNKVQ.png",
            ),
            ("Netflix", "/webchannels/1/netflix", "https://i.imgur.com/jI5c3bw.png"),
            (
                "Nickelodeon",
                "/networks/27/nickelodeon",
                "https://i.imgur.com/OUVoqYc.png",
            ),
            ("PBS", "/networks/85/pbs", "https://i.imgur.com/r9qeDJY.png"),
            ("Showtime", "/networks/9/showtime", "https://i.imgur.com/SawAYkO.png"),
            ("Sky1", "/networks/63/sky-1", "https://i.imgur.com/xbgzhPU.png"),
            ("Starz", "/networks/17/starz", "https://i.imgur.com/Z0ep2Ru.png"),
            ("Sundance", "/networks/33/sundance-tv", "https://i.imgur.com/qldG5p2.png"),
            ("Syfy", "/networks/16/syfy", "https://i.imgur.com/9yCq37i.png"),
            ("TBS", "/networks/32/tbs", "https://i.imgur.com/RVCtt4Z.png"),
            ("TLC", "/networks/80/tlc", "https://i.imgur.com/c24MxaB.png"),
            ("TNT", "/networks/14/tnt", "https://i.imgur.com/WnzpAGj.png"),
            ("TV Land", "/networks/57/tvland", "https://i.imgur.com/1nIeDA5.png"),
            (
                "Travel Channel",
                "/networks/82/travel-channel",
                "https://i.imgur.com/mWXv7SF.png",
            ),
            ("TruTV", "/networks/84/trutv", "https://i.imgur.com/HnB3zfc.png"),
            ("USA", "/networks/30/usa-network", "https://i.imgur.com/Doccw9E.png"),
            ("VH1", "/networks/55/vh1", "https://i.imgur.com/IUtHYzA.png"),
            ("WGN", "/networks/28/wgn-america", "https://i.imgur.com/TL6MzgO.png"),
        ]

        for i in networks:
            self.list.append(
                {
                    "name": i[0],
                    "url": self.tvmaze_link + i[1],
                    "image": i[2],
                    "action": "tvshows",
                }
            )
        self.addDirectory(self.list)
        return self.list

    def languages(self):
        languages = [
            ("Arabic", "ar"),
            ("Bosnian", "bs"),
            ("Bulgarian", "bg"),
            ("Chinese", "zh"),
            ("Croatian", "hr"),
            ("Dutch", "nl"),
            ("English", "en"),
            ("Finnish", "fi"),
            ("French", "fr"),
            ("German", "de"),
            ("Greek", "el"),
            ("Hebrew", "he"),
            ("Hindi", "hi"),
            ("Hungarian", "hu"),
            ("Icelandic", "is"),
            ("Italian", "it"),
            ("Japanese", "ja"),
            ("Korean", "ko"),
            ("Norwegian", "no"),
            ("Persian", "fa"),
            ("Polish", "pl"),
            ("Portuguese", "pt"),
            ("Punjabi", "pa"),
            ("Romanian", "ro"),
            ("Russian", "ru"),
            ("Serbian", "sr"),
            ("Spanish", "es"),
            ("Swedish", "sv"),
            ("Turkish", "tr"),
            ("Ukrainian", "uk"),
        ]

        for i in languages:
            self.list.append(
                {
                    "name": str(i[0]),
                    "url": self.language_link % i[1],
                    "image": "languages.png",
                    "action": "tvshows",
                }
            )
        self.addDirectory(self.list)
        return self.list

    def certifications(self):
        certificates = ["TV-G", "TV-PG", "TV-14", "TV-MA"]

        for i in certificates:
            self.list.append(
                {
                    "name": str(i),
                    "url": self.certification_link % str(i),
                    "image": "certificates.png",
                    "action": "tvshows",
                }
            )
        self.addDirectory(self.list)
        return self.list

    def persons(self, url):
        if url == None:
            self.list = cache.get(self.imdb_person_list, 24, self.personlist_link)
        else:
            self.list = cache.get(self.imdb_person_list, 1, url)

        if self.list is None:
            self.list = []

        for i in range(0, len(self.list)):
            self.list[i].update({"action": "tvshows"})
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
            if self.imdb_user == "":
                raise Exception()
            userlists += cache.get(self.imdb_user_list, 0, self.imdblists_link) or []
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
            self.list[i].update({"image": "userlists.png", "action": "tvshows"})
        self.addDirectory(self.list)
        return self.list

    def trakt_list(self, url, user):
        try:
            dupes = []

            q = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(url).query))
            q.update({"extended": "full"})
            q = (urllib.parse.urlencode(q)).replace("%2C", ",")
            u = url.replace("?" + urllib.parse.urlparse(url).query, "") + "?" + q

            result = trakt.getTraktAsJson(u)
            if not isinstance(result, list):
                return []

            items = []
            for i in result:
                try:
                    if isinstance(i, dict) and "show" in i:
                        items.append(i["show"])
                except Exception:
                    pass
            if len(items) == 0:
                items = result
        except Exception:
            return []

        try:
            q = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(url).query))
            if not int(q["limit"]) == len(items):
                raise Exception()
            q.update({"page": str(int(q["page"]) + 1)})
            q = (urllib.parse.urlencode(q)).replace("%2C", ",")
            next = url.replace("?" + urllib.parse.urlparse(url).query, "") + "?" + q
        except Exception:
            next = ""

        for item in items:
            try:
                title = item["title"]
                if not title:
                    continue
                title = re.sub(r"\s(|[(])(UK|US|AU|\d{4})(|[)])$", "", title)
                title = client.replaceHTMLCodes(title)

                year_raw = item.get("year")
                year = re.sub(r"[^0-9]", "", str(year_raw or ""))
                if not year:
                    continue

                if int(year) > int((self.datetime).strftime("%Y")):
                    continue

                imdb_id = (item.get("ids") or {}).get("imdb")
                if not imdb_id:
                    imdb_id = "0"
                else:
                    imdb_id = "tt" + re.sub(r"[^0-9]", "", str(imdb_id))

                tvdb_raw = (item.get("ids") or {}).get("tvdb")
                tvdb_id = re.sub(r"[^0-9]", "", str(tvdb_raw or ""))

                if not tvdb_id or tvdb_id in dupes:
                    continue
                dupes.append(tvdb_id)

                premiered = item.get("first_aired") or "0"
                try:
                    premiered = re.compile(r"(\d{4}-\d{2}-\d{2})").findall(str(premiered))[0]
                except Exception:
                    premiered = "0"

                studio = item.get("network") or "0"

                genres_raw = item.get("genres") or []
                genre = " / ".join([g.title() for g in genres_raw if isinstance(g, str) and g])
                if not genre:
                    genre = "0"

                runtime_raw = item.get("runtime")
                duration = str(runtime_raw) if runtime_raw not in (None, "") else "0"

                rating_raw = item.get("rating")
                rating = str(rating_raw) if rating_raw not in (None, "", 0, 0.0, "0.0") else "0"

                votes_raw = item.get("votes")
                if votes_raw in (None, ""):
                    votes = "0"
                else:
                    try:
                        votes = str(format(int(votes_raw), ",d"))
                    except Exception:
                        votes = str(votes_raw)

                mpaa = item.get("certification") or "0"

                plot = item.get("overview") or "0"
                plot = client.replaceHTMLCodes(plot)

                self.list.append(
                    {
                        "title": title,
                        "originaltitle": title,
                        "year": year,
                        "premiered": premiered,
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
                        "next": next,
                    }
                )
            except Exception:
                pass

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

    def imdb_search(self, url):
        url_parts = urllib.parse.urlsplit(url)
        query = dict(urllib.parse.parse_qsl(url_parts.query))
        action = query.get("action", "")
        data = query.get("data", "")
        after = query.get("after")
        data_to_query = data
        limit = control.setting("limit.results")
        if not limit:
            limit = 50
        else:
            limit = int(limit)
        if action == "genre":
            if isinstance(data_to_query, str):
                data_to_query = [data_to_query]
            response = imdb.Imdb(limit, self.imdb_lang).get_series_in_genres(
                data_to_query, after=after
            )
        elif action == "keyword":
            if isinstance(data_to_query, str):
                data_to_query = [data_to_query]
            response = imdb.Imdb(limit, self.imdb_lang).get_series_with_keywords(
                data_to_query, after=after
            )
        elif action == "language":
            if isinstance(data_to_query, str):
                data_to_query = [data_to_query]
            response = imdb.Imdb(limit, self.imdb_lang).get_series_in_languages(
                data_to_query, after=after
            )
        elif action == "certification":
            if isinstance(data_to_query, str):
                data_to_query = [data_to_query]
            response = imdb.Imdb(limit, self.imdb_lang).get_series_with_certifications(
                data_to_query, after=after
            )
        elif action == "popular":
            response = imdb.Imdb(limit, self.imdb_lang).get_popular_series(after=after)
        elif action == "rating":
            response = imdb.Imdb(limit, self.imdb_lang).get_top_rated_series(
                after=after
            )
        elif action == "views":
            response = imdb.Imdb(limit, self.imdb_lang).get_most_viewed_series(
                after=after
            )
        elif action == "airing":
            response = imdb.Imdb(limit, self.imdb_lang).get_airing_series(after=after)
        elif action == "premiere":
            response = imdb.Imdb(limit, self.imdb_lang).get_premiere_series(after=after)
        elif action == "person":
            if isinstance(data_to_query, str):
                data_to_query = [data_to_query]
            response = imdb.Imdb(limit, self.imdb_lang).get_series_with_person(
                data_to_query, after=after
            )
        elif action == "search":
            return self.imdb_title_search(
                urllib.parse.unquote_plus(data), "tv", limit
            )
        else:
            raise Exception("Invalid action: %s" % action)
        response = utils.json_loads_as_str(response) if response else {}
        advanced_title_search = (
            (response.get("data") or {}).get("advancedTitleSearch") or {}
        )
        edges = advanced_title_search.get("edges") or []

        page_info = advanced_title_search.get("pageInfo") or {}
        has_next_page = page_info.get("hasNextPage", False)
        end_cursor = page_info.get("endCursor")
        if has_next_page and end_cursor:
            next_query = dict(query)
            next_query["after"] = end_cursor
            _next = urllib.parse.urlunsplit(
                (
                    url_parts.scheme,
                    url_parts.netloc,
                    url_parts.path,
                    urllib.parse.urlencode(next_query),
                    "",
                )
            )
        else:
            _next = ""

        for edge in edges:
            title = (edge.get("node") or {}).get("title")
            if not title:
                continue
            imdb_id = title.get("id") or "0"
            if not imdb_id or imdb_id == "0":
                continue
            try:
                title_text = (title.get("titleText") or {}).get("text") or "0"
            except Exception:
                title_text = "0"
            try:
                original_title_text = (
                    (title.get("originalTitleText") or {}).get("text") or title_text
                )
            except Exception:
                original_title_text = title_text
            try:
                primary_image = (title.get("primaryImage") or {}).get("url") or "0"
            except Exception:
                primary_image = "0"
            if primary_image != "0":
                primary_image = re.sub(r"(\._V1_)\.", r"._V1_SX500.", primary_image)
            try:
                ry = (title.get("releaseYear") or {}).get("year")
                release_year = str(ry) if ry is not None else ""
            except Exception:
                release_year = ""
            ratings_summary = title.get("ratingsSummary") or {}
            agg_val = ratings_summary.get("aggregateRating")
            aggregate_rating = str(agg_val) if agg_val is not None else "0"
            vc_val = ratings_summary.get("voteCount")
            vote_count = str(vc_val) if vc_val is not None else "0"
            try:
                certificate = (title.get("certificate") or {}).get("rating") or "0"
            except Exception:
                certificate = "0"
            if certificate == "Not Rated":
                certificate = "0"
            try:
                title_genres = (title.get("titleGenres") or {}).get("genres") or []
                genres = " / ".join(
                    [
                        (genre.get("genre") or {}).get("text", "")
                        for genre in title_genres
                        if (genre.get("genre") or {}).get("text")
                    ]
                ) or "0"
            except Exception:
                genres = "0"
            try:
                plot_text = (
                    ((title.get("plot") or {}).get("plotText") or {}).get("plainText")
                    or "0"
                )
            except Exception:
                plot_text = "0"

            self.list.append(
                {
                    "title": title_text,
                    "originaltitle": original_title_text,
                    "year": release_year,
                    "genre": genres,
                    "rating": aggregate_rating,
                    "votes": vote_count,
                    "mpaa": certificate,
                    "plot": plot_text,
                    "imdb": imdb_id,
                    "tvdb": "0",
                    "poster": primary_image,
                    "next": _next,
                }
            )
        return self.list

    def imdb_title_search(self, query, kind, limit):
        try:
            response = imdb.Imdb(limit, self.imdb_lang).search_titles(query, kind)
            response = utils.json_loads_as_str(response)
            edges = (
                response.get("data", {}).get("mainSearch", {}).get("edges", [])
            )
            for edge in edges:
                entity = edge.get("node", {}).get("entity", {})
                if entity.get("__typename") != "Title":
                    continue
                imdb_id = entity.get("id", "0")
                if not imdb_id or not imdb_id.startswith("tt"):
                    continue

                ttype = entity.get("titleType") or {}
                if not ttype.get("isSeries"):
                    continue

                title_text = (
                    entity.get("ignoreUseGetUserPreferredTitleTxt", {}) or {}
                ).get("text", "0") or "0"
                original_title_text = (
                    entity.get("ignoreUseGetUserPreferredTitleOrig", {}) or {}
                ).get("text", title_text) or title_text
                release_year = str(
                    (entity.get("releaseYear") or {}).get("startYear", "") or ""
                )
                primary_image = (entity.get("primaryImage") or {}).get(
                    "url", "0"
                ) or "0"
                if primary_image != "0":
                    primary_image = re.sub(r"(\._V1_)\.", r"._V1_SX500.", primary_image)

                self.list.append(
                    {
                        "title": title_text,
                        "originaltitle": original_title_text,
                        "year": release_year,
                        "genre": "0",
                        "rating": "0",
                        "votes": "0",
                        "mpaa": "0",
                        "plot": "0",
                        "imdb": imdb_id,
                        "tvdb": "0",
                        "poster": primary_image,
                        "next": None,
                    }
                )
        except Exception:
            pass
        return self.list

    def tmdb_search(self, url):
        try:
            query = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(url).query))
            data = urllib.parse.unquote_plus(query.get("data", ""))
            items = tmdb.search(data, "tv", self.imdb_lang)
            # drop tmdb-only fields; super_info resolves ids from the title
            for it in items:
                it.pop("duration", None)
                it.pop("tmdb", None)
            self.list = items
        except Exception:
            self.list = []
        return self.list

    def imdb_person_list(self, url):
        url_parts = urllib.parse.urlsplit(url)
        query = dict(urllib.parse.parse_qsl(url_parts.query))
        action = query.get("action", "")
        name = query.get("name", "")
        after = query.get("after")
        if action == "list":
            response = imdb.Imdb().get_person_list(after=after)
        elif action == "search":
            response = imdb.Imdb().search_person(name, after=after)
        else:
            raise Exception("Invalid action: %s" % action)
        response = utils.json_loads_as_str(response) if response else {}
        advanced_name_search = (
            (response.get("data") or {}).get("advancedNameSearch") or {}
        )
        edges = advanced_name_search.get("edges") or []
        for edge in edges:
            name = (edge.get("node") or {}).get("name")
            if not name:
                continue
            imdb_id = name.get("id")
            if not imdb_id:
                continue
            url = self.person_link % imdb_id
            try:
                name_text = (name.get("nameText") or {}).get("text", "0")
            except Exception:
                name_text = "0"
            try:
                primary_image = (name.get("primaryImage") or {}).get("url", "0")
            except Exception:
                primary_image = "0"
            if primary_image != "0":
                primary_image = re.sub(r"(\._V1_)\.", r"._V1_SX500.", primary_image)
            self.list.append({"name": name_text, "url": url, "image": primary_image})
        return self.list

    def imdb_list(self, url):
        items = []
        result = ""
        try:
            dupes = []

            for i in re.findall(r"date\[(\d+)\]", url):
                url = url.replace(
                    "date[%s]" % i,
                    (self.datetime - timedelta(days=int(i))).strftime("%Y-%m-%d"),
                )

            def imdb_watchlist_id(url):
                return client.parseDOM(
                    client.request(url) or "",
                    "meta",
                    ret="content",
                    attrs={"property": "pageId"},
                )[0]

            if url == self.imdbwatchlist_link:
                wl_id = cache.get(imdb_watchlist_id, 8640, url)
                if not wl_id:
                    return []
                url = self.imdblist_link % wl_id

            elif url == self.imdbwatchlist2_link:
                wl_id = cache.get(imdb_watchlist_id, 8640, url)
                if not wl_id:
                    return []
                url = self.imdblist2_link % wl_id

            result = client.request(url)
            if not result:
                return []

            result = result.replace("\n", " ")

            items = client.parseDOM(result, "div", attrs={"class": "lister-item .+?"})
            items += client.parseDOM(result, "div", attrs={"class": "list_item.+?"})
        except Exception:
            return []

        try:
            next = client.parseDOM(
                result, "a", ret="href", attrs={"class": ".+?ister-page-nex.+?"}
            )

            if len(next) == 0:
                next = client.parseDOM(result, "div", attrs={"class": "pagination"})[0]
                next = list(
                    zip(
                        client.parseDOM(next, "a", ret="href"),
                        client.parseDOM(next, "a"),
                    )
                )
                next = [i[0] for i in next if "Next" in i[1]]

            next = url.replace(
                urllib.parse.urlparse(url).query, urllib.parse.urlparse(next[0]).query
            )
            next = client.replaceHTMLCodes(next)
        except Exception:
            next = ""

        for item in items:
            try:
                title = client.parseDOM(item, "a")[1]
                title = client.replaceHTMLCodes(title)

                year_list = client.parseDOM(
                    item, "span", attrs={"class": "lister-item-year.+?"}
                )
                year_list += client.parseDOM(item, "span", attrs={"class": "year_type"})
                year = re.findall(r"(\d{4})", year_list[0])[0]

                if int(year) > int((self.datetime).strftime("%Y")):
                    continue

                imdb = client.parseDOM(item, "a", ret="href")[0]
                imdb = re.findall(r"(tt\d*)", imdb)[0]

                if imdb in dupes:
                    continue
                dupes.append(imdb)

                try:
                    poster = client.parseDOM(item, "img", ret="loadlate")[0]
                except Exception:
                    poster = "0"
                if "/nopicture/" in poster:
                    poster = "0"
                poster = re.sub(
                    r"(?:_SX|_SY|_UX|_UY|_CR|_AL)(?:\d+|_).+?\.", "_SX500.", poster
                )
                poster = client.replaceHTMLCodes(poster)

                rating = "0"
                try:
                    rating = client.parseDOM(
                        item, "span", attrs={"class": "rating-rating"}
                    )[0]
                except Exception:
                    pass
                try:
                    rating = client.parseDOM(rating, "span", attrs={"class": "value"})[
                        0
                    ]
                except Exception:
                    rating = "0"
                try:
                    rating = client.parseDOM(
                        item, "div", ret="data-value", attrs={"class": ".*?imdb-rating"}
                    )[0]
                except Exception:
                    pass
                if rating == "" or rating == "-":
                    rating = "0"
                rating = client.replaceHTMLCodes(rating)

                plot = "0"
                try:
                    plot = client.parseDOM(item, "p", attrs={"class": "text-muted"})[0]
                except Exception:
                    pass
                try:
                    plot = client.parseDOM(
                        item, "div", attrs={"class": "item_description"}
                    )[0]
                except Exception:
                    pass
                plot = plot.rsplit("<span>", 1)[0].strip()
                plot = re.sub(r"<.+?>|</.+?>", "", plot)
                if plot == "":
                    plot = "0"
                plot = client.replaceHTMLCodes(plot)

                self.list.append(
                    {
                        "title": title,
                        "originaltitle": title,
                        "year": year,
                        "rating": rating,
                        "plot": plot,
                        "imdb": imdb,
                        "tvdb": "0",
                        "poster": poster,
                        "next": next,
                    }
                )
            except Exception:
                pass

        return self.list

    def imdb_user_list(self, url):
        items = []
        try:
            result = client.request(url)
            if result:
                items = client.parseDOM(
                    result, "li", attrs={"class": "ipl-zebra-list__item user-list"}
                )
        except Exception:
            items = []

        for item in items:
            try:
                name = client.parseDOM(item, "a")[0]
                name = client.replaceHTMLCodes(name)

                list_url = client.parseDOM(item, "a", ret="href")[0]
                list_url = list_url.split("/list/", 1)[-1].strip("/")
                list_url = self.imdblist_link % list_url
                list_url = client.replaceHTMLCodes(list_url)

                self.list.append({"name": name, "url": list_url, "context": list_url})
            except Exception:
                pass

        self.list = sorted(self.list, key=lambda k: utils.title_key(k["name"]))
        return self.list

    def tvmaze_list(self, url):
        try:
            result = client.request(url)
            if not result:
                return []
            result = client.parseDOM(
                result, "section", attrs={"id": "this-seasons-shows"}
            )

            items = client.parseDOM(result, "div", attrs={"class": "content auto cell"})
            items = [client.parseDOM(i, "a", ret="href") for i in items]
            items = [i[0] for i in items if len(i) > 0]
            items = [re.findall(r"/(\d+)/", i) for i in items]
            items = [i[0] for i in items if len(i) > 0]
            items = items[:50]
        except Exception:
            return []

        def items_list(i):
            try:
                info_url = self.tvmaze_info_link % i

                raw_item = client.request(info_url, decode=True)
                if not raw_item:
                    return None
                item = json.loads(raw_item)

                title = item.get("name") or ""
                if not title:
                    return None
                title = re.sub(r"\s(|[(])(UK|US|AU|\d{4})(|[)])$", "", title)
                title = client.replaceHTMLCodes(title)

                premiered_raw = item.get("premiered") or ""
                year_matches = re.findall(r"(\d{4})", str(premiered_raw))
                if not year_matches:
                    return None
                year = year_matches[0]

                if int(year) > int((self.datetime).strftime("%Y")):
                    return None

                externals = item.get("externals") or {}
                imdb_raw = externals.get("imdb")
                if not imdb_raw:
                    imdb_id = "0"
                else:
                    imdb_id = "tt" + re.sub(r"[^0-9]", "", str(imdb_raw))

                tvdb_raw = externals.get("thetvdb")
                tvdb_id = re.sub(r"[^0-9]", "", str(tvdb_raw or ""))
                if not tvdb_id:
                    return None

                poster = (item.get("image") or {}).get("original") or "0"

                try:
                    premiered = re.findall(r"(\d{4}-\d{2}-\d{2})", str(premiered_raw))[0]
                except Exception:
                    premiered = "0"

                studio = (
                    (item.get("network") or item.get("webChannel") or {}).get("name")
                    or "0"
                )

                genres_raw = item.get("genres") or []
                genre = " / ".join([g.title() for g in genres_raw if isinstance(g, str) and g])
                if not genre:
                    genre = "0"

                runtime_raw = item.get("runtime")
                duration = str(runtime_raw) if runtime_raw not in (None, "") else "0"

                rating_raw = (item.get("rating") or {}).get("average")
                rating = str(rating_raw) if rating_raw not in (None, "", 0, 0.0, "0.0") else "0"

                plot = item.get("summary") or "0"
                plot = re.sub(r"<.+?>|</.+?>|\n", "", plot)
                plot = client.replaceHTMLCodes(plot)

                content = (item.get("type") or "").lower() or "0"

                return {
                    "title": title,
                    "originaltitle": title,
                    "year": year,
                    "premiered": premiered,
                    "studio": studio,
                    "genre": genre,
                    "duration": duration,
                    "rating": rating,
                    "plot": plot,
                    "imdb": imdb_id,
                    "tvdb": tvdb_id,
                    "poster": poster,
                    "content": content,
                }
            except Exception:
                return None

        try:
            results = workers.run_pool(items_list, items, max_workers=4)
            fetched = [r for r in results if r]

            scripted = [i for i in fetched if i["content"] == "scripted"]
            other = [i for i in fetched if i["content"] != "scripted"]
            self.list = scripted + other

            return self.list
        except Exception:
            return []

    def worker(self, level=1):
        self.meta = []
        total = len(self.list)

        self.fanart_tv_headers = {
            "api-key": keystore.get_key("fanart")
        }
        if not self.fanart_tv_user == "":
            self.fanart_tv_headers.update({"client-key": self.fanart_tv_user})

        for i in range(0, total):
            self.list[i].update({"metacache": False})

        self.list = metacache.fetch(self.list, self.lang, self.user)
        if control.busy_active():
            control.busy_update(25)

        for r in range(0, total, 40):
            batch_start = len(self.meta)
            threads = []
            for i in range(r, r + 40):
                if i < total:
                    threads.append(workers.Thread(self.super_info, i))
            [i.start() for i in threads]
            [i.join() for i in threads]

            batch_meta = self.meta[batch_start:]
            if batch_meta:
                metacache.insert(batch_meta)

            if control.busy_active() and total > 0:
                control.busy_update(
                    25 + int(70 * min(r + 40, total) / float(total))
                )

        self.list = [i for i in self.list if not i["tvdb"] == "0"]

        if self.fanart_tv_user == "":
            for i in self.list:
                if not i.get("clearart"):
                    i["clearart"] = "0"
                if not i.get("clearlogo"):
                    i["clearlogo"] = "0"

    def super_info(self, i):
        try:
            if self.list[i]["metacache"]:
                return

            imdb = self.list[i].get("imdb", "0") or "0"
            tvdb = self.list[i].get("tvdb", "0") or "0"

            if imdb == "0":
                imdb = resolve_imdb_from_title(
                    self.list[i]["title"], self.list[i].get("year"), "tv", self.imdb_lang
                )

            if tvdb == "0" and imdb != "0":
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

            if tvdb == "0":
                raw_year = str(self.list[i].get("year") or "").strip()
                m_yr = re.search(r"\d{4}", raw_year)
                if m_yr:
                    y_int = int(m_yr.group(0))
                    years = [str(y_int), str(y_int + 1), str(y_int - 1)]
                else:
                    years = []

                q_results = thetvdb.tvdb_by_query(self.list[i]["title"]) or []
                clean_target = cleantitle.get(self.list[i]["title"])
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

            if not tvdb or tvdb == "0":
                return

            item = thetvdb.tvdb_series_extended(tvdb, meta="translations", short=False)
            if not isinstance(item, dict):
                return

            if imdb == "0":
                imdb = next(
                    (
                        x.get("id")
                        for x in (item.get("remoteIds") or [])
                        if isinstance(x, dict) and x.get("sourceName") == "IMDB"
                    ),
                    "0",
                )
                if not imdb:
                    imdb = "0"

            translations = item.get("translations") or {}
            name_translations = translations.get("nameTranslations") or []
            overview_translations = translations.get("overviewTranslations") or []

            title = next(
                (
                    x.get("name")
                    for x in name_translations
                    if x.get("language") == self.tvdb_lang and not x.get("isAlias", False)
                ),
                next(
                    (
                        x.get("name")
                        for x in name_translations
                        if x.get("language") == "eng" and not x.get("isAlias", False)
                    ),
                    item.get("name"),
                ),
            )
            if not title:
                title = "0"

            premiered = item.get("firstAired") or ""
            try:
                year = re.compile(r"(\d{4})").findall(str(premiered))[0]
            except Exception:
                year = ""
            if not year:
                year = "0"

            if not premiered:
                premiered = "0"

            studio = (item.get("originalNetwork") or {}).get("name") or "0"

            genre = " / ".join(
                [x["name"] for x in (item.get("genres") or []) if isinstance(x, dict) and x.get("name")]
            )
            if not genre:
                genre = "0"

            avg_runtime = item.get("averageRuntime")
            duration = str(avg_runtime) if avg_runtime not in (None, "") else "0"

            # new API doesn't have rating
            rating = "0"

            # new API doesn't have votes
            votes = "0"

            mpaa = next(
                (
                    x.get("name")
                    for x in (item.get("contentRatings") or [])
                    if isinstance(x, dict) and x.get("country") == "usa"
                ),
                "0",
            )
            if not mpaa:
                mpaa = "0"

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

            plot = next(
                (
                    x.get("overview")
                    for x in overview_translations
                    if x.get("language") == self.tvdb_lang
                ),
                next(
                    (
                        x.get("overview")
                        for x in overview_translations
                        if x.get("language") == "eng"
                    ),
                    item.get("overview"),
                ),
            )
            if not plot:
                plot = "0"

            artworks = item.get("artworks") or []
            # prefer our language first, then higher score = better
            artworks = sorted(
                artworks,
                key=lambda x: (
                    x.get("language") != self.tvdb_lang,
                    x.get("language") != "eng",
                    -(x.get("score") or 0),
                ),
            )

            poster = next(
                (
                    x.get("image")
                    for x in artworks
                    if x.get("type") == 2  # seems like type 2 is poster
                ),
                "0",
            )
            if not poster:
                poster = "0"
            if "poster" in self.list[i] and poster == "0":
                poster = self.list[i]["poster"]

            banner = next(
                (
                    x.get("image")
                    for x in artworks
                    if x.get("type") == 1  # seems like type 1 is banner
                ),
                "0",
            )
            if not banner:
                banner = "0"

            fanart = next(
                (
                    x.get("image")
                    for x in artworks
                    if x.get("type") == 3  # seems like type 3 is fanart
                ),
                "0",
            )
            if not fanart:
                fanart = "0"

            art = {}
            if control.setting("fanart") == "true":
                try:
                    artmeta = True
                    raw_art = client.request(
                        self.fanart_tv_art_link % tvdb,
                        headers=self.fanart_tv_headers,
                        timeout="10",
                        error=True,
                        decode=True,
                    )
                    try:
                        art = json.loads(raw_art) if raw_art else {}
                    except Exception:
                        art = {}
                        artmeta = False
                except Exception:
                    art = {}

            try:
                poster2 = art["tvposter"]
                poster2 = (
                    [x for x in poster2 if x.get("lang") == self.lang][::-1]
                    + [x for x in poster2 if x.get("lang") == "en"][::-1]
                    + [x for x in poster2 if x.get("lang") in ["00", ""]][::-1]
                )
                poster2 = poster2[0]["url"]
            except Exception:
                poster2 = "0"

            try:
                fanart2 = art["showbackground"]
                fanart2 = (
                    [x for x in fanart2 if x.get("lang") == self.lang][::-1]
                    + [x for x in fanart2 if x.get("lang") == "en"][::-1]
                    + [x for x in fanart2 if x.get("lang") in ["00", ""]][::-1]
                )
                fanart2 = fanart2[0]["url"]
            except Exception:
                fanart2 = "0"

            try:
                banner2 = art["tvbanner"]
                banner2 = (
                    [x for x in banner2 if x.get("lang") == self.lang][::-1]
                    + [x for x in banner2 if x.get("lang") == "en"][::-1]
                    + [x for x in banner2 if x.get("lang") in ["00", ""]][::-1]
                )
                banner2 = banner2[0]["url"]
            except Exception:
                banner2 = "0"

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

            item = {
                "title": title,
                "year": year,
                "imdb": imdb,
                "tvdb": tvdb,
                "poster": poster,
                "poster2": poster2,
                "banner": banner,
                "banner2": banner2,
                "fanart": fanart,
                "fanart2": fanart2,
                "clearlogo": clearlogo,
                "clearart": clearart,
                "premiered": premiered,
                "studio": studio,
                "genre": genre,
                "duration": duration,
                "rating": rating,
                "votes": votes,
                "mpaa": mpaa,
                "cast": cast,
                "plot": plot,
            }
            item = dict((k, v) for k, v in item.items() if not v == "0")
            self.list[i].update(item)

            meta = {
                "imdb": imdb,
                "tvdb": tvdb,
                "lang": self.lang,
                "user": self.user,
                "item": item,
            }
            self.meta.append(meta)
        except Exception:
            pass

    def tvshowDirectory(self, items):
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

        indicators = (
            playcount.getTVShowIndicators(refresh=True)
            if action == "tvshows"
            else playcount.getTVShowIndicators()
        )

        flatten = True if control.setting("flatten.tvshows") == "true" else False

        watchedMenu = (
            control.lang(32068)
            if trakt.getTraktIndicatorsInfo() == True
            else control.lang(32066)
        )

        unwatchedMenu = (
            control.lang(32069)
            if trakt.getTraktIndicatorsInfo() == True
            else control.lang(32067)
        )

        queueMenu = control.lang(32065)

        traktManagerMenu = control.lang(32070)

        nextMenu = control.lang(32053)

        playRandom = control.lang(32535)

        addToLibrary = control.lang(32551)

        for i in items:
            try:
                label = i["title"]
                systitle = sysname = urllib.parse.quote_plus(i["originaltitle"])
                imdb, tvdb, year = i["imdb"], i["tvdb"], i["year"]

                meta = dict((k, v) for k, v in i.items() if not v == "0")
                meta.update({"code": imdb, "imdbnumber": imdb, "imdb_id": imdb})
                meta.update({"tvdb_id": tvdb})
                meta.update({"mediatype": "tvshow"})
                meta.update(
                    {
                        "trailer": "%s?action=trailer&name=%s&imdb=%s"
                        % (sysaddon, urllib.parse.quote_plus(label), imdb)
                    }
                )
                if not "duration" in i:
                    meta.update({"duration": "60"})
                elif i["duration"] == "0":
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
                    overlay = int(playcount.getTVShowOverlay(indicators, tvdb))
                    if overlay == 7:
                        meta.update({"playcount": 1, "overlay": 7})
                    else:
                        meta.update({"playcount": 0, "overlay": 6})
                except Exception:
                    pass

                if flatten == True:
                    url = (
                        "%s?action=episodes&tvshowtitle=%s&year=%s&imdb=%s&tvdb=%s"
                        % (sysaddon, systitle, year, imdb, tvdb)
                    )
                else:
                    url = "%s?action=seasons&tvshowtitle=%s&year=%s&imdb=%s&tvdb=%s" % (
                        sysaddon,
                        systitle,
                        year,
                        imdb,
                        tvdb,
                    )

                cm = []

                cm.append(
                    (
                        playRandom,
                        "RunPlugin(%s?action=random&rtype=season&tvshowtitle=%s&year=%s&imdb=%s&tvdb=%s)"
                        % (
                            sysaddon,
                            systitle,
                            urllib.parse.quote_plus(str(year)),
                            urllib.parse.quote_plus(str(imdb)),
                            urllib.parse.quote_plus(str(tvdb)),
                        ),
                    )
                )

                cm.append((queueMenu, "RunPlugin(%s?action=queueItem)" % sysaddon))

                cm.append(
                    (
                        watchedMenu,
                        "RunPlugin(%s?action=tvPlaycount&name=%s&imdb=%s&tvdb=%s&query=7)"
                        % (sysaddon, systitle, imdb, tvdb),
                    )
                )

                cm.append(
                    (
                        unwatchedMenu,
                        "RunPlugin(%s?action=tvPlaycount&name=%s&imdb=%s&tvdb=%s&query=6)"
                        % (sysaddon, systitle, imdb, tvdb),
                    )
                )

                if traktCredentials == True:
                    cm.append(
                        (
                            traktManagerMenu,
                            "RunPlugin(%s?action=traktManager&name=%s&tvdb=%s&content=tvshow)"
                            % (sysaddon, sysname, tvdb),
                        )
                    )

                if isOld == True:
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

                if "poster" in i and not i["poster"] == "0":
                    art.update(
                        {
                            "icon": i["poster"],
                            "thumb": i["poster"],
                            "poster": i["poster"],
                        }
                    )
                # elif 'poster2' in i and not i['poster2'] == '0':
                # art.update({'icon': i['poster2'], 'thumb': i['poster2'], 'poster': i['poster2']})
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
                # elif 'banner2' in i and not i['banner2'] == '0':
                # art.update({'banner': i['banner2']})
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
                    "tvshows.tvshowDirectory item error: %s" % e, log_utils.LOGWARNING
                )
                continue

        try:
            url = items[0].get("next") or ""
            if not url:
                raise Exception()

            icon = control.addonNext()
            url = "%s?action=tvshowPage&url=%s" % (
                sysaddon,
                urllib.parse.quote_plus(url),
            )

            item = control.item(label=nextMenu, offscreen=True)

            next_art = {"icon": icon, "thumb": icon, "poster": icon, "banner": icon}
            if addonFanart:
                next_art["fanart"] = addonFanart
            item.setArt(next_art)

            control.addItem(handle=syshandle, url=url, listitem=item, isFolder=True)
        except Exception:
            pass

        control.content(syshandle, "tvshows")
        if "/search/" in params.get("url", ""):
            control.directory(syshandle, cacheToDisc=True, updateListing=True)
        else:
            control.directory(syshandle, cacheToDisc=True)
        views.setView("tvshows", {"skin.estuary": 55, "skin.confluence": 500})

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

        playRandom = control.lang(32535)

        addToLibrary = control.lang(32551)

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

                cm.append(
                    (
                        playRandom,
                        "RunPlugin(%s?action=random&rtype=show&url=%s)"
                        % (sysaddon, urllib.parse.quote_plus(i["url"])),
                    )
                )

                if queue:
                    cm.append((queueMenu, "RunPlugin(%s?action=queueItem)" % sysaddon))

                try:
                    cm.append(
                        (
                            addToLibrary,
                            "RunPlugin(%s?action=tvshowsToLibrary&url=%s)"
                            % (sysaddon, urllib.parse.quote_plus(i["context"])),
                        )
                    )
                except Exception:
                    pass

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
        if self.persons_link in params.get("url", ""):
            control.directory(syshandle, cacheToDisc=True, updateListing=True)
        else:
            control.directory(syshandle, cacheToDisc=True)
