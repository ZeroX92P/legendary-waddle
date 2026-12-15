# -*- coding: utf-8 -*-

import re
import traceback
from urllib.parse import urljoin

from resources.lib.modules import cleantitle, client, log_utils, source_utils

_RE_QUALITY_4K = re.compile(r"\b(?:4k|uhd|2160p?)\b", re.I)
_RE_QUALITY_1080 = re.compile(r"\b(?:fhd|1080p?)\b", re.I)
_RE_QUALITY_CAM = re.compile(r"\b(?:hdcam|hdts|cam|ts)\b", re.I)
_RE_QUALITY_720 = re.compile(r"\b(?:hd|720p?)\b", re.I)
_RE_YEAR = re.compile(r"\b(19\d{2}|20\d{2})\b")

_QUALITY_ORDER = {
    "4K": 0,
    "1080p": 1,
    "720p": 2,
    "SD": 3,
    "CAM": 4,
}


def _detect_quality(text):
    if not text:
        return "SD"
    if _RE_QUALITY_4K.search(text):
        return "4K"
    if _RE_QUALITY_1080.search(text):
        return "1080p"
    if _RE_QUALITY_CAM.search(text):
        return "CAM"
    if _RE_QUALITY_720.search(text):
        return "720p"
    return "SD"


def _extract_clean_variants(item_title):
    """Return set of cleaned title variants (whole title + slash-separated parts)."""
    variants = set()
    if not item_title:
        return variants
    cleaned_full = cleantitle.get(item_title)
    if cleaned_full:
        variants.add(cleaned_full)
    no_brackets = re.sub(r"\([^)]*\)|\[[^\]]*\]", " ", item_title)
    no_year = _RE_YEAR.sub(" ", no_brackets)
    for raw in (no_brackets, no_year):
        c_raw = cleantitle.get(raw)
        if c_raw:
            variants.add(c_raw)
        if "/" in raw:
            for part in raw.split("/"):
                c_part = cleantitle.get(part)
                if c_part:
                    variants.add(c_part)
    return variants


