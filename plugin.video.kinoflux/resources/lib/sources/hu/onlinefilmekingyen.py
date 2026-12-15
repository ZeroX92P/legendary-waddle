# -*- coding: utf-8 -*-

import json
import re
import threading
import time
import traceback
from base64 import b64decode
from urllib.parse import quote, quote_plus, urljoin, urlsplit

from resources.lib.modules import cleantitle, client, log_utils, source_utils

_RE_TAGS = re.compile(r"<[^>]+>")
_RE_QUALITY_4K = re.compile(r"\b(?:4k|uhd|2160p?)\b", re.I)
_RE_QUALITY_1080 = re.compile(r"\b(?:fhd|1080p?)\b", re.I)
_RE_QUALITY_CAM = re.compile(r"\b(?:hdcam|hdts|cam|ts)\b", re.I)
_RE_QUALITY_720 = re.compile(r"\b(?:720p?|hd)\b", re.I)

_WLV_LOCK = threading.Lock()
_WLV_STATE = {"cookie": "", "ua": "", "expires": 0.0}
_DEFAULT_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/159.0.0.0 Safari/537.36"
)


def _merge_cookies(*cookie_strings):
    merged = {}
    for cs in cookie_strings:
        for item in (cs or "").split(";"):
            if "=" in item:
                name, value = item.strip().split("=", 1)
                merged[name.strip()] = value.strip()
    return "; ".join("%s=%s" % kv for kv in merged.items())


def _strip_html(text):
    if not text:
        return ""
    return " ".join(client.replaceHTMLCodes(_RE_TAGS.sub(" ", text)).split())


def _detect_quality(badge_text):
    if not badge_text:
        return "SD"
    if _RE_QUALITY_4K.search(badge_text):
        return "4K"
    if _RE_QUALITY_1080.search(badge_text):
        return "1080p"
    if _RE_QUALITY_CAM.search(badge_text):
        return "CAM"
    if _RE_QUALITY_720.search(badge_text):
        return "720p"
    return "SD"


