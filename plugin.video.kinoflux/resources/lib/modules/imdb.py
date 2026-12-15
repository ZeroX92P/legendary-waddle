from base64 import b64decode
from datetime import datetime, timedelta
from json import dumps
from random import choice, randint
from string import ascii_lowercase, ascii_uppercase, digits

from resources.lib.modules import cache, client
from resources.lib.modules.imdb_gql import (
    QuerySha256s,
    advanced_name_search,
    advanced_title_search,
    main_search,
    title_hero_videos,
)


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


def _to_locale(lang: str) -> str:
    if not lang:
        return "en-US"
    code = str(lang).strip().lower()
    if "-" in code:
        parts = code.split("-", 1)
        return f"{parts[0]}-{parts[1].upper()}"
    return _LOCALE_MAP.get(code, f"{code}-{code.upper()}")


class Imdb:
    def __init__(self, limit: int = 50, lang: str = "en"):
        self.caching_graphql_base = b64decode(
            "aHR0cHM6Ly9jYWNoaW5nLmdyYXBocWwuaW1kYi5jb20v"
        ).decode("utf-8")
        self.amz_sessid = cache.get(self._generate_fake_amz_sessid, 24) or self._generate_fake_amz_sessid()
        self.amz_rid = cache.get(self._generate_fake_rid, 24) or self._generate_fake_rid()
        self.limit = limit
        self.lang = lang or "en"
        self.locale = _to_locale(self.lang)
        self.country = self.locale.split("-")[-1].upper()

    @property
    def request_headers(self) -> dict:
        return {
            "Accept": "application/graphql+json, application/json",
            "content-type": "application/json",
            "x-imdb-client-name": "imdb-web-next",
            "x-amzn-sessionid": self.amz_sessid,
            "x-imdb-client-rid": self.amz_rid,
            "x-imdb-user-language": self.locale,
            "x-imdb-user-country": self.country,
            "x-imdb-weblab-treatment-overrides": "{}",
            "Origin": "https://www.imdb.com",
            "Connection": "keep-alive",
            "Sec-Fetch-Dest": "empty",
            "Sec-Fetch-Mode": "cors",
            "Sec-Fetch-Site": "same-site",
            "Pragma": "no-cache",
            "Cache-Control": "no-cache",
        }

    def _generate_fake_rid(self) -> str:
        # ie 7KY0CRDFF40KGP3TP136
        return "".join(
            [choice(ascii_lowercase + ascii_uppercase + digits) for _ in range(20)]
        )

    def _generate_fake_amz_sessid(self) -> str:
        # ie 198-4028299-3764156
        return f"{randint(100, 999)}-{randint(1000000, 9999999)}-{randint(1000000, 9999999)}"

    def _dict_to_json(self, dict: dict) -> str:
        return dumps(dict, separators=(",", ":"))

    def _get(
        self,
        url: str,
        headers: dict,
        body: dict = None,
        query: str = None,
        max_retries: int = 1,
    ):
        response = client.request(
            url,
            headers=headers,
            post=self._dict_to_json(body).encode("utf-8"),
            referer="https://www.imdb.com/",
            XHR=True,
            decode=True,
        )
        if (
            max_retries > 0
            and query
            and isinstance(response, str)
            and "PERSISTED_QUERY_NOT_FOUND" in response
        ):
            retry_body = dict(body or {})
            retry_body["query"] = query
            if isinstance(retry_body.get("extensions"), dict):
                ext = dict(retry_body["extensions"])
                ext.pop("persistedQuery", None)
                if ext:
                    retry_body["extensions"] = ext
                else:
                    retry_body.pop("extensions", None)
            return self._get(
                url, headers, retry_body, query=None, max_retries=max_retries - 1
            )
        return response

    @property
    def advanced_title_search(self) -> dict:
        return {
            "operationName": "AdvancedTitleSearch",
            "query": advanced_title_search,
            "variables": {
                "locale": self.locale,
                "first": self.limit,
                "titleTypeConstraint": {
                    "anyTitleTypeIds": [],
                    "excludeTitleTypeIds": [],
                },
                "genreConstraint": {"allGenreIds": []},
                "certificateConstraint": {},
                "userRatingsConstraint": {
                    "aggregateRatingRange": {},
                    "ratingsCountRange": {},
                },
                "creditedCompanyConstraint": {},
                "sortBy": "POPULARITY",
                "sortOrder": "ASC",
                "releaseDateConstraint": {"releaseDateRange": {}},
            },
        }

    def get_movies_in_genres(self, genres: list, after: str = None) -> str:
        body = self.advanced_title_search
        end_date = (datetime.now() - timedelta(days=90)).strftime("%Y-%m-%d")
        body["variables"]["genreConstraint"]["allGenreIds"] = genres
        body["variables"]["titleTypeConstraint"]["anyTitleTypeIds"] = [
            "movie",
            "tvMovie",
        ]
        body["variables"]["userRatingsConstraint"]["ratingsCountRange"] = {"min": 100}
        body["variables"]["releaseDateConstraint"]["releaseDateRange"] = {
            "end": end_date
        }
        if after:
            body["variables"]["after"] = after
        return self._get(
            self.caching_graphql_base, self.request_headers, body, advanced_title_search
        )

    def get_movies_with_keywords(self, keywords: list, after: str = None) -> str:
        body = self.advanced_title_search
        body["variables"]["titleTypeConstraint"]["anyTitleTypeIds"] = [
            "movie",
            "tvMovie",
        ]
        body["variables"]["userRatingsConstraint"]["ratingsCountRange"] = {"min": 100}
        body["variables"]["keywordConstraint"] = {
            "allKeywords": keywords,
            "excludeKeywords": [],
        }
        if after:
            body["variables"]["after"] = after
        return self._get(
            self.caching_graphql_base, self.request_headers, body, advanced_title_search
        )

    def get_movies_in_date_range(
        self, start_date: str, end_date: str, after: str = None
    ) -> str:
        body = self.advanced_title_search
        body["variables"]["titleTypeConstraint"]["anyTitleTypeIds"] = [
            "movie",
            "tvMovie",
        ]
        body["variables"]["userRatingsConstraint"]["ratingsCountRange"] = {"min": 100}
        body["variables"]["releaseDateConstraint"]["releaseDateRange"] = {
            "start": start_date,
            "end": end_date,
        }
        if after:
            body["variables"]["after"] = after
        return self._get(
            self.caching_graphql_base, self.request_headers, body, advanced_title_search
        )

    def get_movies_with_person(self, person_ids: list, after: str = None) -> str:
        body = self.advanced_title_search
        body["variables"]["titleTypeConstraint"]["anyTitleTypeIds"] = [
            "movie",
            "tvMovie",
        ]
        body["variables"]["sortOrder"] = "DESC"
        body["variables"]["sortBy"] = "YEAR"
        body["variables"]["creditedNameConstraint"] = {
            "allNameIds": person_ids,
        }
        if after:
            body["variables"]["after"] = after
        return self._get(
            self.caching_graphql_base, self.request_headers, body, advanced_title_search
        )

    def get_movies_in_languages(self, language_ids: list, after: str = None) -> str:
        body = self.advanced_title_search
        end_date = (datetime.now() - timedelta(days=90)).strftime("%Y-%m-%d")
        body["variables"]["titleTypeConstraint"]["anyTitleTypeIds"] = [
            "movie",
            "tvMovie",
        ]
        body["variables"]["userRatingsConstraint"]["ratingsCountRange"] = {"min": 100}
        body["variables"]["languageConstraint"] = {
            "anyPrimaryLanguages": language_ids,
        }
        body["variables"]["releaseDateConstraint"]["releaseDateRange"] = {
            "end": end_date
        }
        if after:
            body["variables"]["after"] = after
        return self._get(
            self.caching_graphql_base, self.request_headers, body, advanced_title_search
        )

    def get_movies_with_certifications(
        self, certifications: list, after: str = None
    ) -> str:
        end_date = (datetime.now() - timedelta(days=90)).strftime("%Y-%m-%d")
        cert_list = []
        for certification in certifications:
            cert_list.append({"rating": certification, "region": "US"})
        body = self.advanced_title_search
        body["variables"]["titleTypeConstraint"]["anyTitleTypeIds"] = [
            "movie",
            "tvMovie",
        ]
        body["variables"]["userRatingsConstraint"]["ratingsCountRange"] = {"min": 100}
        body["variables"]["certificateConstraint"] = {
            "anyRegionCertificateRatings": cert_list
        }
        body["variables"]["releaseDateConstraint"]["releaseDateRange"] = {
            "end": end_date
        }
        if after:
            body["variables"]["after"] = after
        return self._get(
            self.caching_graphql_base, self.request_headers, body, advanced_title_search
        )

    def get_popular_movies(self, after: str = None) -> str:
        body = self.advanced_title_search
        body["variables"]["titleTypeConstraint"]["anyTitleTypeIds"] = [
            "movie",
            "tvMovie",
        ]
        body["variables"]["userRatingsConstraint"]["ratingsCountRange"] = {"min": 1000}
        body["variables"]["rankedTitleListConstraint"] = {
            "allRankedTitleLists": [
                {"rankRange": {"max": 1000}, "rankedTitleListType": "TOP_RATED_MOVIES"},
            ]
        }
        if after:
            body["variables"]["after"] = after
        return self._get(
            self.caching_graphql_base, self.request_headers, body, advanced_title_search
        )

    def get_most_viewed_movies(self, after: str = None) -> str:
        body = self.advanced_title_search
        body["variables"]["titleTypeConstraint"]["anyTitleTypeIds"] = [
            "movie",
            "tvMovie",
        ]
        body["variables"]["userRatingsConstraint"]["ratingsCountRange"] = {"min": 1000}
        body["variables"]["sortOrder"] = "DESC"
        body["variables"]["sortBy"] = "USER_RATING_COUNT"
        if after:
            body["variables"]["after"] = after
        return self._get(
            self.caching_graphql_base, self.request_headers, body, advanced_title_search
        )

    def get_box_office_movies(self, after: str = None) -> str:
        end_date = (datetime.now() - timedelta(days=90)).strftime("%Y-%m-%d")
        body = self.advanced_title_search
        body["variables"]["titleTypeConstraint"]["anyTitleTypeIds"] = [
            "movie",
            "tvMovie",
        ]
        body["variables"]["sortOrder"] = "DESC"
        body["variables"]["sortBy"] = "BOX_OFFICE_GROSS_DOMESTIC"
        body["variables"]["releaseDateConstraint"]["releaseDateRange"] = {
            "end": end_date
        }
        if after:
            body["variables"]["after"] = after
        return self._get(
            self.caching_graphql_base, self.request_headers, body, advanced_title_search
        )

    def get_oscar_winners(self, after: str = None) -> str:
        body = self.advanced_title_search
        body["variables"]["titleTypeConstraint"]["anyTitleTypeIds"] = [
            "movie",
            "tvMovie",
        ]
        body["variables"]["sortOrder"] = "DESC"
        body["variables"]["sortBy"] = "YEAR"
        body["variables"]["awardConstraint"] = {
            "allEventNominations": [
                {
                    "eventId": "ev0000003",
                    "searchAwardCategoryId": "bestPicture",
                    "winnerFilter": "WINNER_ONLY",
                }
            ]
        }
        if after:
            body["variables"]["after"] = after
        return self._get(
            self.caching_graphql_base, self.request_headers, body, advanced_title_search
        )

    def get_in_theaters(self, after: str = None) -> str:
        start_date = (datetime.now() - timedelta(days=365)).strftime("%Y-%m-%d")
        end_date = datetime.now().strftime("%Y-%m-%d")
        body = self.advanced_title_search
        body["variables"]["titleTypeConstraint"]["anyTitleTypeIds"] = ["movie"]
        body["variables"]["sortOrder"] = "DESC"
        body["variables"]["sortBy"] = "RELEASE_DATE"
        body["variables"]["releaseDateConstraint"]["releaseDateRange"] = {
            "start": start_date,
            "end": end_date,
        }
        body["variables"]["userRatingsConstraint"]["ratingsCountRange"] = {"min": 1000}
        if after:
            body["variables"]["after"] = after
        return self._get(
            self.caching_graphql_base, self.request_headers, body, advanced_title_search
        )

    def get_featured_movies(self, after: str = None) -> str:
        start_date = (datetime.now() - timedelta(days=365)).strftime("%Y-%m-%d")
        end_date = (datetime.now() - timedelta(days=90)).strftime("%Y-%m-%d")
        body = self.advanced_title_search
        body["variables"]["titleTypeConstraint"]["anyTitleTypeIds"] = [
            "movie",
            "tvMovie",
        ]
        body["variables"]["releaseDateConstraint"]["releaseDateRange"] = {
            "start": start_date,
            "end": end_date,
        }
        body["variables"]["userRatingsConstraint"]["ratingsCountRange"] = {"min": 1000}
        if after:
            body["variables"]["after"] = after
        return self._get(
            self.caching_graphql_base, self.request_headers, body, advanced_title_search
        )

    def get_movies_added_between(
        self, start_date: str, end_date: str, after: str = None
    ) -> str:
        body = self.advanced_title_search
        body["variables"]["titleTypeConstraint"]["anyTitleTypeIds"] = [
            "movie",
            "tvMovie",
        ]
        body["variables"]["sortOrder"] = "DESC"
        body["variables"]["sortBy"] = "RELEASE_DATE"
        body["variables"]["releaseDateConstraint"]["releaseDateRange"] = {
            "start": start_date,
            "end": end_date,
        }
        body["variables"]["userRatingsConstraint"]["ratingsCountRange"] = {"min": 500}
        if after:
            body["variables"]["after"] = after
        return self._get(
            self.caching_graphql_base, self.request_headers, body, advanced_title_search
        )

    def get_top_netflix_movies(self, after: str = None) -> str:
        body = self.advanced_title_search
        body["variables"]["titleTypeConstraint"]["anyTitleTypeIds"] = [
            "movie",
            "tvMovie",
        ]
        body["variables"]["userRatingsConstraint"]["ratingsCountRange"] = {"min": 1000}
        body["variables"]["creditedCompanyConstraint"] = {
            "anyCompanyIds": ["co0144901"],
            "excludeCompanyIds": [],
        }
        if after:
            body["variables"]["after"] = after
        return self._get(
            self.caching_graphql_base, self.request_headers, body, advanced_title_search
        )

    def get_series_in_genres(self, genres: list, after: str = None) -> str:
        body = self.advanced_title_search
        body["variables"]["titleTypeConstraint"]["anyTitleTypeIds"] = [
            "tvSeries",
            "tvMiniSeries",
        ]
        body["variables"]["genreConstraint"]["allGenreIds"] = genres
        if after:
            body["variables"]["after"] = after
        return self._get(
            self.caching_graphql_base, self.request_headers, body, advanced_title_search
        )

    def get_series_with_keywords(self, keywords: list, after: str = None) -> str:
        body = self.advanced_title_search
        body["variables"]["titleTypeConstraint"]["anyTitleTypeIds"] = [
            "tvSeries",
            "tvMiniSeries",
        ]
        body["variables"]["keywordConstraint"] = {
            "allKeywords": keywords,
            "excludeKeywords": [],
        }
        if after:
            body["variables"]["after"] = after
        return self._get(
            self.caching_graphql_base, self.request_headers, body, advanced_title_search
        )

    def get_series_in_languages(self, language_ids: list, after: str = None) -> str:
        body = self.advanced_title_search
        body["variables"]["titleTypeConstraint"]["anyTitleTypeIds"] = [
            "tvSeries",
            "tvMiniSeries",
        ]
        body["variables"]["languageConstraint"] = {
            "anyPrimaryLanguages": language_ids,
        }
        body["variables"]["userRatingsConstraint"]["ratingsCountRange"] = {"min": 100}
        if after:
            body["variables"]["after"] = after
        return self._get(
            self.caching_graphql_base, self.request_headers, body, advanced_title_search
        )

    def get_series_with_certifications(
        self, certifications: list, after: str = None
    ) -> str:
        cert_list = []
        for certification in certifications:
            cert_list.append({"rating": certification, "region": "US"})
        body = self.advanced_title_search
        body["variables"]["titleTypeConstraint"]["anyTitleTypeIds"] = [
            "tvSeries",
            "tvMiniSeries",
        ]
        body["variables"]["certificateConstraint"] = {
            "anyRegionCertificateRatings": cert_list
        }
        if after:
            body["variables"]["after"] = after
        return self._get(
            self.caching_graphql_base, self.request_headers, body, advanced_title_search
        )

    def get_popular_series(self, after: str = None) -> str:
        body = self.advanced_title_search
        body["variables"]["titleTypeConstraint"]["anyTitleTypeIds"] = [
            "tvSeries",
            "tvMiniSeries",
        ]
        body["variables"]["userRatingsConstraint"]["ratingsCountRange"] = {"min": 100}
        if after:
            body["variables"]["after"] = after
        return self._get(
            self.caching_graphql_base, self.request_headers, body, advanced_title_search
        )

    def get_top_rated_series(self, after: str = None) -> str:
        body = self.advanced_title_search
        body["variables"]["titleTypeConstraint"]["anyTitleTypeIds"] = [
            "tvSeries",
            "tvMiniSeries",
        ]
        body["variables"]["userRatingsConstraint"]["ratingsCountRange"] = {"min": 5000}
        body["variables"]["sortOrder"] = "DESC"
        body["variables"]["sortBy"] = "USER_RATING"
        if after:
            body["variables"]["after"] = after
        return self._get(
            self.caching_graphql_base, self.request_headers, body, advanced_title_search
        )

    def get_most_viewed_series(self, after: str = None) -> str:
        body = self.advanced_title_search
        body["variables"]["titleTypeConstraint"]["anyTitleTypeIds"] = [
            "tvSeries",
            "tvMiniSeries",
        ]
        body["variables"]["userRatingsConstraint"]["ratingsCountRange"] = {"min": 100}
        body["variables"]["sortOrder"] = "DESC"
        body["variables"]["sortBy"] = "USER_RATING_COUNT"
        if after:
            body["variables"]["after"] = after
        return self._get(
            self.caching_graphql_base, self.request_headers, body, advanced_title_search
        )

    def get_airing_series(self, after: str = None) -> str:
        start_date = (datetime.now() - timedelta(days=1)).strftime("%Y-%m-%d")
        end_date = datetime.now().strftime("%Y-%m-%d")
        body = self.advanced_title_search
        body["variables"]["titleTypeConstraint"]["anyTitleTypeIds"] = [
            "tvSeries",
            "tvMiniSeries",
        ]
        body["variables"]["releaseDateConstraint"] = {
            "releaseDateRange": {"start": start_date, "end": end_date}
        }
        if after:
            body["variables"]["after"] = after
        return self._get(
            self.caching_graphql_base, self.request_headers, body
        )

    def get_premiere_series(self, after: str = None) -> str:
        start_date = (datetime.now() - timedelta(days=60)).strftime("%Y-%m-%d")
        end_date = datetime.now().strftime("%Y-%m-%d")
        body = self.advanced_title_search
        body["variables"]["titleTypeConstraint"]["anyTitleTypeIds"] = [
            "tvSeries",
            "tvMiniSeries",
        ]
        body["variables"]["releaseDateConstraint"] = {
            "releaseDateRange": {"start": start_date, "end": end_date}
        }
        body["variables"]["userRatingsConstraint"]["ratingsCountRange"] = {"min": 10}
        body["variables"]["sortOrder"] = "DESC"
        body["variables"]["sortBy"] = "RELEASE_DATE"
        body["variables"]["languageConstraint"] = {
            "anyPrimaryLanguages": ["en"],
        }
        if after:
            body["variables"]["after"] = after
        return self._get(
            self.caching_graphql_base, self.request_headers, body
        )

    def get_series_with_person(self, person_ids: list, after: str = None) -> str:
        body = self.advanced_title_search
        body["variables"]["titleTypeConstraint"]["anyTitleTypeIds"] = [
            "tvSeries",
            "tvMiniSeries",
        ]
        body["variables"]["sortOrder"] = "DESC"
        body["variables"]["sortBy"] = "YEAR"
        body["variables"]["creditedNameConstraint"] = {
            "allNameIds": person_ids,
        }
        if after:
            body["variables"]["after"] = after
        return self._get(
            self.caching_graphql_base, self.request_headers, body, advanced_title_search
        )

    @property
    def advanced_name_search(self) -> dict:
        return {
            "operationName": "AdvancedNameSearch",
            "query": advanced_name_search,
            "variables": {
                "first": 50,
                "locale": self.locale,
                "sortBy": "POPULARITY",
                "sortOrder": "ASC",
            },
        }

    def get_person_list(self, after: str = None) -> str:
        body = self.advanced_name_search
        body["variables"]["genderIdentityConstraint"] = {
            "anyGender": ["MALE", "FEMALE", "NON_BINARY", "OTHER"]
        }
        body["variables"]["first"] = 100
        if after:
            body["variables"]["after"] = after
        return self._get(self.caching_graphql_base, self.request_headers, body)

    def search_titles(self, query: str, kind: str = "movie", after: str = None) -> str:
        """AKA/localized title search (mobile MainSearchQuery); the web
        AdvancedTitleSearch does not match alternate-language titles."""
        title_type = ["TV"] if kind in ("tv", "show", "tvshow") else ["MOVIE"]
        options = {
            "searchTerm": query,
            "type": ["TITLE"],
            "titleSearchOptions": {"type": title_type},
        }
        body = {
            "operationName": "MainSearchQuery",
            "variables": {
                "first": self.limit,
                "options": options,
                "knownForLimit": 1,
                "creditedRoleLimit": 3,
            },
            "extensions": {
                "persistedQuery": {
                    "version": 1,
                    "sha256Hash": QuerySha256s.main_search,
                }
            },
        }
        if after:
            body["variables"]["after"] = after
        return self._get(
            "https://api.graphql.imdb.com/",
            self.request_headers,
            body,
            main_search,
        )

    def title_videos(self, tconst: str) -> str:
        body = {
            "operationName": "TitleHeroVideosAndImagesQuery",
            "variables": {"tConst": tconst},
            "extensions": {
                "persistedQuery": {
                    "version": 1,
                    "sha256Hash": QuerySha256s.title_hero_videos,
                }
            },
        }
        return self._get(
            "https://api.graphql.imdb.com/",
            self.request_headers,
            body,
            title_hero_videos,
        )

    def search_person(self, search_term: str, after: str = None) -> str:
        body = self.advanced_name_search
        body["variables"]["nameTextConstraint"] = {"searchTerm": search_term}
        body["variables"]["first"] = 50
        if after:
            body["variables"]["after"] = after
        return self._get(self.caching_graphql_base, self.request_headers, body)


