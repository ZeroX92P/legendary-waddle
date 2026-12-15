# -*- coding: utf-8 -*-

import re
import traceback
from json import loads
from urllib.parse import urljoin

from resources.lib.modules import (
    cache,
    cleantitle,
    client,
    dom_parser,
    log_utils,
    source_utils,
)

_RE_IMDB = re.compile(r"(?:https?://)?(?:www\.)?imdb\.com/title/(tt\d+)", re.I)


class source:
    def __init__(self):
        self.priority = 1
        self.language = ["hu"]
        self.domains = ["sorozatok.net"]
        self.base_link = "https://sorozatok.net"
        self.search_json_link = "/api/search.json?v=1733742000"

    def tvshow(self, imdb, tvdb, tvshowtitle, localtvshowtitle, aliases, year):
        try:
            search_json = cache.get(self.getSearchJsonSnet, 1)
            if not search_json or not isinstance(search_json, list):
                return

            clean_show_title = cleantitle.get(tvshowtitle) or ""
            clean_localshow_title = cleantitle.get(localtvshowtitle) or ""
            targets = {t for t in (clean_show_title, clean_localshow_title) if t}
            if not targets:
                return

            matched_item = None
            for item in search_json:
                if not isinstance(item, dict) or not item.get("url"):
                    continue
                cat_name = cleantitle.get(item.get("cat_name")) or ""
                cat_eng_name = cleantitle.get(item.get("cat_eng")) or ""
                if (cat_name and cat_name in targets) or (
                    cat_eng_name and cat_eng_name in targets
                ):
                    matched_item = item
                    break

            if matched_item is None:
                best_ratio = 0.0
                for item in search_json:
                    if not isinstance(item, dict) or not item.get("url"):
                        continue
                    cat_name = cleantitle.get(item.get("cat_name")) or ""
                    cat_eng_name = cleantitle.get(item.get("cat_eng")) or ""
                    for cand in (cat_name, cat_eng_name):
                        if len(cand) < 4:
                            continue
                        for target in targets:
                            if len(target) < 4:
                                continue
                            if cand in target or target in cand:
                                ratio = float(min(len(cand), len(target))) / max(
                                    len(cand), len(target)
                                )
                                if ratio >= 0.6 and ratio > best_ratio:
                                    best_ratio = ratio
                                    matched_item = item

            if not matched_item:
                return
            rel_url = str(matched_item.get("url") or "").strip().lstrip("/")
            if not rel_url:
                return
            return "%s/%s-online" % (self.base_link, rel_url)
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

    def episode(self, url, imdb, tvdb, title, premiered, season, episode):
        try:
            if not url:
                return
            url_content = client.request(url, decode=True, timeout="15")
            if not url_content:
                return

            imdb_match = _RE_IMDB.search(url_content)
            if (
                imdb_match
                and imdb
                and imdb_match.group(1).lower() != str(imdb).lower()
            ):
                return

            s_num = int(season)
            e_num = int(episode)
            ep_pattern = re.compile(
                r"(?<!\d)%d\.\s*[eé]vad\s+%d\.\s*(?:epiz[oó]d|r[eé]sz)\b"
                % (s_num, e_num),
                re.I,
            )

            matched_href = None
            fallback_href = None
            for anchor in dom_parser.parse_dom(url_content, "a", req="href"):
                a_title = client.replaceHTMLCodes(anchor.attrs.get("title", ""))
                if not a_title or not ep_pattern.search(a_title):
                    continue
                href_val = client.replaceHTMLCodes(anchor.attrs.get("href", ""))
                if not href_val:
                    continue
                a_class = anchor.attrs.get("class", "").lower()
                if "clip-link" in a_class:
                    matched_href = href_val
                    break
                if fallback_href is None:
                    fallback_href = href_val

            href = matched_href or fallback_href
            if not href:
                return
            return urljoin(self.base_link, href)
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
            url_content = client.request(url, decode=True, timeout="15")
            if not url_content:
                return sources

            iframes = dom_parser.parse_dom(
                url_content, "iframe", attrs={"class": "video-player"}, req="src"
            )
            if not iframes:
                return sources

            seen_urls = set()
            for iframe in iframes:
                raw_src = client.replaceHTMLCodes(iframe.attrs.get("src", ""))
                if not raw_src:
                    continue
                iframe_url = urljoin(self.base_link, raw_src)
                iframe_content = client.request(
                    iframe_url, decode=True, timeout="15"
                )
                if not iframe_content:
                    continue
                links = client.parseDOM(iframe_content, "a", ret="href")
                for raw_link in links:
                    link = client.replaceHTMLCodes(raw_link)
                    if not link:
                        continue
                    target_url = urljoin(iframe_url, link)
                    final_url = client.request(
                        target_url, output="geturl", timeout="15"
                    )
                    if not final_url:
                        continue
                    final_url = client.replaceHTMLCodes(final_url)
                    if final_url in seen_urls:
                        continue
                    seen_urls.add(final_url)

                    valid, host = source_utils.is_host_valid(final_url, hostDict)
                    if valid or source_utils.is_streamplay_host(final_url):
                        if not host:
                            host = source_utils.top_domain(final_url) or "streamplay"
                        sources.append(
                            {
                                "source": host,
                                "quality": "SD",
                                "language": "hu",
                                "info": "",
                                "url": final_url,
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
        return source_utils.resolve_streamplay(url)

    def getSearchJsonSnet(self):
        try:
            url_content = client.request(
                "%s%s" % (self.base_link, self.search_json_link),
                decode=True,
                timeout="15",
            )
            if not url_content:
                return []
            data = loads(url_content)
            return data if isinstance(data, list) else []
        except Exception:
            return []
