# -*- coding: utf-8 -*-

"""TMDb fallback for Trakt (used when trakt.hasApiKey() is False).

Provides movie metadata / search; function shapes mirror the trakt.py helpers.
"""

import json
import urllib.parse

from resources.lib.modules import cache, client, control, keystore, log_utils

BASE = "https://api.themoviedb.org/3"
IMG = "https://image.tmdb.org/t/p/w780%s"


def get_key():
    try:
        key = control.setting("tm.user").strip()
    except Exception:
        key = ""
    return key or keystore.get_key("tmdb")


_LOCALE_MAP = {
    "ar": "ar-SA",
    "bg": "bg-BG",
    "bs": "bs-BA",
    "cs": "cs-CZ",
    "da": "da-DK",
    "de": "de-DE",
    "el": "el-GR",
    "en": "en-US",
    "es": "es-ES",
    "et": "et-EE",
    "fa": "fa-IR",
    "fi": "fi-FI",
    "fr": "fr-FR",
    "he": "he-IL",
    "hi": "hi-IN",
    "hr": "hr-HR",
    "hu": "hu-HU",
    "id": "id-ID",
    "is": "is-IS",
    "it": "it-IT",
    "ja": "ja-JP",
    "ko": "ko-KR",
    "lt": "lt-LT",
    "lv": "lv-LV",
    "mk": "mk-MK",
    "nl": "nl-NL",
    "no": "nb-NO",
    "pl": "pl-PL",
    "pt": "pt-PT",
    "ro": "ro-RO",
    "ru": "ru-RU",
    "sk": "sk-SK",
    "sl": "sl-SI",
    "sr": "sr-RS",
    "sv": "sv-SE",
    "th": "th-TH",
    "tr": "tr-TR",
    "uk": "uk-UA",
    "vi": "vi-VN",
    "zh": "zh-CN",
}


def _locale(lang):
    if not lang:
        return "en-US"
    code = str(lang).strip().lower()
    if "-" in code:
        parts = code.split("-", 1)
        return "%s-%s" % (parts[0], parts[1].upper())
    return _LOCALE_MAP.get(code, "%s-%s" % (code, code.upper()))


_lang = _locale


def _get(path, params=None):
    query_params = dict(params or {})
    query_params["api_key"] = get_key()
    url = "%s%s?%s" % (BASE, path, urllib.parse.urlencode(query_params))
    try:
        raw = client.request(
            url, headers={"Accept": "application/json"}, error=True, decode=True
        )
        if not raw:
            log_utils.log("TMDB empty response for %s" % path, log_utils.LOGWARNING)
            return None
        data = json.loads(raw)
        if isinstance(data, dict) and data.get("success") is False:
            log_utils.log(
                "TMDB error for %s :: %s" % (path, data.get("status_message")),
                log_utils.LOGWARNING,
            )
            return None
        return data
    except Exception as e:
        log_utils.log("TMDB parse error for %s :: %s" % (path, e), log_utils.LOGWARNING)
        return None


def _cache(func, *args, hours=168):
    return cache.get(func, hours, *args)


def find_by_imdb(imdb):
    """imdb tt-id -> {'tmdb':id, 'type':'movie'|'tv'} or None."""
    if not imdb or str(imdb) == "0":
        return None
    if not str(imdb).startswith("tt"):
        imdb = "tt" + str(imdb)
    return _cache(_find_by_imdb, imdb)


def _find_by_imdb(imdb):
    r = _get("/find/%s" % imdb, {"external_source": "imdb_id"})
    if not r:
        return None
    if r.get("movie_results"):
        return {"tmdb": str(r["movie_results"][0]["id"]), "type": "movie"}
    if r.get("tv_results"):
        return {"tmdb": str(r["tv_results"][0]["id"]), "type": "tv"}
    return None


def _find_tv_by_tvdb(tvdb_id):
    r = _get("/find/%s" % tvdb_id, {"external_source": "tvdb_id"})
    if not r:
        return None
    tv_results = r.get("tv_results") or []
    if tv_results:
        return str(tv_results[0]["id"])
    return None


def find_tv_by_tvdb(tvdb_id):
    """tvdb id -> tmdb tv id string or None."""
    if not tvdb_id or str(tvdb_id) == "0":
        return None
    return _cache(_find_tv_by_tvdb, str(tvdb_id))


def _movie(tmdb_id, lang):
    lang_code = (str(lang).strip().lower().split("-")[0]) if lang else "en"
    img_langs = "en,null" if lang_code == "en" else "%s,en,null" % lang_code
    return _get(
        "/movie/%s" % tmdb_id,
        {
            "language": _locale(lang),
            "append_to_response": "credits,alternative_titles,release_dates,external_ids,images",
            "include_image_language": img_langs,
        },
    )


