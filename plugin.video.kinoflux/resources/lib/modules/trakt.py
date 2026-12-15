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
import re
import threading
import urllib.parse

from resources.lib.modules import cache, cleandate, client, control, log_utils, utils

BASE_URL = "https://api.trakt.tv"
DEFAULT_V2_API_KEY = "0360fe7363367fae82f2cf97a2340544dbae85d69f0468aebccb0b00f2ccaad8"
DEFAULT_CLIENT_SECRET = "f6e3087ff8d5243a1183f4a1b2bebb7e11a5584a13b131e0230b507f31f0fc80"
REDIRECT_URI = "urn:ietf:wg:oauth:2.0:oob"

_REFRESH_LOCK = threading.Lock()


def _tvdb_id(tvdb):
    s = str(tvdb).strip() if tvdb is not None else ""
    return int(s) if s.isdigit() else tvdb


def _safe_num(val):
    if val is None or val == "":
        return 0
    try:
        return float(val)
    except Exception:
        return 0


def getApiKey():
    key = control.setting("trakt.apikey").strip()
    return key if key else DEFAULT_V2_API_KEY


def getApiSecret():
    secret = control.setting("trakt.secret").strip()
    return secret if secret else DEFAULT_CLIENT_SECRET


def hasApiKey():
    # shared key was revoked when Trakt's API went paid; needs the user's own
    return control.setting("trakt.apikey").strip() != ""


def apiKeyNotice():
    control.okDialog(control.lang(32632), heading=control.lang(32631))


def __getTrakt(url, post=None):
    try:
        url = urllib.parse.urljoin(BASE_URL, url)
        if isinstance(post, dict):
            post = json.dumps(post).encode("utf-8")
        headers = {
            "Content-Type": "application/json",
            "trakt-api-key": getApiKey(),
            "trakt-api-version": "2",
        }

        sent_token = ""
        if getTraktCredentialsInfo():
            sent_token = control.setting("trakt.token").strip()
            headers.update({"Authorization": "Bearer %s" % sent_token})

        result = client.request(
            url, post=post, headers=headers, output="extended", error=True, decode=True
        )

        if not result:
            return None

        resp_code = str(result[1])
        resp_header = result[2]
        body = result[0]

        if resp_code in ("500", "502", "503", "504", "520", "521", "522", "524"):
            log_utils.log("Temporary Trakt Error: %s" % resp_code, log_utils.LOGWARNING)
            return None
        elif resp_code == "404":
            log_utils.log("Object Not Found : %s" % resp_code, log_utils.LOGWARNING)
            return None
        elif resp_code == "429":
            log_utils.log(
                "Trakt Rate Limit Reached: %s" % resp_code, log_utils.LOGWARNING
            )
            return None
        elif resp_code == "405":
            log_utils.log("Trakt Method Not Allowed: %s" % resp_code, log_utils.LOGWARNING)
            return None

        if resp_code != "401":
            return body, resp_header

        refresh_setting = control.setting("trakt.refresh").strip()
        if not refresh_setting:
            log_utils.log(
                "Trakt 401 with no refresh token configured", log_utils.LOGWARNING
            )
            return None

        with _REFRESH_LOCK:
            current_token = control.setting("trakt.token").strip()
            if current_token and current_token != sent_token:
                token = current_token
            else:
                refresh_setting = control.setting("trakt.refresh").strip()
                if not refresh_setting:
                    return None
                oauth = urllib.parse.urljoin(BASE_URL, "/oauth/token")
                opost = {
                    "client_id": getApiKey(),
                    "client_secret": getApiSecret(),
                    "redirect_uri": REDIRECT_URI,
                    "grant_type": "refresh_token",
                    "refresh_token": refresh_setting,
                }
                oheaders = {
                    "Content-Type": "application/json",
                    "trakt-api-version": "2",
                }

                ores = client.request(
                    oauth,
                    post=json.dumps(opost).encode("utf-8"),
                    headers=oheaders,
                    decode=True,
                )
                if not ores:
                    return None
                odata = utils.json_loads_as_str(ores)
                if not isinstance(odata, dict) or not odata.get("access_token"):
                    return None

                token = odata["access_token"]
                refresh = odata.get("refresh_token", refresh_setting)

                control.setSetting("trakt.token", token)
                control.setSetting("trakt.refresh", refresh)

        headers["Authorization"] = "Bearer %s" % token

        retry = client.request(
            url, post=post, headers=headers, output="extended", error=True, decode=True
        )
        if not retry or str(retry[1]) in ("401", "403", "404", "405", "429", "500", "502", "503", "504"):
            return None
        return retry[0], retry[2]
    except Exception as e:
        log_utils.log("Unknown Trakt Error: %s" % e, log_utils.LOGWARNING)
        return None


