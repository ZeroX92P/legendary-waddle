# -*- coding: utf-8 -*-

import re
import traceback
from json import loads
from urllib.parse import parse_qs, quote_plus, urlencode, urljoin, urlparse

from resources.lib.modules import cleantitle, client, log_utils, source_utils


class source:
    def __init__(self):
        self.priority = 1
        self.language = ["hu"]
        self.domains = ["mozikatalogus.hu"]
        self.base_link = "https://mozikatalogus.hu"
        self.search_link = "filmkereso?film_title2=%s&film_type=%s&language=all&imdb_min=&imdb_max=&release_date_min=%s&release_date_max=%s&category_in=[]&category_not_in=[]"
        self.movie_category = "1"
        self.tvshow_category = "2"

    def getURL(self, imdb, title, localtitle, year, media_type=None):
        try:
            clean_title = cleantitle.get(title) if title else ""
            clean_local = cleantitle.get(localtitle) if localtitle else ""
            target_year = int(year) if year and str(year).isdigit() else None
            searched = set()

            for raw_title in [localtitle, title]:
                if not raw_title:
                    continue
                query = cleantitle.query(raw_title)
                if not query or query in searched:
                    continue
                searched.add(query)

                year_min = str(target_year - 1) if target_year else ""
                year_max = str(target_year + 1) if target_year else ""
                url = urljoin(
                    self.base_link,
                    self.search_link
                    % (quote_plus(query), media_type or "", year_min, year_max),
                )
                url_content = client.request(url, decode=True, timeout="15")
                if not url_content:
                    continue
                items = client.parseDOM(url_content, "film-card-component", ret=":film")

                candidates = []
                for item in items:
                    try:
                        json_data = loads(client.replaceHTMLCodes(item))
                    except Exception:
                        continue
                    if not isinstance(json_data, dict):
                        continue
                    slug = json_data.get("slug")
                    if not slug:
                        continue
                    item_type = json_data.get("type")
                    if (
                        media_type
                        and item_type is not None
                        and str(item_type) != str(media_type)
                    ):
                        continue

                    raw_hu = json_data.get("hungarian_title") or ""
                    raw_hu_no_year = re.sub(r"\s*[-–]\s*\d{4}\s*$", "", raw_hu)
                    found_hu = cleantitle.get(raw_hu)
                    found_hu_no_year = cleantitle.get(raw_hu_no_year)
                    found_orig = cleantitle.get(json_data.get("original_title") or "")
                    found_year_raw = str(json_data.get("release_date") or "").strip()[:4]
                    found_year = (
                        int(found_year_raw) if found_year_raw.isdigit() else None
                    )

                    if target_year and found_year and abs(found_year - target_year) > 1:
                        continue

                    found_titles = [
                        t for t in (found_hu, found_hu_no_year, found_orig) if t
                    ]
                    exact_title = bool(
                        (clean_title and clean_title in found_titles)
                        or (clean_local and clean_local in found_titles)
                    )
                    partial_title = bool(
                        (
                            clean_title
                            and len(clean_title) >= 4
                            and any(clean_title in ft for ft in found_titles)
                        )
                        or (
                            clean_local
                            and len(clean_local) >= 4
                            and any(clean_local in ft for ft in found_titles)
                        )
                    )
                    if not (exact_title or partial_title):
                        continue

                    exact_year = bool(target_year and found_year == target_year)
                    candidates.append(
                        (
                            exact_title,
                            exact_year,
                            urljoin(self.base_link + "/film/", slug),
                        )
                    )

                if candidates:
                    candidates.sort(key=lambda x: (x[0], x[1]), reverse=True)
                    return candidates[0][2]
        except Exception:
            log_utils.log(
                ">>>> %s TRACE <<<<\n%s"
                % (
                    __file__.replace("\\", "/").rsplit("/", 1)[-1].split(".")[0],
                    traceback.format_exc(),
                ),
                log_utils.LOGDEBUG,
            )

    def movie(self, imdb, title, localtitle, aliases, year):
        return self.getURL(imdb, title, localtitle, year, self.movie_category)

    def tvshow(self, imdb, tvdb, tvshowtitle, localtvshowtitle, aliases, year):
        return self.getURL(
            imdb, tvshowtitle, localtvshowtitle, year, self.tvshow_category
        )

    def episode(self, url, imdb, tvdb, title, premiered, season, episode):
        if not url:
            return
        if isinstance(url, dict):
            show_url = self.getURL(
                imdb,
                url.get("title"),
                url.get("localtitle"),
                url.get("year"),
                self.tvshow_category,
            )
        else:
            show_url = url
        if not show_url:
            return
        return show_url.rstrip("/") + ("/%s-evad/%s-resz" % (season, episode))

    def sources(self, url, hostDict, hostprDict):
        sources = []
        try:
            if not url:
                return sources
            url_content = client.request(url, decode=True, timeout="15")
            if not url_content:
                return sources

            iframe_entries = []
            for m in re.finditer(
                r'<iframe-component\b[^>]*\b:url=(["\'])(.*?)\1[^>]*>',
                url_content,
                re.S | re.I,
            ):
                start = max(0, m.start() - 1000)
                end = min(len(url_content), m.end() + 500)
                iframe_entries.append((m.group(2), url_content[start:end]))

            if not iframe_entries:
                iframe_urls = client.parseDOM(
                    url_content, "iframe-component", ret=":url"
                )
                cleaned_page = re.sub(
                    r"<film-card-component\b[^>]*>.*?</film-card-component>",
                    "",
                    url_content,
                    flags=re.S | re.I,
                )
                iframe_entries = [(u, cleaned_page) for u in (iframe_urls or [])]

            if not iframe_entries:
                return sources

            main_html = re.sub(
                r"<film-card-component\b[^>]*>.*?</film-card-component>",
                "",
                url_content,
                flags=re.S | re.I,
            )
            page_flag_grayscale = bool(
                re.search(
                    r'(?:flag|nyelv|lang|szinkron|felirat|hungar|magyar)[^>]{0,250}grayscale\(\s*1\s*\)'
                    r'|grayscale\(\s*1\s*\)[^>]{0,250}(?:flag|nyelv|lang|szinkron|felirat|hungar|magyar)',
                    main_html,
                    re.S | re.I,
                )
            )

            seen_urls = set()
            for iframe_raw, local_ctx in iframe_entries:
                raw_url = client.replaceHTMLCodes(iframe_raw).strip()
                if not raw_url:
                    continue
                try:
                    decoded_url = loads(raw_url)
                    source_url = (
                        decoded_url if isinstance(decoded_url, str) else raw_url
                    )
                except Exception:
                    source_url = (
                        raw_url.replace(r"\/", "/")
                        .replace(r"\u0026", "&")
                        .strip('"')
                    )
                source_url = source_url.strip()
                if not source_url:
                    continue
                if source_url.startswith("//"):
                    source_url = "https:%s" % source_url
                parsed_src = urlparse(source_url)
                if (
                    parsed_src.netloc.lower().endswith(("videa.hu", "videakid.hu"))
                    and parsed_src.path.rstrip("/") == "/player"
                ):
                    qs = parse_qs(parsed_src.query)
                    if "f" in qs and qs["f"]:
                        source_url = "%s://%s/player?%s" % (
                            parsed_src.scheme or "https",
                            parsed_src.netloc,
                            urlencode({"f": qs["f"][0]}),
                        )
                    elif "v" in qs and qs["v"]:
                        source_url = "%s://%s/player?%s" % (
                            parsed_src.scheme or "https",
                            parsed_src.netloc,
                            urlencode({"v": qs["v"][0]}),
                        )
                if source_url in seen_urls:
                    continue

                quality = "SD"
                local_clean = re.sub(
                    r"<film-card-component\b[^>]*>.*?</film-card-component>",
                    "",
                    local_ctx,
                    flags=re.S | re.I,
                )
                is_sub = (
                    bool(re.search(r"grayscale\(\s*1\s*\)", local_clean, re.I))
                    or page_flag_grayscale
                )
                info = "felirat" if is_sub else "szinkron"

                valid, host = source_utils.is_host_valid(source_url, hostDict)
                if not valid and source_utils.is_streamplay_host(source_url):
                    valid = True
                    host = source_utils.top_domain(source_url) or "streamplay"
                if valid:
                    seen_urls.add(source_url)
                    sources.append(
                        {
                            "source": client.replaceHTMLCodes(host),
                            "quality": quality,
                            "language": "hu",
                            "url": source_url,
                            "info": info,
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
