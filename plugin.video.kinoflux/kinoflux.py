# -*- coding: utf-8 -*-

"""
KinoFlux — Plugin Entrypoint & Action Router
"""

import sys
import urllib.parse

params = dict(urllib.parse.parse_qsl(sys.argv[2].lstrip("?"))) if len(sys.argv) > 2 else {}

action = params.get("action")
name = params.get("name")
title = params.get("title")
year = params.get("year")
imdb = params.get("imdb")
tvdb = params.get("tvdb")
tmdb = params.get("tmdb")
season = params.get("season")
episode = params.get("episode")
tvshowtitle = params.get("tvshowtitle")
premiered = params.get("premiered") or params.get("date")
url = params.get("url")
image = params.get("image")
meta = params.get("meta")
select = params.get("select")
query = params.get("query")
source = params.get("source")
content = params.get("content")
windowedtrailer = params.get("windowedtrailer")
windowedtrailer = int(windowedtrailer) if windowedtrailer in ("0", "1") else 0


if action is None:
    from resources.lib.indexers import navigator
    from resources.lib.modules import cache

    cache.cache_version_check()
    navigator.navigator().root()

elif action == "movieNavigator":
    from resources.lib.indexers import navigator

    navigator.navigator().movies()

elif action == "movieliteNavigator":
    from resources.lib.indexers import navigator

    navigator.navigator().movies(lite=True)

elif action == "mymovieNavigator":
    from resources.lib.indexers import navigator

    navigator.navigator().mymovies()

elif action == "mymovieliteNavigator":
    from resources.lib.indexers import navigator

    navigator.navigator().mymovies(lite=True)

elif action == "tvNavigator":
    from resources.lib.indexers import navigator

    navigator.navigator().tvshows()

elif action == "tvliteNavigator":
    from resources.lib.indexers import navigator

    navigator.navigator().tvshows(lite=True)

elif action == "mytvNavigator":
    from resources.lib.indexers import navigator

    navigator.navigator().mytvshows()

elif action == "mytvliteNavigator":
    from resources.lib.indexers import navigator

    navigator.navigator().mytvshows(lite=True)

elif action == "libraryNavigator":
    from resources.lib.indexers import navigator

    navigator.navigator().library()

elif action == "toolNavigator":
    from resources.lib.indexers import navigator

    navigator.navigator().tools()

elif action == "searchNavigator":
    from resources.lib.indexers import navigator

    navigator.navigator().search()

elif action == "viewsNavigator":
    from resources.lib.indexers import navigator

    navigator.navigator().views()

elif action == "clearCache":
    from resources.lib.indexers import navigator

    nav = navigator.navigator()
    nav.clearCache()
    nav.tools()

elif action == "clearCacheSearch":
    from resources.lib.indexers import navigator

    nav = navigator.navigator()
    nav.clearCacheSearch(content)
    if content == "movie":
        from resources.lib.indexers import movies

        movies.movies().search(source)
    elif content == "tvshow":
        from resources.lib.indexers import tvshows

        tvshows.tvshows().search(source)
    else:
        nav.tools()

elif action == "clearCacheMeta":
    from resources.lib.indexers import navigator

    nav = navigator.navigator()
    nav.clearCacheMeta()
    nav.tools()

elif action == "clearProgress":
    from resources.lib.indexers import navigator

    nav = navigator.navigator()
    nav.clearProgress()
    nav.tools()

elif action == "infoCheck":
    from resources.lib.indexers import navigator

    navigator.navigator().infoCheck("")

elif action in ("movies", "moviePage"):
    from resources.lib.indexers import movies

    movies.movies().get(url)

elif action == "movieWidget":
    from resources.lib.indexers import movies

    movies.movies().widget()

elif action == "movieSearch":
    from resources.lib.indexers import movies

    movies.movies().search(source)

elif action == "movieContinue":
    from resources.lib.indexers import movies

    movies.movies().continue_listing()

elif action == "movieContinueDelete":
    from resources.lib.indexers import movies

    movies.movies().continue_listing_delete(imdb)

elif action == "movieSearchnew":
    from resources.lib.indexers import movies

    movies.movies().search_new(source or "trakt")