def _trakt_body(url, post=None):
    res = __getTrakt(url, post)
    return res[0] if res else None


def getTraktAsJson(url, post=None):
    try:
        if isinstance(post, dict):
            post = json.dumps(post).encode("utf-8")
        res = __getTrakt(url, post)
        if not res:
            return None
        r, res_headers = res
        if not r:
            return None
        r = utils.json_loads_as_str(r)
        if res_headers and isinstance(r, list):
            sort_by = res_headers.get("X-Sort-By") or res_headers.get("x-sort-by")
            sort_how = res_headers.get("X-Sort-How") or res_headers.get("x-sort-how")
            if sort_by and sort_how:
                r = sort_list(sort_by, sort_how, r)
        return r
    except Exception:
        return None


def authTrakt():
    try:
        if not hasApiKey():
            apiKeyNotice()
            return

        if getTraktCredentialsInfo():
            if control.yesnoDialog(
                control.lang(32511),
                control.lang(32512),
                "",
                "Trakt",
            ):
                control.setSetting("trakt.user", "")
                control.setSetting("trakt.token", "")
                control.setSetting("trakt.refresh", "")
            control.openSettings("3.1")
            return

        result = getTraktAsJson("/oauth/device/code", {"client_id": getApiKey()})
        if not isinstance(result, dict) or not result.get("device_code"):
            control.infoDialog("Trakt authorization failed", sound=True, icon="ERROR")
            return

        verification_url = control.lang(32513) % result["verification_url"]
        user_code = control.lang(32514) % result["user_code"]
        expires_in = max(1, int(result.get("expires_in") or 600))
        device_code = result["device_code"]
        interval = max(1, int(result.get("interval") or 5))

        progressDialog = control.new_progress_dialog()
        progressDialog.create("Trakt", "%s\n%s" % (verification_url, user_code))
        monitor = control.get_monitor()

        r = None
        for i in range(0, expires_in):
            try:
                if progressDialog.iscanceled() or monitor.abortRequested():
                    break
                pct = int((i * 100) / expires_in)
                progressDialog.update(pct, "%s\n%s" % (verification_url, user_code))
                if monitor.waitForAbort(1):
                    break
                if i % interval != 0:
                    continue
                resp = getTraktAsJson(
                    "/oauth/device/token",
                    {
                        "client_id": getApiKey(),
                        "client_secret": getApiSecret(),
                        "code": device_code,
                    },
                )
                if isinstance(resp, dict) and "access_token" in resp:
                    r = resp
                    break
            except Exception:
                pass

        try:
            progressDialog.close()
        except Exception:
            pass

        if not isinstance(r, dict) or "access_token" not in r:
            control.openSettings("3.1")
            return

        token, refresh = r["access_token"], r.get("refresh_token", "")

        headers = {
            "Content-Type": "application/json",
            "trakt-api-key": getApiKey(),
            "trakt-api-version": "2",
            "Authorization": "Bearer %s" % token,
        }

        me_raw = client.request(
            urllib.parse.urljoin(BASE_URL, "/users/me"), headers=headers, decode=True
        )
        me_data = utils.json_loads_as_str(me_raw) if me_raw else {}
        user = me_data.get("username", "") if isinstance(me_data, dict) else ""

        control.setSetting("trakt.user", user)
        control.setSetting("trakt.token", token)
        control.setSetting("trakt.refresh", refresh)
        control.openSettings("3.1")
    except Exception:
        control.openSettings("3.1")


def getTraktCredentialsInfo():
    # a manually pasted token is enough; device-auth also sets user + refresh
    return control.setting("trakt.token").strip() != ""


def getTraktIndicatorsInfo():
    indicators = (
        control.setting("indicators")
        if not getTraktCredentialsInfo()
        else control.setting("indicators.alt")
    )
    return indicators == "1"


def getTraktAddonMovieInfo():
    try:
        scrobble = control.addon("script.trakt").getSetting("scrobble_movie")
    except Exception:
        scrobble = ""
    try:
        ExcludeHTTP = control.addon("script.trakt").getSetting("ExcludeHTTP")
    except Exception:
        ExcludeHTTP = ""
    try:
        authorization = control.addon("script.trakt").getSetting("authorization")
    except Exception:
        authorization = ""
    return scrobble == "true" and ExcludeHTTP == "false" and authorization != ""