def resolve_imdb_from_title(title, year=None, kind="tv", lang="en"):
    """imdb tt-id for a title: Trakt search if keyed, else IMDb MainSearch.
    Returns "0" on failure."""
    import json as _json
    import re as _re

    from resources.lib.modules import trakt

    target_year = None
    if year is not None:
        m = _re.search(r"\d{4}", str(year))
        if m:
            try:
                target_year = int(m.group(0))
            except ValueError:
                target_year = None

    try:
        if trakt.hasApiKey():
            fn = trakt.SearchTVShow if kind == "tv" else trakt.SearchMovie
            r = fn(title, str(target_year) if target_year else None, full=False)
            if r:
                node = r[0].get("show" if kind == "tv" else "movie", {})
                imdb = node.get("ids", {}).get("imdb", "0")
                imdb = "tt" + _re.sub(r"[^0-9]", "", str(imdb))
                return imdb if imdb != "tt" else "0"
    except Exception:
        pass

    try:
        raw = Imdb(20, lang if lang else "en").search_titles(title, kind)
        data = _json.loads(raw) if isinstance(raw, str) else raw
        if not isinstance(data, dict):
            return "0"
        edges = data.get("data", {}).get("mainSearch", {}).get("edges", []) or []
        want_series = kind == "tv"
        for e in edges:
            ent = (e.get("node") or {}).get("entity") or {}
            if ent.get("__typename") != "Title":
                continue
            if bool((ent.get("titleType") or {}).get("isSeries")) != want_series:
                continue
            iid = ent.get("id", "") or ""
            if iid.startswith("tt"):
                if target_year is not None:
                    sy_raw = (ent.get("releaseYear") or {}).get("startYear")
                    if sy_raw is not None:
                        try:
                            if abs(int(sy_raw) - target_year) > 2:
                                continue
                        except (ValueError, TypeError):
                            pass
                return iid
        for e in edges:
            ent = (e.get("node") or {}).get("entity") or {}
            if ent.get("__typename") != "Title":
                continue
            if bool((ent.get("titleType") or {}).get("isSeries")) != want_series:
                continue
            iid = ent.get("id", "") or ""
            if iid.startswith("tt"):
                return iid
    except Exception:
        pass

    return "0"


