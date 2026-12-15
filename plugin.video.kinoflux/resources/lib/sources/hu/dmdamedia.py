# -*- coding: utf-8 -*-

import hashlib
import re
import traceback
from urllib.parse import urljoin

from resources.lib.modules import (
    cache,
    cleantitle,
    client,
    control,
    dom_parser,
    log_utils,
    source_utils,
)

_RE_TAGS = re.compile(r"<[^>]+>")
_RE_IMDB = re.compile(r"imdb\.com/title/(tt\d+)", re.I)
_MAX_DETAIL_FETCHES = 8


def _strip_html(text):
    if not text:
        return ""
    return " ".join(client.replaceHTMLCodes(_RE_TAGS.sub(" ", text)).split())


class source:
    def __init__(self):
        self.priority = 1
        self.language = ["hu"]
        self.domains = ["dmdamedia.hu"]
        self.base_link = "https://dmdamedia.hu"
        self.login_link = "/login"
        self.favorites_link = "/kedvencek"
        self.username = control.setting("dmdamedia.user")
        self.password = control.setting("dmdamedia.pass")

    def _get_login_cookie(self):
        if not (self.username and self.password):
            return ""
        pw_hash = hashlib.sha256(self.password.encode("utf-8")).hexdigest()[:16]
        return cache.get(self.getDmdamediaCookie, 24, self.username, pw_hash) or ""

    def getURL(self, imdb, title, localtitle, searchType):
        try:
            raw_titles = [t for t in (localtitle, title) if t and str(t).strip()]
            if not raw_titles:
                return

            clean_targets = set()
            for t in raw_titles:
                ct = cleantitle.get(t)
                if ct:
                    clean_targets.add(ct)

            seen_queries = set()
            seen_urls = set()
            candidates = []

            for raw_t in raw_titles:
                s_title = cleantitle.query(raw_t)
                if not s_title:
                    continue
                q_key = s_title.strip().lower()
                if not q_key or q_key in seen_queries:
                    continue
                seen_queries.add(q_key)

                url_content = client.request(
                    "%s/search" % self.base_link,
                    post={"search": s_title},
                    decode=True,
                    timeout="15",
                )
                if not url_content:
                    continue

                centers = client.parseDOM(
                    url_content, "div", attrs={"class": "center"}
                )
                if not centers:
                    continue
                grids = client.parseDOM(
                    centers[0], "div", attrs={"class": "movie-grid"}
                )
                if not grids:
                    continue

                clean_s = cleantitle.get(s_title) or ""
                all_targets = clean_targets | ({clean_s} if clean_s else set())
                if not all_targets:
                    continue

                anchors = dom_parser.parse_dom(grids[0], "a", req="href")
                for anchor in anchors:
                    href = client.replaceHTMLCodes(anchor.attrs.get("href", ""))
                    content = anchor.content
                    if not href:
                        continue
                    if 'badge-type">%s</div>' % searchType not in content:
                        continue

                    infos = client.parseDOM(
                        content, "div", attrs={"class": "card-info"}
                    )
                    if not infos:
                        continue
                    titles_h3 = client.parseDOM(
                        infos[0], "h3", attrs={"class": "card-title"}
                    )
                    if not titles_h3:
                        continue
                    _title = _strip_html(titles_h3[0])
                    clean_item = cleantitle.get(_title) or ""
                    if not clean_item:
                        continue

                    is_exact = clean_item in all_targets
                    is_match = is_exact or any(
                        (t in clean_item)
                        or (len(clean_item) >= 3 and clean_item in t)
                        for t in all_targets
                    )
                    if not is_match:
                        continue

                    full_url = urljoin(self.base_link, href)
                    if full_url in seen_urls:
                        continue
                    seen_urls.add(full_url)
                    candidates.append((0 if is_exact else 1, full_url))

            candidates.sort(key=lambda x: x[0])

            for _, cand_url in candidates[:_MAX_DETAIL_FETCHES]:
                try:
                    detail_html = client.request(
                        cand_url, decode=True, timeout="15"
                    )
                    if not detail_html:
                        continue
                    hero_info = client.parseDOM(
                        detail_html, "div", attrs={"class": "hero-info"}
                    )
                    if not hero_info:
                        continue
                    meta = client.parseDOM(
                        hero_info[0], "div", attrs={"class": "hero-meta"}
                    )
                    if not meta:
                        continue
                    localimdb = client.parseDOM(
                        meta[0], "a", attrs={"class": "imdb-link"}, ret="href"
                    )
                    if not localimdb:
                        continue
                    imdb_match = _RE_IMDB.search(
                        client.replaceHTMLCodes(localimdb[0])
                    )
                    if (
                        imdb_match
                        and imdb
                        and imdb_match.group(1).lower() == str(imdb).lower()
                    ):
                        return cand_url
                except Exception:
                    continue
            return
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

    def movie(self, imdb, title, localtitle, aliases, year):
        return self.getURL(imdb, title, localtitle, "Film")

    def tvshow(self, imdb, tvdb, tvshowtitle, localtvshowtitle, aliases, year):
        return self.getURL(imdb, tvshowtitle, localtvshowtitle, "Sorozat")

    def episode(self, url, imdb, tvdb, title, premiered, season, episode):
        try:
            if not url:
                return
            return "%s/%s.evad/%s.resz" % (url.rstrip("/"), season, episode)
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

            loginCookie = self._get_login_cookie()
            url_content = client.request(
                url,
                cookie=loginCookie or None,
                decode=True,
                timeout="15",
            )
            if not url_content:
                return sources

            providerList = client.parseDOM(
                url_content, "div", attrs={"class": "provider-list"}
            )
            if not providerList:
                return sources

            anchors = dom_parser.parse_dom(
                providerList[0],
                "a",
                attrs={"class": re.compile(r".*provider-btn.*", re.I)},
                req="href",
            )
            seen_urls = set()
            for anchor in anchors:
                href = client.replaceHTMLCodes(anchor.attrs.get("href", ""))
                provider = _strip_html(anchor.content)
                if not href or not provider:
                    continue
                upper_prov = provider.upper()
                if "BEKÜLDÉS" in upper_prov or "EGYÉB" in upper_prov:
                    continue

                valid, host = False, ""
                tokens = [
                    tok.strip("()[]{}.,;:-")
                    for tok in provider.split()
                    if tok.strip("()[]{}.,;:-")
                ]
                for tok in tokens:
                    valid, host = source_utils.is_host_valid(tok, hostDict)
                    if valid:
                        break
                if not valid:
                    continue

                host = client.replaceHTMLCodes(host)
                srcurl = urljoin(url, href)
                if srcurl in seen_urls:
                    continue
                seen_urls.add(srcurl)

                sources.append(
                    {
                        "source": host,
                        "quality": "SD",
                        "language": "hu",
                        "info": "",
                        "url": srcurl,
                        "direct": False,
                        "debridonly": False,
                    }
                )
            return sources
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
            loginCookie = self._get_login_cookie()
            url_content = client.request(
                url,
                cookie=loginCookie or None,
                decode=True,
                timeout="15",
            )
            if not url_content:
                return None
            iframes = client.parseDOM(url_content, "iframe", ret="src")
            if not iframes:
                return None
            srcurl = client.replaceHTMLCodes(iframes[0])
            if not srcurl:
                return None
            if srcurl.startswith("/player"):
                resolved = client.request(
                    urljoin(self.base_link, srcurl),
                    cookie=loginCookie or None,
                    output="geturl",
                    timeout="15",
                )
                if not resolved:
                    return None
                srcurl = client.replaceHTMLCodes(resolved)
            else:
                srcurl = urljoin(url, srcurl)
            srcurl = source_utils.resolve_streamplay(srcurl)
            if not srcurl:
                return None
            if any(
                x in srcurl.lower()
                for x in ("streamwish", "filemoon", "embedwish")
            ):
                srcurl = "%s$$%s" % (srcurl, url)
            return srcurl
        except Exception:
            log_utils.log(
                ">>>> %s TRACE <<<<\n%s"
                % (
                    __file__.replace("\\", "/").rsplit("/", 1)[-1].split(".")[0],
                    traceback.format_exc(),
                ),
                log_utils.LOGDEBUG,
            )
            return None

    def getDmdamediaCookie(self, username="", pw_hash=""):
        try:
            if self.username and self.password:
                login_cookie = client.request(
                    "%s%s" % (self.base_link, self.login_link),
                    post={
                        "felhasznalonev": self.username,
                        "jelszo": self.password,
                        "submit": "",
                    },
                    output="cookie",
                    timeout="15",
                )
                if login_cookie:
                    url_content = client.request(
                        "%s%s" % (self.base_link, self.favorites_link),
                        cookie=login_cookie,
                        decode=True,
                        timeout="15",
                    )
                    if url_content and "Kijelentkez" in url_content:
                        return login_cookie
        except Exception:
            log_utils.log(
                ">>>> %s TRACE <<<<\n%s"
                % (
                    __file__.replace("\\", "/").rsplit("/", 1)[-1].split(".")[0],
                    traceback.format_exc(),
                ),
                log_utils.LOGDEBUG,
            )
        return ""