def getTraktAddonEpisodeInfo():
    try:
        scrobble = control.addon("script.trakt").getSetting("scrobble_episode")
    except Exception:
        scrobble = ""
    try:
        ExcludeHTTP = control.addon("script.trakt").getSetting("ExcludeHTTP")
    except Exception:
        ExcludeHTTP = ""
    try:
        authorization = control.addon("script.trakt").getSetting("authorization")
    except Exception:
        authorization = ""
    return scrobble == "true" and ExcludeHTTP == "false" and authorization != ""


def manager(name, imdb, tvdb, content):
    try:
        post = (
            {"movies": [{"ids": {"imdb": imdb}}]}
            if content == "movie"
            else {"shows": [{"ids": {"tvdb": _tvdb_id(tvdb)}}]}
        )

        items = [(control.lang(32516), "/sync/collection")]
        items += [(control.lang(32517), "/sync/collection/remove")]
        items += [(control.lang(32518), "/sync/watchlist")]
        items += [(control.lang(32519), "/sync/watchlist/remove")]
        items += [(control.lang(32520), "/users/me/lists/%s/items")]

        result = getTraktAsJson("/users/me/lists")
        if isinstance(result, list):
            lists = [
                (i["name"], i["ids"]["slug"])
                for i in result
                if isinstance(i, dict) and i.get("name") and (i.get("ids") or {}).get("slug")
            ]
            lists = [lists[i // 2] for i in range(len(lists) * 2)]
            for i in range(0, len(lists), 2):
                lists[i] = (
                    (control.lang(32521) % lists[i][0]),
                    "/users/me/lists/%s/items" % lists[i][1],
                )
            for i in range(1, len(lists), 2):
                lists[i] = (
                    (control.lang(32522) % lists[i][0]),
                    "/users/me/lists/%s/items/remove" % lists[i][1],
                )
            items += lists

        select = control.selectDialog([i[0] for i in items], control.lang(32515))

        if select == -1:
            return
        elif select == 4:
            t = control.lang(32520)
            k = control.keyboard("", t)
            k.doModal()
            new = k.getText() if k.isConfirmed() else None
            if not new:
                return
            result = _trakt_body(
                "/users/me/lists", post={"name": new, "privacy": "private"}
            )

            try:
                slug_val = utils.json_loads_as_str(result)["ids"]["slug"]
            except Exception:
                return control.infoDialog(
                    control.lang(32515),
                    heading=str(name),
                    sound=True,
                    icon="ERROR",
                )
            result = _trakt_body(items[select][1] % slug_val, post=post)
        else:
            result = _trakt_body(items[select][1], post=post)

        icon = control.infoLabel("ListItem.Icon") if result is not None else "ERROR"

        control.infoDialog(
            control.lang(32515),
            heading=str(name),
            sound=True,
            icon=icon,
        )
    except Exception:
        return


def slug(name):
    name = name.strip()
    name = name.lower()
    name = re.sub(r"[^a-z0-9_]", "-", name)
    name = re.sub(r"--+", "-", name)
    return name


def sort_list(sort_key, sort_direction, list_data):
    reverse = sort_direction != "asc"
    if not isinstance(list_data, list):
        return list_data
    if sort_key == "rank":
        return sorted(list_data, key=lambda x: _safe_num(x.get("rank")), reverse=reverse)
    elif sort_key == "added":
        return sorted(
            list_data, key=lambda x: str(x.get("listed_at") or ""), reverse=reverse
        )
    elif sort_key == "title":
        return sorted(
            list_data,
            key=lambda x: utils.title_key(
                (x.get(x.get("type", "")) or {}).get("title") or ""
            ),
            reverse=reverse,
        )
    elif sort_key == "released":
        return sorted(
            list_data,
            key=lambda x: _released_key(x.get(x.get("type", "")) or {}),
            reverse=reverse,
        )
    elif sort_key == "runtime":
        return sorted(
            list_data,
            key=lambda x: _safe_num((x.get(x.get("type", "")) or {}).get("runtime")),
            reverse=reverse,
        )
    elif sort_key == "popularity":
        return sorted(
            list_data,
            key=lambda x: _safe_num((x.get(x.get("type", "")) or {}).get("votes")),
            reverse=reverse,
        )
    elif sort_key == "percentage":
        return sorted(
            list_data,
            key=lambda x: _safe_num((x.get(x.get("type", "")) or {}).get("rating")),
            reverse=reverse,
        )
    elif sort_key == "votes":
        return sorted(
            list_data,
            key=lambda x: _safe_num((x.get(x.get("type", "")) or {}).get("votes")),
            reverse=reverse,
        )
    else:
        return list_data


def _released_key(item):
    if not isinstance(item, dict):
        return ""
    val = item.get("released") or item.get("first_aired")
    return str(val) if val else ""


def getActivity():
    try:
        i = getTraktAsJson("/sync/last_activities")
        if not isinstance(i, dict):
            return 0

        activity = []
        activity.append(i["movies"]["collected_at"])
        activity.append(i["episodes"]["collected_at"])
        activity.append(i["movies"]["watchlisted_at"])
        activity.append(i["shows"]["watchlisted_at"])
        activity.append(i["seasons"]["watchlisted_at"])
        activity.append(i["episodes"]["watchlisted_at"])
        activity.append(i["lists"]["updated_at"])
        activity.append(i["lists"]["liked_at"])
        activity = [int(cleandate.iso_2_utc(x)) for x in activity if x]
        if not activity:
            return 0
        return sorted(activity, key=int)[-1]
    except Exception:
        return 0


def getWatchedActivity():
    try:
        i = getTraktAsJson("/sync/last_activities")
        if not isinstance(i, dict):
            return 0

        activity = []
        activity.append(i["movies"]["watched_at"])
        activity.append(i["episodes"]["watched_at"])
        activity = [int(cleandate.iso_2_utc(x)) for x in activity if x]
        if not activity:
            return 0
        return sorted(activity, key=int)[-1]
    except Exception:
        return 0


def cachesyncMovies(timeout=0):
    indicators = cache.get(syncMovies, timeout, control.setting("trakt.user").strip())
    return indicators


def timeoutsyncMovies():
    timeout = cache.timeout(syncMovies, control.setting("trakt.user").strip())
    return timeout


def syncMovies(user):
    try:
        if not getTraktCredentialsInfo():
            return None
        indicators = getTraktAsJson("/users/me/watched/movies")
        if not isinstance(indicators, list):
            return None
        indicators = [
            (i.get("movie") or {}).get("ids") or {}
            for i in indicators
            if isinstance(i, dict)
        ]
        indicators = [str(i["imdb"]) for i in indicators if i.get("imdb")]
        return indicators
    except Exception:
        return None


def cachesyncTVShows(timeout=0):
    indicators = cache.get(syncTVShows, timeout, control.setting("trakt.user").strip())
    return indicators


def timeoutsyncTVShows():
    timeout = cache.timeout(syncTVShows, control.setting("trakt.user").strip())
    return timeout


def syncTVShows(user):
    try:
        if not getTraktCredentialsInfo():
            return None
        raw = getTraktAsJson("/users/me/watched/shows?extended=full")
        if not isinstance(raw, list):
            return None
        indicators = []
        for i in raw:
            show = i.get("show") or {}
            tvdb = (show.get("ids") or {}).get("tvdb")
            if tvdb is None:
                continue
            aired_eps = int(show.get("aired_episodes") or 0)
            watched_eps = []
            for s in i.get("seasons") or []:
                snum = s.get("number")
                if not snum or int(snum) <= 0:
                    continue
                for e in s.get("episodes") or []:
                    if e.get("number") is not None:
                        watched_eps.append((snum, e["number"]))
            indicators.append((str(tvdb), aired_eps, watched_eps))
        return indicators
    except Exception:
        return None


def syncSeason(imdb):
    try:
        if not getTraktCredentialsInfo():
            return None
        data = getTraktAsJson(
            "/shows/%s/progress/watched?specials=false&hidden=false" % imdb
        )
        if not isinstance(data, dict):
            return None
        seasons_data = data.get("seasons") or []
        indicators = [
            (i["number"], [x["completed"] for x in (i.get("episodes") or [])])
            for i in seasons_data
            if i.get("number") is not None
        ]
        indicators = [
            "%01d" % int(i[0]) for i in indicators if i[1] and False not in i[1]
        ]
        return indicators
    except Exception:
        return None


def markMovieAsWatched(imdb):
    if not str(imdb).startswith("tt"):
        imdb = "tt" + str(imdb)
    return _trakt_body("/sync/history", {"movies": [{"ids": {"imdb": imdb}}]})


def markMovieAsNotWatched(imdb):
    if not str(imdb).startswith("tt"):
        imdb = "tt" + str(imdb)
    return _trakt_body("/sync/history/remove", {"movies": [{"ids": {"imdb": imdb}}]})


def markTVShowAsWatched(tvdb):
    return _trakt_body("/sync/history", {"shows": [{"ids": {"tvdb": _tvdb_id(tvdb)}}]})


def markTVShowAsNotWatched(tvdb):
    return _trakt_body(
        "/sync/history/remove", {"shows": [{"ids": {"tvdb": _tvdb_id(tvdb)}}]}
    )


def markEpisodeAsWatched(tvdb, season, episode):
    season, episode = int("%01d" % int(season)), int("%01d" % int(episode))
    return _trakt_body(
        "/sync/history",
        {
            "shows": [
                {
                    "seasons": [{"episodes": [{"number": episode}], "number": season}],
                    "ids": {"tvdb": _tvdb_id(tvdb)},
                }
            ]
        },
    )


def markEpisodeAsNotWatched(tvdb, season, episode):
    season, episode = int("%01d" % int(season)), int("%01d" % int(episode))
    return _trakt_body(
        "/sync/history/remove",
        {
            "shows": [
                {
                    "seasons": [{"episodes": [{"number": episode}], "number": season}],
                    "ids": {"tvdb": _tvdb_id(tvdb)},
                }
            ]
        },
    )


def getMovieTranslation(id, lang, full=False):
    url = "/movies/%s/translations/%s" % (id, lang)
    try:
        items = getTraktAsJson(url)
        if not items:
            return None
        item = items[0]
        return item if full else item.get("title")
    except Exception:
        return None


def getTVShowTranslation(id, lang, season=None, episode=None, full=False):
    if season and episode:
        url = "/shows/%s/seasons/%s/episodes/%s/translations/%s" % (
            id,
            season,
            episode,
            lang,
        )
    else:
        url = "/shows/%s/translations/%s" % (id, lang)

    try:
        items = getTraktAsJson(url)
        if not items:
            return None
        item = items[0]
        return item if full else item.get("title")
    except Exception:
        return None


def getMovieAliases(id):
    try:
        return getTraktAsJson("/movies/%s/aliases" % id) or []
    except Exception:
        return []


def getTVShowAliases(id):
    try:
        return getTraktAsJson("/shows/%s/aliases" % id) or []
    except Exception:
        return []


def getMovieSummary(id, full=True):
    try:
        url = "/movies/%s" % id
        if full:
            url += "?extended=full"
        return getTraktAsJson(url)
    except Exception:
        return None


def getTVShowSummary(id, full=True):
    try:
        url = "/shows/%s" % id
        if full:
            url += "?extended=full"
        return getTraktAsJson(url)
    except Exception:
        return None


def getPeople(id, content_type, full=True):
    try:
        url = "/%s/%s/people" % (content_type, id)
        if full:
            url += "?extended=full"
        return getTraktAsJson(url)
    except Exception:
        return None


def SearchAll(title, year, full=True):
    try:
        movies_res = SearchMovie(title, year, full) or []
        shows_res = SearchTVShow(title, year, full) or []
        return movies_res + shows_res
    except Exception:
        return []


def SearchMovie(title, year, full=True):
    try:
        url = "/search/movie?query=%s" % urllib.parse.quote_plus(title)

        if year:
            url += "&year=%s" % year
        if full:
            url += "&extended=full"
        return getTraktAsJson(url)
    except Exception:
        return None


def SearchTVShow(title, year, full=True):
    try:
        url = "/search/show?query=%s" % urllib.parse.quote_plus(title)

        if year:
            url += "&year=%s" % year
        if full:
            url += "&extended=full"
        return getTraktAsJson(url)
    except Exception:
        return None


def IdLookup(content, type, type_id):
    try:
        r = getTraktAsJson("/search/%s/%s?type=%s" % (type, type_id, content))
        if not r:
            return {}
        return r[0].get(content, {}).get("ids", {}) or {}
    except Exception:
        return {}


def getGenre(content, type, type_id):
    try:
        r = "/search/%s/%s?type=%s&extended=full" % (type, type_id, content)
        r = getTraktAsJson(r)
        if not r:
            return []
        return r[0].get(content, {}).get("genres", []) or []
    except Exception:
        return []
