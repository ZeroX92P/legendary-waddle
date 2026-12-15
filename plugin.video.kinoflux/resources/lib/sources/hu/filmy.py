# -*- coding: utf-8 -*-

import re
import traceback
from urllib.parse import quote_plus, urljoin

from resources.lib.modules import (
    cleantitle,
    client,
    dom_parser,
    log_utils,
    source_utils,
)

_RE_IMDB = re.compile(r"imdb\.com/title/(tt\d+)", re.I)
_MAX_DETAIL_FETCHES = 8


class source:
    def __init__(self):
        self.priority = 1
        self.language = ["hu"]
        self.domains = ["filmi.hu"]
        self.base_link = "https://filmi.hu"

    def searchItem(self, imdb, title, localtitle, aliases, year, isTvShow):
        try:
            raw_titles = [t for t in (localtitle, title) if t and str(t).strip()]
            if not raw_titles:
                return

            clean_targets = set()
            for t in raw_titles:
                ct = cleantitle.get(t)
                if ct:
                    clean_targets.add(ct)

            results = []
            seen_urls = set()
            seen_queries = set()

            for searchTitle in raw_titles:
                cleanTitle = cleantitle.query(searchTitle)
                if not cleanTitle:
                    continue
                q_key = cleanTitle.strip().lower()
                if not q_key or q_key in seen_queries:
                    continue
                seen_queries.add(q_key)

                searchItem_title = quote_plus(cleanTitle)
                search_url = "%s/?search=%s" % (self.base_link, searchItem_title)

                response = client.request(search_url, decode=True, timeout="15")
                if not response:
                    continue

                rowListDivs = client.parseDOM(
                    response, "div", attrs={"class": "row list.*?"}
                )
                if not rowListDivs:
                    continue

                cards = client.parseDOM(
                    rowListDivs[0], "div", attrs={"class": "card tip"}
                )
                clean_q = cleantitle.get(cleanTitle) or ""
                all_targets = clean_targets | ({clean_q} if clean_q else set())
                if not all_targets:
                    continue

                for card in cards:
                    if not (
                        ("SOROZAT" in card and isTvShow)
                        or ("SOROZAT" not in card and not isTvShow)
                    ):
                        continue

                    itemYear = 0
                    try:
                        evjarats = client.parseDOM(
                            card, "small", attrs={"title": ".*évjárat"}
                        )
                        if evjarats:
                            ym = re.search(r"</i>\s*([0-9]{4})", evjarats[0])
                            if ym:
                                itemYear = int(ym.group(1))
                    except Exception:
                        itemYear = 0

                    titleDivs = client.parseDOM(
                        card, "div", attrs={"class": "card-title.*?"}
                    )
                    if not titleDivs:
                        continue
                    anchors = dom_parser.parse_dom(titleDivs[0], "a", req="href")
                    if not anchors:
                        continue

                    itemTitle = client.replaceHTMLCodes(anchors[0].content)
                    itemUrl = client.replaceHTMLCodes(
                        anchors[0].attrs.get("href", "")
                    )
                    if not itemUrl or itemUrl in seen_urls:
                        continue

                    clean_item = cleantitle.get(itemTitle) or ""
                    if not clean_item:
                        continue

                    is_exact = clean_item in all_targets
                    is_match = is_exact or any(t in clean_item for t in all_targets)
                    if is_match:
                        seen_urls.add(itemUrl)
                        results.append(
                            {
                                "url": itemUrl,
                                "year": itemYear,
                                "exact": is_exact,
                            }
                        )

            if not results:
                return

            target_year = 0
            if year:
                try:
                    target_year = int(str(year)[:4])
                except (TypeError, ValueError):
                    target_year = 0

            results = sorted(
                results,
                key=lambda x: (
                    0 if x["exact"] else 1,
                    abs(x["year"] - target_year)
                    if (target_year and x["year"])
                    else 9999,
                ),
            )

            for item in results[:_MAX_DETAIL_FETCHES]:
                try:
                    detail_url = urljoin(self.base_link, item["url"])
                    response_2 = client.request(
                        detail_url, decode=True, timeout="15"
                    )
                    if not response_2:
                        continue

                    imdb_match = _RE_IMDB.search(response_2)
                    if imdb:
                        if (
                            imdb_match
                            and imdb_match.group(1).lower() == str(imdb).lower()
                        ):
                            return item["url"]
                    else:
                        if (
                            not target_year
                            or not item["year"]
                            or abs(item["year"] - target_year) <= 1
                        ):
                            return item["url"]
                except Exception:
                    continue
            return
        except Exception as e:
            log_utils.log(
                "error in searchItem: %s" % e,
                log_utils.LOGDEBUG,
            )
            return

    def movie(self, imdb, title, localtitle, aliases, year):
        return self.searchItem(imdb, title, localtitle, aliases, year, False)

    def tvshow(self, imdb, tvdb, tvshowtitle, localtvshowtitle, aliases, year):
        return self.searchItem(
            imdb, tvshowtitle, localtvshowtitle, aliases, year, True
        )

    def sources(self, url, hostDict, hostprDict):
        sources = []
        try:
            if not url:
                return sources

            full_url = urljoin(self.base_link, url)
            content = client.request(full_url, decode=True, timeout="15")
            if not content:
                return sources
            streams = client.parseDOM(content, "iframe", ret="data-src")
            seen_urls = set()
            for raw_stream in streams:
                stream = client.replaceHTMLCodes(raw_stream)
                if not stream:
                    continue
                stream = urljoin(full_url, stream)
                if stream in seen_urls:
                    continue
                seen_urls.add(stream)

                valid, host = source_utils.is_host_valid(stream, hostDict)
                if not (valid or source_utils.is_streamplay_host(stream)):
                    continue
                if not host:
                    host = source_utils.top_domain(stream) or "streamplay"
                host = client.replaceHTMLCodes(host)
                if any(x in stream.lower() for x in ("filemoon", "streamwish")):
                    stream = "%s$$%s" % (stream, full_url)
                sources.append(
                    {
                        "source": host,
                        "quality": "SD",
                        "language": "hu",
                        "info": "",
                        "url": stream,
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

    def episode(self, url, imdb, tvdb, title, premiered, season, episode):
        try:
            if not url:
                return
            s_num = str(int(season))
            e_num = str(int(episode))

            if s_num != "1":
                content = client.request(
                    urljoin(self.base_link, url), decode=True, timeout="15"
                )
                if not content:
                    return
                season_divs = client.parseDOM(
                    content, "div", attrs={"class": "col-12"}
                )
                if not season_divs:
                    return
                season_pat = re.compile(
                    r"(?<!\d)%s\.\s*[eé]vad\b" % re.escape(s_num), re.I
                )
                matched_season = None
                for div_html in season_divs:
                    for anchor in dom_parser.parse_dom(div_html, "a", req="href"):
                        a_title = client.replaceHTMLCodes(
                            anchor.attrs.get("title", "")
                        )
                        if a_title and season_pat.search(a_title):
                            href_val = client.replaceHTMLCodes(
                                anchor.attrs.get("href", "")
                            )
                            if href_val:
                                matched_season = href_val
                                break
                    if matched_season:
                        break
                if not matched_season:
                    return
                url = matched_season

            if e_num != "1":
                content = client.request(
                    urljoin(self.base_link, url), decode=True, timeout="15"
                )
                if not content:
                    return
                episode_divs = client.parseDOM(
                    content, "div", attrs={"class": "col-12 mt-2"}
                )
                if not episode_divs:
                    return
                ep_pat = re.compile(
                    r"(?<!\d)%s\.\s*[eé]vad\s+(?<!\d)%s\.\s*r[eé]sz\b"
                    % (re.escape(s_num), re.escape(e_num)),
                    re.I,
                )
                matched_ep = None
                for div_html in episode_divs:
                    for anchor in dom_parser.parse_dom(div_html, "a", req="href"):
                        a_title = client.replaceHTMLCodes(
                            anchor.attrs.get("title", "")
                        )
                        if a_title and ep_pat.search(a_title):
                            href_val = client.replaceHTMLCodes(
                                anchor.attrs.get("href", "")
                            )
                            if href_val:
                                matched_ep = href_val
                                break
                    if matched_ep:
                        break
                if not matched_ep:
                    return
                url = matched_ep

            return url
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

    def resolve(self, url):
        return source_utils.resolve_streamplay(url)
