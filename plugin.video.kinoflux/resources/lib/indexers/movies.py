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
import traceback
import urllib.parse

from resources.lib.indexers import navigator
from resources.lib.modules import (
    cache,
    cleangenre,
    client,
    control,
    imdb,
    keystore,
    log_utils,
    metacache,
    playcount,
    trakt,
    utils,
    views,
    workers,
)

# aliased: `tmdb` is a local var name in super_info() and would shadow the module
from resources.lib.modules import tmdb as tmdb_api

params = (
    dict(urllib.parse.parse_qsl(sys.argv[2].lstrip("?")))
    if len(sys.argv) > 2
    else dict()
)

action = params.get("action")


class movies:
    def __init__(self):
        self.list = []

        self.imdb_link = "https://www.imdb.com"
        self.trakt_link = "https://api.trakt.tv"
        self.datetime = datetime.datetime.now(
            datetime.timezone.utc
        ) - datetime.timedelta(hours=5)
        self.systime = (self.datetime).strftime("%Y%m%d%H%M%S%f")
        self.year_date = (self.datetime - datetime.timedelta(days=365)).strftime(
            "%Y-%m-%d"
        )
        self.today_date = (self.datetime).strftime("%Y-%m-%d")
        self.trakt_user = control.setting("trakt.user").strip()
        self.imdb_user = control.setting("imdb.user").replace("ur", "")
        self.tm_user = control.setting("tm.user")
        self.fanart_tv_user = control.setting("fanart.tv.user")
        self.user = str(control.setting("fanart.tv.user")) + str(
            control.setting("tm.user")
        )
        self.lang = control.apiLanguage()["trakt"]
        self.imdb_lang = control.apiLanguage()["imdb"]

        self.search_link = "https://api.trakt.tv/search/movie?limit=20&page=1&query="
        self.search_by_imdb_link = "https://api.trakt.tv/search/imdb/%s?type=movie"
        self.tmdb_link = "https://api.themoviedb.org"
        self.imdbsearch_link = (
            "https://www.imdb.com/pseudoimdb_search/?action=search&data=%s"
        )
        self.tmdbsearch_link = (
            "https://api.themoviedb.org/pseudotmdb_search/?action=search&data=%s"
        )
        self.fanart_tv_art_link = "https://webservice.fanart.tv/v3/movies/%s"
        self.fanart_tv_level_link = "https://webservice.fanart.tv/v3/level"
        self.tm_art_link = (
            "https://api.themoviedb.org/3/movie/%s/images?api_key=%s&language=en-US&include_image_language=en,%s,null"
            % ("%s", self.tm_user or tmdb_api.get_key(), self.lang)
        )
        self.tm_img_link = "https://image.tmdb.org/t/p/w%s%s"

        self.persons_link = (
            "https://www.imdb.com/pseudoimdb_persons/?action=search&name="
        )
        self.personlist_link = "https://www.imdb.com/pseudoimdb_persons/?action=list"
        self.person_link = (
            "https://www.imdb.com/pseudoimdb_search/?action=person&data=%s"
        )
        self.keyword_link = (
            "https://www.imdb.com/pseudoimdb_search/?action=keyword&data=%s"
        )
        self.oscars_link = "https://www.imdb.com/pseudoimdb_search/?action=oscars"
        self.theaters_link = "https://www.imdb.com/pseudoimdb_search/?action=theaters"
        self.year_link = (
            "https://www.imdb.com/pseudoimdb_search/?action=year&data=%s-%s"
        )

        self.popular_link = "https://www.imdb.com/pseudoimdb_search/?action=popular"
        self.views_link = "https://www.imdb.com/pseudoimdb_search/?action=views"
        self.featured_link = "https://www.imdb.com/pseudoimdb_search/?action=featured"
        self.genre_link = "https://www.imdb.com/pseudoimdb_search/?action=genre&data=%s"
        self.language_link = (
            "https://www.imdb.com/pseudoimdb_search/?action=language&data=%s"
        )
        self.certification_link = (
            "https://www.imdb.com/pseudoimdb_search/?action=certification&data=%s"
        )
        self.boxoffice_link = "https://www.imdb.com/pseudoimdb_search/?action=boxoffice"

        self.added_link = (
            "https://www.imdb.com/pseudoimdb_search/?action=added&data=%s-%s"
            % (self.year_date, self.today_date)
        )
        self.topnetflix_link = (
            "https://www.imdb.com/pseudoimdb_search/?action=topnetflix"
        )
        self.trending_link = "https://api.trakt.tv/movies/trending?limit=40&page=1"
        self.traktlists_link = "https://api.trakt.tv/users/me/lists"
        self.traktlikedlists_link = (
            "https://api.trakt.tv/users/likes/lists?limit=1000000"
        )
        self.traktlist_link = "https://api.trakt.tv/users/%s/lists/%s/items"
        self.traktcollection_link = "https://api.trakt.tv/users/me/collection/movies"
        self.traktwatchlist_link = "https://api.trakt.tv/users/me/watchlist/movies"
        self.traktfeatured_link = "https://api.trakt.tv/recommendations/movies?limit=40"
        self.trakthistory_link = (
            "https://api.trakt.tv/users/me/history/movies?limit=40&page=1"
        )
        self.imdblists_link = (
            "https://www.imdb.com/user/ur%s/lists?tab=all&sort=mdfd&order=desc&filter=titles"
            % self.imdb_user
        )
        self.imdblist_link = "https://www.imdb.com/list/%s/?view=detail&sort=alpha,asc&title_type=movie,tvMovie&start=1"
        self.imdblist2_link = "https://www.imdb.com/list/%s/?view=detail&sort=date_added,desc&title_type=movie,tvMovie&start=1"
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
                    self.movieDirectory(self.list)
                return self.list

            if u and u in self.tmdb_link and "/pseudotmdb_search" in url:
                self.list = cache.get(self.tmdb_search, 1, url) or []
                if idx:
                    self.worker(level=0)

            elif u and u in self.trakt_link and "/users/" in url:
                try:
                    if url == self.trakthistory_link:
                        raise Exception()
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
                self.list = cache.get(self.trakt_list, 1, url, self.trakt_user) or []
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

            if idx and create_directory:
                self.movieDirectory(self.list)
            return self.list
        except Exception:
            log_utils.log(
                "movies.get error (%s): %s" % (url, traceback.format_exc()),
                log_utils.LOGWARNING,
            )
            if idx and create_directory:
                self._close_empty()
            return self.list

    def widget(self):
        setting = control.setting("movie.widget")

        if setting == "2":
            # Trending is Trakt-only; fall back to Popular when no key
            self.get(self.trending_link if trakt.hasApiKey() else self.popular_link)
        elif setting == "3":
            self.get(self.popular_link)
        elif setting == "4":
            self.get(self.theaters_link)
        elif setting == "5":
            self.get(self.added_link)
        else:
            self.get(self.featured_link)

    def search(self, source=None):
        nav = navigator.navigator()
        if not source:
            nav.addDirectoryItem(
                32628, "movieSearch&source=imdb", "search.png", "DefaultMovies.png"
            )
            nav.addDirectoryItem(
                32629, "movieSearch&source=tmdb", "search.png", "DefaultMovies.png"
            )
            nav.addDirectoryItem(
                32630, "movieSearch&source=trakt", "search.png", "DefaultMovies.png"
            )
            nav.endDirectory()
            return

        nav.addDirectoryItem(
            32603,
            "movieSearchnew&source=%s" % source,
            "search.png",
            "DefaultMovies.png",
        )
        terms = cache.search_history_list("movie", source)
        for term in terms:
            nav.addDirectoryItem(
                term,
                "movieSearchterm&name=%s&source=%s"
                % (urllib.parse.quote_plus(term), source),
                "search.png",
                "DefaultMovies.png",
            )
        if terms:
            nav.addDirectoryItem(
                32605,
                "clearCacheSearch&content=movie&source=%s" % source,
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

        cache.search_history_add("movie", source, q)
        # render results as the content of this folder (no Container.Update,
        # so Back returns to the provider menu instead of re-triggering search)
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

    def continue_listing(self):
        from resources.lib.modules import player

        try:
            items = player.progress().list(is_series=False)
            if not items:
                syshandle = int(sys.argv[1])
                control.content(syshandle, "movies")
                control.directory(syshandle)
                views.setView("movies", {"skin.estuary": 55, "skin.confluence": 500})
                return
            for imdb_id, _, _, _ in items:
                self.list.append(
                    {
                        "imdb": imdb_id,
                        "tvdb": "0",
                        "action": "play",
                    }
                )
            self.worker()
            self.movieDirectory(self.list)
        except Exception:
            self._close_empty()

    def continue_listing_delete(self, imdb):
        from resources.lib.modules import player

        try:
            player.progress().remove(imdb, None, None, None)
            control.refresh()
        except Exception:
            pass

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
            ("Documentary", "Documentary", True),
            ("Drama", "Drama", True),
            ("Family", "Family", True),
            ("Fantasy", "Fantasy", True),
            ("History", "History", True),
            ("Horror", "Horror", True),
            ("Music", "Music", True),
            ("Musical", "Musical", True),
            ("Mystery", "Mystery", True),
            ("Romance", "Romance", True),
            ("Science Fiction", "Sci-Fi", True),
            ("Sport", "Sport", True),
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
                    "action": "movies",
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
            ("Macedonian", "mk"),
            ("Norwegian", "no"),
            ("Persian", "fa"),
            ("Polish", "pl"),
            ("Portuguese", "pt"),
            ("Punjabi", "pa"),
            ("Romanian", "ro"),
            ("Russian", "ru"),
            ("Serbian", "sr"),
            ("Slovenian", "sl"),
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
                    "action": "movies",
                }
            )
        self.addDirectory(self.list)
        return self.list

    def certifications(self):
        certificates = ["G", "PG", "PG-13", "R", "NC-17"]

        for i in certificates:
            self.list.append(
                {
                    "name": str(i),
                    "url": self.certification_link % str(i),
                    "image": "certificates.png",
                    "action": "movies",
                }
            )
        self.addDirectory(self.list)
        return self.list

    def years(self):
        year = self.datetime.strftime("%Y")

        for i in range(int(year) - 0, 1900, -1):
            self.list.append(
                {
                    "name": str(i),
                    "url": self.year_link % (str(i), str(i)),
                    "image": "years.png",
                    "action": "movies",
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
            self.list[i].update({"action": "movies"})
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
            self.list[i].update({"image": "userlists.png", "action": "movies"})
        self.addDirectory(self.list, queue=True)
        return self.list

    def trakt_list(self, url, user):
        try:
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
                    if isinstance(i, dict) and "movie" in i:
                        items.append(i["movie"])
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
                title = client.replaceHTMLCodes(title)

                year_raw = item.get("year")
                year = re.sub(r"[^0-9]", "", str(year_raw or ""))
                if not year:
                    continue

                if int(year) > int((self.datetime).strftime("%Y")):
                    continue

                imdb_id = (item.get("ids") or {}).get("imdb")
                if not imdb_id:
                    continue
                imdb_id = "tt" + re.sub(r"[^0-9]", "", str(imdb_id))

                tmdb_raw = (item.get("ids") or {}).get("tmdb")
                tmdb_id = str(tmdb_raw) if tmdb_raw is not None else "0"

                premiered = item.get("released") or "0"
                try:
                    premiered = re.compile(r"(\d{4}-\d{2}-\d{2})").findall(str(premiered))[0]
                except Exception:
                    premiered = "0"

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

                tagline = item.get("tagline") or "0"
                tagline = client.replaceHTMLCodes(tagline)

                self.list.append(
                    {
                        "title": title,
                        "originaltitle": title,
                        "year": year,
                        "premiered": premiered,
                        "genre": genre,
                        "duration": duration,
                        "rating": rating,
                        "votes": votes,
                        "mpaa": mpaa,
                        "plot": plot,
                        "tagline": tagline,
                        "imdb": imdb_id,
                        "tmdb": tmdb_id,
                        "tvdb": "0",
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
            response = imdb.Imdb(limit, self.imdb_lang).get_movies_in_genres(
                data_to_query, after=after
            )
        elif action == "keyword":
            if isinstance(data_to_query, str):
                data_to_query = [data_to_query]
            response = imdb.Imdb(limit, self.imdb_lang).get_movies_with_keywords(
                data_to_query, after=after
            )
        elif action == "year":
            # try to match YYYY-YYYY
            match = re.match(r"(\d{4})-(\d{4})", data_to_query)
            if match:
                start_year, end_year = match.groups()
                # convert to 2023-12-12
                start_date = datetime.date(int(start_year), 1, 1).strftime("%Y-%m-%d")
                end_date = datetime.date(int(end_year), 12, 31).strftime("%Y-%m-%d")
                response = imdb.Imdb(limit, self.imdb_lang).get_movies_in_date_range(
                    start_date, end_date, after=after
                )
            else:
                raise NotImplementedError(
                    "Only YYYY-YYYY date ranges are supported at this time"
                )
        elif action == "added":
            # try to match YYYY-MM-DD-YYYY-MM-DD
            match = re.match(r"(\d{4}-\d{2}-\d{2})-(\d{4}-\d{2}-\d{2})", data_to_query)
            if match:
                start_date, end_date = match.groups()
                response = imdb.Imdb(limit, self.imdb_lang).get_movies_added_between(
                    start_date, end_date, after=after
                )
            else:
                raise NotImplementedError(
                    "Only YYYY-MM-DD-YYYY-MM-DD date ranges are supported at this time"
                )
        elif action == "person":
            if isinstance(data_to_query, str):
                data_to_query = [data_to_query]
            response = imdb.Imdb(limit, self.imdb_lang).get_movies_with_person(
                data_to_query, after=after
            )
        elif action == "language":
            if isinstance(data_to_query, str):
                data_to_query = [data_to_query]
            response = imdb.Imdb(limit, self.imdb_lang).get_movies_in_languages(
                data_to_query, after=after
            )
        elif action == "certification":
            if isinstance(data_to_query, str):
                data_to_query = [data_to_query]
            response = imdb.Imdb(limit, self.imdb_lang).get_movies_with_certifications(
                data_to_query, after=after
            )
        elif action == "popular":
            response = imdb.Imdb(limit, self.imdb_lang).get_popular_movies(after=after)
        elif action == "views":
            response = imdb.Imdb(limit, self.imdb_lang).get_most_viewed_movies(
                after=after
            )
        elif action == "boxoffice":
            response = imdb.Imdb(limit, self.imdb_lang).get_box_office_movies(
                after=after
            )
        elif action == "oscars":
            response = imdb.Imdb(limit, self.imdb_lang).get_oscar_winners(after=after)
        elif action == "theaters":
            response = imdb.Imdb(limit, self.imdb_lang).get_in_theaters(after=after)
        elif action == "featured":
            response = imdb.Imdb(limit, self.imdb_lang).get_featured_movies(after=after)
        elif action == "topnetflix":
            response = imdb.Imdb(limit, self.imdb_lang).get_top_netflix_movies(
                after=after
            )
        elif action == "search":
            return self.imdb_title_search(
                urllib.parse.unquote_plus(data), "movie", limit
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
                runtime_sec = (title.get("runtime") or {}).get("seconds")
                runtime = str(int(runtime_sec) // 60) if runtime_sec else "0"
            except Exception:
                runtime = "0"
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

            cast_edges = (title.get("cast") or {}).get("edges") or []
            cast = []
            for x in cast_edges:
                node = x.get("node") or {}
                name_obj = node.get("name") or {}
                actor_name = (name_obj.get("nameText") or {}).get("text") or ""
                if not actor_name:
                    continue
                chars = "/".join(
                    y.get("name", "")
                    for y in (node.get("characters") or [])
                    if isinstance(y, dict) and y.get("name")
                )
                img_url = (name_obj.get("primaryImage") or {}).get("url") or ""
                if img_url:
                    img_url = img_url.replace("._V1_.", "._V1_SX250.")
                cast.append([actor_name, chars, img_url])
            if not cast:
                cast = "0"

            director_edges = (title.get("directors") or {}).get("edges") or []
            director = " / ".join(
                [
                    (((x.get("node") or {}).get("name") or {}).get("nameText") or {}).get(
                        "text", ""
                    )
                    for x in director_edges
                    if (((x.get("node") or {}).get("name") or {}).get("nameText") or {}).get(
                        "text"
                    )
                ]
            )
            if not director:
                director = "0"

            writer_edges = (title.get("writers") or {}).get("edges") or []
            writer = " / ".join(
                [
                    (((x.get("node") or {}).get("name") or {}).get("nameText") or {}).get(
                        "text", ""
                    )
                    for x in writer_edges
                    if (((x.get("node") or {}).get("name") or {}).get("nameText") or {}).get(
                        "text"
                    )
                ]
            )
            if not writer:
                writer = "0"

            self.list.append(
                {
                    "title": title_text,
                    "originaltitle": original_title_text,
                    "year": release_year,
                    "genre": genres,
                    "duration": runtime,
                    "rating": aggregate_rating,
                    "votes": vote_count,
                    "mpaa": certificate,
                    "director": director,
                    "writer": writer,
                    "cast": cast,
                    "plot": plot_text,
                    "tagline": "0",
                    "imdb": imdb_id,
                    "tmdb": "0",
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

                ttype = (entity.get("titleType") or {})
                if kind == "movie" and ttype.get("isSeries"):
                    continue
                if kind in ("tv", "show", "tvshow") and not ttype.get("isSeries"):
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
                primary_image = (entity.get("primaryImage") or {}).get("url", "0") or "0"
                if primary_image != "0":
                    primary_image = re.sub(r"(\._V1_)\.", r"._V1_SX500.", primary_image)

                # leave fields "0"; super_info() enriches from TMDb (MainSearch
                # only carries 3 castless/thumbless names)
                self.list.append(
                    {
                        "title": title_text,
                        "originaltitle": original_title_text,
                        "year": release_year,
                        "genre": "0",
                        "duration": "0",
                        "rating": "0",
                        "votes": "0",
                        "mpaa": "0",
                        "director": "0",
                        "writer": "0",
                        "cast": "0",
                        "plot": "0",
                        "tagline": "0",
                        "imdb": imdb_id,
                        "tmdb": "0",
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
            self.list = tmdb_api.search(data, "movie", self.lang)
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
            for i in re.findall(r"date\[(\d+)\]", url):
                url = url.replace(
                    "date[%s]" % i,
                    (self.datetime - datetime.timedelta(days=int(i))).strftime(
                        "%Y-%m-%d"
                    ),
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
                try:
                    year = re.compile(r"(\d{4})").findall(year_list[0])[0]
                except Exception:
                    year = "0"

                if year != "0" and int(year) > int((self.datetime).strftime("%Y")):
                    continue

                imdb = client.parseDOM(item, "a", ret="href")[0]
                imdb = re.findall(r"(tt\d*)", imdb)[0]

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

                try:
                    genre = client.parseDOM(item, "span", attrs={"class": "genre"})[0]
                except Exception:
                    genre = "0"
                genre = " / ".join([i.strip() for i in genre.split(",")])
                if genre == "":
                    genre = "0"
                genre = client.replaceHTMLCodes(genre)

                try:
                    duration = re.findall(r"(\d+?) min(?:s|)", item)[-1]
                except Exception:
                    duration = "0"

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

                try:
                    votes = client.parseDOM(
                        item, "div", ret="title", attrs={"class": ".*?rating-list"}
                    )[0]
                except Exception:
                    votes = "0"
                try:
                    votes = re.findall(r"\((.+?) vote(?:s|)\)", votes)[0]
                except Exception:
                    votes = "0"
                if votes == "":
                    votes = "0"
                votes = client.replaceHTMLCodes(votes)

                try:
                    mpaa = client.parseDOM(
                        item, "span", attrs={"class": "certificate"}
                    )[0]
                except Exception:
                    mpaa = "0"
                if mpaa == "" or mpaa == "NOT_RATED":
                    mpaa = "0"
                mpaa = mpaa.replace("_", "-")
                mpaa = client.replaceHTMLCodes(mpaa)

                try:
                    director = re.findall(r"Director(?:s|):(.+?)(?:\||</div>)", item)[0]
                except Exception:
                    director = "0"
                director = client.parseDOM(director, "a")
                director = " / ".join(director)
                if director == "":
                    director = "0"
                director = client.replaceHTMLCodes(director)

                try:
                    cast = re.findall(r"Stars(?:s|):(.+?)(?:\||</div>)", item)[0]
                except Exception:
                    cast = "0"
                cast = client.replaceHTMLCodes(cast)
                cast = client.parseDOM(cast, "a")
                if cast == []:
                    cast = "0"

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
                        "genre": genre,
                        "duration": duration,
                        "rating": rating,
                        "votes": votes,
                        "mpaa": mpaa,
                        "director": director,
                        "cast": cast,
                        "plot": plot,
                        "tagline": "0",
                        "imdb": imdb,
                        "tmdb": "0",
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

        self.list = [i for i in self.list if not i["imdb"] == "0"]

        self.list = metacache.local(self.list, self.tm_img_link, "poster3", "fanart2")

        if self.fanart_tv_user == "":
            for i in self.list:
                if not i.get("clearlogo"):
                    i["clearlogo"] = "0"
                if not i.get("clearart"):
                    i["clearart"] = "0"

    def super_info(self, i):
        try:
            if self.list[i]["metacache"] == True:
                raise Exception()

            imdb = self.list[i]["imdb"]

            tmdb_images = None
            if trakt.hasApiKey() and imdb and imdb != "0":
                item = trakt.getMovieSummary(imdb)
                if not isinstance(item, dict):
                    raise Exception()

                title = item.get("title") or ""
                title = client.replaceHTMLCodes(title)

                originaltitle = title

                year = item.get("year") or 0
                year = re.sub(r"[^0-9]", "", str(year))

                imdb = (item.get("ids") or {}).get("imdb") or "0"
                imdb = "tt" + re.sub(r"[^0-9]", "", str(imdb))

                tmdb_raw = (item.get("ids") or {}).get("tmdb")
                tmdb = str(tmdb_raw) if tmdb_raw is not None else "0"

                premiered = item.get("released") or "0"
                try:
                    premiered = re.compile(r"(\d{4}-\d{2}-\d{2})").findall(str(premiered))[0]
                except Exception:
                    premiered = "0"

                genre = item.get("genres") or []
                genre = [x.title() for x in genre if isinstance(x, str)]
                genre = " / ".join(genre).strip()
                if not genre:
                    genre = "0"

                runtime_val = item.get("runtime")
                duration = str(runtime_val) if runtime_val not in (None, "") else "0"

                rating = item.get("rating") or "0"
                if not rating or str(rating) in ("0.0", "0"):
                    rating = "0"
                else:
                    rating = str(rating)

                votes = item.get("votes")
                if votes in (None, ""):
                    votes = "0"
                else:
                    try:
                        votes = str(format(int(votes), ",d"))
                    except Exception:
                        votes = str(votes)

                mpaa = item.get("certification") or "0"

                tagline = item.get("tagline") or "0"

                plot = item.get("overview") or "0"

                people = trakt.getPeople(imdb, "movies") or {}
                crew = people.get("crew") or {}

                director = writer = ""
                if "directing" in crew:
                    director = ", ".join(
                        [
                            d["person"]["name"]
                            for d in (crew.get("directing") or [])
                            if (d.get("job") or "").lower() == "director"
                            and (d.get("person") or {}).get("name")
                        ]
                    )
                if "writing" in crew:
                    writer = ", ".join(
                        [
                            w["person"]["name"]
                            for w in (crew.get("writing") or [])
                            if (w.get("job") or "").lower()
                            in ("writer", "screenplay", "author")
                            and (w.get("person") or {}).get("name")
                        ]
                    )

                # old fallback code from times when IMDb didn't have roles
                # kept it in case there is no character for a specific person
                if self.list[i].get("cast", "0") == "0":
                    cast = []
                else:
                    cast = self.list[i]["cast"]
                people_cast = people.get("cast") or []

                if cast:
                    people_cast_dict = {
                        person["person"]["name"]: person.get("character", "")
                        for person in people_cast
                        if (person.get("person") or {}).get("name")
                    }

                    for existing_person in cast:
                        if (
                            existing_person[1] == ""
                            and existing_person[0] in people_cast_dict
                        ):
                            existing_person[1] = people_cast_dict[existing_person[0]]
                else:
                    cast = [
                        (person["person"]["name"], person.get("character", ""), "")
                        for person in people_cast
                        if (person.get("person") or {}).get("name")
                    ]

                try:
                    if self.lang == "en" or self.lang not in item.get(
                        "available_translations", [self.lang]
                    ):
                        raise Exception()

                    trans_item = trakt.getMovieTranslation(
                        imdb, self.lang, full=True
                    )
                    if isinstance(trans_item, dict):
                        title = trans_item.get("title") or title
                        tagline = trans_item.get("tagline") or tagline
                        plot = trans_item.get("overview") or plot
                except Exception:
                    pass
            else:
                # no Trakt key: enrich from TMDb
                s = tmdb_api.movie_summary(
                    imdb, self.lang, tmdb_id=self.list[i].get("tmdb")
                    if self.list[i].get("tmdb", "0") not in ("0", "", None)
                    else None,
                )
                if not s:
                    raise Exception()

                tmdb_images = s.get("images") or None
                title = client.replaceHTMLCodes(s.get("title") or "")
                originaltitle = client.replaceHTMLCodes(
                    s.get("originaltitle") or title
                )
                year = re.sub(r"[^0-9]", "", str(s.get("year", "") or ""))
                imdb = s.get("imdb", imdb) or imdb
                if imdb and not str(imdb).startswith("tt"):
                    imdb = "tt" + re.sub(r"[^0-9]", "", str(imdb))
                tmdb = str(s.get("tmdb", "0") or "0")

                premiered = "0"
                try:
                    premiered = re.findall(
                        r"(\d{4}-\d{2}-\d{2})", s.get("premiered", "") or ""
                    )[0]
                except Exception:
                    premiered = "0"

                genre = s.get("genre", "0") or "0"
                duration = str(s.get("duration", "0") or "0")

                rating = s.get("rating", "0") or "0"
                if not rating or rating in ("0.0", "0"):
                    rating = "0"

                votes = s.get("votes", "0") or "0"
                try:
                    votes = str(format(int(votes), ",d"))
                except Exception:
                    pass

                mpaa = s.get("mpaa", "0") or "0"
                tagline = s.get("tagline", "0") or "0"
                plot = s.get("plot", "0") or "0"
                director = s.get("director", "") or ""
                writer = s.get("writer", "") or ""

                if self.list[i].get("cast", "0") != "0":
                    cast = self.list[i]["cast"]
                else:
                    cast = s.get("cast", []) if s.get("cast", "0") != "0" else []

            art = {}
            if control.setting("fanart") == "true":
                try:
                    artmeta = True
                    raw_art = client.request(
                        self.fanart_tv_art_link % imdb,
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
                poster2 = art["movieposter"]
                poster2 = (
                    [x for x in poster2 if x.get("lang") == self.lang][::-1]
                    + [x for x in poster2 if x.get("lang") == "en"][::-1]
                    + [x for x in poster2 if x.get("lang") in ["00", ""]][::-1]
                )
                poster2 = poster2[0]["url"]
            except Exception:
                poster2 = "0"

            try:
                if "moviebackground" in art:
                    fanart = art["moviebackground"]
                else:
                    fanart = art["moviethumb"]
                fanart = (
                    [x for x in fanart if x.get("lang") == self.lang][::-1]
                    + [x for x in fanart if x.get("lang") == "en"][::-1]
                    + [x for x in fanart if x.get("lang") in ["00", ""]][::-1]
                )
                fanart = fanart[0]["url"]
            except Exception:
                fanart = "0"

            try:
                banner = art["moviebanner"]
                banner = (
                    [x for x in banner if x.get("lang") == self.lang][::-1]
                    + [x for x in banner if x.get("lang") == "en"][::-1]
                    + [x for x in banner if x.get("lang") in ["00", ""]][::-1]
                )
                banner = banner[0]["url"]
            except Exception:
                banner = "0"

            try:
                if "hdmovielogo" in art:
                    clearlogo = art["hdmovielogo"]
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
                if "hdmovieclearart" in art:
                    clearart = art["hdmovieclearart"]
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

            art2 = {}
            try:
                if isinstance(tmdb_images, dict) and (
                    tmdb_images.get("posters") or tmdb_images.get("backdrops")
                ):
                    art2 = tmdb_images
                elif tmdb and tmdb != "0" and tmdb_api.get_key():
                    raw_art2 = client.request(
                        self.tm_art_link % tmdb, timeout="10", error=True, decode=True
                    )
                    if raw_art2:
                        art2 = json.loads(raw_art2)
            except Exception:
                art2 = {}

            try:
                poster3 = art2["posters"]
                poster3 = (
                    [x for x in poster3 if x.get("iso_639_1") == self.lang]
                    + [x for x in poster3 if x.get("iso_639_1") == "en"]
                    + [
                        x
                        for x in poster3
                        if x.get("iso_639_1") not in [self.lang, "en"]
                    ]
                )
                poster3 = [(x.get("width") or 0, x["file_path"]) for x in poster3 if x.get("file_path")]
                poster3 = [
                    (x[0], x[1]) if 0 < x[0] < 300 else ("300", x[1]) for x in poster3
                ]
                poster3 = self.tm_img_link % poster3[0]
            except Exception:
                poster3 = "0"

            try:
                fanart2 = art2["backdrops"]
                fanart2 = (
                    [x for x in fanart2 if x.get("iso_639_1") == self.lang]
                    + [x for x in fanart2 if x.get("iso_639_1") == "en"]
                    + [
                        x
                        for x in fanart2
                        if x.get("iso_639_1") not in [self.lang, "en"]
                    ]
                )
                fanart2 = [x for x in fanart2 if (x.get("width") or 0) >= 1280] + [
                    x for x in fanart2 if (x.get("width") or 0) < 1280
                ]
                fanart2 = [(x.get("width") or 0, x["file_path"]) for x in fanart2 if x.get("file_path")]
                fanart2 = [
                    (x[0], x[1]) if 0 < x[0] < 1280 else ("1280", x[1]) for x in fanart2
                ]
                fanart2 = self.tm_img_link % fanart2[0]
            except Exception:
                fanart2 = "0"

            item = {
                "title": title,
                "originaltitle": originaltitle,
                "year": year,
                "imdb": imdb,
                "tmdb": tmdb,
                "poster": "0",
                "poster2": poster2,
                "poster3": poster3,
                "banner": banner,
                "fanart": fanart,
                "fanart2": fanart2,
                "clearlogo": clearlogo,
                "clearart": clearart,
                "premiered": premiered,
                "genre": genre,
                "duration": duration,
                "rating": rating,
                "votes": votes,
                "mpaa": mpaa,
                "director": director,
                "writer": writer,
                "cast": cast,
                "plot": plot,
                "tagline": tagline,
            }
            item = dict((k, v) for k, v in item.items() if not v == "0")
            self.list[i].update(item)

            meta = {
                "imdb": imdb,
                "tmdb": tmdb,
                "tvdb": "0",
                "lang": self.lang,
                "user": self.user,
                "item": item,
            }
            self.meta.append(meta)
        except Exception:
            pass

    def movieDirectory(self, items):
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

        indicators = (
            playcount.getMovieIndicators(refresh=True)
            if action == "movies"
            else playcount.getMovieIndicators()
        )

        playbackMenu = (
            control.lang(32063)
            if control.setting("hosts.mode") == "2"
            else control.lang(32064)
        )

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

        addToLibrary = control.lang(32551)

        for i in items:
            try:
                label = "%s (%s)" % (i["title"], i["year"])
                imdb, tmdb, title, year = (
                    i["imdb"],
                    i["tmdb"],
                    i["originaltitle"],
                    i["year"],
                )
                sysname = urllib.parse.quote_plus("%s (%s)" % (title, year))
                systitle = urllib.parse.quote_plus(title)

                meta = dict((k, v) for k, v in i.items() if not v == "0")
                meta.update({"code": imdb, "imdbnumber": imdb, "imdb_id": imdb})
                meta.update({"tmdb_id": tmdb})
                meta.update({"mediatype": "movie"})
                meta.update(
                    {
                        "trailer": "%s?action=trailer&name=%s&imdb=%s"
                        % (sysaddon, urllib.parse.quote_plus(label), imdb)
                    }
                )
                # meta.update({'trailer': 'plugin://script.extendedinfo/?info=playtrailer&&id=%s' % imdb})
                if not "duration" in i:
                    meta.update({"duration": "120"})
                elif i["duration"] == "0":
                    meta.update({"duration": "120"})
                try:
                    meta.update({"duration": str(int(meta["duration"]) * 60)})
                except Exception:
                    pass
                try:
                    meta.update({"genre": cleangenre.lang(meta["genre"], self.lang)})
                except Exception:
                    pass

                poster = [
                    i[x]
                    for x in ["poster3", "poster", "poster2"]
                    if i.get(x, "0") != "0"
                ]
                poster = poster[0] if poster else addonPoster
                meta.update({"poster": poster})

                sysmeta = urllib.parse.quote_plus(json.dumps(meta))

                url = "%s?action=play&title=%s&year=%s&imdb=%s&meta=%s&t=%s" % (
                    sysaddon,
                    systitle,
                    year,
                    imdb,
                    sysmeta,
                    self.systime,
                )
                sysurl = urllib.parse.quote_plus(url)
                if isPlayable == "true" and control.setting("hosts.mode") == "1":
                    url += "&select=2"

                path = "%s?action=play&title=%s&year=%s&imdb=%s" % (
                    sysaddon,
                    systitle,
                    year,
                    imdb,
                )

                cm = []

                cm.append((queueMenu, "RunPlugin(%s?action=queueItem)" % sysaddon))

                try:
                    overlay = int(playcount.getMovieOverlay(indicators, imdb))
                    if overlay == 7:
                        cm.append(
                            (
                                unwatchedMenu,
                                "RunPlugin(%s?action=moviePlaycount&imdb=%s&query=6)"
                                % (sysaddon, imdb),
                            )
                        )
                        meta.update({"playcount": 1, "overlay": 7})
                    else:
                        cm.append(
                            (
                                watchedMenu,
                                "RunPlugin(%s?action=moviePlaycount&imdb=%s&query=7)"
                                % (sysaddon, imdb),
                            )
                        )
                        meta.update({"playcount": 0, "overlay": 6})
                except Exception:
                    pass

                try:
                    if action == "movieContinue":
                        cm.append(
                            (
                                control.lang(32625),
                                "RunPlugin(%s?action=movieContinueDelete&imdb=%s)"
                                % (sysaddon, imdb),
                            )
                        )
                except Exception:
                    pass

                if traktCredentials == True:
                    cm.append(
                        (
                            traktManagerMenu,
                            "RunPlugin(%s?action=traktManager&name=%s&imdb=%s&content=movie)"
                            % (sysaddon, sysname, imdb),
                        )
                    )

                cm.append(
                    (
                        playbackMenu,
                        "RunPlugin(%s?action=alterSources&url=%s&meta=%s)"
                        % (sysaddon, sysurl, sysmeta),
                    )
                )

                if isOld == True:
                    cm.append((control.lang2(19033), "Action(Info)"))

                cm.append(
                    (
                        addToLibrary,
                        "RunPlugin(%s?action=movieToLibrary&name=%s&title=%s&year=%s&imdb=%s&tmdb=%s)"
                        % (sysaddon, sysname, systitle, year, imdb, tmdb),
                    )
                )

                item = control.item(label=label, offscreen=True)

                art = {}
                art.update({"icon": poster, "thumb": poster, "poster": poster})

                if "banner" in i and not i["banner"] == "0":
                    art.update({"banner": i["banner"]})
                else:
                    art.update({"banner": addonBanner})

                if "clearlogo" in i and not i["clearlogo"] == "0":
                    art.update({"clearlogo": i["clearlogo"]})

                if "clearart" in i and not i["clearart"] == "0":
                    art.update({"clearart": i["clearart"]})

                if (
                    settingFanart == "true"
                    and "fanart2" in i
                    and not i["fanart2"] == "0"
                ):
                    art.update({"fanart": i["fanart2"]})
                elif (
                    settingFanart == "true" and "fanart" in i and not i["fanart"] == "0"
                ):
                    art.update({"fanart": i["fanart"]})
                elif addonFanart:
                    art.update({"fanart": addonFanart})
                if art.get("fanart"):
                    art.setdefault("landscape", art["fanart"])

                item.setArt(art)
                item.addContextMenuItems(cm)
                item.setProperty("IsPlayable", isPlayable)
                control.set_info(
                    item, meta, setUniqueIDs={"imdb": imdb, "tmdb": tmdb}
                )

                control.addItem(
                    handle=syshandle, url=url, listitem=item, isFolder=False
                )
            except Exception as e:
                log_utils.log(
                    "movies.movieDirectory item error: %s" % e, log_utils.LOGWARNING
                )
                continue
        try:
            url = items[0].get("next") or ""
            if not url:
                raise Exception()

            icon = control.addonNext()
            url = "%s?action=moviePage&url=%s" % (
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

        control.content(syshandle, "movies")
        if "/search/" in params.get("url", ""):
            control.directory(syshandle, cacheToDisc=True, updateListing=True)
        else:
            control.directory(syshandle, cacheToDisc=True)
        views.setView("movies", {"skin.estuary": 55, "skin.confluence": 500})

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
                        "RunPlugin(%s?action=random&rtype=movie&url=%s)"
                        % (sysaddon, urllib.parse.quote_plus(i["url"])),
                    )
                )

                if queue:
                    cm.append((queueMenu, "RunPlugin(%s?action=queueItem)" % sysaddon))

                try:
                    cm.append(
                        (
                            addToLibrary,
                            "RunPlugin(%s?action=moviesToLibrary&url=%s)"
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
        if self.person_link in params.get("url", ""):
            control.directory(syshandle, cacheToDisc=True, updateListing=True)
        else:
            control.directory(syshandle, cacheToDisc=True)
