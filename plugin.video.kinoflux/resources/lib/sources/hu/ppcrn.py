# -*- coding: utf-8 -*-

import re
import traceback
from urllib.parse import parse_qsl, quote_plus, urlencode, urljoin, urlparse

from resources.lib.modules import cleantitle, client, log_utils, source_utils


class source:
    def __init__(self):
        self.priority = 1
        self.language = ["hu"]
        self.domains = ["ppcrn.eu"]
        self.base_link = "https://ppcrn.eu"
        self.series_search = "/index.php/kereses/%s"
        self.movie_search = self.series_search

    def getURL(
        self, imdb, title, localtitle, year, isSeries, season=None, episode=None
    ):
        try:
            imdb_id = str(imdb or "").strip()
            if not re.match(r"^tt\d+$", imdb_id, re.I):
                imdb_id = ""
            clean_title = cleantitle.get(title) if title else ""
            clean_local = cleantitle.get(localtitle) if localtitle else ""

            search_titles = []
            if localtitle:
                search_titles.append(localtitle)
            if title and title != localtitle:
                search_titles.append(title)

            searched = set()
            for search_title in search_titles:
                query = cleantitle.query(
                    cleantitle.normalize(search_title.lower())
                )
                if not query:
                    continue
                if season is not None and str(season).strip():
                    query += " %s evad" % season
                if episode is not None and str(episode).strip():
                    query += " %s resz" % episode
                query = query.replace(" ", "-")
                if query in searched:
                    continue
                searched.add(query)

                search_path = (
                    self.series_search if isSeries else self.movie_search
                ) % quote_plus(query, safe="-")
                url_content = client.request(
                    urljoin(self.base_link, search_path),
                    decode=True,
                    timeout="15",
                )
                if not url_content:
                    continue
                content_divs = client.parseDOM(
                    url_content,
                    "div",
                    attrs={"class": "content"},
                )
                if not content_divs:
                    continue
                cards = client.parseDOM(content_divs[0], "div", {"class": "card"})
                if not cards:
                    continue

                card_pairs = []
                for card in cards:
                    links = client.parseDOM(
                        card, "a", {"class": "card__play"}, ret="href"
                    )
                    if links:
                        card_pairs.append((card, links[0]))

                card_pairs = sorted(
                    card_pairs,
                    key=lambda x: "feliratos" in x[0].lower()
                    or "eredeti nyelvű" in x[0].lower(),
                )
                count = 0
                for card, card_link in card_pairs:
                    if count > 5:
                        # we don't request all items to avoid DoSing the site
                        # chances are low that we find the correct link after 5 attempts
                        break
                    card_content = client.parseDOM(
                        card,
                        "div",
                        attrs={"class": "card__content"},
                    )
                    if not card_content:
                        continue
                    card_titles = client.parseDOM(
                        card_content[0],
                        "h3",
                        attrs={"class": "card__title"},
                    )
                    if not card_titles:
                        continue
                    card_title = client.replaceHTMLCodes(card_titles[0])
                    clean_card = cleantitle.get(card_title)
                    if not clean_card:
                        continue
                    if (
                        (clean_title and clean_title in clean_card)
                        or (clean_local and clean_local in clean_card)
                    ):
                        log_utils.log(
                            "PPCRN Source Title Match Found: %s" % card_title,
                            log_utils.LOGDEBUG,
                        )
                        card_link = client.replaceHTMLCodes(card_link).strip()
                        if season is not None and str(season).strip():
                            card_link = re.sub(
                                r"(\d+)-evad", "%s-evad" % season, card_link
                            )
                        if episode is not None and str(episode).strip():
                            card_link = re.sub(
                                r"(\d+)-resz", "%s-resz" % episode, card_link
                            )
                        log_utils.log(
                            "PPCRN Source Fetching URL: %s" % card_link,
                            log_utils.LOGDEBUG,
                        )
                        page_url = urljoin(self.base_link, card_link)
                        page_html = client.request(
                            page_url, decode=True, timeout="15"
                        )
                        count += 1
                        if not page_html:
                            continue
                        card_meta = client.parseDOM(
                            page_html,
                            "div",
                            attrs={"class": "card__meta"},
                        )
                        if not card_meta:
                            continue
                        if not imdb_id or not re.search(
                            r"\b%s\b" % re.escape(imdb_id), card_meta[0], re.I
                        ):
                            continue
                        return page_url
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

    def tvshow(self, imdb, tvdb, tvshowtitle, localtvshowtitle, aliases, year):
        return {
            "imdb": imdb,
            "tvdb": tvdb,
            "title": tvshowtitle,
            "localtitle": localtvshowtitle,
            "aliases": aliases,
            "year": year,
        }

    def episode(self, url, imdb, tvdb, title, premiered, season, episode):
        if not url:
            return
        return self.getURL(
            imdb,
            url.get("title"),
            url.get("localtitle"),
            url.get("year"),
            True,
            season,
            episode,
        )

    def sources(self, url, hostDict, hostprDict):
        sources = []
        try:
            if not url:
                return sources
            page_url = urljoin(self.base_link, url)
            page_html = client.request(page_url, decode=True, timeout="15")
            if not page_html:
                return sources

            info = "szinkron"
            if "magyar felirat" in page_html.lower():
                info = "felirat"

            try:
                iframe_match = re.search(
                    r"setTimeout\(function\(\)\{document\.getElementById\('afilm'\)\.src='(.*?)';\},1000\);",
                    page_html,
                )
                if iframe_match:
                    iframe_url = client.replaceHTMLCodes(
                        iframe_match.group(1)
                    ).strip()
                    if iframe_url.startswith("//"):
                        iframe_url = "https:" + iframe_url
                    elif not iframe_url.startswith("http"):
                        iframe_url = urljoin(page_url, iframe_url)
                    url_content = client.request(
                        iframe_url, decode=True, timeout="15"
                    )
                    inner_frames = (
                        client.parseDOM(
                            url_content,
                            "iframe",
                            attrs={"id": "filmecske"},
                            ret="src",
                        )
                        if url_content
                        else []
                    )
                    if inner_frames:
                        inner_url = client.replaceHTMLCodes(
                            inner_frames[0]
                        ).strip()
                        if inner_url.startswith("//"):
                            inner_url = "https:" + inner_url
                        inner_url = urljoin(iframe_url, inner_url)
                        url_content = client.request(
                            inner_url, decode=True, timeout="15"
                        )
                        final_frames = (
                            client.parseDOM(url_content, "iframe", ret="src")
                            if url_content
                            else []
                        )
                        if final_frames:
                            final_iframe = client.replaceHTMLCodes(
                                final_frames[0]
                            ).strip()
                            if final_iframe.startswith("//"):
                                final_iframe = "https:" + final_iframe
                            final_iframe = urljoin(inner_url, final_iframe)
                            valid, host = source_utils.is_host_valid(
                                final_iframe, hostDict
                            )
                            if not valid and source_utils.is_streamplay_host(
                                final_iframe
                            ):
                                valid = True
                                host = (
                                    source_utils.top_domain(final_iframe)
                                    or "streamplay"
                                )
                            if valid:
                                sources.append(
                                    {
                                        "source": client.replaceHTMLCodes(host),
                                        "quality": "SD",
                                        "info": info,
                                        "language": "hu",
                                        "url": (final_iframe, True),
                                        "direct": False,
                                        "debridonly": False,
                                    }
                                )
            except Exception:
                log_utils.log(
                    "PPCRN primary iframe error: %s" % traceback.format_exc(),
                    log_utils.LOGDEBUG,
                )

            try:
                card_movie = client.parseDOM(
                    page_html, "div", attrs={"class": "card__movie"}
                )
                anchors = client.parseDOM(card_movie, "a")
                anchor_hrefs = client.parseDOM(card_movie, "a", ret="href")
                for anchor, anchor_href in zip(anchors, anchor_hrefs):
                    if "további linkek" not in anchor.lower():
                        continue
                    anchor_href = client.replaceHTMLCodes(anchor_href).strip()
                    if anchor_href.startswith("//"):
                        anchor_href = "https:" + anchor_href
                    elif not anchor_href.startswith("http"):
                        anchor_href = urljoin(page_url, anchor_href)
                    url_content = client.request(
                        anchor_href, decode=True, timeout="15"
                    )
                    if not url_content:
                        continue
                    table_info = "szinkron"
                    if "magyar felirat" in url_content.lower():
                        table_info = "felirat"
                    tables = client.parseDOM(url_content, "table")
                    if not tables:
                        continue
                    rows = client.parseDOM(tables[0], "tr")
                    for row in rows:
                        try:
                            row_lower = row.lower()
                            if "magyar szinkron" in row_lower:
                                table_info = "szinkron"
                            elif "felirat" in row_lower:
                                table_info = "felirat"
                            if "megnyitás" not in row_lower:
                                continue
                            tds = client.parseDOM(row, "td")
                            if len(tds) < 2:
                                continue
                            video_quality = re.sub(
                                r"<.*?>", "", client.replaceHTMLCodes(tds[0])
                            ).strip()
                            video_source = re.sub(
                                r"<.*?>", "", client.replaceHTMLCodes(tds[1])
                            ).strip()
                            row_links = client.parseDOM(row, "a", ret="href")
                            if not row_links:
                                continue
                            video_link = client.replaceHTMLCodes(
                                row_links[0]
                            ).strip()
                            if video_link.startswith("//"):
                                video_link = "https:" + video_link
                            elif not video_link.startswith("http"):
                                video_link = urljoin(anchor_href, video_link)

                            valid, host = source_utils.is_host_valid(
                                video_source, hostDict
                            )
                            if not valid and source_utils.is_streamplay_host(
                                video_source
                            ):
                                valid = True
                                host = (
                                    source_utils.top_domain(video_source)
                                    or "streamplay"
                                )
                            if valid:
                                vq_lower = video_quality.lower()
                                if (
                                    "kamerás" in vq_lower
                                    or re.search(
                                        r"\b(?:hdcam|cam|ts|tc)\b", vq_lower
                                    )
                                ):
                                    quality = "CAM"
                                elif "4k" in vq_lower or "2160" in vq_lower:
                                    quality = "4K"
                                elif "1080" in vq_lower:
                                    quality = "1080p"
                                elif "720" in vq_lower:
                                    quality = "720p"
                                elif re.search(r"\bhd\b", vq_lower):
                                    quality = "HD"
                                else:
                                    quality = "SD"
                                sources.append(
                                    {
                                        "source": client.replaceHTMLCodes(host),
                                        "quality": quality,
                                        "info": ", ".join(
                                            p
                                            for p in (table_info, video_quality)
                                            if p
                                        ),
                                        "language": "hu",
                                        "url": (video_link, False),
                                        "direct": False,
                                        "debridonly": False,
                                    }
                                )
                        except Exception:
                            continue
            except Exception:
                log_utils.log(
                    "PPCRN extra links error: %s" % traceback.format_exc(),
                    log_utils.LOGDEBUG,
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
            if isinstance(url, (tuple, list)) and len(url) == 2:
                url, is_resolved = url
            else:
                is_resolved = True
            if not url:
                return
            if is_resolved:
                return source_utils.resolve_streamplay(url)

            # Re-encode query parameters without double-encoding already encoded chars
            parsed_url = urlparse(url)
            if parsed_url.query:
                parsed_url = parsed_url._replace(
                    query=urlencode(
                        parse_qsl(parsed_url.query, keep_blank_values=True)
                    )
                )
                url = parsed_url.geturl()

            url_content = client.request(url, decode=True, timeout="15")
            if not url_content:
                return
            iframes = client.parseDOM(
                url_content, "iframe", attrs={"id": "filmecske"}, ret="src"
            )
            if not iframes:
                return
            iframe = client.replaceHTMLCodes(iframes[0]).strip()
            if iframe.startswith("//"):
                iframe = "https:" + iframe
            iframe = urljoin(url, iframe)
            url_content = client.request(iframe, decode=True, timeout="15")
            if not url_content:
                return
            final_iframes = client.parseDOM(url_content, "iframe", ret="src")
            if not final_iframes:
                return
            final_url = client.replaceHTMLCodes(final_iframes[0]).strip()
            if final_url.startswith("//"):
                final_url = "https:" + final_url
            final_url = urljoin(iframe, final_url)
            return source_utils.resolve_streamplay(final_url)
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