class source:
    def __init__(self):
        self.priority = 1
        self.language = ["hu"]
        self.domains = ["onlinefilmekingyen1.com"]
        self.base_link = "https://www.onlinefilmekingyen1.com"
        self.search_link = "/wp-json/dbmovies/v1/search?keyword=%s"
        self.go_link = "/wp-json/dbmovies/v1/sources/go/%s"
        self.ajax_link = "/wp-admin/admin-ajax.php"

    def _get_wlv_session(self, referer, force_refresh=False):
        now = time.monotonic()
        with _WLV_LOCK:
            if (
                not force_refresh
                and _WLV_STATE["cookie"]
                and now < _WLV_STATE["expires"]
            ):
                return _WLV_STATE["cookie"], _WLV_STATE["ua"]

            ua = _DEFAULT_UA
            ajax_url = urljoin(self.base_link, self.ajax_link)
            res = client.request(
                ajax_url,
                post={"action": "wlv_ses"},
                referer=referer,
                headers={
                    "User-Agent": ua,
                    "Origin": self.base_link,
                    "Accept": "*/*",
                },
                output="extended",
                error=True,
                decode=True,
                timeout="15",
            )
            cookie = res[4] if res and len(res) > 4 and res[4] else ""
            if "wlv_ses=" in cookie:
                _WLV_STATE["cookie"] = cookie
                _WLV_STATE["ua"] = ua
                _WLV_STATE["expires"] = time.monotonic() + 3600.0
            return cookie, ua

    def _resolve_wlv_boot(self, body, go_url, cookie, ua):
        m_id = re.search(
            r"fd\.append\(\s*['\"]id['\"]\s*,\s*['\"]([^'\"]+)['\"]\s*\)", body
        )
        m_sig = re.search(
            r"fd\.append\(\s*['\"]sig['\"]\s*,\s*['\"]([^'\"]+)['\"]\s*\)", body
        )
        m_key = re.search(r"var\s+k\s*=\s*['\"]([^'\"]+)['\"]", body)
        if not (m_id and m_sig and m_key):
            return None

        m_action = re.search(
            r"fd\.append\(\s*['\"]action['\"]\s*,\s*['\"]([^'\"]+)['\"]\s*\)",
            body,
        )
        action_name = m_action.group(1) if m_action else "wlv_resolve"

        m_fetch = re.search(
            r"fetch\(\s*['\"]([^'\"]*admin-ajax\.php[^'\"]*)['\"]", body
        )
        ajax_url = (
            m_fetch.group(1).replace("\\/", "/")
            if m_fetch
            else urljoin(self.base_link, self.ajax_link)
        )
        ajax_url = urljoin(self.base_link, ajax_url)

        resp = client.request(
            ajax_url,
            post={
                "action": action_name,
                "id": m_id.group(1),
                "sig": m_sig.group(1),
            },
            cookie=cookie,
            referer=go_url,
            headers={
                "User-Agent": ua,
                "Origin": self.base_link,
                "Accept": "application/json, text/plain, */*",
            },
            error=True,
            decode=True,
            timeout="15",
        )
        if not resp:
            return None
        try:
            payload = json.loads(resp)
        except Exception:
            return None
        if not isinstance(payload, dict) or not payload.get("success"):
            return None
        enc_b64 = (payload.get("data") or {}).get("p")
        if not enc_b64:
            return None

        key = m_key.group(1)
        raw = b64decode(enc_b64)
        decoded = "".join(
            chr(b ^ ord(key[i % len(key)])) for i, b in enumerate(raw)
        ).strip()
        if decoded.startswith("//"):
            decoded = "https:" + decoded
        if decoded.startswith("http"):
            return decoded
        return None

    def movie(self, imdb, title, localtitle, aliases, year):
        try:
            raw_titles = [t for t in (localtitle, title) if t and str(t).strip()]
            clean_targets = set()
            for t in raw_titles:
                ct = cleantitle.get(t)
                if ct:
                    clean_targets.add(ct)
            if not clean_targets:
                return

            target_year = None
            if year:
                try:
                    target_year = int(str(year)[:4])
                except (TypeError, ValueError):
                    target_year = None

            searched = set()
            fallback_url = None

            for sTitle in raw_titles:
                query = cleantitle.query(sTitle)
                if not query:
                    continue
                q_key = query.strip().lower()
                if not q_key or q_key in searched:
                    continue
                searched.add(q_key)

                resp = client.request(
                    urljoin(self.base_link, self.search_link % quote_plus(query)),
                    referer=self.base_link + "/",
                    decode=True,
                    timeout="15",
                )
                if not resp:
                    continue
                try:
                    data = json.loads(resp)
                except Exception:
                    continue
                if not isinstance(data, dict) or not data.get("success"):
                    continue

                posts = data.get("posts") or {}
                if isinstance(posts, list):
                    items = posts
                elif isinstance(posts, dict):
                    items = list(posts.values())
                else:
                    continue

                for post in items:
                    if not isinstance(post, dict):
                        continue
                    if post.get("type") != "dbmvs-movies":
                        continue
                    post_title = client.replaceHTMLCodes(post.get("title") or "")
                    clean_post = cleantitle.get(post_title)
                    if not clean_post:
                        continue

                    post_year_str = str(post.get("date") or "")[:4]
                    post_year = (
                        int(post_year_str)
                        if (post_year_str.isascii() and post_year_str.isdigit())
                        else None
                    )
                    if target_year and post_year and abs(target_year - post_year) > 1:
                        continue

                    permalink = post.get("permalink")
                    if not permalink:
                        continue
                    full_permalink = urljoin(self.base_link, str(permalink).strip())

                    if clean_post in clean_targets:
                        return full_permalink

                    if fallback_url is None and any(
                        (ct in clean_post)
                        or (len(clean_post) >= 3 and clean_post in ct)
                        for ct in clean_targets
                    ):
                        fallback_url = full_permalink

            return fallback_url
        except Exception:
            log_utils.log(
                ">>>> %s TRACE <<<<\n%s"
                % (
                    __file__.replace("\\", "/").rsplit("/", 1)[-1].split(".")[0],
                    traceback.format_exc(),
                ),
                log_utils.LOGDEBUG,
            )
        return

    def sources(self, url, hostDict, hostprDict):
        sources = []
        try:
            if not url:
                return sources
            res = client.request(
                url, output="extended", error=True, decode=True, timeout="15"
            )
            if not res:
                return sources
            url_content, _, _, _, page_cookie = res
            if not url_content:
                return sources

            items = re.findall(
                r'<a([^>]*class="[^"]*esd-item[^"]*"[^>]*)>(.*?)</a>',
                url_content,
                re.S,
            )
            for attrs, inner in items:
                hash_match = re.search(r'data-hash="([^"]+)"', attrs)
                if not hash_match:
                    continue
                data_hash = hash_match.group(1).strip()
                if not data_hash:
                    continue

                server_raw = client.parseDOM(
                    inner, "span", attrs={"class": "esd-item-server"}
                )
                server = _strip_html(server_raw[0]) if server_raw else ""
                if not server:
                    continue

                valid, host = False, ""
                tokens = [
                    tok.strip("()[]{}.,;:-")
                    for tok in server.split()
                    if tok.strip("()[]{}.,;:-")
                ]
                for tok in tokens:
                    valid, host = source_utils.is_host_valid(tok, hostDict)
                    if valid:
                        break
                if not valid:
                    continue
                host = client.replaceHTMLCodes(host)

                lang_dom = client.parseDOM(
                    inner, "span", attrs={"class": "esd-item-language"}
                )
                lang_raw = _strip_html(lang_dom[0]).lower() if lang_dom else ""
                if "felirat" in lang_raw:
                    info = "felirat"
                elif "magyar" in lang_raw or "szinkron" in lang_raw:
                    info = "szinkron"
                else:
                    info = lang_raw

                badge = client.parseDOM(
                    inner, "span", attrs={"class": "esd-item-badge"}
                )
                badge_text = _strip_html(badge[0]).lower() if badge else ""
                quality = _detect_quality(badge_text)

                go_url = urljoin(
                    self.base_link, self.go_link % quote(data_hash, safe="")
                )
                sources.append(
                    {
                        "source": host,
                        "quality": quality,
                        "language": "hu",
                        "info": info,
                        "url": {
                            "url": go_url,
                            "referer": url,
                            "cookie": page_cookie or "",
                        },
                        "direct": False,
                        "debridonly": False,
                    }
                )
        except Exception:
            log_utils.log(
                ">>>> %s TRACE <<<<\n%s"
                % (
                    __file__.replace("\\", "/").rsplit("/", 1)[-1].split(".")[0],
                    traceback.format_exc(),
                ),
                log_utils.LOGDEBUG,
            )
        return sources

    def resolve(self, url):
        try:
            if not url:
                return None
            if isinstance(url, dict):
                go_url = url.get("url")
                referer = url.get("referer") or (self.base_link + "/")
                cookie = url.get("cookie") or None
            elif isinstance(url, (list, tuple)):
                go_url = url[0] if len(url) > 0 else None
                referer = url[1] if len(url) > 1 and url[1] else (self.base_link + "/")
                cookie = url[2] if len(url) > 2 else None
            else:
                go_url = url
                referer = self.base_link + "/"
                cookie = None

            if not go_url:
                return None

            wlv_cookie, ua = self._get_wlv_session(referer)
            merged_cookie = _merge_cookies(cookie, wlv_cookie)
            req_headers = {
                "User-Agent": ua,
                "Referer": referer,
                "Accept": (
                    "text/html,application/xhtml+xml,application/xml;q=0.9,"
                    "image/avif,image/webp,*/*;q=0.8"
                ),
                "Upgrade-Insecure-Requests": "1",
                "Sec-Fetch-Dest": "iframe",
                "Sec-Fetch-Mode": "navigate",
                "Sec-Fetch-Site": "same-origin",
            }
            res = client.request(
                go_url,
                headers=req_headers,
                referer=referer,
                cookie=merged_cookie or None,
                redirect=False,
                output="extended",
                error=True,
                decode=True,
                timeout="15",
            )
            if res and str(res[1]) == "403":
                wlv_cookie, ua = self._get_wlv_session(referer, force_refresh=True)
                merged_cookie = _merge_cookies(cookie, wlv_cookie)
                req_headers["User-Agent"] = ua
                res = client.request(
                    go_url,
                    headers=req_headers,
                    referer=referer,
                    cookie=merged_cookie or None,
                    redirect=False,
                    output="extended",
                    error=True,
                    decode=True,
                    timeout="15",
                )
            if not res:
                log_utils.log(
                    "onlinefilmekingyen: no response for %s" % go_url,
                    log_utils.LOGWARNING,
                )
                return None

            body, status_code, resp_headers, _, go_cookie = res
            active_cookie = _merge_cookies(merged_cookie, go_cookie)
            resolved = None

            if str(status_code) in ("301", "302", "303", "307", "308") and resp_headers:
                loc = resp_headers.get("Location") or resp_headers.get("location")
                if loc:
                    resolved = urljoin(go_url, loc.strip())
            elif body and str(status_code).startswith("2"):
                iframes = client.parseDOM(body, "iframe", ret="src")
                if not iframes:
                    m = re.search(
                        r'<iframe[^>]+src=[\'"]([^\'"]+)[\'"]',
                        body,
                        re.I,
                    )
                    if m:
                        iframes = [m.group(1)]
                if iframes:
                    iframe_src = client.replaceHTMLCodes(iframes[0]).strip()
                    if iframe_src.startswith("//"):
                        iframe_src = "https:" + iframe_src
                    resolved = urljoin(go_url, iframe_src)
                else:
                    resolved = self._resolve_wlv_boot(body, go_url, active_cookie, ua)

            if not resolved or "/wp-json/dbmovies/v1/sources/go/" in resolved:
                snippet = _strip_html(body or "")[:120]
                log_utils.log(
                    "onlinefilmekingyen: failed to resolve %s (status=%s, referer=%s, msg=%s)"
                    % (go_url, status_code, referer, snippet),
                    log_utils.LOGWARNING,
                )
                return None

            try:
                scheme = urlsplit(resolved).scheme.lower()
                if scheme not in ("http", "https"):
                    return None
            except ValueError:
                return None

            return source_utils.resolve_streamplay(resolved)
        except Exception:
            return None
