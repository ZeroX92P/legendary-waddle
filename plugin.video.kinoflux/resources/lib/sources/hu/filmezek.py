# -*- coding: utf-8 -*-

import json
import re
import traceback
from urllib.parse import quote_plus, urljoin, urlsplit

from resources.lib.modules import (
    cleantitle,
    client,
    log_utils,
    source_utils,
    workers,
)


class source:
    def __init__(self):
        self.priority = 1
        self.language = ["hu"]
        self.domains = ["filmezek.com"]
        self.cache_ttl = 30
        self.base_link = "https://filmezek.com"
        self.search_path = "/searchinput.php?searchType=1&term=%s"
        self.load_path = "/ajax/load.php"

    @staticmethod
    def _normalize_quality(text):
        q = re.sub(r"<.*?>", "", str(text or "")).strip().lower()
        if (
            "mozis" in q
            or "hchdrip" in q
            or re.search(r"\b(?:hdcam|hdts|camrip|cam|ts|tc|telesync)\b", q)
        ):
            return "CAM"
        if "2160" in q or "4k" in q or "uhd" in q:
            return "4K"
        if "1440" in q:
            return "1440p"
        if "1080" in q or "fhd" in q:
            return "1080p"
        if "720" in q or re.search(r"\bhd\b", q):
            return "720p"
        if re.search(r"\bscr\b", q):
            return "SCR"
        return "SD"

    def getURL(self, imdb, title, localtitle, year, isSeries, season=None):
        try:
            imdb_id = str(imdb or "").strip()
            if not re.match(r"^tt\d+$", imdb_id, re.I):
                imdb_id = ""
            clean_title = cleantitle.get(title) if title else ""
            clean_local = cleantitle.get(localtitle) if localtitle else ""

            season_num = None
            if season is not None:
                try:
                    season_num = int(str(season).strip())
                except (ValueError, TypeError):
                    season_num = None

            searched = set()
            checked_links = set()
            for search_title in [localtitle, title]:
                if not search_title:
                    continue
                cleaned_query = cleantitle.query(search_title)
                if not cleaned_query or cleaned_query in searched:
                    continue
                searched.add(cleaned_query)

                resp = client.request(
                    urljoin(
                        self.base_link,
                        self.search_path % quote_plus(cleaned_query),
                    ),
                    headers={
                        "X-Requested-With": "XMLHttpRequest",
                        "Referer": self.base_link + "/",
                    },
                    decode=True,
                    timeout="15",
                )
                if not resp:
                    continue
                try:
                    items = json.loads(resp)
                except Exception:
                    continue
                if not isinstance(items, list):
                    continue

                count = 0
                for item in items:
                    if count > 5:
                        break
                    if not isinstance(item, dict):
                        continue
                    item_type = (item.get("MovieTipus") or "").lower()
                    item_path_type = item.get("type") or ""
                    item_slug = item.get("MovieSlug") or ""
                    item_title = client.replaceHTMLCodes(
                        item.get("MovieTitle") or ""
                    )
                    if not item_slug or not item_path_type or not item_title:
                        continue

                    if isSeries:
                        if (
                            item_type != "sorozat"
                            and item_path_type != "online-sorozatok"
                        ):
                            continue
                        if season_num is not None and not (
                            re.search(
                                r"(?<!\d)0*%d\.\s*évad\b" % season_num,
                                item_title,
                                re.I,
                            )
                            or re.search(
                                r"(?:^|-)0*%d-evad(?:$|/)" % season_num,
                                item_slug,
                                re.I,
                            )
                        ):
                            continue
                    else:
                        if (
                            item_type != "film"
                            and item_path_type != "online-filmek"
                        ):
                            continue

                    clean_item = cleantitle.get(item_title)
                    if not clean_item:
                        continue
                    exact = (clean_title and clean_item == clean_title) or (
                        clean_local and clean_item == clean_local
                    )
                    partial = (
                        (
                            clean_title
                            and (
                                clean_title in clean_item
                                or (
                                    len(clean_item) >= 4
                                    and clean_item in clean_title
                                )
                            )
                        )
                        or (
                            clean_local
                            and (
                                clean_local in clean_item
                                or (
                                    len(clean_item) >= 4
                                    and clean_item in clean_local
                                )
                            )
                        )
                    )
                    if not (exact or partial):
                        continue

                    moviebox_link = "%s/%s/%s/" % (
                        self.base_link,
                        item_path_type.strip("/"),
                        item_slug.strip("/"),
                    )
                    if moviebox_link in checked_links:
                        continue
                    checked_links.add(moviebox_link)

                    url_content = client.request(
                        moviebox_link, decode=True, timeout="15"
                    )
                    if not url_content:
                        continue
                    count += 1
                    if not imdb_id:
                        continue

                    imdb_pat = re.compile(
                        r"(?:/title/|\b)%s(?:/|\b|\?|$)" % re.escape(imdb_id),
                        re.I,
                    )
                    page_imdb_links = client.parseDOM(
                        url_content, "a", ret="href"
                    )
                    has_imdb = any(
                        imdb_pat.search(href) for href in page_imdb_links
                    )
                    if not has_imdb:
                        try:
                            trailer = client.parseDOM(
                                url_content, "div", attrs={"class": "trailer"}
                            )
                            if trailer:
                                movielist = client.parseDOM(
                                    trailer[0],
                                    "a",
                                    attrs={"class": "movielist"},
                                    ret="href",
                                )
                                if movielist:
                                    has_imdb = bool(
                                        imdb_pat.search(movielist[0])
                                    )
                        except Exception:
                            pass
                    if has_imdb:
                        return moviebox_link, url_content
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
        try:
            page = self.getURL(imdb, title, localtitle, year, False)
            if not page:
                return
            page_url, _ = page
            return (page_url, None)
        except Exception:
            log_utils.log(
                ">>>> %s TRACE <<<<\n%s"
                % (
                    __file__.replace("\\", "/").rsplit("/", 1)[-1].split(".")[0],
                    traceback.format_exc(),
                ),
                log_utils.LOGDEBUG,
            )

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
        try:
            if not url:
                return
            page = self.getURL(
                imdb,
                url.get("title"),
                url.get("localtitle"),
                url.get("year"),
                True,
                season,
            )
            if not page:
                return
            page_url, url_content = page
            list_groups = client.parseDOM(
                url_content, "div", attrs={"class": "list-group"}
            )
            ep_pat = re.compile(
                r"(?<!\d)%s\.\s*rész\b" % re.escape(str(episode)), re.I
            )
            for list_group in list_groups:
                if ep_pat.search(list_group):
                    links = client.parseDOM(list_group, "a", ret="href")
                    if not links:
                        continue
                    episode_link = urljoin(
                        page_url or self.base_link,
                        client.replaceHTMLCodes(links[0]).strip(),
                    )
                    return (episode_link, str(episode))
        except Exception:
            log_utils.log(
                ">>>> %s TRACE <<<<\n%s"
                % (
                    __file__.replace("\\", "/").rsplit("/", 1)[-1].split(".")[0],
                    traceback.format_exc(),
                ),
                log_utils.LOGDEBUG,
            )

    def sources(self, url, hostDict, hostprDict):
        sources = []
        try:
            if not url:
                return sources
            url, episode = url
            url_content = client.request(url, decode=True, timeout="15")
            if not url_content:
                return sources
            if episode:
                episode_content = client.parseDOM(
                    url_content, "div", attrs={"id": "resz%s" % episode}
                )
                if not episode_content:
                    return sources
                url_content = episode_content[0]

            embed_urls = client.parseDOM(
                url_content, "iframe", attrs={"id": "embedPlayer"}, ret="src"
            )
            embed_urls.extend(
                client.parseDOM(
                    url_content,
                    "button",
                    attrs={"class": ".*embed-switch.*"},
                    ret="data-url",
                )
            )
            seen_urls = set()

            def add_embed(embed_url, quality="SD", info=""):
                embed_url = client.replaceHTMLCodes(embed_url).strip()
                if not embed_url:
                    return
                if embed_url.startswith("//"):
                    embed_url = "https:" + embed_url
                embed_url = urljoin(url, embed_url)
                if not embed_url or embed_url in seen_urls:
                    return
                try:
                    if urlsplit(embed_url).scheme.lower() not in (
                        "http",
                        "https",
                    ):
                        return
                except ValueError:
                    return
                valid, host = source_utils.is_host_valid(embed_url, hostDict)
                if not valid and source_utils.is_streamplay_host(embed_url):
                    valid = True
                    host = source_utils.top_domain(embed_url) or "streamplay"
                if valid:
                    seen_urls.add(embed_url)
                    sources.append(
                        {
                            "source": client.replaceHTMLCodes(host),
                            "quality": quality or "SD",
                            "language": "hu",
                            "url": embed_url,
                            "direct": False,
                            "debridonly": False,
                            "info": info,
                        }
                    )

            for embed_url in embed_urls:
                add_embed(embed_url)

            seen_submitted = set()
            submitted_urls = []
            submitted_panels = client.parseDOM(
                url_content, "div", attrs={"id": "submitted-links-panel"}
            )
            for panel in submitted_panels:
                for submitted_href in client.parseDOM(panel, "a", ret="href"):
                    submitted_url = urljoin(
                        url, client.replaceHTMLCodes(submitted_href).strip()
                    )
                    if not submitted_url or submitted_url in seen_submitted:
                        continue
                    try:
                        submitted_parts = urlsplit(submitted_url)
                    except ValueError:
                        continue
                    submitted_host = (submitted_parts.hostname or "").lower()
                    if (
                        submitted_parts.scheme.lower() not in ("http", "https")
                        or submitted_host
                        not in ("online-filmek.app", "www.online-filmek.app")
                    ):
                        continue
                    seen_submitted.add(submitted_url)
                    submitted_urls.append(submitted_url)

            def _fetch_submitted(s_url):
                return (
                    s_url,
                    client.request(
                        s_url,
                        headers={"Referer": url},
                        decode=True,
                        timeout="15",
                    ),
                )

            if len(submitted_urls) > 1:
                submitted_pages = workers.run_pool(
                    _fetch_submitted, submitted_urls, max_workers=4
                )
            elif len(submitted_urls) == 1:
                submitted_pages = [_fetch_submitted(submitted_urls[0])]
            else:
                submitted_pages = []

            for submitted_url, submitted_content in submitted_pages:
                if not submitted_content:
                    log_utils.log(
                        "Filmezek submitted-links page could not be loaded",
                        log_utils.LOGWARNING,
                    )
                    continue
                submitted_rows = re.findall(
                    r"<tr\b[^>]*>(.*?)</tr>",
                    submitted_content,
                    flags=re.DOTALL | re.I,
                )
                for row in submitted_rows:
                    try:
                        row_links = client.parseDOM(
                            row,
                            "a",
                            attrs={"class": ".*playicon.*"},
                            ret="href",
                        )
                        if not row_links:
                            continue
                        row_cells = client.parseDOM(row, "td")
                        if len(row_cells) < 4:
                            continue
                        row_language = client.replaceHTMLCodes(
                            row_cells[2]
                        ).lower()
                        info = (
                            "felirat"
                            if "felirat" in row_language
                            else (
                                "szinkron"
                                if "szinkron" in row_language
                                else ""
                            )
                        )
                        quality = self._normalize_quality(
                            client.replaceHTMLCodes(row_cells[3])
                        )
                        add_embed(
                            urljoin(submitted_url, row_links[0]),
                            quality,
                            info,
                        )
                    except Exception:
                        continue

            seen_ajax = set()
            rows = re.findall(
                r"<tr\b[^>]*>(.*?)</tr>", url_content, flags=re.DOTALL | re.I
            )
            for row in rows:
                try:
                    if "data-video_id" not in row:
                        continue
                    video_ids = client.parseDOM(
                        row,
                        "i",
                        attrs={"data-video_id": ".+?"},
                        ret="data-video_id",
                    )
                    media_types = client.parseDOM(
                        row,
                        "i",
                        attrs={"data-mediatype": ".+?"},
                        ret="data-mediatype",
                    )
                    if not video_ids or not media_types:
                        continue
                    video_id = video_ids[0].strip()
                    media_type = media_types[0].strip()
                    ajax_key = (media_type, video_id)
                    if ajax_key in seen_ajax:
                        continue

                    tds = client.parseDOM(row, "td")
                    if len(tds) < 4:
                        continue
                    info = ""
                    video_dub = client.replaceHTMLCodes(tds[2])
                    if not episode:
                        video_source = client.replaceHTMLCodes(tds[1])
                        video_quality = client.replaceHTMLCodes(tds[3])
                    else:
                        video_source = client.replaceHTMLCodes(tds[3])
                        video_quality = client.replaceHTMLCodes(tds[1])
                    video_source = (
                        re.sub(r"<.*?>", "", video_source)
                        .replace("tipp", "")
                        .strip()
                    )
                    if not video_source:
                        continue
                    dub_lower = video_dub.lower()
                    if "szinkron" in dub_lower:
                        info = "szinkron"
                    elif "felirat" in dub_lower:
                        info = "felirat"
                    elif "eredeti" in dub_lower:
                        info = "eredeti"

                    quality = self._normalize_quality(video_quality)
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
                        seen_ajax.add(ajax_key)
                        sources.append(
                            {
                                "source": client.replaceHTMLCodes(host),
                                "quality": quality,
                                "language": "hu",
                                "url": (url, media_type, video_id),
                                "direct": False,
                                "debridonly": False,
                                "info": info,
                            }
                        )
                except Exception:
                    continue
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
            if isinstance(url, str):
                if url.startswith("//"):
                    url = "https:" + url
                return source_utils.resolve_streamplay(url)
            url, media_type, video_id = url
            if isinstance(video_id, str) and video_id.startswith(("http", "//")):
                if video_id.startswith("//"):
                    video_id = "https:" + video_id
                return source_utils.resolve_streamplay(video_id)
            page_url = url
            load_url = urljoin(page_url, self.load_path)
            post_data = {
                "datatype": media_type,
                "videodataid": video_id,
            }
            response = client.request(
                load_url,
                post=post_data,
                headers={
                    "X-Requested-With": "XMLHttpRequest",
                    "Referer": page_url,
                },
                decode=True,
                output="extended",
                error=True,
                timeout="15",
            )
            if not response:
                log_utils.log(
                    "Filmezek load endpoint returned no response",
                    log_utils.LOGWARNING,
                )
                return

            url_content, status_code, _, _, _ = response
            if not status_code or not str(status_code).startswith("2"):
                log_utils.log(
                    "Filmezek load endpoint returned HTTP %s" % status_code,
                    log_utils.LOGWARNING,
                )
                return
            if not isinstance(url_content, str) or not url_content.strip():
                log_utils.log(
                    "Filmezek load endpoint returned an empty URL",
                    log_utils.LOGWARNING,
                )
                return

            try:
                parsed = json.loads(url_content)
                resolved = (
                    parsed.strip()
                    if isinstance(parsed, str)
                    else url_content.strip().strip('"')
                )
            except Exception:
                resolved = (
                    url_content.replace("\\/", "/").strip().strip('"')
                )
            if not resolved:
                return
            if resolved.startswith("//"):
                resolved = "https:" + resolved
            return source_utils.resolve_streamplay(resolved)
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
