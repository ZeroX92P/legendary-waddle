import json
import threading
from urllib.parse import urlencode, urljoin

from resources.lib.modules import cache, client, keystore

BASE_URL = "https://api4.thetvdb.com"
BASE_HEADERS = {
    "Content-Type": "application/json",
}
TOKEN_TTL_HOURS = 24 * 25
_TOKEN_LOCK = threading.Lock()
_LAST_TOKEN = None


def get_tvdb_token():
    """Endpoint to fetch a token from TVDB. Must be called every 30 days."""
    url = urljoin(BASE_URL, "/v4/login")
    # TODO: support subscriber PINs?
    data = json.dumps({"apikey": keystore.get_key("tvdb")}).encode("utf-8")
    r = client.request(url, post=data, headers=BASE_HEADERS, decode=True, timeout=10)
    if not r:
        raise Exception("Failed to get TVDB token: empty response")
    json_response = json.loads(r)
    if json_response.get("status") == "success":
        token = (json_response.get("data") or {}).get("token")
        if token:
            return token
    raise Exception(f"Failed to get TVDB token: {json_response}")


def _get_token(force_refresh: bool = False, failed_token: str = None):
    global _LAST_TOKEN
    with _TOKEN_LOCK:
        if force_refresh and failed_token and _LAST_TOKEN and _LAST_TOKEN != failed_token:
            return _LAST_TOKEN
        ttl = 0 if force_refresh else TOKEN_TTL_HOURS
        token = cache.get(get_tvdb_token, ttl)
        if token:
            _LAST_TOKEN = token
        return token


def _call_tvdb_api(url: str, data: dict = None):
    """Generic function to call the TVDB API. Will fetch/refresh a token if needed."""
    payload = json.dumps(data).encode("utf-8") if data else None
    token = _get_token(force_refresh=False)
    if not token:
        raise Exception("Failed to acquire TVDB token")

    headers = BASE_HEADERS.copy()
    headers["Authorization"] = f"Bearer {token}"

    res = client.request(
        url,
        post=payload,
        headers=headers,
        output="extended",
        error=True,
        decode=True,
        timeout=10,
    )
    if res and res[1] == "401":
        token = _get_token(force_refresh=True, failed_token=token)
        if not token:
            raise Exception("Failed to refresh TVDB token after 401")
        headers["Authorization"] = f"Bearer {token}"
        res = client.request(
            url,
            post=payload,
            headers=headers,
            output="extended",
            error=True,
            decode=True,
            timeout=10,
        )

    if not res or not res[0]:
        raise Exception(f"Failed to call TVDB API: empty response for {url}")

    json_response = json.loads(res[0])
    if json_response.get("status") == "success":
        resp_data = json_response.get("data")
        if isinstance(resp_data, dict) and (json_response.get("links") or {}).get("next"):
            resp_data["hasNextPage"] = True
        return resp_data
    raise Exception(f"Failed to call TVDB API: {json_response}")


def tvdb_by_imdb(imdb_id: str):
    return _call_tvdb_api(urljoin(BASE_URL, f"/v4/search/remoteid/{imdb_id}"))


def tvdb_by_query(query: str, content_type: str = "series", limit: int = 100):
    return _call_tvdb_api(
        urljoin(
            BASE_URL,
            f"/v4/search?{urlencode({'query': query, 'type': content_type, 'limit': limit})}",
        )
    )


def tvdb_series_info(tvdb_id: str):
    return _call_tvdb_api(urljoin(BASE_URL, f"/v4/series/{tvdb_id}"))


def tvdb_episode_info(
    tvdb_id: str, season_type: str = "default", language: str = "eng", page: int = 0
):
    return _call_tvdb_api(
        urljoin(
            BASE_URL,
            f"/v4/series/{tvdb_id}/episodes/{season_type}/{language}?{urlencode({'page': page})}",
        )
    )


def tvdb_series_translations(tvdb_id: str, language: str = "eng"):
    return _call_tvdb_api(
        urljoin(BASE_URL, f"/v4/series/{tvdb_id}/translations/{language}")
    )


def _fetch_series_translation(tvdb_id: str, lang_3: str):
    try:
        res = tvdb_series_translations(tvdb_id, lang_3)
        if isinstance(res, dict):
            name = res.get("name")
            if name:
                return str(name)
    except Exception:
        pass
    return None


def tvdb_series_translation(tvdb_id: str, lang_3: str):
    """Return cached (168h) localized series title for 3-letter TVDB language code."""
    if not tvdb_id or str(tvdb_id) == "0" or not lang_3:
        return None
    return cache.get(_fetch_series_translation, 168, str(tvdb_id), str(lang_3))


def tvdb_series_extended(tvdb_id: str, meta: str = None, short: bool = True):
    params = {"short": "true" if short else "false"}
    if meta:
        params["meta"] = meta
    return _call_tvdb_api(
        urljoin(
            BASE_URL,
            f"/v4/series/{tvdb_id}/extended?{urlencode(params)}",
        )
    )