def title_trailer(tconst, prefer=("DEF_1080p", "DEF_720p", "DEF_480p", "DEF_SD", "DEF_AUTO")):
    """Direct IMDb trailer stream URL for a title id (tt...), or None."""
    import json as _json

    if not tconst or str(tconst).strip() in ("", "0", "None"):
        return None
    tconst_str = str(tconst).strip()
    if not tconst_str.startswith("tt"):
        digits_only = "".join(ch for ch in tconst_str if ch.isdigit())
        if not digits_only or digits_only == "0":
            return None
        tconst = "tt" + digits_only
    else:
        digits_only = "".join(ch for ch in tconst_str[2:] if ch.isdigit())
        if not digits_only or digits_only == "0":
            return None
        tconst = "tt" + digits_only
    try:
        raw = Imdb().title_videos(tconst)
        data = _json.loads(raw) if isinstance(raw, str) else raw
        if not isinstance(data, dict):
            return None
        edges = (
            (data.get("data") or {})
            .get("title", {}) or {}
        ).get("primaryVideos", {}) or {}
        edges = edges.get("edges", []) or []
        cands = []
        for e in edges:
            node = (e.get("node") or {})
            is_trailer = "trailer" in ((node.get("contentType") or {}).get("id", "") or "")
            for u in node.get("playbackURLs", []) or []:
                if not u.get("url"):
                    continue
                cands.append((is_trailer, u.get("videoDefinition", ""), u.get("videoMimeType", ""), u["url"]))
        if not cands:
            return None

        def score(c):
            is_trailer, defi, mime, _ = c
            return (
                0 if is_trailer else 1,
                prefer.index(defi) if defi in prefer else 99,
                0 if mime == "MP4" else 1,
            )

        cands.sort(key=score)
        return cands[0][3]
    except Exception:
        return None
