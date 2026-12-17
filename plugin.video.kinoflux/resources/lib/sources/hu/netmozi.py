# -*- coding: utf-8 -*-

"""
KinoFlux Add-on
Updated NetMozi scraper using linkpayload, indexListingAccess, loadLinks,
multi-table parsing, redirect/cookie handling, Cloudflare ALPN handling,
and forced kodi.log diagnostics.
"""

import hashlib
import json
import os
import random
import re
import threading
import time
import traceback
from base64 import b64decode
from urllib.parse import quote_plus, urljoin, urlsplit

import xbmc
import xbmcgui

from resolveurl.lib.captcha_lib import get_response
from resources.lib.modules import (
    cache,
    cleantitle,
    client,
    control,
    linkpayload,
    log_utils,
    source_utils,
)

_XHR_HEADERS = {
    "X-Requested-With": "XMLHttpRequest",
    "Accept": "application/json",
}

_TV_USER_AGENTS = {
    "Kodi (Smart TV)": "Mozilla/5.0 (SMART-TV; Linux; Kodi) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/159.0.8154.58 Safari/537.36 Kodi/21.2",
    "Samsung TV (Tizen)": "Mozilla/5.0 (SMART-TV; LINUX; Tizen 6.0) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/159.0.8154.58 Safari/537.36 TV",
    "LG TV (webOS)": "Mozilla/5.0 (Web0S; Linux/SmartTV) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/159.0.8154.58 Safari/537.36 WebAppManager",
    "Android TV": "Mozilla/5.0 (Linux; Android 11; SHIELD Android TV Build/RQ1A.210105.003; wv) AppleWebKit/537.36 (KHTML, like Gecko) Version/4.0 Chrome/159.0.8154.58 Mobile Safari/537.36",
}

_SITE_COOKIE_LOCK = threading.Lock()


def _debug(msg):
    log_utils.log("[NetMozi] %s" % msg, log_utils.LOGDEBUG)


def _warning(msg):
    log_utils.log("[NetMozi] %s" % msg, log_utils.LOGWARNING)


def _merge_cookies(*cookie_strings):
    merged = {}
    for cs in cookie_strings:
        for item in (cs or "").split(";"):
            if "=" in item:
                name, value = item.strip().split("=", 1)
                merged[name] = value
    return "; ".join("%s=%s" % kv for kv in merged.items())


def _extract_details_links(html):
    urls = []
    for tag in re.findall(r"<a\b[^>]*>", html or "", re.S | re.I):
        if "details_links_btn" in tag:
            m = re.search(r'\bhref=[\'"]([^\'"]+)[\'"]', tag, re.I)
            if m:
                urls.append(client.replaceHTMLCodes(m.group(1)))
    return urls


