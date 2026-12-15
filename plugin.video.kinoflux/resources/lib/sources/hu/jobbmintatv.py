# -*- coding: utf-8 -*-

import re
import traceback
from urllib.parse import quote, urljoin

from resources.lib.modules import cleantitle, client, log_utils, source_utils

_MAX_DETAIL_FETCHES = 8


class source:
    def __init__(self):
        self.priority = 1
        self.language = ["hu"]
        self.domains = ["jobbmintatv.pro"]
        self.base_link = "https://jobbmintatv.pro"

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
                searchItem_title = cleantitle.query(searchTitle)
                if not searchItem_title:
                    continue
                q_key = searchItem_title.strip().lower()
                if not q_key or q_key in seen_queries:
                    continue
                seen_queries.add(q_key)

                try:
                    encoded_search_text = quote(
                        searchItem_title, encoding="ISO-8859-2"
                    )
                except UnicodeEncodeError:
                    normalized = (
                        cleantitle.normalize(searchItem_title) or searchItem_title
                    )
                    encoded_search_text = quote(
                        normalized, encoding="ISO-8859-2", errors="ignore"
                    )

                search_url = "%s/ajax.php?keres2=%s" % (
                    self.base_link,
                    encoded_search_text,
                )

                response = client.request(
                    search_url,
                    charset="ISO-8859-2",
                    decode=True,
                    timeout="15",
                )
                if not response:
                    continue

                links = client.parseDOM(
                    response, "a", attrs={"href": ".*online.*"}, ret="href"
                )
                links_content = client.parseDOM(
                    response, "a", attrs={"href": ".*online.*"}
                )

                clean_search = cleantitle.get(searchItem_title) or ""
                all_targets = clean_targets | ({clean_search} if clean_search else set())
                if not all_targets:
                    continue

                for link, content in zip(links, links_content):
                    divs = client.parseDOM(content, "div")
                    if not divs:
                        continue
                    div = divs[0]
                    bs = client.parseDOM(div, "b")
                    if not bs:
                        continue
                    spans = client.parseDOM(div, "span")
                    span = spans[0] if spans else ""

                    itemUrl = urljoin(self.base_link, client.replaceHTMLCodes(link))
                    if not itemUrl or itemUrl in seen_urls:
                        continue

                    itemYear = 0
                    year_match = re.search(r"\].*?([0-9]{4})", span)
                    if year_match:
                        try:
                            itemYear = int(year_match.group(1))
                        except ValueError:
                            itemYear = 0

                    eng_match = re.search(
                        r"<br\s*/?>(.*?)<br\s*/?>", div, re.I | re.S
                    )
                    itemTitle = client.replaceHTMLCodes(bs[0])
                    engTitle = (
                        client.replaceHTMLCodes(eng_match.group(1))
                        if eng_match
                        else ""
                    )

                    clean_item = cleantitle.get(itemTitle) or ""
                    clean_eng = cleantitle.get(engTitle) or ""

                    is_exact = bool(
                        (clean_item and clean_item in all_targets)
                        or (clean_eng and clean_eng in all_targets)
                    )
                    is_sub = is_exact or any(
                        (clean_item and t in clean_item)
                        or (clean_eng and t in clean_eng)
                        for t in all_targets
                    )
                    if is_sub:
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
                    response_2 = client.request(
                        item["url"],
                        charset="ISO-8859-2",
                        decode=True,
                        timeout="15",
                    )
                    if not response_2:
                        continue

                    is_candidate_tv = bool(re.search(r"evads", response_2, re.I))
                    if is_candidate_tv != bool(isTvShow):
                        continue

                    imdb_match = re.search(
                        r"imdb\.com/title/(tt\d+)", response_2, re.I
                    )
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

            content = client.request(
                url, charset="ISO-8859-2", decode=True, timeout="15"
            )
            if not content:
                return sources
            streams = client.parseDOM(content, "iframe", ret="src")
            seen_urls = set()
            for raw_stream in streams:
                stream = client.replaceHTMLCodes(raw_stream)
                if not stream:
                    continue
                stream = urljoin(url, stream)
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
                    stream = "%s$$%s" % (stream, url)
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
            return "%s/%s_evad/%s_resz" % (url.rstrip("/"), season, episode)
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