elif action == "movieSearchterm":
    from resources.lib.indexers import movies

    movies.movies().search_term(name, source or "trakt")

elif action == "moviePerson":
    from resources.lib.indexers import movies

    movies.movies().person()

elif action == "movieGenres":
    from resources.lib.indexers import movies

    movies.movies().genres()

elif action == "movieLanguages":
    from resources.lib.indexers import movies

    movies.movies().languages()

elif action == "movieCertificates":
    from resources.lib.indexers import movies

    movies.movies().certifications()

elif action == "movieYears":
    from resources.lib.indexers import movies

    movies.movies().years()

elif action == "moviePersons":
    from resources.lib.indexers import movies

    movies.movies().persons(url)

elif action == "movieUserlists":
    from resources.lib.indexers import movies

    movies.movies().userlists()

elif action in ("tvshows", "tvshowPage"):
    from resources.lib.indexers import tvshows

    tvshows.tvshows().get(url)

elif action == "tvSearch":
    from resources.lib.indexers import tvshows

    tvshows.tvshows().search(source)

elif action == "tvSearchnew":
    from resources.lib.indexers import tvshows

    tvshows.tvshows().search_new(source or "trakt")

elif action == "tvSearchterm":
    from resources.lib.indexers import tvshows

    tvshows.tvshows().search_term(name, source or "trakt")

elif action == "tvPerson":
    from resources.lib.indexers import tvshows

    tvshows.tvshows().person()

elif action == "tvGenres":
    from resources.lib.indexers import tvshows

    tvshows.tvshows().genres()

elif action == "tvNetworks":
    from resources.lib.indexers import tvshows

    tvshows.tvshows().networks()

elif action == "tvLanguages":
    from resources.lib.indexers import tvshows

    tvshows.tvshows().languages()

elif action == "tvCertificates":
    from resources.lib.indexers import tvshows

    tvshows.tvshows().certifications()

elif action == "tvPersons":
    from resources.lib.indexers import tvshows

    tvshows.tvshows().persons(url)

elif action == "tvUserlists":
    from resources.lib.indexers import tvshows

    tvshows.tvshows().userlists()

elif action == "seasons":
    from resources.lib.indexers import episodes

    episodes.seasons().get(tvshowtitle, year, imdb, tvdb)

elif action == "episodes":
    from resources.lib.indexers import episodes

    episodes.episodes().get(tvshowtitle, year, imdb, tvdb, season, episode)

elif action == "calendar":
    from resources.lib.indexers import episodes

    episodes.episodes().calendar(url)

elif action == "tvContinue":
    from resources.lib.indexers import episodes

    episodes.episodes().continue_listing()

elif action == "tvContinueDelete":
    from resources.lib.indexers import episodes

    episodes.episodes().continue_listing_delete(imdb, tvdb, season, episode)

elif action == "tvWidget":
    from resources.lib.indexers import episodes

    episodes.episodes().widget()

elif action == "calendars":
    from resources.lib.indexers import episodes

    episodes.episodes().calendars()

elif action == "episodeUserlists":
    from resources.lib.indexers import episodes

    episodes.episodes().userlists()

elif action == "refresh":
    from resources.lib.modules import control

    control.refresh()

elif action == "queueItem":
    from resources.lib.modules import control

    control.queueItem()

elif action == "openSettings":
    from resources.lib.indexers import navigator
    from resources.lib.modules import control

    control.openSettings(query)
    nav = navigator.navigator()
    if query == "4.0":
        nav.library()
    else:
        nav.tools()

elif action == "artwork":
    from resources.lib.modules import control

    control.artwork()

elif action == "addView":
    from resources.lib.indexers import navigator
    from resources.lib.modules import views

    views.addView(content)
    navigator.navigator().tools()

elif action == "moviePlaycount":
    from resources.lib.modules import playcount

    playcount.movies(imdb, query)

elif action == "episodePlaycount":
    from resources.lib.modules import playcount

    playcount.episodes(imdb, tvdb, season, episode, query)

elif action == "tvPlaycount":
    from resources.lib.modules import playcount

    playcount.tvshows(name, imdb, tvdb, season, query)