class source:
    def __init__(self):
        self.priority = 1
        self.language = ["hu"]
        self.domains = ["onlinefilmvilag2.eu"]
        self.base_link = "https://onlinefilmvilag2.eu"

    @staticmethod
    def get_quality_order(item, exact_targets=None):
        """Sort exact matches first, then unnumbered originals before sequels, then by quality."""
        anchors = client.parseDOM(item, "a")
        if not anchors:
            return (1, 1, 99, float("inf"))
        parsed_item = client.replaceHTMLCodes(anchors[0])
        quality = _detect_quality(parsed_item)
        quality_rank = _QUALITY_ORDER.get(quality, 3)

        exact_rank = 0
        if exact_targets:
            variants = _extract_clean_variants(parsed_item)
            exact_rank = 0 if (variants & exact_targets) else 1

        # Strip bracketed tags, slash-separated original titles, and 4+ digit years
        cleaned_item = re.sub(r"\([^)]*\)|\[[^\]]*\]", " ", parsed_item).strip()
        cleaned_item = re.sub(r"/[^/]*/", " ", cleaned_item).strip()
        cleaned_item = re.sub(r"\d{4,}", "", cleaned_item)
        cleaned_item = re.sub(r"(\d+)\.", r"\1", cleaned_item)
        parts = cleaned_item.split()
        last_part = parts[-1] if parts else ""
        if last_part.isascii() and last_part.isdigit():
            has_number = 1
            numeric_rank = int(last_part)
        else:
            has_number = 0
            numeric_rank = 0
        return (exact_rank, has_number, quality_rank, numeric_rank)

    def getURL(self, imdb, title, localtitle, year):
        try:
            url_content = client.request(self.base_link, decode=True, timeout="15")
            if not url_content:
                return
            searchDiv = client.parseDOM(url_content, "div", attrs={"id": "search"})
            if not searchDiv:
                return
            innerFrameDiv = client.parseDOM(
                searchDiv, "div", attrs={"class": "inner_frame"}
            )
            if not innerFrameDiv:
                return
            searchURLs = client.parseDOM(innerFrameDiv, "form", ret="action")
            uids = client.parseDOM(
                innerFrameDiv, "input", attrs={"id": "uid"}, ret="value"
            )
            if not searchURLs or not uids:
                return
            searchURL = urljoin(self.base_link, client.replaceHTMLCodes(searchURLs[0]))
            uid = client.replaceHTMLCodes(uids[0])

            target_year = None
            if year:
                try:
                    target_year = int(str(year)[:4])
                except (TypeError, ValueError):
                    target_year = None

            raw_titles = [t for t in (localtitle, title) if t and str(t).strip()]
            clean_targets = set()
            for t in raw_titles:
                ct = cleantitle.get(t)
                if ct:
                    clean_targets.add(ct)
            if not clean_targets:
                return

            title_years = set()
            for t in raw_titles:
                for y in _RE_YEAR.findall(str(t)):
                    title_years.add(int(y))

            seen_queries = set()
            fallback_match = None

            for raw_title in raw_titles:
                search_title = cleantitle.query(raw_title)
                if not search_title:
                    continue
                q_key = search_title.strip().lower()
                if not q_key or q_key in seen_queries:
                    continue
                seen_queries.add(q_key)

                search_html = client.request(
                    searchURL,
                    post={"uid": uid, "key": search_title},
                    decode=True,
                    timeout="15",
                )
                if not search_html:
                    continue
                searchResult = client.parseDOM(
                    search_html, "div", attrs={"class": "search-results"}
                )
                if not searchResult:
                    continue
                resultsUser = client.parseDOM(
                    searchResult, "div", attrs={"class": "results-user"}
                )
                if not resultsUser:
                    continue
                ul = client.parseDOM(resultsUser, "ul")
                if not ul:
                    continue
                lis = client.parseDOM(ul, "li")
                if not lis:
                    continue
                lis = sorted(
                    lis,
                    key=lambda li: self.get_quality_order(li, clean_targets),
                )
                for li in lis:
                    hrefs = client.parseDOM(li, "a", ret="href")
                    titles = client.parseDOM(li, "a")
                    if not hrefs or not titles:
                        continue
                    href = urljoin(
                        self.base_link, client.replaceHTMLCodes(hrefs[0])
                    ).replace("http://", "https://")
                    if (
                        "filmkeres-es-hibas-link-jelentese.html" in href
                        or "miert-van-kevesebb-tartalom-mostanaban-az-oldalon-.html"
                        in href
                        or "/sorozat/" in href
                    ):
                        continue

                    item_title = client.replaceHTMLCodes(titles[0])
                    if not item_title:
                        continue

                    if target_year:
                        found_years = [
                            int(y)
                            for y in _RE_YEAR.findall(item_title)
                            if int(y) not in title_years
                        ]
                        if found_years and not any(
                            abs(y - target_year) <= 1 for y in found_years
                        ):
                            continue

                    variants = _extract_clean_variants(item_title)
                    if not variants:
                        continue

                    if variants & clean_targets:
                        return (href, item_title)

                    if fallback_match is None and any(
                        ct in v for ct in clean_targets for v in variants
                    ):
                        fallback_match = (href, item_title)

            return fallback_match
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
        return self.getURL(imdb, title, localtitle, year)

    def sources(self, url, hostDict, hostprDict):
        sources = []
        try:
            if not url:
                return sources
            if isinstance(url, (tuple, list)):
                page_url = url[0] if len(url) > 0 else ""
                title = url[1] if len(url) > 1 else ""
            else:
                page_url = url
                title = ""
            if not page_url:
                return sources

            url_content = client.request(page_url, decode=True, timeout="15")
            if not url_content:
                return sources
            articles = client.parseDOM(url_content, "div", attrs={"class": "article"})
            if not articles:
                return sources
            article = articles[0]

            headers = client.parseDOM(article, "h2")
            if headers:
                spans = client.parseDOM(
                    headers[0], "span", attrs={"class": "span-a-title"}
                )
                if spans:
                    title = spans[0]
            title = client.replaceHTMLCodes(title)
            quality = _detect_quality(title)

            editorAreas = client.parseDOM(
                article, "div", attrs={"class": "editor-area"}
            )
            if not editorAreas:
                return sources
            editorArea = editorAreas[0]

            site_sources = client.parseDOM(editorArea, "iframe", ret="src")
            site_sources2 = client.parseDOM(editorArea, "a", ret="href")
            seen_urls = set()
            for raw_src in site_sources + site_sources2:
                src = client.replaceHTMLCodes(raw_src)
                if not src:
                    continue
                if src.startswith("://"):
                    src = "https" + src
                elif src.startswith("//"):
                    src = "https:" + src
                elif not src.lower().startswith(("http://", "https://")):
                    src = urljoin(page_url, src)
                if src in seen_urls:
                    continue
                seen_urls.add(src)

                valid, host = source_utils.is_host_valid(src, hostDict)
                if valid or source_utils.is_streamplay_host(src):
                    if not host:
                        host = source_utils.top_domain(src) or "streamplay"
                    sources.append(
                        {
                            "source": host,
                            "quality": quality,
                            "language": "hu",
                            "info": title,
                            "url": src,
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