class source:
    def __init__(self):
        self.priority = 1
        self.language = ["hu"]
        self.domains = ["netmozi.com"]
        self.base_link = "https://netmozi.com"
        self.search_link = "/?type=%s&search=%s"
        self.load_links_link = "/details/loadLinks/%s%s"
        self.login_link = "/login"
        self.username = control.setting("netmozi.user")
        self.password = control.setting("netmozi.pass")
        self._desktop_ua = client.agent()
        self._session_ua = ""

    def _tv_agent_cache_key(self, tv_device=""):
        return ""

    def _active_ua(self):
        return getattr(self, "_session_ua", "") or getattr(
            self, "_desktop_ua", ""
        )

    def _req_headers(self, extra=None):
        hdrs = dict(extra) if extra else {}
        ua = self._active_ua()
        if ua:
            hdrs.setdefault("User-Agent", ua)
        return hdrs or None

    @staticmethod
    def _safe_resolve_content(content):
        if not content:
            return ""
        try:
            resolved = linkpayload.resolveContent(content)
            return resolved if resolved is not None else content
        except Exception as exc:
            _debug("linkpayload.resolveContent error: %s" % exc)
            return content

    def _get_site_cookie(self, refresh=False):
        # cache.get() does not coalesce simultaneous misses. Serialize this outer
        # lookup so parallel scraper threads reuse the first completed login.
        with _SITE_COOKIE_LOCK:
            if (control.setting("netmozi.tvcode") or "").lower() in ("true", "1"):
                tv_device = control.setting("netmozi.tvdevice") or "Kodi (Smart TV)"
                duration = 0 if refresh else 24 * 365
                cookie = (
                    cache.get(
                        self.getNetmoziTvCookie, duration, "tvcode", tv_device
                    )
                    or ""
                )
                if cookie:
                    self._session_ua = (
                        cache.get(self._tv_agent_cache_key, 24 * 365, tv_device) or ""
                    )
                else:
                    self._session_ua = ""
                return cookie
            self._session_ua = ""
            if self.username and self.password:
                pw_hash = hashlib.md5(
                    self.password.encode("utf-8", errors="ignore")
                ).hexdigest()[:12]
                duration = 0 if refresh else 24
                return (
                    cache.get(
                        self.getNetmoziCookie,
                        duration,
                        "user",
                        self.username,
                        pw_hash,
                    )
                    or ""
                )
            duration = 0 if refresh else 24
            guest_cookie = (
                cache.get(self._get_guest_cookie, duration, "guest") or ""
            )
            saved_session = self._guest_session()
            return _merge_cookies(guest_cookie, saved_session)

    def _is_guest(self):
        if (control.setting("netmozi.tvcode") or "").lower() in ("true", "1"):
            return False
        return not (self.username and self.password)

    def _guest_session(self, cookie=None):
        """Persist guest PHPSESSID from loadLinks captcha (6h server exemption)."""
        path = os.path.join(control.dataPath, "netmozi_guest.session")
        if cookie is not None:
            try:
                control.makeFile(control.dataPath)
                with open(path, "w", encoding="utf-8") as f:
                    f.write(cookie.strip())
            except Exception as exc:
                _debug("guest_session save error: %s" % exc)
            return cookie
        try:
            if os.path.isfile(path):
                with open(path, "r", encoding="utf-8") as f:
                    return f.read().strip()
        except Exception as exc:
            _debug("guest_session read error: %s" % exc)
        return ""

    def _get_guest_cookie(self, mode="guest"):
        cookie = (
            client.request(
                self.base_link,
                headers=self._req_headers(),
                output="cookie",
                alpn=False,
                timeout="15",
            )
            or ""
        )
        _debug("guest_cookie len=%d" % len(cookie))
        return cookie

    def getURL(self, imdb, title, localtitle, year, searchType):
        try:
            _debug(
                "getURL start: imdb=%s title=%s localtitle=%s type=%s"
                % (imdb, title, localtitle, searchType)
            )
            imdb_id = str(imdb or "").strip()
            if not re.match(r"^tt\d+$", imdb_id, re.I):
                imdb_id = ""
            clean_targets = {
                cleantitle.get(t)
                for t in (title, localtitle)
                if t and cleantitle.get(t)
            }
            target_year = str(year or "")[:4]
            if not imdb_id and not clean_targets:
                _debug("getURL: missing imdb and title")
                return

            def getImdbRow(infoRows):
                if infoRows:
                    for row in infoRows:
                        if "imdb.com/title/" in row:
                            return row
                return ""

            site_cookie = self._get_site_cookie()
            searched = set()
            total_cards = 0
            for sTitle in [imdb_id, localtitle, title]:
                if not sTitle or sTitle in searched:
                    continue
                searched.add(sTitle)
                search_url = "%s%s" % (self.base_link, self.search_link) % (
                    searchType,
                    quote_plus(str(sTitle)),
                )
                res = client.request(
                    search_url,
                    cookie=site_cookie,
                    headers=self._req_headers(),
                    output="extended",
                    decode=True,
                    alpn=False,
                    timeout="15",
                )
                if not res:
                    continue
                url_content, _, _, _, page_cookie = res
                url_content = self._safe_resolve_content(url_content)

                # 1. Classic layout (div.col-12) + lazy AJAX indexListingAccess
                movies = client.parseDOM(
                    url_content, "div", attrs={"class": "col-12.*?"}
                )
                modern_cards = []
                if not movies:
                    grid_items = client.parseDOM(
                        url_content, "ul", attrs={"class": "movie-grid.*?"}
                    )
                    if grid_items:
                        modern_cards = client.parseDOM(grid_items[0], "li")
                    if not modern_cards and "movie-card-info" in url_content:
                        modern_cards = re.findall(
                            r"<li\b[^>]*>(?:(?!</li>).)*?movie-card-info(?:(?!</li>).)*?</li>",
                            url_content,
                            re.S,
                        )

                if not movies and not modern_cards:
                    results_url = client.parseDOM(
                        url_content,
                        "div",
                        attrs={"id": "indexListingAccess"},
                        ret="data-results-url",
                    )
                    results_token = client.parseDOM(
                        url_content,
                        "div",
                        attrs={"id": "indexListingAccess"},
                        ret="data-results-token",
                    )
                    if results_url and results_url[0] and results_token and results_token[0]:
                        ajax_res = client.request(
                            urljoin(self.base_link, results_url[0]),
                            post={"token": results_token[0]},
                            cookie=_merge_cookies(site_cookie, page_cookie),
                            referer=search_url,
                            headers=self._req_headers(_XHR_HEADERS),
                            decode=True,
                            alpn=False,
                            timeout="15",
                        )
                        if ajax_res:
                            try:
                                data = json.loads(ajax_res)
                                if data.get("success"):
                                    html_map = data.get("html") or {}
                                    classic_html = self._safe_resolve_content(
                                        html_map.get("classic", "")
                                    )
                                    modern_html = self._safe_resolve_content(
                                        html_map.get("modern", "")
                                    )
                                    movies = client.parseDOM(
                                        classic_html, "div", attrs={"class": "col-12.*?"}
                                    )
                                    if not movies and modern_html:
                                        modern_cards = client.parseDOM(modern_html, "li")
                            except Exception as e:
                                _debug("ajax error: %s" % e)

                total_cards += len(movies or []) + len(modern_cards or [])

                # Check Modern cards (logged-in default view: ul.movie-grid > li)
                for card in modern_cards or []:
                    try:
                        href_m = re.search(
                            r'<a\b[^>]*\bhref=[\'"]([^\'"]*/(?:filmek|sorozatok)/\d+/[^\'"]+)[\'"]',
                            card,
                            re.I,
                        )
                        if not href_m:
                            continue
                        card_url = client.replaceHTMLCodes(href_m.group(1)).strip()
                        if imdb_id and re.search(
                            r"imdb\.com/title/%s(?:/|\b|[\"'?&])"
                            % re.escape(imdb_id),
                            card,
                            re.I,
                        ):
                            _debug("getURL FOUND (modern imdb)=%s" % card_url)
                            return card_url
                        if clean_targets:
                            h3_m = client.parseDOM(card, "h3", attrs={"class": "movie-title.*?"})
                            title_raw = (
                                client.parseDOM(h3_m[0], "a")[0]
                                if h3_m and client.parseDOM(h3_m[0], "a")
                                else ""
                            )
                            card_clean = cleantitle.get(client.replaceHTMLCodes(title_raw))
                            if card_clean and card_clean in clean_targets:
                                if not target_year or target_year in card:
                                    _debug("getURL FOUND (modern title)=%s" % card_url)
                                    return card_url
                    except Exception:
                        continue

                for movie in movies or []:
                    try:
                        movie_clean = re.sub(
                            r'\s+title="[^"]*?"', "", movie, count=1, flags=re.S
                        )
                        hrefs = client.parseDOM(
                            movie_clean, "a", attrs={"class": "col_a"}, ret="href"
                        )
                        if not hrefs:
                            continue
                        url = hrefs[0]
                        info_divs = client.parseDOM(
                            movie_clean, "div", attrs={"class": "col-sm-6"}
                        )
                        if len(info_divs) < 2:
                            continue
                        infoRows = client.parseDOM(
                            info_divs[1], "div", attrs={"class": "row"}
                        )
                        imdbRow = getImdbRow(infoRows=infoRows)
                        if imdb_id and imdbRow and re.search(
                            r"imdb\.com/title/%s(?:/|\b|[\"'?&])"
                            % re.escape(imdb_id),
                            imdbRow,
                            re.I,
                        ):
                            _debug("getURL FOUND=%s" % url)
                            return url
                    except Exception:
                        continue

            if total_cards == 0:
                _warning(
                    "getURL returned 0 cards (imdb=%s, title=%s)"
                    % (imdb_id or "-", title or localtitle or "-")
                )
            _debug("getURL returned None")
            return
        except Exception:
            _debug("getURL TRACE:\n%s" % traceback.format_exc())
            return

    def movie(self, imdb, title, localtitle, aliases, year):
        try:
            return self.getURL(imdb, title, localtitle, year, "1")
        except Exception:
            _debug("movie TRACE:\n%s" % traceback.format_exc())
            return

    def tvshow(self, imdb, tvdb, tvshowtitle, localtvshowtitle, aliases, year):
        try:
            return self.getURL(imdb, tvshowtitle, localtvshowtitle, year, "2")
        except Exception:
            _debug("tvshow TRACE:\n%s" % traceback.format_exc())
            return

    def episode(self, url, imdb, tvdb, title, premiered, season, episode):
        try:
            if not url:
                return
            base_series = re.sub(r"/s\d+/e\d+/?$", "", str(url).rstrip("/"))
            return "%s/s%s/e%s" % (base_series, season, episode)
        except Exception:
            _debug("episode TRACE:\n%s" % traceback.format_exc())
            return

    def _get_movie_urls(self, content, site_cookie, page_url):
        movie_urls = _extract_details_links(content)
        _debug("details_links_btn count=%d" % len(movie_urls))
        direct_html = None

        if not movie_urls:
            loader_m = re.search(
                r"<[^>]*\bdata-link-loader\b[^>]*>", content or "", re.S | re.I
            )
            _debug("data-link-loader found=%s" % bool(loader_m))
            if loader_m:
                tag = loader_m.group(0)

                def _attr(name):
                    m = re.search(
                        r'\bdata-%s=[\'"]([^\'"]*)[\'"]' % name, tag, re.I
                    )
                    return m.group(1) if m else ""

                movie_id = _attr("movie-id")
                token = _attr("token")
                csrf = _attr("csrf")
                if movie_id:
                    post_data = {"token": token}
                    for field in ("season", "episode"):
                        val = _attr(field)
                        if val:
                            post_data[field] = val
                    load_url = urljoin(
                        self.base_link, self.load_links_link % (movie_id, csrf)
                    )
                    res = client.request(
                        load_url,
                        post=post_data,
                        cookie=site_cookie,
                        referer=page_url,
                        headers=self._req_headers(_XHR_HEADERS),
                        output="extended",
                        error=True,
                        decode=True,
                        alpn=False,
                        timeout="15",
                    )
                    if res:
                        resp_body, _, _, _, resp_cookie = res
                        try:
                            data = json.loads(resp_body or "")
                        except ValueError:
                            data = {"success": 0}
                        session_cookie = resp_cookie or ""
                        solved_captcha = False
                        req_cookie = site_cookie
                        for attempt in range(3):
                            if not (
                                data.get("captcha") == 1 and data.get("html")
                            ):
                                break
                            if data.get("error"):
                                try:
                                    xbmcgui.Dialog().notification(
                                        "NetMozi",
                                        str(data["error"]),
                                        xbmcgui.NOTIFICATION_ERROR,
                                    )
                                except Exception:
                                    pass
                            req_cookie = _merge_cookies(
                                req_cookie, session_cookie
                            )
                            solved = self._read_captcha_form(
                                data["html"], self.base_link, req_cookie
                            )
                            if not solved:
                                _debug(
                                    "loadLinks captcha cancelled or disabled"
                                )
                                return [], None, req_cookie
                            answer, fields = solved
                            retry_post = dict(post_data)
                            retry_post["captcha"] = answer
                            retry_post["csrf_token"] = fields["csrf_token"]
                            retry_post["captcha_context"] = fields.get(
                                "captcha_context", ""
                            )
                            res = client.request(
                                load_url,
                                post=retry_post,
                                cookie=req_cookie,
                                referer=page_url,
                                headers=self._req_headers(_XHR_HEADERS),
                                output="extended",
                                error=True,
                                decode=True,
                                alpn=False,
                                timeout="15",
                            )
                            if not res:
                                data = {"success": 0}
                                break
                            resp_body, _, _, _, retry_cookie = res
                            try:
                                data = json.loads(resp_body or "")
                            except ValueError:
                                data = {"success": 0}
                            session_cookie = _merge_cookies(
                                session_cookie, retry_cookie or ""
                            )
                            solved_captcha = True

                        site_cookie = _merge_cookies(
                            req_cookie, session_cookie
                        )
                        if data.get("success") == 1:
                            if (
                                solved_captcha
                                and session_cookie
                                and self._is_guest()
                            ):
                                with _SITE_COOKIE_LOCK:
                                    self._guest_session(
                                        _merge_cookies(
                                            self._guest_session(),
                                            session_cookie,
                                        )
                                    )
                            if data.get("linkPayload"):
                                try:
                                    movie_urls = linkpayload.unpack(
                                        data["linkPayload"]["value"], token
                                    )
                                except Exception as exc:
                                    _debug("linkpayload.unpack error: %s" % exc)
                                    movie_urls = []
                            else:
                                html = data.get("html", "")
                                movie_urls = _extract_details_links(html)
                                if (
                                    not movie_urls
                                    and "link-provider-table" in html
                                ):
                                    direct_html = html
                            _debug(
                                "loadLinks movie_urls=%d -> %s"
                                % (len(movie_urls or []), movie_urls)
                            )
                        else:
                            _debug(
                                "loadLinks unsuccessful: %s"
                                % (resp_body or "")[:200]
                            )

        mindjart = (
            [
                u
                for u in movie_urls
                if "/links/vv/" in u or "/mindjart/vv/" in u or "megnezed" in u
            ]
            if movie_urls
            else []
        )
        return (mindjart or movie_urls), direct_html, site_cookie

    def _read_captcha_form(self, content, url, cookie):
        if control.setting("hosts.captcha") != "true":
            _debug("captcha found, de hosts.captcha != true")
            return None
        image = re.search(
            r'<img[^>]*src="([^"]+)"[^>]*data-link-captcha-image', content
        )
        fields = dict(
            re.findall(
                r'<input[^>]*name="([^"]+)"[^>]*value="([^"]*)"', content
            )
        )
        if not image or "csrf_token" not in fields:
            _debug("captcha form parse failed")
            return None
        img_bytes = client.request(
            urljoin(url, client.replaceHTMLCodes(image.group(1))),
            cookie=cookie,
            referer=url,
            headers=self._req_headers(),
            output="bytes",
            error=True,
            alpn=False,
            timeout="15",
        )
        if not img_bytes:
            _debug("captcha image fetch failed")
            return None
        control.makeFile(control.dataPath)
        # Unique filename per attempt so Kodi's texture cache does not show a stale captcha image
        img_path = os.path.join(
            control.dataPath,
            "netmozi_captcha_%d_%d.png"
            % (int(time.time() * 1000), random.randint(0, 9999)),
        )
        try:
            with open(img_path, "wb") as f:
                f.write(img_bytes)
            answer = get_response(img_path)
        finally:
            try:
                if os.path.exists(img_path):
                    os.remove(img_path)
            except Exception:
                pass
        if not answer or not answer.strip():
            _debug("captcha no answer")
            return None
        return answer.strip().upper(), fields

    def _solve_link_captcha(self, content, url, cookie):
        form = re.search(
            r'<form[^>]*data-link-captcha[^>]*data-endpoint="([^"]+)"', content
        )
        if not form:
            _debug("captcha form endpoint parse failed")
            return False, cookie
        solved = self._read_captcha_form(content, url, cookie)
        if not solved:
            return False, cookie
        answer, fields = solved
        post_data = {
            "captcha": answer,
            "csrf_token": fields["csrf_token"],
            "captcha_context": fields.get("captcha_context", ""),
            "token": fields.get("token", ""),
        }
        res = client.request(
            urljoin(url, form.group(1)),
            post=post_data,
            cookie=cookie,
            referer=url,
            headers=self._req_headers(_XHR_HEADERS),
            output="extended",
            error=True,
            decode=True,
            alpn=False,
            timeout="15",
        )
        if not res:
            return False, cookie
        body, _, _, _, resp_cookie = res
        updated_cookie = _merge_cookies(cookie, resp_cookie)
        try:
            ok = json.loads(body).get("success") == 1
            _debug("captcha solve ok=%s" % ok)
            return ok, updated_cookie
        except Exception:
            return False, updated_cookie

    def _get_link_page(
        self, url, cookie="", referer=None, stop_on_external=False
    ):
        ref = referer or (self.base_link + "/")
        current_url = url
        content = ""
        nav_headers = self._req_headers(
            {
                "Accept": (
                    "text/html,application/xhtml+xml,application/xml;q=0.9,"
                    "image/avif,image/webp,*/*;q=0.8"
                ),
                "Upgrade-Insecure-Requests": "1",
                "Sec-Fetch-Dest": "document",
                "Sec-Fetch-Mode": "navigate",
            }
        )
        for attempt in range(3):
            hop_url = current_url
            hop_ref = ref
            for _ in range(5):
                req_hdrs = dict(nav_headers or {})
                try:
                    req_host = (urlsplit(hop_url).hostname or "").lower()
                    ref_host = (urlsplit(hop_ref).hostname or "").lower()
                    req_hdrs["Sec-Fetch-Site"] = (
                        "same-origin" if req_host == ref_host else "cross-site"
                    )
                except Exception:
                    pass
                res = client.request(
                    hop_url,
                    cookie=cookie,
                    referer=hop_ref,
                    headers=req_hdrs,
                    redirect=False,
                    output="extended",
                    error=True,
                    decode=True,
                    alpn=False,
                    timeout="15",
                )
                if not res:
                    _debug("_get_link_page empty res (%s)" % hop_url)
                    return None
                content, code, resp_headers, _, page_cookie = res
                cookie = _merge_cookies(cookie, page_cookie)
                loc = (
                    resp_headers.get("Location") or resp_headers.get("location")
                    if resp_headers
                    else None
                )
                if str(code) in ("301", "302", "303", "307", "308") and loc:
                    hop_ref = hop_url
                    hop_url = urljoin(hop_url, loc.strip())
                    if stop_on_external:
                        next_host = (urlsplit(hop_url).hostname or "").lower()
                        if (
                            next_host
                            and "megnezed.com" not in next_host
                            and "netmozi.com" not in next_host
                        ):
                            return "", cookie, None, [], hop_url
                    continue
                break
            current_url = hop_url
            _debug(
                "_get_link_page try=%d code=%s len=%d url=%s"
                % (attempt + 1, code, len(content or ""), current_url)
            )
            if "data-link-captcha" not in (content or ""):
                content = self._safe_resolve_content(content)
                low = (content or "").lower()
                if "link-provider-table" not in low and (
                    "cf-turnstile" in low
                    or "just a moment" in low
                    or "challenge-platform" in low
                    or "ellenorizd" in low
                    or str(code) in ("403", "429", "503")
                ):
                    snippet = " ".join(
                        re.sub(r"<[^>]+>", " ", content or "").split()
                    )[:140]
                    _warning(
                        "link page blocked (code=%s url=%s msg=%s)"
                        % (code, current_url, snippet)
                    )
                break
            solved, cookie = self._solve_link_captcha(content, current_url, cookie)
            if not solved:
                return None
        else:
            return None

        scope, routes = None, []
        payload = re.search(
            r'<script[^>]*data-link-payload[^>]*data-link-context="([^"]+)"[^>]*>(.*?)</script>',
            content,
            re.S,
        )
        if payload:
            try:
                data = json.loads(payload.group(2))
                scope = data["scope"]
                routes = linkpayload.unpack(data["value"], payload.group(1))
                _debug("payload scope=%s routes=%d" % (scope, len(routes or [])))
            except Exception as exc:
                _debug("payload parse error: %s" % exc)
        return content, cookie, scope, routes, current_url

    def sources(self, url, hostDict, hostprDict):
        sources = []
        try:
            _debug("sources start url=%s" % url)
            if not url:
                return sources

            site_cookie = self._get_site_cookie()
            page_url = urljoin(self.base_link, url)
            url_content = client.request(
                page_url,
                cookie=site_cookie,
                headers=self._req_headers(),
                decode=True,
                alpn=False,
                timeout="15",
            )
            _debug("details len=%d (%s)" % (len(url_content or ""), page_url))
            if not url_content:
                _warning("sources empty page response (%s)" % page_url)
                return sources
            url_content = self._safe_resolve_content(url_content)
            if "regeljbe.png" in url_content:
                _debug("regeljbe.png talalat -> cookie frissites")
                site_cookie = self._get_site_cookie(refresh=True)
                if site_cookie:
                    url_content = client.request(
                        page_url,
                        cookie=site_cookie,
                        headers=self._req_headers(),
                        decode=True,
                        alpn=False,
                        timeout="15",
                    )
                    url_content = self._safe_resolve_content(url_content)
                if not url_content or "regeljbe.png" in url_content:
                    _warning(
                        "regeljbe.png talalat frissites utan is -> nincs beleptetve"
                    )
                    return sources

            movie_urls, direct_html, site_cookie = self._get_movie_urls(
                url_content, site_cookie, page_url
            )
            link_cookie = site_cookie
            if direct_html and not movie_urls:
                movieURL = page_url
                url_content = direct_html
                scope, routes = None, []
            else:
                if not movie_urls:
                    _warning("movie_urls ures (%s)" % page_url)
                    return sources

                movieURL = urljoin(self.base_link, movie_urls[0])
                page = self._get_link_page(
                    movieURL, cookie=site_cookie, referer=page_url
                )
                if not page:
                    _debug("_get_link_page None")
                    return sources
                url_content, page_cookie, scope, routes, movieURL = page
                link_cookie = _merge_cookies(site_cookie, page_cookie)
                _debug("movieURL=%s" % movieURL)

            tables = re.findall(
                r"<table\b[^>]*>.*?</table>", url_content or "", re.S | re.I
            )
            _debug("tables=%d" % len(tables))
            mURL = urlsplit(movieURL)
            base_mindjart = "%s://%s" % (mURL.scheme, mURL.netloc)

            for table_idx, table_html in enumerate(tables):
                # Skip torrent table (e.g. diablo-lang / diablo-name)
                if "diablo-" in table_html and "col-host" not in table_html:
                    _debug("table[%d] skipped (torrent)" % table_idx)
                    continue
                rows = re.findall(r"<tr([^>]*)>(.*?)</tr>", table_html, re.S)
                _debug("table[%d] rows=%d" % (table_idx, len(rows)))
                for row_attrs, row in rows:
                    try:
                        row_clean = (
                            row.replace("\r", "")
                            .replace("\n", "")
                            .replace("</td>", "</td>\n")
                            .replace("\t", "")
                        )
                        cols = re.findall(r"<td.*?>(.*?)</td>", row_clean)
                        if len(cols) < 6:
                            continue

                        if "red_mark.png" in cols[1]:
                            continue

                        host_m = re.search(
                            r'data-link-host="([^"]+)"', row_attrs
                        )
                        host_name = (
                            host_m.group(1).strip()
                            if host_m
                            else re.sub(r"<.*?>", "", cols[5]).strip()
                        )
                        if not host_name:
                            continue

                        valid, host = source_utils.is_host_valid(
                            host_name, hostDict
                        )
                        if not valid and not source_utils.is_streamplay_host(
                            host_name
                        ):
                            continue
                        host = client.replaceHTMLCodes(host or host_name)

                        if "hungary.gif" in cols[0]:
                            info = "szinkron"
                        elif "usa.gif" in cols[0]:
                            info = "külföldi"
                        elif "uk-hu.png" in cols[0]:
                            info = "felirat"
                        else:
                            info = ""

                        qual_text = re.sub(r"<.*?>", "", cols[4]).strip()
                        if "mozis hang" in qual_text.lower():
                            info = "szinkron (mozis hang)"

                        if len(cols) > 7 and "tooltip" in cols[7]:
                            tip_m = re.search(
                                r'title=[\'"]([^\'"]+)[\'"]', cols[7], re.I
                            )
                            if tip_m:
                                info = " ".join(
                                    [info, "(" + tip_m.group(1) + ")"]
                                ).strip()

                        combined_q = " ".join([qual_text, info])
                        is_cam = bool(
                            re.search(
                                r"\b(?:hdcam|hdts|camrip|cam|ts|tc|telesync|telecine)\b",
                                combined_q,
                                re.I,
                            )
                        )
                        if is_cam:
                            quality = "CAM"
                        elif re.search(
                            r"\b(?:4k|2160p?|uhd)\b", combined_q, re.I
                        ):
                            quality = "4K"
                        elif re.search(r"\b1440p?\b", combined_q, re.I):
                            quality = "1440p"
                        elif re.search(r"\b1080p?\b", combined_q, re.I):
                            quality = "1080p"
                        elif re.search(r"\b720p?\b", combined_q, re.I):
                            quality = "720p"
                        elif re.search(
                            r"\b(?:hd|hdrip|brrip|bdrip|web-?dl|bluray)\b",
                            combined_q,
                            re.I,
                        ):
                            quality = "HD"
                        else:
                            quality = "SD"

                        route = (
                            re.search(
                                r'data-link-route="%s:([0-9]+)"'
                                % re.escape(scope),
                                cols[3],
                            )
                            if scope
                            else None
                        )
                        if route:
                            route_idx = int(route.group(1))
                            if not (0 <= route_idx < len(routes)):
                                continue
                            link_href = routes[route_idx]
                        else:
                            href_m = re.search(
                                r'href=[\'"]([^\'"]+)[\'"]', cols[3]
                            )
                            if not href_m:
                                continue
                            link_href = href_m.group(1)

                        src = urljoin(base_mindjart, link_href)
                        sources.append(
                            {
                                "source": host,
                                "quality": quality,
                                "language": "hu",
                                "info": info,
                                "url": {
                                    "url": src,
                                    "referer": movieURL,
                                    "cookie": link_cookie,
                                    "ua": self._active_ua(),
                                },
                                "direct": False,
                                "debridonly": False,
                            }
                        )
                    except Exception:
                        continue
            _debug("sources found=%d" % len(sources))
            return sources
        except Exception:
            _debug("sources TRACE:\n%s" % traceback.format_exc())
            return sources

    def resolve(self, url):
        prev_session_ua = self._session_ua
        try:
            site_cookie = self._get_site_cookie()
            if isinstance(url, dict):
                cookies = _merge_cookies(site_cookie, url.get("cookie"))
                target = url.get("url")
                referer = url.get("referer")
                if url.get("ua"):
                    self._session_ua = url.get("ua")
            else:
                cookies = site_cookie
                target = url
                referer = None

            if not target:
                return

            _debug("resolve target=%s" % target)
            page = self._get_link_page(
                target, cookie=cookies, referer=referer, stop_on_external=True
            )
            if not page:
                _debug("resolve: _get_link_page returned None for %s" % target)
                return
            url_content, cookies, _, _, final_url = page
            _debug("resolve final_url=%s" % final_url)
            if final_url and (
                "megnezed.com" in final_url or "mindjart.megnezed" in final_url
            ):
                matches = re.search(
                    r'function\s+counter.*?var\s+link[^=]*=\s*["\']([^"\']+)["\']',
                    url_content or "",
                    re.S,
                )
                if matches:
                    raw_b64 = matches.group(1).strip()
                    try:
                        pad = (-len(raw_b64)) % 4
                        decoded = (
                            b64decode(raw_b64 + ("=" * pad))
                            .decode("utf-8", errors="ignore")
                            .strip()
                        )
                        if decoded.startswith("//"):
                            decoded = "https:" + decoded
                        final_url = (
                            decoded
                            if decoded.startswith(("http://", "https://"))
                            else urljoin(final_url, decoded)
                        )
                    except Exception:
                        final_url = urljoin(final_url, raw_b64)
                    _debug("resolve b64=%s" % final_url)
                else:
                    data = re.search(
                        r'<iframe[^>]*src=[\'"]([^\'"]+)[\'"]',
                        url_content or "",
                        re.IGNORECASE,
                    )
                    if data:
                        iframe_src = client.replaceHTMLCodes(
                            data.group(1)
                        ).strip()
                        if iframe_src.startswith("//"):
                            iframe_src = "https:" + iframe_src
                        final_url = urljoin(final_url, iframe_src)
                        _debug("resolve iframe=%s" % final_url)
                    else:
                        _debug("resolve: cannot find iframe in %s" % final_url)
                        return
            return source_utils.resolve_streamplay(final_url)
        except Exception:
            _debug("resolve TRACE:\n%s" % traceback.format_exc())
            return
        finally:
            self._session_ua = prev_session_ua

    def getNetmoziCookie(self, mode="user", username=None, pw_hash=None):
        user = username if username is not None else self.username
        if user and self.password:
            login_url = "%s%s" % (self.base_link, self.login_link)
            page = client.request(
                login_url,
                headers=self._req_headers(),
                output="extended",
                error=True,
                decode=True,
                alpn=False,
                timeout="15",
            )
            if not page:
                _warning(
                    "password login stopped: login page request returned no response"
                )
                return None
            content, _, _, _, cookies = page
            action = re.search(
                r'<form[^>]*action="(/login/do[^"]*)"', content or ""
            )
            post_url = urljoin(
                self.base_link, action.group(1) if action else "/login/do"
            )
            session_cookie_count = sum(
                1 for item in (cookies or "").split(";") if "=" in item
            )
            _debug(
                "password login form: http=%s action=%s session_cookies=%s"
                % (page[1], urlsplit(post_url).path, session_cookie_count)
            )
            res = client.request(
                post_url,
                post={"username": user, "password": self.password},
                cookie=cookies,
                referer=login_url,
                headers=self._req_headers(),
                output="extended",
                error=True,
                decode=True,
                alpn=False,
                timeout="15",
            )
            if res:
                cookies = _merge_cookies(cookies, res[4])
                home = client.request(
                    self.base_link,
                    cookie=cookies,
                    headers=self._req_headers(),
                    decode=True,
                    alpn=False,
                    timeout="15",
                )
                if home and "logout" in home:
                    _debug("NetMozi login ok")
                    return cookies
                response = res[0] or ""
                if isinstance(response, bytes):
                    response = response.decode("utf-8", "replace")
                response_lower = response.lower()
                cloudflare_challenge = any(
                    marker in response_lower
                    for marker in ("just a moment", "cf-chl-", "cloudflare")
                )
                _warning(
                    "password login rejected: post_http=%s response_chars=%s "
                    "session_cookies=%s session_authenticated=%s "
                    "response_has_recaptcha=%s response_has_cloudflare_challenge=%s"
                    % (
                        res[1],
                        len(response),
                        session_cookie_count,
                        bool(home and "logout" in home),
                        "recaptcha" in response_lower,
                        cloudflare_challenge,
                    )
                )
            else:
                _warning("password login stopped: login POST returned no response")
            return None
        return ""

    def getNetmoziTvCookie(self, mode="tvcode", tv_device=None):
        """Use NetMozi's device-code flow so login does not depend on browser CAPTCHA."""
        tv_device = (
            tv_device or control.setting("netmozi.tvdevice") or "Kodi (Smart TV)"
        )
        tv_agent = _TV_USER_AGENTS.get(
            tv_device, _TV_USER_AGENTS["Kodi (Smart TV)"]
        )
        login_url = urljoin(self.base_link, "/login/tv")
        page = client.request(
            login_url,
            output="extended",
            error=True,
            decode=True,
            alpn=False,
            headers={"User-Agent": tv_agent},
            timeout="15",
        )
        if not page:
            _warning("TV login page unreachable")
            return ""

        content = page[0] or ""
        csrf = re.search(r'data-tv-login[^>]*data-csrf="([^"]+)"', content)
        if not csrf:
            _warning("TV login page did not contain the expected CSRF token")
            return ""

        cookies = page[4]
        headers = dict(_XHR_HEADERS, **{"User-Agent": tv_agent})
        tv_token = csrf.group(1)
        start_url = urljoin(self.base_link, "/login/tvStart" + tv_token)
        start = client.request(
            start_url,
            post=b"",
            cookie=cookies,
            referer=login_url,
            headers=headers,
            output="extended",
            error=True,
            decode=True,
            alpn=False,
            timeout="15",
        )
        try:
            data = json.loads(start[0]) if start else {}
        except (TypeError, ValueError):
            data = {}
        if (
            not isinstance(data, dict)
            or data.get("success") != 1
            or not data.get("code")
        ):
            reason = data.get("error") if isinstance(data, dict) else None
            _warning(
                "TV login code request failed: %s"
                % (reason or "invalid response")
            )
            return ""

        cookies = _merge_cookies(cookies, start[4])
        try:
            interval = max(1, min(int(data.get("interval", 4)), 30))
            expires_in = max(1, min(int(data.get("expires_in", 600)), 1800))
        except (TypeError, ValueError):
            interval, expires_in = 4, 600
        deadline = time.time() + expires_in
        message = (
            "Nyisd meg a netmozi.com/login/tv oldalt egy böngészőben, "
            "jelentkezz be, majd hagyd jóvá ezt a kódot:\n[B]%s[/B]"
            % data["code"]
        )
        progress = xbmcgui.DialogProgress()
        progress.create("NetMozi – belépés TV-kóddal", message)
        status = "pending"
        result = {}
        try:
            while time.time() < deadline:
                percent = int(100 * (deadline - time.time()) / expires_in)
                progress.update(max(0, min(100, 100 - percent)), message)
                for _ in range(interval * 2):
                    if progress.iscanceled():
                        status = "cancelled"
                        break
                    xbmc.sleep(500)
                if status == "cancelled":
                    break

                poll_url = urljoin(self.base_link, "/login/tvPoll" + tv_token)
                poll = client.request(
                    poll_url,
                    post=b"",
                    cookie=cookies,
                    referer=login_url,
                    headers=headers,
                    output="extended",
                    error=True,
                    decode=True,
                    alpn=False,
                    timeout="15",
                )
                try:
                    result = json.loads(poll[0]) if poll else {}
                except (TypeError, ValueError):
                    result = {}
                if not isinstance(result, dict):
                    result = {}
                status = result.get("status", "pending")
                if status == "approved":
                    cookies = _merge_cookies(cookies, poll[4])
                    break
                if status in ("expired", "limit"):
                    break
        finally:
            progress.close()

        if status != "approved":
            _debug("TV login ended: %s" % status)
            if status in ("expired", "limit"):
                xbmcgui.Dialog().ok(
                    "NetMozi",
                    result.get("message")
                    or "A TV-belépési kód lejárt; indítsd újra a belépést.",
                )
            return ""

        home = client.request(
            self.base_link,
            cookie=cookies,
            decode=True,
            alpn=False,
            timeout="15",
        )
        if home and "logout" in home:
            _debug("TV login ok")
            cache.set(self._tv_agent_cache_key, "", tv_device)
            self._session_ua = ""
            return cookies

        home = client.request(
            self.base_link,
            cookie=cookies,
            headers={"User-Agent": tv_agent},
            decode=True,
            alpn=False,
            timeout="15",
        )
        tv_ok = bool(home and "logout" in home)
        if tv_ok:
            _debug("TV login ok (with tv_agent)")
            cache.set(self._tv_agent_cache_key, tv_agent, tv_device)
            self._session_ua = tv_agent
            return cookies

        _warning("TV login approved but session validation failed (tv_agent=False)")
        xbmcgui.Dialog().ok(
            "NetMozi",
            "A jóváhagyás sikerült, de a Kodi-munkamenet nem lett bejelentkezve. Nézd meg a kodi.log fájlt.",
        )
        return ""