elif action == "trailer":
    from resources.lib.modules import trailer

    trailer.trailer().play(name, url, windowedtrailer, imdb)

elif action == "traktManager":
    from resources.lib.modules import trakt

    trakt.manager(name, imdb, tvdb, content)

elif action == "authTrakt":
    from resources.lib.modules import trakt

    trakt.authTrakt()

elif action == "smuSettings":
    try:
        import resolveurl

        resolveurl.display_settings()
    except Exception:
        from resources.lib.modules import control

        control.infoDialog("ResolveURL not available", icon="ERROR")

elif action == "play":
    from resources.lib.modules import sources

    sources.sources().play(
        title, year, imdb, tvdb, season, episode, tvshowtitle, premiered, meta, select
    )

elif action == "addItem":
    from resources.lib.modules import sources

    sources.sources().addItem(title)

elif action == "playItem":
    from resources.lib.modules import sources

    sources.sources().playItem(title, source)

elif action == "alterSources":
    from resources.lib.modules import sources

    sources.sources().alterSources(url, meta)

elif action == "clearSources":
    from resources.lib.indexers import navigator
    from resources.lib.modules import sources

    sources.sources().clearSources()
    navigator.navigator().tools()

elif action == "random":
    import json
    from random import randint

    from resources.lib.modules import control

    rtype = params.get("rtype")
    rlist = []
    r = None
    if rtype == "movie":
        from resources.lib.indexers import movies

        rlist = movies.movies().get(url, create_directory=False) or []
        r = sys.argv[0] + "?action=play"
    elif rtype == "episode":
        from resources.lib.indexers import episodes

        rlist = (
            episodes.episodes().get(
                tvshowtitle, year, imdb, tvdb, season, create_directory=False
            )
            or []
        )
        r = sys.argv[0] + "?action=play"
    elif rtype == "season":
        from resources.lib.indexers import episodes

        rlist = (
            episodes.seasons().get(
                tvshowtitle, year, imdb, tvdb, create_directory=False
            )
            or []
        )
        r = sys.argv[0] + "?action=random&rtype=episode"
    elif rtype == "show":
        from resources.lib.indexers import tvshows

        rlist = tvshows.tvshows().get(url, create_directory=False) or []
        r = sys.argv[0] + "?action=random&rtype=season"

    try:
        if not rlist or not r:
            raise ValueError("empty random list")
        chosen = rlist[randint(0, len(rlist) - 1)]
        for p in (
            "title",
            "year",
            "imdb",
            "tvdb",
            "season",
            "episode",
            "tvshowtitle",
            "premiered",
            "select",
        ):
            val = chosen.get("title") if (rtype == "show" and p == "tvshowtitle") else chosen.get(p)
            if val is not None:
                r += "&" + p + "=" + urllib.parse.quote_plus(str(val))
        try:
            r += "&meta=" + urllib.parse.quote_plus(json.dumps(chosen))
        except Exception:
            r += "&meta=" + urllib.parse.quote_plus("{}")
        if rtype == "movie":
            control.infoDialog(str(chosen.get("title") or ""), control.lang(32536), time=30000)
        elif rtype == "episode":
            control.infoDialog(
                "%s - Season %s - %s"
                % (
                    chosen.get("tvshowtitle", ""),
                    chosen.get("season", ""),
                    chosen.get("title", ""),
                ),
                control.lang(32536),
                time=30000,
            )
        control.execute("RunPlugin(%s)" % r)
    except Exception:
        control.infoDialog(control.lang(32537), time=8000)

elif action == "movieToLibrary":
    from resources.lib.modules import libtools

    libtools.libmovies().add(name, title, year, imdb, tmdb)

elif action == "moviesToLibrary":
    from resources.lib.modules import libtools

    libtools.libmovies().range(url)

elif action == "tvshowToLibrary":
    from resources.lib.modules import libtools

    libtools.libtvshows().add(tvshowtitle, year, imdb, tvdb)

elif action == "tvshowsToLibrary":
    from resources.lib.modules import libtools

    libtools.libtvshows().range(url)

elif action == "updateLibrary":
    from resources.lib.indexers import navigator
    from resources.lib.modules import libtools

    libtools.libepisodes().update(query)
    navigator.navigator().library()
