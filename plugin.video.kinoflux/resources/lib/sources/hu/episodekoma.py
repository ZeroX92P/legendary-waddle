# -*- coding: utf-8 -*-

import hashlib
import json
import os
import re
import threading
import traceback
from time import sleep
from urllib.parse import urlencode, urljoin

import requests
from resolveurl.lib.captcha_lib import get_response
from resources.lib.modules import (
    cache,
    cleantitle,
    client,
    control,
    log_utils,
    source_utils,
)

_COOKIE_LOCK = threading.Lock()


def _merge_cookies(*cookie_strs):
    merged = {}
    for raw in cookie_strs:
        if not raw:
            continue
        for part in str(raw).split(";"):
            part = part.strip()
            if "=" not in part:
                continue
            k, v = part.split("=", 1)
            k = k.strip()
            if k:
                merged[k] = v.strip()
    return "; ".join("%s=%s" % (k, v) for k, v in merged.items())


def _header_get(headers, name):
    if not headers:
        return None
    val = headers.get(name)
    if val is not None:
        return val
    val = headers.get(name.lower())
    if val is not None:
        return val
    target = name.lower()
    try:
        for k, v in headers.items():
            if str(k).lower() == target:
                return v
    except Exception:
        pass
    return None


class source:
    def __init__(self):
        self.priority = 1
        self.language = ["hu"]
        self.domains = ["www.sorozat-barat.info", "www.sorozat-barat.club"]
        self.login_base_link = "https://www.sorozat-barat.club"
        self.base_link = "https://www.sorozat-barat.info"
        self.search_link = "/series/autocompleteV2?%s"
        self.user = (control.setting("episodekoma.user") or "").strip()
        self.password = (control.setting("episodekoma.pass") or "").strip()
        self.user_agent = client._cached_random_agent()
        self.headers = {
            "User-Agent": self.user_agent,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8,application/signed-exchange;v=b3;q=0.7",
            "Accept-Language": "en-US,en;q=0.9",
            "Cache-Control": "no-cache",
            "Pragma": "no-cache",
        }

    def _has_credentials(self):
        return bool(self.user and self.password)

    def _get_auth_cookie(self, duration=24):
        if not self._has_credentials():
            return None
        pw_hash = hashlib.md5(
            self.password.encode("utf-8", errors="ignore")
        ).hexdigest()[:12]
        with _COOKIE_LOCK:
            return cache.get(
                self.getEpisodeKomaCookie, duration, self.user, pw_hash
            )

    def tvshow(self, imdb, tvdb, tvshowtitle, localtvshowtitle, aliases, year):
        if not self._has_credentials():
            log_utils.log(
                "episodekoma: skipped (missing user/password in settings)",
                log_utils.LOGINFO,
            )
            return
        return {
            "imdb": imdb,
            "tvdb": tvdb,
            "tvshowtitle": tvshowtitle,
            "localtvshowtitle": localtvshowtitle,
            "aliases": aliases,
            "year": year,
        }

    def episode(self, url, imdb, tvdb, title, premiered, season, episode):
        try:
            if not url or not self._has_credentials():
                return

            cookie = self._get_auth_cookie(24)
            if not cookie:
                log_utils.log(
                    "episodekoma: no auth cookie available",
                    log_utils.LOGINFO,
                )
                return
            cookie_refreshed = False

            season_str = str(season).zfill(2)
            episode_str = str(episode).zfill(2)
            imdb_id = str(imdb or "").strip()
            if not re.match(r"^tt\d+$", imdb_id, re.I):
                imdb_id = ""

            local_name = url.get("localtvshowtitle") or ""
            orig_name = url.get("tvshowtitle") or ""
            raw_names = [local_name, orig_name]
            if local_name and " " in local_name:
                raw_names.append(local_name.replace(" ", ""))
            for alias in url.get("aliases") or []:
                alias_title = (
                    alias.get("title") if isinstance(alias, dict) else alias
                )
                if alias_title and alias_title not in raw_names:
                    raw_names.append(alias_title)

            seen_queries = set()
            seen_show_urls = set()
            diag = {
                "terms": [],
                "statuses": [],
                "ac_counts": [],
                "matched": 0,
                "seasons": 0,
                "eps": 0,
            }

            for search_name in raw_names:
                if not search_name:
                    continue
                term = cleantitle.getsearch(search_name)
                if not term or term in seen_queries:
                    continue
                seen_queries.add(term)
                diag["terms"].append(term)

                query = urlencode({"term": term})
                query = urljoin(self.base_link, self.search_link % query)

                headers = self.headers.copy()
                headers.update(
                    {
                        "Referer": "%s/" % self.base_link,
                        "X-Requested-With": "XMLHttpRequest",
                        "Sec-Fetch-Dest": "empty",
                        "Sec-Fetch-Mode": "cors",
                        "Sec-Fetch-Site": "same-origin",
                        "Sec-GPC": "1",
                        "Accept": "application/json, text/javascript, */*; q=0.01",
                    }
                )

                res_ac = client.request(
                    query,
                    cookie=cookie,
                    headers=headers,
                    output="extended",
                    error=True,
                    decode=True,
                    timeout="15",
                    use_pool=False,
                )
                result = res_ac[0] if res_ac else None
                status_ac = res_ac[1] if res_ac else "None"
                diag["statuses"].append(str(status_ac))

                parsed_ac = None
                if result and str(status_ac).startswith("2"):
                    try:
                        parsed_ac = json.loads(result)
                    except (ValueError, TypeError):
                        parsed_ac = None

                if parsed_ac is None:
                    if not cookie_refreshed:
                        cookie_refreshed = True
                        fresh_cookie = self._get_auth_cookie(0)
                        if fresh_cookie:
                            cookie = fresh_cookie
                            res_ac = client.request(
                                query,
                                cookie=cookie,
                                headers=headers,
                                output="extended",
                                error=True,
                                decode=True,
                                timeout="15",
                                use_pool=False,
                            )
                            result = res_ac[0] if res_ac else None
                            status_ac = res_ac[1] if res_ac else "None"
                            diag["statuses"].append("retry:" + str(status_ac))
                            if result and str(status_ac).startswith("2"):
                                try:
                                    parsed_ac = json.loads(result)
                                except (ValueError, TypeError):
                                    parsed_ac = None
                            if parsed_ac is None:
                                log_utils.log(
                                    "episodekoma non-JSON/error after cookie refresh (status=%s): %r"
                                    % (status_ac, (result or "")[:120]),
                                    log_utils.LOGWARNING,
                                )
                                continue
                        else:
                            log_utils.log(
                                "episodekoma cookie refresh returned None (prev status=%s)"
                                % status_ac,
                                log_utils.LOGWARNING,
                            )
                            return
                    else:
                        log_utils.log(
                            "episodekoma non-JSON/error response (status=%s): %r"
                            % (status_ac, (result or "")[:120]),
                            log_utils.LOGDEBUG,
                        )
                        continue

                result = parsed_ac
                if not isinstance(result, list):
                    continue
                diag["ac_counts"].append(len(result))
                if not result:
                    continue

                clean_search = cleantitle.get(search_name)
                search_lower = search_name.lower()
                matched_candidates = []
                for item in result:
                    if not isinstance(item, dict):
                        continue
                    item_url = item.get("url")
                    if not item_url or item_url in seen_show_urls:
                        continue
                    raw_label = (item.get("label") or "").strip()
                    value = (item.get("value") or "").strip()
                    candidate_titles = []
                    if raw_label:
                        candidate_titles.append(raw_label)
                        stripped_label = re.sub(r"\s*\([^)]*\)", "", raw_label).strip()
                        if stripped_label:
                            candidate_titles.append(stripped_label)
                        for paren in re.findall(r"\(([^)]+)\)", raw_label):
                            paren = paren.strip()
                            if paren and not paren.isdigit():
                                candidate_titles.append(paren)
                    if value:
                        candidate_titles.append(value)
                        stripped_val = re.sub(r"\s*\([^)]*\)", "", value).strip()
                        if stripped_val:
                            candidate_titles.append(stripped_val)

                    matched = False
                    for cand in candidate_titles:
                        if (clean_search and clean_search == cleantitle.get(cand)) or (
                            search_lower == cand.lower()
                        ):
                            matched = True
                            break
                    if matched:
                        matched_candidates.append(item_url)

                if not matched_candidates:
                    continue
                diag["matched"] += len(matched_candidates)

                nav_headers = self.headers.copy()
                nav_headers.update(
                    {
                        "Sec-Fetch-Dest": "document",
                        "Sec-Fetch-Mode": "navigate",
                        "Sec-Fetch-Site": "same-origin",
                        "Sec-GPC": "1",
                        "Referer": "%s/" % self.base_link,
                        "TE": "trailers",
                        "Upgrade-Insecure-Requests": "1",
                    }
                )

                for show_path in matched_candidates:
                    if show_path in seen_show_urls:
                        continue
                    seen_show_urls.add(show_path)

                    season_query = urljoin(
                        self.base_link, show_path + "/" + season_str + "_evad"
                    )
                    page_html = client.request(
                        season_query,
                        cookie=cookie,
                        headers=nav_headers,
                        decode=True,
                        timeout="15",
                        use_pool=False,
                    )
                    if (
                        page_html
                        and self._looks_logged_out(page_html)
                        and not cookie_refreshed
                    ):
                        cookie_refreshed = True
                        fresh_cookie = self._get_auth_cookie(0)
                        if fresh_cookie:
                            cookie = fresh_cookie
                            page_html = client.request(
                                season_query,
                                cookie=cookie,
                                headers=nav_headers,
                                decode=True,
                                timeout="15",
                                use_pool=False,
                            )
                    if not page_html:
                        continue

                    imdb_links = client.parseDOM(
                        page_html,
                        "a",
                        attrs={"href": r"https?://(?:www\.)?imdb\.com/title/.+?"},
                        ret="href",
                    )
                    if (
                        imdb_links
                        and imdb_id
                        and self.checkImdb(imdb_links[0])
                        and not re.search(
                            r"/title/%s(?:/|\b|\?|$)" % re.escape(imdb_id),
                            imdb_links[0],
                            re.I,
                        )
                    ):
                        continue

                    seasons = client.parseDOM(
                        page_html, "ul", attrs={"class": r".*\bseasons\b.*"}
                    )
                    seasons = client.parseDOM(seasons, "a", ret="href")
                    seasons = [
                        i for i in seasons if "/" + season_str + "_evad" in i
                    ]
                    diag["seasons"] += len(seasons)
                    if not seasons:
                        continue

                    ep_list_query = urljoin(self.base_link, seasons[0])
                    if ep_list_query == season_query:
                        ep_list_html = page_html
                    else:
                        ep_list_html = client.request(
                            ep_list_query,
                            cookie=cookie,
                            headers=nav_headers,
                            decode=True,
                            timeout="15",
                            use_pool=False,
                        )
                        if (
                            ep_list_html
                            and self._looks_logged_out(ep_list_html)
                            and not cookie_refreshed
                        ):
                            cookie_refreshed = True
                            fresh_cookie = self._get_auth_cookie(0)
                            if fresh_cookie:
                                cookie = fresh_cookie
                                ep_list_html = client.request(
                                    ep_list_query,
                                    cookie=cookie,
                                    headers=nav_headers,
                                    decode=True,
                                    timeout="15",
                                    use_pool=False,
                                )
                    if not ep_list_html:
                        continue

                    episodes = client.parseDOM(
                        ep_list_html,
                        "ul",
                        attrs={"class": r".*\bepisodes\b.*\bactive\b.*"},
                    )
                    if not episodes:
                        episodes = client.parseDOM(
                            ep_list_html,
                            "ul",
                            attrs={"class": r".*\bepisodes\b.*"},
                        )
                    episodes = client.parseDOM(episodes, "a", ret="href")
                    episodes = [
                        i for i in episodes if "_" + episode_str + "_resz" in i
                    ]
                    diag["eps"] += len(episodes)
                    if not episodes:
                        continue
                    return episodes[0]
            log_utils.log(
                "episodekoma episode 0 hits (S%sE%s): terms=%s statuses=%s ac_counts=%s matched=%s seasons=%s eps=%s"
                % (
                    season_str,
                    episode_str,
                    diag["terms"][:4],
                    diag["statuses"][:4],
                    diag["ac_counts"][:4],
                    diag["matched"],
                    diag["seasons"],
                    diag["eps"],
                ),
                log_utils.LOGINFO,
            )
            return
        except Exception:
            log_utils.log(
                "episodekoma episode exception:\n%s" % traceback.format_exc(),
                log_utils.LOGWARNING,
            )
            return

    def sources(self, url, hostDict, hostprDict):
        sources = []
        try:
            if not url:
                return sources

            cookie = self._get_auth_cookie(24)
            if not cookie:
                return sources

            query = urljoin(self.base_link, url)
            headers = self.headers.copy()
            headers.update(
                {
                    "Sec-Fetch-Dest": "document",
                    "Sec-Fetch-Mode": "navigate",
                    "Sec-Fetch-Site": "same-origin",
                    "Sec-GPC": "1",
                    "Referer": query,
                    "TE": "trailers",
                    "Upgrade-Insecure-Requests": "1",
                }
            )
            res = client.request(
                query,
                cookie=cookie,
                headers=headers,
                output="extended",
                error=True,
                decode=True,
                timeout="15",
                use_pool=False,
            )
            if not res:
                log_utils.log(
                    "episodekoma sources: request failed for %s" % query,
                    log_utils.LOGINFO,
                )
                return sources
            result, status_src, resp_headers, _, _ = res
            if not result:
                log_utils.log(
                    "episodekoma sources: empty response (status=%s) for %s"
                    % (status_src, query),
                    log_utils.LOGINFO,
                )
                return sources

            # Handle robot verification or expired auth session in sources()
            solved_src = self.solveCaptcha(
                query, cookie, result or "", resp_headers or {}
            )
            if solved_src:
                result, resp_headers = solved_src

            tables = client.parseDOM(
                result, "table", attrs={"class": r".*\bepisodes\b.*"}
            )
            if not tables:
                tables = client.parseDOM(
                    result, "table", attrs={"id": "hosts"}
                )
            if not tables and self._looks_logged_out(result):
                log_utils.log(
                    "episodekoma sources: session looks logged out, refreshing cookie",
                    log_utils.LOGINFO,
                )
                fresh_cookie = self._get_auth_cookie(0)
                log_utils.log(
                    "episodekoma sources: refreshed cookie obtained=%s"
                    % bool(fresh_cookie),
                    log_utils.LOGINFO,
                )
                if fresh_cookie:
                    cookie = fresh_cookie
                    res_retry = client.request(
                        query,
                        cookie=cookie,
                        headers=headers,
                        output="extended",
                        error=True,
                        decode=True,
                        timeout="15",
                        use_pool=False,
                    )
                    if res_retry and res_retry[0]:
                        result, status_src, resp_headers, _, _ = res_retry
                        solved_src = self.solveCaptcha(
                            query, cookie, result or "", resp_headers or {}
                        )
                        if solved_src:
                            result, resp_headers = solved_src
                        tables = client.parseDOM(
                            result, "table", attrs={"class": r".*\bepisodes\b.*"}
                        )
                        if not tables:
                            tables = client.parseDOM(
                                result, "table", attrs={"id": "hosts"}
                            )

            tbodies = client.parseDOM(tables, "tbody") if tables else []
            tr_source = tbodies if tbodies else tables
            all_trs = client.parseDOM(tr_source, "tr") if tr_source else []
            items = [
                i for i in all_trs if "watch.png" in i and "fire.png" not in i
            ]
            if not items:
                title_m = re.search(
                    r"<title[^>]*>(.*?)</title>", result or "", re.S | re.I
                )
                page_title = (
                    re.sub(r"\s+", " ", client.replaceHTMLCodes(title_m.group(1)))
                    if title_m
                    else ""
                )
                body_m = re.search(
                    r"<body[^>]*>(.*?)</body>", result or "", re.S | re.I
                )
                snippet_src = body_m.group(1) if body_m else (result or "")
                snippet_src = re.sub(
                    r"<(?:script|style)[^>]*>.*?</(?:script|style)>",
                    " ",
                    snippet_src,
                    flags=re.S | re.I,
                )
                snippet = re.sub(r"<[^>]+>", " ", snippet_src)
                snippet = re.sub(r"\s+", " ", client.replaceHTMLCodes(snippet)).strip()[:180]
                final_geturl = client.request(
                    query,
                    cookie=cookie,
                    headers=headers,
                    output="geturl",
                    timeout="15",
                    use_pool=False,
                )
                log_utils.log(
                    "episodekoma sources 0 rows (status=%s, html=%d, tables=%d, trs=%d, final_url=%s, title=%r, text=%r, url=%s)"
                    % (
                        status_src,
                        len(result),
                        len(tables),
                        len(all_trs),
                        final_geturl,
                        page_title,
                        snippet,
                        query,
                    ),
                    log_utils.LOGINFO,
                )
                return sources

            for i in items:
                try:
                    tds = client.parseDOM(i, "td")
                    if len(tds) < 5:
                        continue
                    raw_host = client.replaceHTMLCodes(tds[1])
                    raw_host = re.sub(r"<.*?>", " ", raw_host)
                    raw_host = (
                        re.split(
                            r"(?:feltöltő|#|&)",
                            raw_host,
                            maxsplit=1,
                            flags=re.I,
                        )[0]
                        .strip()
                        .lower()
                    )
                    if not raw_host:
                        continue
                    valid, host = source_utils.is_host_valid(raw_host, hostDict)
                    if not valid and source_utils.is_streamplay_host(raw_host):
                        valid = True
                        host = source_utils.top_domain(raw_host) or "streamplay"
                    if not valid:
                        continue
                    lang = client.parseDOM(
                        i, "img", attrs={"class": "flags"}, ret="alt"
                    )
                    if not lang:
                        flag_srcs = client.parseDOM(
                            i, "img", attrs={"class": "flags"}, ret="src"
                        )
                        if flag_srcs:
                            l = flag_srcs[0].rsplit("/", 1)[-1].split(".")[0].strip()
                            if l in ("hu", "hu-hu"):
                                lang = "szinkron"
                            elif l.endswith("-hu"):
                                lang = "felirat"
                            else:
                                lang = ""
                        else:
                            lang = ""
                    else:
                        lang = lang[0].strip()
                    links = client.parseDOM(
                        i, "a", attrs={"rel": "nofollow"}, ret="href"
                    )
                    redirect_links = [
                        l for l in links if l.startswith("/video/redirect")
                    ]
                    if not redirect_links:
                        continue
                    link_url = client.replaceHTMLCodes(redirect_links[0])
                    sources.append(
                        {
                            "source": client.replaceHTMLCodes(host),
                            "quality": "HD" if "hd.png" in i else "SD",
                            "language": "hu",
                            "info": lang,
                            "url": urljoin(self.base_link, link_url),
                            "direct": False,
                            "debridonly": False,
                        }
                    )
                except Exception:
                    log_utils.log(
                        ">>>> %s TRACE <<<<\n%s"
                        % (
                            __file__.replace("\\", "/")
                            .rsplit("/", 1)[-1]
                            .split(".")[0],
                            traceback.format_exc(),
                        ),
                        log_utils.LOGDEBUG,
                    )
            return sources
        except Exception:
            log_utils.log(
                "episodekoma sources exception:\n%s" % traceback.format_exc(),
                log_utils.LOGWARNING,
            )
            return sources

    def resolve(self, url, _allow_fallback=True):
        original_url = url
        try:
            cookie = self._get_auth_cookie(24) or ""
            adfly_cached = cache.get(self.getEpisodeKomaAdflyCookie, 1)
            try:
                adfly_value = int(adfly_cached or 0) + 1
            except (ValueError, TypeError):
                adfly_value = 1
            cache.set(self.getEpisodeKomaAdflyCookie, str(adfly_value))

            cached_sess = cache.get(self.getEpisodeKomaSessionCookie, 1)
            cookie = _merge_cookies(
                cookie,
                "addtl_consent=1~; szoveges=1; sticky=1",
                ("adfly=%s" % adfly_value) if adfly_value != 1 else "",
                cached_sess or "",
            )

            headers = client.request(
                url,
                headers=self.headers,
                redirect=False,
                cookie=cookie,
                output="headers",
                timeout="15",
                use_pool=False,
            )
            if not headers:
                return
            session_cookie = _header_get(headers, "Set-Cookie")
            if session_cookie:
                session_cookie = self.clean_cookie_string(session_cookie)
                if session_cookie:
                    cache.set(self.getEpisodeKomaSessionCookie, session_cookie)
                    cookie = _merge_cookies(cookie, session_cookie)
            location = _header_get(headers, "Location")
            if not location:
                return
            url = urljoin(url, location)

            if adfly_value != 1:
                # if adfly value is not 1, we get a redirect to a new domain
                # so we need empty cookies (or cached movie-page session cookie)
                cookie = (
                    cache.get(self.getEpisodeKomaMoviePageSessionCookie, 1)
                    or ""
                )

            res = client.request(
                url,
                headers=self.headers,
                cookie=cookie or None,
                output="extended",
                redirect=False,
                decode=True,
                timeout="15",
                use_pool=False,
            )
            if not res:
                return
            result, _, headers, _, _ = res
            if not cookie:
                session_cookie = _header_get(headers, "Set-Cookie")
                if session_cookie:
                    session_cookie = self.clean_cookie_string(session_cookie)
                    if session_cookie:
                        cache.set(
                            self.getEpisodeKomaMoviePageSessionCookie,
                            session_cookie,
                        )
                        cookie = session_cookie
                if not cookie:
                    log_utils.log(
                        "episodekoma resolve: no session cookie received",
                        log_utils.LOGDEBUG,
                    )
                    return

            solved = self.solveCaptcha(url, cookie, result or "", headers or {})
            if not solved:
                return
            result, headers = solved

            if adfly_value == 1:
                iframe_urls = client.parseDOM(
                    result, "iframe", attrs={"id": "partner"}, ret="src"
                )
                if not iframe_urls or not iframe_urls[0]:
                    if _allow_fallback:
                        log_utils.log(
                            "episodekoma partner iframe missing; retrying with alternate resolver flow",
                            log_utils.LOGWARNING,
                        )
                        return self.resolve(original_url, _allow_fallback=False)
                    log_utils.log(
                        "episodekoma partner iframe missing",
                        log_utils.LOGDEBUG,
                    )
                    return
                iframe = urljoin(url, client.replaceHTMLCodes(iframe_urls[0]))
                partner_html = client.request(iframe, decode=True, timeout="15")
                if not partner_html:
                    return
                items = client.parseDOM(
                    partner_html, "a", attrs={"class": "item"}, ret="href"
                )
                items = [i.rsplit("/", 1)[-1].split("?")[0] for i in items]
                data = {"action": "content_loaded", "data": items}
                data = json.dumps(data, separators=(",", ":")).encode("utf-8")
                final_url = urljoin(iframe, "/client-api")
                api_headers = self.headers.copy()
                api_headers.update(
                    {
                        "Referer": iframe,
                        "Sec-Fetch-Dest": "empty",
                        "Sec-Fetch-Mode": "cors",
                        "Sec-Fetch-Site": "same-origin",
                        "Sec-GPC": "1",
                        "Origin": urljoin(iframe, "/")[:-1],
                        "Accept": "*/*",
                        "Content-Type": "application/json",
                    }
                )
                client.request(
                    final_url,
                    post=data,
                    headers=api_headers,
                    decode=True,
                    timeout="15",
                )
                sleep(5)
                final_url = urljoin(self.base_link, "/video/getTargetUrl")
                api_headers["Referer"] = url
                api_headers.pop("Origin", None)
                target_resp = client.request(
                    final_url,
                    headers=api_headers,
                    cookie=cookie,
                    decode=True,
                    timeout="15",
                    use_pool=False,
                )
                if not target_resp:
                    return
                target_data = json.loads(target_resp)
                final_url = target_data.get("url")
                if not final_url:
                    return
                doc_headers = self.headers.copy()
                doc_headers.update(
                    {
                        "Referer": url,
                        "Sec-Fetch-Dest": "document",
                        "Sec-Fetch-Mode": "navigate",
                        "Sec-Fetch-Site": "same-origin",
                        "Sec-GPC": "1",
                        "TE": "trailers",
                        "Upgrade-Insecure-Requests": "1",
                        "DNT": "1",
                    }
                )
                res2 = client.request(
                    final_url,
                    headers=doc_headers,
                    cookie=cookie,
                    output="extended",
                    decode=True,
                    timeout="15",
                    use_pool=False,
                )
                if not res2:
                    return
                result, _, headers, _, _ = res2
                solved2 = self.solveCaptcha(
                    final_url, cookie, result or "", headers or {}
                )
                if not solved2:
                    return
                result, _ = solved2

            found = client.parseDOM(result or "", "puremotion", ret="data-url")
            if found and found[0]:
                resolved_url = found[0]
            else:
                video_divs = client.parseDOM(
                    result or "", "div", attrs={"id": "video"}
                )
                if not video_divs:
                    return
                video_links = client.parseDOM(video_divs[0], "a", ret="href")
                if not video_links:
                    return
                resolved_url = video_links[0]
            # some mega links contain that garbage
            resolved_url = client.replaceHTMLCodes(resolved_url).replace(
                "#{{ key }}", ""
            )
            return source_utils.resolve_streamplay(resolved_url)
        except Exception:
            log_utils.log(
                "episodekoma resolve exception:\n%s" % traceback.format_exc(),
                log_utils.LOGWARNING,
            )
            return

    def solveCaptcha(self, orig_url, cookie, result, headers):
        tries = 0
        while self._needs_captcha(result or "") or (
            "robot" in (_header_get(headers, "Location") or "").lower()
        ):
            if control.setting("hosts.captcha") != "true":
                log_utils.log(
                    "episodekoma captcha required but hosts.captcha != true",
                    log_utils.LOGDEBUG,
                )
                return None
            if tries >= 3:
                return None
            tries += 1
            captcha_url = urljoin(orig_url, "/captcha")
            control.makeFile(control.dataPath)
            image_path = os.path.join(control.dataPath, "captcha.jpg")
            cap_headers = self.headers.copy()
            if cookie:
                cap_headers["Cookie"] = cookie
            cap_headers["User-Agent"] = self.user_agent
            img_bytes = client.request(
                captcha_url,
                headers=cap_headers,
                output="bytes",
                compression=False,
                timeout="15",
                use_pool=False,
            )
            if not img_bytes:
                return None
            # Unfortunately we have to save the image locally, because the server
            # returns html content type which Kodi won't display
            response = None
            try:
                with open(image_path, "wb") as f:
                    f.write(img_bytes)
                response = get_response(image_path)
            except Exception as cap_exc:
                log_utils.log(
                    "episodekoma captcha aborted (%s)" % cap_exc,
                    log_utils.LOGINFO,
                )
                return None
            finally:
                try:
                    if os.path.exists(image_path):
                        os.remove(image_path)
                except Exception:
                    pass
            if not response:
                return None

            submit_url = urljoin(captcha_url, "/nem-vagyok-robot")
            data = {"captcha": response, "captchasubmit": "Mehet"}
            res1 = client.request(
                submit_url,
                headers=self.headers,
                cookie=cookie,
                output="extended",
                redirect=False,
                post=data,
                decode=True,
                timeout="15",
                use_pool=False,
            )
            if not res1:
                return None
            result, _, headers, _, _ = res1
            loc = _header_get(headers, "Location")
            if not loc:
                continue
            next_url = urljoin(orig_url, loc)
            res2 = client.request(
                next_url,
                headers=self.headers,
                cookie=cookie,
                output="extended",
                redirect=False,
                decode=True,
                timeout="15",
                use_pool=False,
            )
            if not res2:
                return None
            result, _, headers, _, _ = res2
        return result, headers

    def getEpisodeKomaSessionCookie(self):
        """Dummy function to store a session cookie in cache"""
        return ""

    def getEpisodeKomaMoviePageSessionCookie(self):
        """Dummy function to store a session cookie in cache"""
        return ""

    def getEpisodeKomaAdflyCookie(self):
        return "0"

    @staticmethod
    def clean_cookie_string(cookie_str):
        if not cookie_str:
            return ""
        # Split comma-joined Set-Cookie headers without splitting Expires dates
        parts = re.split(r",(?=\s*[^;,=\s]+=)", cookie_str)
        skip_attrs = {
            "expires",
            "path",
            "domain",
            "samesite",
            "secure",
            "httponly",
            "max-age",
            "priority",
            "partitioned",
        }
        cookie_dict = {}
        for part in parts:
            for item in part.split(";"):
                item = item.strip()
                if "=" not in item:
                    continue
                key, value = item.split("=", 1)
                key = key.strip()
                if not key or key.lower() in skip_attrs:
                    continue
                cookie_dict[key] = value.strip()
        return "; ".join("%s=%s" % (k, v) for k, v in cookie_dict.items())

    def _solve_login_captcha(self, sess, base_url):
        captcha_setting = control.setting("hosts.captcha")
        if captcha_setting != "true":
            log_utils.log(
                "episodekoma login captcha required but hosts.captcha=%r"
                % (captcha_setting,),
                log_utils.LOGWARNING,
            )
            return None
        captcha_url = urljoin(base_url, "/captcha")
        r_cap = sess.get(captcha_url, headers={"Referer": base_url}, timeout=15)
        if not r_cap.content:
            log_utils.log(
                "episodekoma login captcha image empty (status=%s, url=%s)"
                % (getattr(r_cap, "status_code", "?"), captcha_url),
                log_utils.LOGWARNING,
            )
            return None
        control.makeFile(control.dataPath)
        image_path = os.path.join(control.dataPath, "login_captcha.jpg")
        try:
            with open(image_path, "wb") as f:
                f.write(r_cap.content)
            ans = get_response(image_path)
            log_utils.log(
                "episodekoma login captcha solved=%s (bytes=%d)"
                % (bool(ans), len(r_cap.content)),
                log_utils.LOGINFO,
            )
            return ans
        except Exception as cap_exc:
            log_utils.log(
                "episodekoma login captcha aborted (%s)" % cap_exc,
                log_utils.LOGINFO,
            )
            return None
        finally:
            try:
                if os.path.exists(image_path):
                    os.remove(image_path)
            except Exception:
                pass

    @staticmethod
    def _extract_login_form(html, fallback_url):
        forms = re.findall(
            r"<form\b([^>]*)>(.*?)</form>",
            html or "",
            re.S | re.I,
        )
        chosen = None
        for attrs, body in forms:
            if (
                'action="/login"' in attrs.lower()
                or "login" in attrs.lower()
                or 'name="password"' in body.lower()
                or 'name="login"' in body.lower()
            ):
                chosen = (attrs, body)
                break
        if not chosen:
            return (urljoin(fallback_url, "/login"), "", {})

        attrs, form_html = chosen
        act_m = re.search(r'action=["\']([^"\']*)', attrs, re.I)
        action = act_m.group(1) if act_m and act_m.group(1) else "/login"
        action_url = urljoin(fallback_url, action)

        hidden = {}
        for inp in re.findall(r"<input\b[^>]*>", form_html, re.I):
            t_m = re.search(r'type=["\']?([^"\'\s>]+)', inp, re.I)
            n_m = re.search(r'name=["\']([^"\']+)', inp, re.I)
            v_m = re.search(r'value=["\']([^"\']*)', inp, re.I)
            if t_m and t_m.group(1).lower() == "hidden" and n_m:
                hidden[n_m.group(1)] = v_m.group(1) if v_m else ""
        return (action_url, form_html, hidden)

    @staticmethod
    def _needs_captcha(html):
        return bool(
            html
            and (
                "Ellenörzőkód" in html
                or "Ellenőrzőkód" in html
                or 'name="captcha"' in html
                or "name='captcha'" in html
            )
        )

    @staticmethod
    def _looks_logged_out(html):
        if not html:
            return False
        low = html.lower()
        return (
            'action="/login"' in low
            or 'name="password"' in low
            or "name='password'" in low
            or 'name="loginsubmit"' in low
            or "csak regisztrált" in low
            or "jelentkezz be" in low
        )

    def getEpisodeKomaCookie(self, user=None, pw_hash=None):
        try:
            login_user = user if user is not None else self.user
            sess = requests.Session()
            sess.headers.update(self.headers)
            sess.headers["User-Agent"] = self.user_agent

            r1 = sess.get(self.login_base_link, timeout=15)
            action1, form1_html, hidden1 = self._extract_login_form(
                r1.text, r1.url or self.login_base_link
            )
            needs_cap1 = self._needs_captcha(form1_html or r1.text)
            log_utils.log(
                "episodekoma login step1: url=%s action1=%s len=%d needs_captcha=%s cookies=%s"
                % (
                    r1.url,
                    action1,
                    len(r1.text or ""),
                    needs_cap1,
                    sorted(c.name for c in sess.cookies),
                ),
                log_utils.LOGINFO,
            )

            post1 = dict(hidden1)
            post1.update({"login": login_user, "loginsubmit": "Belépés"})
            if needs_cap1:
                cap = self._solve_login_captcha(
                    sess, r1.url or self.login_base_link
                )
                if not cap:
                    return None
                post1["captcha"] = cap

            r2 = sess.post(
                action1,
                data=post1,
                headers={"Referer": r1.url or (self.login_base_link + "/")},
                timeout=15,
                allow_redirects=True,
            )

            cookie_dict = {
                c.name: c.value
                for c in sess.cookies
                if "sorozat-barat.info" in (c.domain or "")
            }
            log_utils.log(
                "episodekoma login step2: r2_url=%s len=%d needs_captcha=%s info_cookies=%s all_cookies=%s"
                % (
                    r2.url,
                    len(r2.text or ""),
                    self._needs_captcha(r2.text or ""),
                    sorted(cookie_dict.keys()),
                    sorted(c.name for c in sess.cookies),
                ),
                log_utils.LOGINFO,
            )

            last_html = r2.text or ""
            action2 = None
            if "member" not in cookie_dict:
                sleep(1)
                action2, form2_html, hidden2 = self._extract_login_form(
                    r2.text, r2.url or self.login_base_link
                )
                post2 = dict(hidden2)
                post2.update(
                    {
                        "login": login_user,
                        "password": self.password,
                        "loginsubmit": "Belépés",
                    }
                )
                if self._needs_captcha(form2_html):
                    cap2 = self._solve_login_captcha(
                        sess, r2.url or self.login_base_link
                    )
                    if not cap2:
                        return None
                    post2["captcha"] = cap2

                r3 = sess.post(
                    action2,
                    data=post2,
                    headers={"Referer": r2.url or action1},
                    timeout=15,
                    allow_redirects=True,
                )
                last_html = r3.text or last_html

                # Extract target-domain (.info) cookies preserved across /auth/... redirects
                cookie_dict = {
                    c.name: c.value
                    for c in sess.cookies
                    if "sorozat-barat.info" in (c.domain or "")
                }
                if "member" not in cookie_dict:
                    # Also collect non-.info fallback cookies if host stayed on .club
                    for c in sess.cookies:
                        if c.name not in cookie_dict:
                            cookie_dict[c.name] = c.value
                    # Check if HTML contains an explicit /auth/ redirect link
                    auth_m = re.search(
                        r'https?://[^"\'\s<>]*sorozat-barat\.info/auth/[^"\'\s<>]+',
                        r3.text or "",
                    )
                    if auth_m:
                        sess.get(
                            auth_m.group(0), timeout=15, allow_redirects=True
                        )
                        info_only = {
                            c.name: c.value
                            for c in sess.cookies
                            if "sorozat-barat.info" in (c.domain or "")
                        }
                        if info_only:
                            cookie_dict = info_only

                final_url = r3.url
                if "member" not in cookie_dict:
                    # Fallback matching original plugin: post password directly to base_link/login carrying session cookies
                    info_login = urljoin(self.base_link, "/login")
                    all_cookie_hdr = "; ".join(
                        f"{c.name}={c.value}" for c in sess.cookies
                    )
                    r4 = sess.post(
                        info_login,
                        data=post2,
                        headers={
                            "Referer": r2.url or action1,
                            "Cookie": all_cookie_hdr,
                        },
                        timeout=15,
                        allow_redirects=True,
                    )
                    final_url = r4.url
                    last_html = r4.text or last_html
                    # Follow HTML meta refresh or JS window.location redirect if /auth/... returned 200
                    meta_m = re.search(
                        r'http-equiv=["\']?refresh["\']?[^>]*url=([^"\'>\s]+)',
                        r4.text or "",
                        re.I,
                    )
                    js_m = re.search(
                        r'window\.location(?:\.href)?\s*=\s*["\']([^"\']+)["\']',
                        r4.text or "",
                        re.I,
                    )
                    next_loc = (
                        meta_m.group(1)
                        if meta_m
                        else (js_m.group(1) if js_m else None)
                    )
                    if next_loc:
                        r5 = sess.get(
                            urljoin(final_url, next_loc),
                            timeout=15,
                            allow_redirects=True,
                        )
                        final_url = r5.url
                        last_html = r5.text or last_html
                    info_cookies = {
                        c.name: c.value
                        for c in sess.cookies
                        if "sorozat-barat.info" in (c.domain or "")
                    }
                    if "member" in info_cookies:
                        cookie_dict = info_cookies
                    else:
                        for c in sess.cookies:
                            if c.name not in cookie_dict:
                                cookie_dict[c.name] = c.value
            else:
                final_url = r2.url

            # Clean out deleted/empty cookies before validation
            cookie_dict = {
                k: v
                for k, v in cookie_dict.items()
                if v and str(v).strip().lower() != "deleted"
            }

            home_ok = ("Profilom" in (last_html or "")) or ("/logout" in (last_html or ""))
            home_len = len(last_html or "")
            if cookie_dict and not home_ok:
                try:
                    test_hdr = "; ".join(
                        f"{k}={v}" for k, v in cookie_dict.items()
                    )
                    home_test = sess.get(
                        self.base_link + "/",
                        headers={
                            "Cookie": test_hdr,
                            "Referer": "%s/" % self.base_link,
                        },
                        timeout=15,
                        allow_redirects=True,
                    )
                    home_html = home_test.text or ""
                    home_len = len(home_html)
                    home_ok = (
                        not self._looks_logged_out(home_html)
                        and ("/logout" in home_html or "Profilom" in home_html)
                    )
                    log_utils.log(
                        "episodekoma login home check: url=%s len=%d profilom=%s cookies=%s member_len=%d"
                        % (
                            home_test.url,
                            home_len,
                            home_ok,
                            sorted(cookie_dict.keys()),
                            len(cookie_dict.get("member") or ""),
                        ),
                        log_utils.LOGINFO,
                    )
                    if home_ok:
                        return test_hdr
                except Exception as exc:
                    log_utils.log(
                        "episodekoma login home check error: %s" % exc,
                        log_utils.LOGWARNING,
                    )

            if not home_ok and "member" not in cookie_dict:
                has_pw = bool(
                    'name="password"' in (r2.text or "").lower()
                    or "name='password'" in (r2.text or "").lower()
                )
                err_txt = re.sub(
                    r"<[^>]+>",
                    " ",
                    " ".join(
                        re.findall(
                            r'<div[^>]*class="[^"]*(?:alert|error|hiba|msg)[^"]*"[^>]*>(.*?)</div>',
                            (r2.text or "") + "\n" + (last_html or ""),
                            re.S | re.I,
                        )
                    ),
                )
                err_txt = re.sub(r"\s+", " ", err_txt).strip()[:160]
                log_utils.log(
                    "episodekoma login failed (a1=%s, r2=%s, pw_form=%s, a2=%s, final=%s, cookies=%s, msg=%r)"
                    % (
                        action1,
                        r2.url,
                        has_pw,
                        action2,
                        final_url,
                        sorted(cookie_dict.keys()),
                        err_txt,
                    ),
                    log_utils.LOGWARNING,
                )
                return None

            log_utils.log(
                "episodekoma login ok: cookie_names=%s member_len=%d home_ok=%s home_len=%d final=%s"
                % (
                    sorted(cookie_dict.keys()),
                    len(cookie_dict.get("member") or ""),
                    home_ok,
                    home_len,
                    final_url,
                ),
                log_utils.LOGINFO,
            )
            return "; ".join(f"{k}={v}" for k, v in cookie_dict.items())
        except Exception:
            log_utils.log(
                "episodekoma login exception:\n%s" % traceback.format_exc(),
                log_utils.LOGWARNING,
            )
            return

    def checkImdb(self, url):
        url = client.request(url, output="geturl", timeout="15")
        return url is not None
