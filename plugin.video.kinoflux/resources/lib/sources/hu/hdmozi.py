# -*- coding: utf-8 -*-

"""
KinoFlux Add-on
HDMozi (hdmozi.hu) source adapted from plugin.video.video_3728 (v1.0.6).
"""

import json
import re
import traceback
from urllib.parse import quote, quote_plus, urljoin, urlparse

from resources.lib.modules import (
    cleantitle,
    client,
    log_utils,
    pyaes,
    source_utils,
    workers,
)


class source:
    def __init__(self):
        self.priority = 1
        self.language = ["hu"]
        self.domains = ["hdmozi.hu"]
        self.base_link = "https://hdmozi.hu"
        self.search_link = "/?s=%s"
        self.ajax_link = "/wp-admin/admin-ajax.php"
        self.rpm_host = "https://rpmshare.rpmstream.live"
        self.rpm_key = b"kiemtienmua911ca"
        self.rpm_iv = b"1234567890oiuytr"
        self.avcaption_host = "https://avcaption.com"
        self.user_agent = (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:162.0) "
            "Gecko/20100101 Firefox/162.0"
        )

    def _fetch(self, url, post=None, referer=None, xhr=False, timeout="15"):
        hdrs = {
            "User-Agent": self.user_agent,
            "Origin": self.base_link,
        }
        if xhr:
            hdrs["X-Requested-With"] = "XMLHttpRequest"
        if referer:
            hdrs["Referer"] = referer
        for use_pool in (True, False):
            res = client.request(
                url,
                post=post,
                headers=hdrs,
                referer=referer or (self.base_link + "/"),
                output="extended",
                error=True,
                decode=True,
                use_pool=use_pool,
                timeout=timeout,
            )
            if res and res[0] and str(res[1]).startswith("2"):
                return res[0]
        if res:
            log_utils.log(
                "hdmozi: HTTP %s for %s" % (res[1], url),
                log_utils.LOGWARNING,
            )
        else:
            log_utils.log(
                "hdmozi: empty response for %s" % url,
                log_utils.LOGWARNING,
            )
        return None

    def _search(self, title, localtitle, year, is_series, aliases=None):
        try:
            searched = set()
            seen_urls = set()
            checked_detail_urls = set()
            clean_title = cleantitle.get(title) if title else ""
            clean_local = cleantitle.get(localtitle) if localtitle else ""
            norm_title = (
                cleantitle.get(cleantitle.normalize(title)) if title else ""
            )
            norm_local = (
                cleantitle.get(cleantitle.normalize(localtitle))
                if localtitle
                else ""
            )
            alias_titles = (
                source_utils.aliases_to_array(aliases) if aliases else []
            )
            target_year = int(year) if year and str(year).isdigit() else None
            target_type = "tvshows" if is_series else "movies"

            search_queries = []
            for s_title in [localtitle, title] + alias_titles[:4]:
                if not s_title or not str(s_title).strip():
                    continue
                q1 = cleantitle.query(s_title)
                if q1:
                    search_queries.append(q1)
                q2 = " ".join(re.sub(r"[:\-–']+", " ", str(s_title)).split())
                if q2 and q2.lower() != (q1 or "").lower():
                    search_queries.append(q2)

            for query in search_queries:
                q_key = query.strip().lower()
                if not q_key or q_key in searched:
                    continue
                searched.add(q_key)

                url_content = self._fetch(
                    urljoin(self.base_link, self.search_link % quote_plus(query)),
                    xhr=True,
                )
                if not url_content:
                    continue

                items = client.parseDOM(
                    url_content, "div", attrs={"class": "result-item"}
                )
                if not items:
                    items = client.parseDOM(
                        url_content, "article", attrs={"class": "item.*?"}
                    )
                candidates = []
                for item in items:
                    if (
                        is_series
                        and 'class="tvshows"' not in item
                        and "class='tvshows'" not in item
                        and "/tvshows/" not in item
                    ):
                        continue
                    if (
                        not is_series
                        and 'class="movies"' not in item
                        and "class='movies'" not in item
                        and "/movies/" not in item
                    ):
                        continue

                    title_div = client.parseDOM(
                        item, "div", attrs={"class": "title"}
                    )
                    if not title_div:
                        continue
                    item_title = client.parseDOM(title_div[0], "a")
                    item_url = client.parseDOM(title_div[0], "a", ret="href")
                    if not item_title or not item_url:
                        continue
                    item_title = re.sub(
                        r"\s*\(\d{4}.*?\)",
                        "",
                        client.replaceHTMLCodes(item_title[0]),
                    ).strip()
                    item_url = item_url[0].strip()
                    if "/%s/" % target_type not in item_url:
                        continue
                    if item_url in seen_urls:
                        continue

                    clean_item = cleantitle.get(item_title)
                    norm_item = cleantitle.get(cleantitle.normalize(item_title))
                    if not clean_item:
                        continue
                    exact = (
                        (clean_title and clean_item == clean_title)
                        or (clean_local and clean_item == clean_local)
                        or (norm_title and norm_item == norm_title)
                        or (norm_local and norm_item == norm_local)
                    )
                    partial = (
                        (
                            clean_title
                            and len(clean_title) >= 4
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
                            and len(clean_local) >= 4
                            and (
                                clean_local in clean_item
                                or (
                                    len(clean_item) >= 4
                                    and clean_item in clean_local
                                )
                            )
                        )
                        or (
                            norm_local
                            and len(norm_local) >= 4
                            and (
                                norm_local in norm_item
                                or (
                                    len(norm_item) >= 4
                                    and norm_item in norm_local
                                )
                            )
                        )
                    )
                    if not (exact or partial):
                        continue

                    meta_year = client.parseDOM(
                        item, "span", attrs={"class": "year"}
                    )
                    item_year_raw = meta_year[0].strip()[:4] if meta_year else ""
                    item_year = (
                        int(item_year_raw) if item_year_raw.isdigit() else None
                    )
                    if target_year and item_year and abs(item_year - target_year) > 1:
                        continue

                    seen_urls.add(item_url)
                    exact_year = bool(target_year and item_year == target_year)
                    candidates.append((exact, exact_year, item_url))

                if candidates:
                    candidates.sort(key=lambda x: (x[0], x[1]), reverse=True)
                    return candidates[0][2]

                # Fallback: check original title on detail pages if localized search missed
                for item in items[:5]:
                    if is_series and "/tvshows/" not in item:
                        continue
                    if not is_series and "/movies/" not in item:
                        continue
                    title_div = client.parseDOM(
                        item, "div", attrs={"class": "title"}
                    )
                    if not title_div:
                        continue
                    item_url_list = client.parseDOM(
                        title_div[0], "a", ret="href"
                    )
                    if not item_url_list:
                        continue
                    detail_url = item_url_list[0].strip()
                    if not detail_url or detail_url in checked_detail_urls:
                        continue
                    meta_year = client.parseDOM(
                        item, "span", attrs={"class": "year"}
                    )
                    item_year_raw = meta_year[0].strip()[:4] if meta_year else ""
                    item_year = (
                        int(item_year_raw) if item_year_raw.isdigit() else None
                    )
                    if target_year and item_year and abs(item_year - target_year) > 1:
                        continue
                    checked_detail_urls.add(detail_url)
                    detail_html = self._fetch(detail_url, xhr=True)
                    if not detail_html:
                        continue
                    orig_m = re.search(
                        r'EREDETI[^<]*CÍM</b>\s*<span[^>]*class="valor"[^>]*>(.*?)</span>',
                        detail_html,
                        re.S | re.I,
                    )
                    if orig_m:
                        orig_clean = cleantitle.get(
                            client.replaceHTMLCodes(orig_m.group(1))
                        )
                        if orig_clean and orig_clean in (
                            t for t in (clean_title, clean_local) if t
                        ):
                            return detail_url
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
        return self._search(title, localtitle, year, False, aliases=aliases)

    def tvshow(self, imdb, tvdb, tvshowtitle, localtvshowtitle, aliases, year):
        return self._search(
            tvshowtitle, localtvshowtitle, year, True, aliases=aliases
        )

    def episode(self, url, imdb, tvdb, title, premiered, season, episode):
        try:
            if not url:
                return
            try:
                target_season = int(str(season).strip())
                target_episode = int(str(episode).strip())
            except (ValueError, TypeError):
                return

            html = self._fetch(url, xhr=True)
            if not html:
                return

            seasons = client.parseDOM(html, "div", attrs={"class": "se-c"})
            for se_block in seasons:
                se_num = client.parseDOM(
                    se_block, "span", attrs={"class": "se-t.*?"}
                )
                if not se_num:
                    continue
                se_text = se_num[0].strip()
                if not se_text.isdigit() or int(se_text) != target_season:
                    continue
                ep_items = client.parseDOM(se_block, "li")
                for ep_item in ep_items:
                    num = client.parseDOM(
                        ep_item, "div", attrs={"class": "numerando"}
                    )
                    if not num:
                        continue
                    parts = [p.strip() for p in num[0].split("-")]
                    if len(parts) < 2 or not parts[1].isdigit():
                        continue
                    if int(parts[1]) != target_episode:
                        continue
                    ep_title_div = client.parseDOM(
                        ep_item, "div", attrs={"class": "episodiotitle"}
                    )
                    if not ep_title_div:
                        continue
                    ep_href = client.parseDOM(ep_title_div[0], "a", ret="href")
                    if ep_href:
                        return ep_href[0].strip()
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

    def _detect_quality(self, opt_title, page_title=""):
        opt = (opt_title or "").lower()
        if re.search(r"\b(?:hdcam|hdts|camrip|cam|ts|tc|telesync)\b", opt):
            return "CAM"
        if re.search(r"\b(?:4k|2160p?|uhd)\b", opt):
            return "4K"
        if re.search(r"\b(?:1440p?|2k|qhd)\b", opt):
            return "1440p"
        if re.search(r"\b(?:1080p?|fhd)\b", opt):
            return "1080p"
        if re.search(r"\b(?:720p?|hd|hdrip|web-?dl|bluray)\b", opt):
            return "720p"

        # Only check unambiguous resolution/CAM tags as whole words on page_title
        page = (page_title or "").lower()
        if re.search(r"\b(?:hdcam|hdts|camrip)\b", page):
            return "CAM"
        if re.search(r"\b(?:4k|2160p|uhd)\b", page):
            return "4K"
        if re.search(r"\b1440p\b", page):
            return "1440p"
        if re.search(r"\b1080p\b", page):
            return "1080p"
        if re.search(r"\b720p\b", page):
            return "720p"
        return "SD"

    def _detect_info(self, opt_title, page_title=""):
        opt = (opt_title or "").lower()
        if re.search(r"\b(?:felirat(?:os)?|subbed|hunsub|engsub)\b", opt):
            return "felirat"
        if re.search(r"\b(?:szinkron(?:os)?|magyar|hun|dubbed)\b", opt):
            return "szinkron"

        page = (page_title or "").lower()
        if re.search(r"\b(?:felirat(?:os)?|subbed|hunsub)\b", page):
            return "felirat"
        if re.search(r"\b(?:szinkron(?:os)?|magyar|hun)\b", page):
            return "szinkron"
        return ""

    def _decrypt_rpmshare(self, hex_payload):
        encrypted = bytes.fromhex(hex_payload.strip())
        decrypter = pyaes.Decrypter(
            pyaes.AESModeOfOperationCBC(self.rpm_key, self.rpm_iv)
        )
        plain = decrypter.feed(encrypted) + decrypter.feed()
        return plain.decode("utf-8", errors="ignore")

    def _expand_rpmshare(self, embed_url, quality, info):
        results = []
        video_id = (
            embed_url.split("/#", 1)[1].strip()
            if "/#" in embed_url
            else embed_url.rstrip("/").split("/")[-1]
        )
        video_id = video_id.split("?", 1)[0].split("&", 1)[0].strip()
        if not video_id:
            return results

        parsed_embed = urlparse(embed_url)
        rpm_base = (
            "%s://%s" % (parsed_embed.scheme or "https", parsed_embed.netloc)
            if parsed_embed.netloc
            else self.rpm_host
        )
        rpm_netloc = parsed_embed.netloc or "rpmshare.rpmstream.live"

        rpm_cookie = (
            client.request(
                rpm_base + "/",
                headers={
                    "Referer": self.base_link + "/",
                    "User-Agent": self.user_agent,
                },
                output="cookie",
                use_pool=True,
                timeout="10",
            )
            or ""
        )

        api_url = "%s/api/v1/video?id=%s&w=2048&h=1152&r=hdmozi.hu" % (
            rpm_base,
            quote_plus(video_id),
        )
        resp_hex = client.request(
            api_url,
            cookie=rpm_cookie or None,
            headers={
                "Referer": rpm_base + "/",
                "User-Agent": self.user_agent,
            },
            use_pool=True,
            decode=True,
            timeout="15",
        )
        if not resp_hex:
            pub_url = "%s/api/public/resolve?file1=%s&host=%s" % (
                rpm_base,
                quote_plus(video_id),
                quote_plus(rpm_netloc),
            )
            pub_resp = client.request(
                pub_url,
                cookie=rpm_cookie or None,
                headers={
                    "Referer": rpm_base + "/",
                    "User-Agent": self.user_agent,
                    "X-Forwarded-Host": rpm_netloc,
                },
                use_pool=True,
                decode=True,
                timeout="15",
            )
            if pub_resp:
                try:
                    pub_json = json.loads(pub_resp)
                    target = (
                        pub_json.get("url")
                        if isinstance(pub_json, dict)
                        else None
                    )
                    if target and isinstance(target, str):
                        results.append(
                            {
                                "source": source_utils.top_domain(target)
                                or "rpmshare",
                                "quality": quality if quality != "SD" else "HD",
                                "language": "hu",
                                "info": info,
                                "url": target,
                                "direct": False,
                                "debridonly": False,
                            }
                        )
                except Exception:
                    pass
            return results

        decoded_blob = self._decrypt_rpmshare(resp_hex)
        header_parts = [
            "User-Agent=" + quote(self.user_agent),
            "Referer=" + quote(rpm_base + "/"),
        ]
        if rpm_cookie:
            header_parts.append("Cookie=" + quote(rpm_cookie))
        header_suffix = "|" + "&".join(header_parts)

        src_url = None
        cf_val = None
        try:
            parsed_json = json.loads(decoded_blob)
            if isinstance(parsed_json, dict):
                src_url = parsed_json.get("source")
                cf_val = parsed_json.get("cf")
        except Exception:
            source_m = re.search(r'"source"\s*:\s*"([^"]+)"', decoded_blob)
            if source_m:
                src_url = source_m.group(1).replace("\\/", "/")
            cf_m = re.search(r'"cf"\s*:\s*"([^"]+)"', decoded_blob)
            if cf_m:
                cf_val = cf_m.group(1).replace("\\/", "/")

        if src_url and isinstance(src_url, str):
            results.append(
                {
                    "source": "rpmshare",
                    "quality": quality if quality != "SD" else "HD",
                    "language": "hu",
                    "info": info,
                    "url": src_url + header_suffix,
                    "direct": True,
                    "debridonly": False,
                }
            )

        if cf_val and isinstance(cf_val, str):
            cf_url = (
                cf_val
                if cf_val.startswith("http")
                else urljoin(self.rpm_host + "/", cf_val.lstrip("/"))
            )
            results.append(
                {
                    "source": "rpmshare",
                    "quality": quality if quality != "SD" else "HD",
                    "language": "hu",
                    "info": (info + " (alt)").strip(),
                    "url": cf_url + header_suffix,
                    "direct": True,
                    "debridonly": False,
                }
            )
        return results

    def _expand_avcaption(self, embed_url, quality, info):
        results = []
        m = re.search(r"/watch/([a-f0-9]{16,})", embed_url) or re.search(
            r"([a-f0-9]{32})", embed_url
        )
        if not m:
            return results
        stream_id = m.group(1)
        token_resp = client.request(
            "%s/api/stream/%s/token" % (self.avcaption_host, stream_id),
            headers={
                "User-Agent": self.user_agent,
                "Referer": embed_url,
                "X-Requested-With": "XMLHttpRequest",
                "Accept": "application/json, text/plain, */*",
            },
            decode=True,
            timeout="15",
        )
        if not token_resp:
            return results
        data = json.loads(token_resp)
        master_m3u8 = data.get("master_m3u8") or ""
        playlist_token = data.get("playlist_token") or ""
        variants = data.get("variants") or []

        stream_urls = []
        lines = [line.strip() for line in master_m3u8.splitlines() if line.strip()]
        for idx, line in enumerate(lines):
            if line.startswith("#EXT-X-STREAM-INF"):
                for j in range(idx + 1, len(lines)):
                    if not lines[j].startswith("#"):
                        rel = lines[j]
                        full = urljoin(self.avcaption_host + "/", rel)
                        stream_urls.append(full)
                        break

        if not stream_urls and playlist_token:
            for v in variants:
                label = v.get("label", "") if isinstance(v, dict) else ""
                stream_urls.append(
                    "%s/api/stream/%s/playlist?token=%s&v=%s"
                    % (
                        self.avcaption_host,
                        stream_id,
                        quote_plus(str(playlist_token)),
                        quote_plus(str(label)),
                    )
                )

        for surl in stream_urls:
            vm = re.search(r"[?&]v=([^&]+)", surl)
            q = (
                source_utils.label_to_quality(vm.group(1))
                if vm
                else quality
            )
            results.append(
                {
                    "source": "avcaption",
                    "quality": q,
                    "language": "hu",
                    "info": info,
                    "url": surl + "|User-Agent=" + quote(self.user_agent),
                    "direct": True,
                    "debridonly": False,
                }
            )
        return results

    def sources(self, url, hostDict, hostprDict):
        sources = []
        try:
            if not url:
                return sources
            html = self._fetch(url, xhr=True)
            if not html:
                return sources

            page_title = ""
            h1 = client.parseDOM(html, "h1")
            if h1:
                page_title = client.replaceHTMLCodes(h1[0])

            player_ul = client.parseDOM(html, "ul", attrs={"id": "playeroptionsul"})
            if player_ul:
                lis = re.findall(r"<li([^>]*)>(.*?)</li>", player_ul[0], re.S)
            else:
                lis = re.findall(
                    r"<li([^>]*dooplay_player_option[^>]*)>(.*?)</li>",
                    html,
                    re.S,
                )
            if not lis:
                log_utils.log(
                    "hdmozi: no player options found on %s" % url,
                    log_utils.LOGWARNING,
                )
                return sources
            ajax_url = urljoin(self.base_link, self.ajax_link)

            options = []
            for attrs, inner in lis:
                if "dooplay_player_option" not in attrs:
                    continue
                dp = re.search(r'data-post=[\'"]([^\'"]+)[\'"]', attrs)
                dt = re.search(r'data-type=[\'"]([^\'"]+)[\'"]', attrs)
                dn = re.search(r'data-nume=[\'"]([^\'"]+)[\'"]', attrs)
                if not (dp and dt and dn):
                    continue
                if dn.group(1).lower() == "trailer":
                    continue

                title_span = client.parseDOM(inner, "span", attrs={"class": "title"})
                opt_title = client.replaceHTMLCodes(title_span[0]) if title_span else ""
                if "trailer" in opt_title.lower():
                    continue
                options.append((dp.group(1), dt.group(1), dn.group(1), opt_title))

            def _process_option(opt):
                post_id, data_type, data_nume, opt_title = opt
                opt_sources = []
                try:
                    resp = self._fetch(
                        ajax_url,
                        post={
                            "action": "doo_player_ajax",
                            "post": post_id,
                            "nume": data_nume,
                            "type": data_type,
                        },
                        referer=url,
                        xhr=True,
                    )
                    if not resp:
                        return opt_sources
                    try:
                        embed_url = (json.loads(resp).get("embed_url") or "").strip()
                    except Exception:
                        return opt_sources
                    if not embed_url:
                        return opt_sources
                    if embed_url.startswith("//"):
                        embed_url = "https:" + embed_url

                    quality = self._detect_quality(opt_title, page_title)
                    info = self._detect_info(opt_title, page_title)
                    embed_host = (urlparse(embed_url).hostname or "").lower()

                    if (
                        embed_host == "rpmstream.live"
                        or embed_host.endswith(".rpmstream.live")
                        or "rpmshare" in embed_host
                    ):
                        try:
                            opt_sources.extend(
                                self._expand_rpmshare(embed_url, quality, info)
                            )
                        except Exception:
                            log_utils.log(
                                "hdmozi rpmshare expand error: %s"
                                % traceback.format_exc(),
                                log_utils.LOGDEBUG,
                            )
                    elif (
                        embed_host == "avcaption.com"
                        or embed_host.endswith(".avcaption.com")
                    ):
                        try:
                            opt_sources.extend(
                                self._expand_avcaption(embed_url, quality, info)
                            )
                        except Exception:
                            log_utils.log(
                                "hdmozi avcaption expand error: %s"
                                % traceback.format_exc(),
                                log_utils.LOGDEBUG,
                            )
                    elif (
                        embed_host.endswith(".sssrr.org")
                        or embed_host == "sssrr.org"
                        or ".sora" in embed_host
                    ):
                        opt_sources.append(
                            {
                                "source": source_utils.top_domain(embed_url) or "direct",
                                "quality": quality,
                                "language": "hu",
                                "info": info,
                                "url": embed_url,
                                "direct": True,
                                "debridonly": False,
                            }
                        )
                    else:
                        valid, host = source_utils.is_host_valid(embed_url, hostDict)
                        if not valid and source_utils.is_streamplay_host(embed_url):
                            valid = True
                            host = source_utils.top_domain(embed_url) or "streamplay"
                        if not valid:
                            try:
                                import resolveurl

                                if resolveurl.HostedMediaFile(embed_url).valid_url():
                                    valid = True
                                    host = (
                                        source_utils.top_domain(embed_url)
                                        or embed_host
                                    )
                            except Exception:
                                pass
                        if not valid and "abyss" in embed_host:
                            valid = True
                            host = "abyssplayer"
                        if valid:
                            opt_sources.append(
                                {
                                    "source": client.replaceHTMLCodes(host),
                                    "quality": quality,
                                    "language": "hu",
                                    "info": info,
                                    "url": embed_url,
                                    "direct": False,
                                    "debridonly": False,
                                }
                            )
                        else:
                            log_utils.log(
                                "hdmozi: unsupported host %s" % embed_host,
                                log_utils.LOGWARNING,
                            )
                except Exception:
                    log_utils.log(
                        "hdmozi option error (%s): %s"
                        % (opt_title, traceback.format_exc()),
                        log_utils.LOGDEBUG,
                    )
                return opt_sources

            if len(options) > 1:
                for batch in workers.run_pool(_process_option, options, max_workers=3):
                    if batch:
                        sources.extend(batch)
            elif len(options) == 1:
                sources.extend(_process_option(options[0]))
            if options and not sources:
                log_utils.log(
                    "hdmozi: %d player options yielded 0 playable sources (%s)"
                    % (len(options), url),
                    log_utils.LOGWARNING,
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
        return source_utils.resolve_streamplay(url)
