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


import os
import sys

from resources.lib.modules import control, trakt


class navigator:
    def __init__(self):
        self.sysaddon = sys.argv[0] if len(sys.argv) > 0 else ""
        self.syshandle = int(sys.argv[1]) if len(sys.argv) > 1 else -1
        self.artPath = control.artPath()
        self.addonFanart = control.addonFanart()
        self.imdbCredentials = control.setting("imdb.user").strip() != ""
        self.traktCredentials = trakt.getTraktCredentialsInfo()
        self.traktIndicators = trakt.getTraktIndicatorsInfo()
        self.queueMenu = control.lang(32065)

    def root(self):
        self.addDirectoryItem(
            32001, "movieNavigator", "movies.png", "DefaultMovies.png"
        )
        self.addDirectoryItem(32002, "tvNavigator", "tvshows.png", "DefaultTVShows.png")

        if control.setting("lists.widget") != "0":
            self.addDirectoryItem(
                32003, "mymovieNavigator", "mymovies.png", "DefaultVideoPlaylists.png"
            )
            self.addDirectoryItem(
                32004, "mytvNavigator", "mytvshows.png", "DefaultVideoPlaylists.png"
            )

        if control.setting("movie.widget") != "0":
            self.addDirectoryItem(
                32005,
                "movieWidget",
                "latest-movies.png",
                "DefaultRecentlyAddedMovies.png",
            )

        if (
            self.traktIndicators and control.setting("tv.widget.alt") != "0"
        ) or (not self.traktIndicators and control.setting("tv.widget") != "0"):
            self.addDirectoryItem(
                32006,
                "tvWidget",
                "latest-episodes.png",
                "DefaultRecentlyAddedEpisodes.png",
            )

        self.addDirectoryItem(
            32008, "toolNavigator", "tools.png", "DefaultAddonProgram.png"
        )

        self.addDirectoryItem(
            32010, "searchNavigator", "search.png", "DefaultFolder.png"
        )

        self.endDirectory()

    def movies(self, lite=False):
        if control.setting("progress") == "true":
            self.addDirectoryItem(
                32624, "movieContinue", "userlists.png", "DefaultMovies.png"
            )
        self.addDirectoryItem(32011, "movieGenres", "genres.png", "DefaultMovies.png")
        self.addDirectoryItem(32012, "movieYears", "years.png", "DefaultMovies.png")
        self.addDirectoryItem(32013, "moviePersons", "people.png", "DefaultMovies.png")
        self.addDirectoryItem(
            32014, "movieLanguages", "languages.png", "DefaultMovies.png"
        )
        self.addDirectoryItem(
            32015, "movieCertificates", "certificates.png", "DefaultMovies.png"
        )
        self.addDirectoryItem(
            32017,
            "movies&url=trending",
            "people-watching.png",
            "DefaultRecentlyAddedMovies.png",
        )
        self.addDirectoryItem(
            32018, "movies&url=popular", "most-popular.png", "DefaultMovies.png"
        )
        self.addDirectoryItem(
            32623, "movies&url=topnetflix", "networks.png", "DefaultMovies.png"
        )
        self.addDirectoryItem(
            32019, "movies&url=views", "most-voted.png", "DefaultMovies.png"
        )
        self.addDirectoryItem(
            32020, "movies&url=boxoffice", "box-office.png", "DefaultMovies.png"
        )
        self.addDirectoryItem(
            32021, "movies&url=oscars", "oscar-winners.png", "DefaultMovies.png"
        )
        self.addDirectoryItem(
            32022,
            "movies&url=theaters",
            "in-theaters.png",
            "DefaultRecentlyAddedMovies.png",
        )
        self.addDirectoryItem(
            32005, "movieWidget", "latest-movies.png", "DefaultRecentlyAddedMovies.png"
        )

        if not lite:
            if control.setting("lists.widget") != "0":
                self.addDirectoryItem(
                    32003,
                    "mymovieliteNavigator",
                    "mymovies.png",
                    "DefaultVideoPlaylists.png",
                )

            self.addDirectoryItem(
                32028, "moviePerson", "people-search.png", "DefaultMovies.png"
            )
            self.addDirectoryItem(
                32010, "movieSearch", "search.png", "DefaultMovies.png"
            )

        self.endDirectory()

    def mymovies(self, lite=False):
        if not self.accountCheck():
            return

        if self.traktCredentials and self.imdbCredentials:
            self.addDirectoryItem(
                32032,
                "movies&url=traktcollection",
                "trakt.png",
                "DefaultMovies.png",
                queue=True,
                context=(32551, "moviesToLibrary&url=traktcollection"),
            )
            self.addDirectoryItem(
                32033,
                "movies&url=traktwatchlist",
                "trakt.png",
                "DefaultMovies.png",
                queue=True,
                context=(32551, "moviesToLibrary&url=traktwatchlist"),
            )
            self.addDirectoryItem(
                32034,
                "movies&url=imdbwatchlist",
                "imdb.png",
                "DefaultMovies.png",
                queue=True,
            )

        elif self.traktCredentials:
            self.addDirectoryItem(
                32032,
                "movies&url=traktcollection",
                "trakt.png",
                "DefaultMovies.png",
                queue=True,
                context=(32551, "moviesToLibrary&url=traktcollection"),
            )
            self.addDirectoryItem(
                32033,
                "movies&url=traktwatchlist",
                "trakt.png",
                "DefaultMovies.png",
                queue=True,
                context=(32551, "moviesToLibrary&url=traktwatchlist"),
            )

        elif self.imdbCredentials:
            self.addDirectoryItem(
                32032,
                "movies&url=imdbwatchlist",
                "imdb.png",
                "DefaultMovies.png",
                queue=True,
            )
            self.addDirectoryItem(
                32033,
                "movies&url=imdbwatchlist2",
                "imdb.png",
                "DefaultMovies.png",
                queue=True,
            )

        if self.traktCredentials:
            self.addDirectoryItem(
                32035,
                "movies&url=traktfeatured",
                "trakt.png",
                "DefaultMovies.png",
                queue=True,
            )

        elif self.imdbCredentials:
            self.addDirectoryItem(
                32035,
                "movies&url=featured",
                "imdb.png",
                "DefaultMovies.png",
                queue=True,
            )

        if self.traktIndicators:
            self.addDirectoryItem(
                32036,
                "movies&url=trakthistory",
                "trakt.png",
                "DefaultMovies.png",
                queue=True,
            )

        self.addDirectoryItem(
            32039, "movieUserlists", "userlists.png", "DefaultMovies.png"
        )

        if not lite:
            self.addDirectoryItem(
                32031, "movieliteNavigator", "movies.png", "DefaultMovies.png"
            )
            self.addDirectoryItem(
                32028, "moviePerson", "people-search.png", "DefaultMovies.png"
            )
            self.addDirectoryItem(
                32010, "movieSearch", "search.png", "DefaultMovies.png"
            )

        self.endDirectory()

    def tvshows(self, lite=False):
        if control.setting("progress") == "true":
            self.addDirectoryItem(
                32624, "tvContinue", "userlists.png", "DefaultTVShows.png"
            )
        self.addDirectoryItem(32011, "tvGenres", "genres.png", "DefaultTVShows.png")
        self.addDirectoryItem(32016, "tvNetworks", "networks.png", "DefaultTVShows.png")
        self.addDirectoryItem(
            32014, "tvLanguages", "languages.png", "DefaultTVShows.png"
        )
        self.addDirectoryItem(
            32015, "tvCertificates", "certificates.png", "DefaultTVShows.png"
        )
        self.addDirectoryItem(
            32017,
            "tvshows&url=trending",
            "people-watching.png",
            "DefaultRecentlyAddedEpisodes.png",
        )
        self.addDirectoryItem(
            32018, "tvshows&url=popular", "most-popular.png", "DefaultTVShows.png"
        )
        self.addDirectoryItem(
            32023, "tvshows&url=rating", "highly-rated.png", "DefaultTVShows.png"
        )
        self.addDirectoryItem(
            32019, "tvshows&url=views", "most-voted.png", "DefaultTVShows.png"
        )
        self.addDirectoryItem(
            32024, "tvshows&url=airing", "airing-today.png", "DefaultTVShows.png"
        )
        self.addDirectoryItem(
            32026, "tvshows&url=premiere", "new-tvshows.png", "DefaultTVShows.png"
        )
        self.addDirectoryItem(
            32006,
            "calendar&url=added",
            "latest-episodes.png",
            "DefaultRecentlyAddedEpisodes.png",
            queue=True,
        )
        self.addDirectoryItem(
            32027, "calendars", "calendar.png", "DefaultRecentlyAddedEpisodes.png"
        )

        if not lite:
            if control.setting("lists.widget") != "0":
                self.addDirectoryItem(
                    32004,
                    "mytvliteNavigator",
                    "mytvshows.png",
                    "DefaultVideoPlaylists.png",
                )

            self.addDirectoryItem(
                32028, "tvPerson", "people-search.png", "DefaultTVShows.png"
            )
            self.addDirectoryItem(32010, "tvSearch", "search.png", "DefaultTVShows.png")

        self.endDirectory()

    def mytvshows(self, lite=False):
        if not self.accountCheck():
            return

        if self.traktCredentials and self.imdbCredentials:
            self.addDirectoryItem(
                32032,
                "tvshows&url=traktcollection",
                "trakt.png",
                "DefaultTVShows.png",
                context=(32551, "tvshowsToLibrary&url=traktcollection"),
            )
            self.addDirectoryItem(
                32033,
                "tvshows&url=traktwatchlist",
                "trakt.png",
                "DefaultTVShows.png",
                context=(32551, "tvshowsToLibrary&url=traktwatchlist"),
            )
            self.addDirectoryItem(
                32034, "tvshows&url=imdbwatchlist", "imdb.png", "DefaultTVShows.png"
            )

        elif self.traktCredentials:
            self.addDirectoryItem(
                32032,
                "tvshows&url=traktcollection",
                "trakt.png",
                "DefaultTVShows.png",
                context=(32551, "tvshowsToLibrary&url=traktcollection"),
            )
            self.addDirectoryItem(
                32033,
                "tvshows&url=traktwatchlist",
                "trakt.png",
                "DefaultTVShows.png",
                context=(32551, "tvshowsToLibrary&url=traktwatchlist"),
            )

        elif self.imdbCredentials:
            self.addDirectoryItem(
                32032, "tvshows&url=imdbwatchlist", "imdb.png", "DefaultTVShows.png"
            )
            self.addDirectoryItem(
                32033, "tvshows&url=imdbwatchlist2", "imdb.png", "DefaultTVShows.png"
            )

        if self.traktCredentials:
            self.addDirectoryItem(
                32035, "tvshows&url=traktfeatured", "trakt.png", "DefaultTVShows.png"
            )

        elif self.imdbCredentials:
            self.addDirectoryItem(
                32035,
                "tvshows&url=popular",
                "imdb.png",
                "DefaultTVShows.png",
                queue=True,
            )

        if self.traktIndicators:
            self.addDirectoryItem(
                32036,
                "calendar&url=trakthistory",
                "trakt.png",
                "DefaultTVShows.png",
                queue=True,
            )
            self.addDirectoryItem(
                32037,
                "calendar&url=progress",
                "trakt.png",
                "DefaultRecentlyAddedEpisodes.png",
                queue=True,
            )
            self.addDirectoryItem(
                32038,
                "calendar&url=mycalendar",
                "trakt.png",
                "DefaultRecentlyAddedEpisodes.png",
                queue=True,
            )

        self.addDirectoryItem(
            32040, "tvUserlists", "userlists.png", "DefaultTVShows.png"
        )

        if self.traktCredentials:
            self.addDirectoryItem(
                32041, "episodeUserlists", "userlists.png", "DefaultTVShows.png"
            )

        if not lite:
            self.addDirectoryItem(
                32031, "tvliteNavigator", "tvshows.png", "DefaultTVShows.png"
            )
            self.addDirectoryItem(
                32028, "tvPerson", "people-search.png", "DefaultTVShows.png"
            )
            self.addDirectoryItem(32010, "tvSearch", "search.png", "DefaultTVShows.png")

        self.endDirectory()

    def tools(self):
        self.addDirectoryItem(
            32043, "openSettings&query=0.0", "tools.png", "DefaultAddonProgram.png"
        )
        self.addDirectoryItem(
            32044, "openSettings&query=3.1", "tools.png", "DefaultAddonProgram.png"
        )
        self.addDirectoryItem(
            32045, "openSettings&query=1.0", "tools.png", "DefaultAddonProgram.png"
        )
        self.addDirectoryItem(
            32047, "openSettings&query=2.0", "tools.png", "DefaultAddonProgram.png"
        )
        self.addDirectoryItem(
            32556, "libraryNavigator", "tools.png", "DefaultAddonProgram.png"
        )
        self.addDirectoryItem(
            32049, "viewsNavigator", "tools.png", "DefaultAddonProgram.png"
        )
        self.addDirectoryItem(
            32050, "clearSources", "tools.png", "DefaultAddonProgram.png"
        )
        self.addDirectoryItem(
            32604, "clearCacheSearch", "tools.png", "DefaultAddonProgram.png"
        )
        self.addDirectoryItem(
            32052, "clearCache", "tools.png", "DefaultAddonProgram.png"
        )
        self.addDirectoryItem(
            32051, "clearCacheMeta", "tools.png", "DefaultAddonProgram.png"
        )
        self.addDirectoryItem(
            32627, "clearProgress", "tools.png", "DefaultAddonProgram.png"
        )
        self.addDirectoryItem(
            32073,
            "authTrakt",
            "trakt.png",
            "DefaultAddonProgram.png",
            isFolder=False,
        )

        self.endDirectory()

    def library(self):
        self.addDirectoryItem(
            32557, "openSettings&query=4.0", "tools.png", "DefaultAddonProgram.png"
        )
        self.addDirectoryItem(
            32558,
            "updateLibrary&query=tool",
            "library_update.png",
            "DefaultAddonProgram.png",
        )
        self.addDirectoryItem(
            32559,
            control.setting("library.movie"),
            "movies.png",
            "DefaultMovies.png",
            isAction=False,
        )
        self.addDirectoryItem(
            32560,
            control.setting("library.tv"),
            "tvshows.png",
            "DefaultTVShows.png",
            isAction=False,
        )

        if self.traktCredentials:
            self.addDirectoryItem(
                32561,
                "moviesToLibrary&url=traktcollection",
                "trakt.png",
                "DefaultMovies.png",
                isFolder=False,
            )
            self.addDirectoryItem(
                32562,
                "moviesToLibrary&url=traktwatchlist",
                "trakt.png",
                "DefaultMovies.png",
                isFolder=False,
            )
            self.addDirectoryItem(
                32563,
                "tvshowsToLibrary&url=traktcollection",
                "trakt.png",
                "DefaultTVShows.png",
                isFolder=False,
            )
            self.addDirectoryItem(
                32564,
                "tvshowsToLibrary&url=traktwatchlist",
                "trakt.png",
                "DefaultTVShows.png",
                isFolder=False,
            )

        self.endDirectory()

    def search(self):
        self.addDirectoryItem(32001, "movieSearch", "search.png", "DefaultMovies.png")
        self.addDirectoryItem(32002, "tvSearch", "search.png", "DefaultTVShows.png")
        self.addDirectoryItem(
            32029, "moviePerson", "people-search.png", "DefaultMovies.png"
        )
        self.addDirectoryItem(
            32030, "tvPerson", "people-search.png", "DefaultTVShows.png"
        )

        self.endDirectory()

    def views(self):
        try:
            control.idle()

            items = [
                (control.lang(32001), "movies"),
                (control.lang(32002), "tvshows"),
                (control.lang(32054), "seasons"),
                (control.lang(32038), "episodes"),
            ]

            select = control.selectDialog([i[0] for i in items], control.lang(32049))

            if select == -1:
                self.tools()
                return

            content = items[select][1]

            title = control.lang(32059)
            url = "%s?action=addView&content=%s" % (self.sysaddon, content)

            poster, banner, fanart = (
                control.addonPoster(),
                control.addonBanner(),
                control.addonFanart(),
            )

            item = control.item(label=title, offscreen=True)
            control.set_info(item, {"title": title, "mediatype": "video"})
            arts = {
                "icon": poster,
                "thumb": poster,
                "poster": poster,
                "banner": banner,
            }
            if fanart:
                arts["fanart"] = fanart
            item.setArt(arts)

            control.addItem(
                handle=self.syshandle, url=url, listitem=item, isFolder=True
            )
            control.content(self.syshandle, content)
            control.directory(self.syshandle, cacheToDisc=True)

            from resources.lib.modules import views

            views.setView(content, {})
        except Exception:
            self.tools()
            return

    def accountCheck(self):
        if not self.traktCredentials and not self.imdbCredentials:
            control.idle()
            control.infoDialog(control.lang(32042), sound=True, icon="WARNING")
            if self.syshandle >= 0:
                control.directory(self.syshandle, succeeded=False)
            return False
        return True

    def infoCheck(self, version):
        try:
            control.infoDialog("", control.lang(32074), time=5000, sound=False)
            return "1"
        except Exception:
            return "1"

    def clearCache(self):
        control.idle()
        yes = control.yesnoDialog(control.lang(32056), "", "")
        if not yes:
            return
        from resources.lib.modules import cache

        cache.cache_clear()
        control.infoDialog(control.lang(32057), sound=True, icon="INFO")

    def clearCacheMeta(self):
        control.idle()
        yes = control.yesnoDialog(control.lang(32056), "", "")
        if not yes:
            return
        from resources.lib.modules import cache

        cache.cache_clear_meta()
        control.infoDialog(control.lang(32057), sound=True, icon="INFO")

    def clearCacheSearch(self, content=None):
        control.idle()
        yes = control.yesnoDialog(control.lang(32056), "", "")
        if not yes:
            return
        from resources.lib.modules import cache

        cache.cache_clear_search(media=content)
        control.infoDialog(control.lang(32057), sound=True, icon="INFO")

    def clearProgress(self):
        control.idle()
        yes = control.yesnoDialog(control.lang(32056), "", "")
        if not yes:
            return
        from resources.lib.modules import player

        player.progress().clear()
        control.infoDialog(control.lang(32057), sound=True, icon="INFO")

    def addDirectoryItem(
        self,
        name,
        query,
        thumb,
        icon,
        context=None,
        queue=False,
        isAction=True,
        isFolder=True,
    ):
        try:
            name = control.lang(name)
        except Exception:
            pass
        url = "%s?action=%s" % (self.sysaddon, query) if isAction else query
        thumb = os.path.join(self.artPath, thumb) if self.artPath is not None else icon
        cm = []
        if queue:
            cm.append((self.queueMenu, "RunPlugin(%s?action=queueItem)" % self.sysaddon))
        if context is not None:
            cm.append(
                (
                    control.lang(context[0]),
                    "RunPlugin(%s?action=%s)" % (self.sysaddon, context[1]),
                )
            )
        item = control.item(label=name, offscreen=True)
        plot_hints = {
            "movieNavigator": "Böngéssz a népszerű, mozikban futó és műfaj szerinti filmek között.",
            "tvNavigator": "Fedezd fel a legnépszerűbb és aktuálisan futó sorozatokat.",
            "mymovieNavigator": "Saját filmes gyűjtemények, figyelőlisták és előzmények.",
            "mytvNavigator": "Saját sorozatlisták és követett epizódok.",
            "movieWidget": "Frissen megjelent és kiemelt filmek gyorslistája.",
            "tvWidget": "Legújabb és közelmúltban sugárzott epizódok.",
            "toolNavigator": "Beállítások, cache törlés és ResolveURL eszközök.",
            "searchNavigator": "Gyors keresés filmekre, sorozatokra és színészekre.",
        }
        control.set_info(
            item,
            {
                "title": name,
                "plot": plot_hints.get(query, str(name)),
                "mediatype": "video",
            },
        )
        if cm:
            item.addContextMenuItems(cm)
        arts = {"icon": thumb, "thumb": thumb, "poster": thumb}
        if self.addonFanart:
            arts["fanart"] = self.addonFanart
            arts["landscape"] = self.addonFanart
        item.setArt(arts)
        control.addItem(handle=self.syshandle, url=url, listitem=item, isFolder=isFolder)

    def endDirectory(self):
        control.content(self.syshandle, "addons")
        control.directory(self.syshandle, cacheToDisc=True)