def movie_summary(imdb, lang="en", tmdb_id=None):
    """Return a dict shaped for indexers.movies.super_info's `item`."""
    try:
        if not tmdb_id:
            found = find_by_imdb(imdb)
            if not found or found["type"] != "movie":
                log_utils.log(
                    "TMDB movie_summary: no tmdb id for imdb=%s" % imdb,
                    log_utils.LOGDEBUG,
                )
                return None
            tmdb_id = found["tmdb"]

        item = _cache(_movie, str(tmdb_id), lang)
        if not item:
            return None

        title = item.get("title") or item.get("original_title") or ""
        originaltitle = item.get("original_title") or title
        year = str(item.get("release_date", "") or "")[:4]
        premiered = item.get("release_date", "") or "0"

        genre = " / ".join(
            [g["name"] for g in (item.get("genres") or []) if g.get("name")]
        )

        duration = str(item.get("runtime", 0) or 0)

        rating = str(item.get("vote_average", 0) or 0)
        votes = str(item.get("vote_count", 0) or 0)

        mpaa = "0"
        try:
            lang_country = _locale(lang).split("-")[-1].upper()
            for rd in (item.get("release_dates") or {}).get("results") or []:
                if rd.get("iso_3166_1") in ("US", lang_country):
                    for x in rd.get("release_dates") or []:
                        if x.get("certification"):
                            mpaa = x["certification"]
                            break
                if mpaa != "0":
                    break
        except Exception:
            pass

        credits_data = item.get("credits") or {}
        crew = credits_data.get("crew") or []
        director = ", ".join(
            [c["name"] for c in crew if c.get("job") == "Director" and c.get("name")]
        )
        writer = ", ".join(
            [
                c["name"]
                for c in crew
                if c.get("job") in ("Writer", "Screenplay", "Author") and c.get("name")
            ]
        )

        cast = []
        for c in (credits_data.get("cast") or [])[:20]:
            name = c.get("name") or ""
            if not name:
                continue
            thumb = _img(c.get("profile_path"))
            cast.append((name, c.get("character") or "", thumb))

        imdb_id = (item.get("external_ids") or {}).get("imdb_id") or imdb or "0"

        return {
            "title": title,
            "originaltitle": originaltitle,
            "year": year or "0",
            "premiered": premiered,
            "genre": genre or "0",
            "duration": duration,
            "rating": rating,
            "votes": votes,
            "mpaa": mpaa,
            "director": director or "0",
            "writer": writer or "0",
            "cast": cast or "0",
            "plot": item.get("overview", "0") or "0",
            "tagline": item.get("tagline", "0") or "0",
            "imdb": imdb_id,
            "tmdb": str(tmdb_id),
            "images": item.get("images") or {},
        }
    except Exception:
        return None


def movie_genres(imdb, tmdb_id=None):
    s = movie_summary(imdb, "en", tmdb_id)
    if not s or s.get("genre", "0") == "0":
        return []
    return [g.strip().lower() for g in s["genre"].split("/")]


def tv_genres(tmdb_id):
    if not tmdb_id or str(tmdb_id) == "0":
        return []
    r = _cache(_get, "/tv/%s" % tmdb_id, {"language": "en-US"})
    if not r:
        return []
    return [g["name"].strip().lower() for g in (r.get("genres") or []) if g.get("name")]


def tv_genres_by_tvdb(tvdb_id):
    tmdb_id = find_tv_by_tvdb(tvdb_id)
    if not tmdb_id:
        return []
    return tv_genres(tmdb_id)


def movie_translation(imdb, lang):
    s = movie_summary(imdb, lang)
    return s.get("title") if s else None


def movie_aliases(imdb, lang="en"):
    found = find_by_imdb(imdb)
    if not found or found["type"] != "movie":
        return []
    item = _cache(_movie, str(found["tmdb"]), lang)
    if not item:
        return []
    alt = item.get("alternative_titles") or {}
    return [
        {"title": t.get("title", "")}
        for t in (alt.get("titles") or [])
        if t.get("title")
    ]


def _img(path):
    return (IMG % path) if path else ""


def search(query, kind="movie", lang="en", year=None):
    """Return internal list items for indexers.<movies|tvshows>.

    kind: 'movie' or 'tv'.
    """
    try:
        path = "/search/tv" if kind in ("tv", "show", "tvshow") else "/search/movie"
        params = {"language": _locale(lang), "query": query, "include_adult": "false"}
        if year:
            params["year" if path.endswith("movie") else "first_air_date_year"] = year
        r = _get(path, params)
        if not r:
            return []

        items = []
        for x in r.get("results") or []:
            is_tv = path.endswith("tv")
            title = (x.get("name") if is_tv else x.get("title")) or x.get(
                "original_name" if is_tv else "original_title", ""
            )
            orig = x.get("original_name" if is_tv else "original_title", title)
            date = x.get("first_air_date" if is_tv else "release_date", "") or ""
            items.append(
                {
                    "title": title,
                    "originaltitle": orig,
                    "year": date[:4] or "0",
                    "premiered": date or "0",
                    "genre": "0",
                    "duration": "0",
                    "rating": str(x.get("vote_average", 0) or 0),
                    "votes": str(x.get("vote_count", 0) or 0),
                    "mpaa": "0",
                    "director": "0",
                    "writer": "0",
                    "cast": "0",
                    "plot": x.get("overview", "0") or "0",
                    "tagline": "0",
                    "imdb": "0",
                    "tmdb": str(x.get("id", 0)),
                    "tvdb": "0",
                    "poster": _img(x.get("poster_path")) or "0",
                    "next": "",
                }
            )
        return items
    except Exception:
        return []
