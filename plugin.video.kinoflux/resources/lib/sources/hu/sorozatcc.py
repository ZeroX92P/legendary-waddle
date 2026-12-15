# -*- coding: utf-8 -*-

import re
import traceback
from json import JSONDecodeError, dumps, loads
from urllib.parse import urljoin

from resources.lib.modules import cleantitle, client, log_utils, source_utils


def _merge_cookies(*cookie_strings):
    merged = {}
    for cs in cookie_strings:
        for item in (cs or "").split(";"):
            if "=" in item:
                name, value = item.strip().split("=", 1)
                if name:
                    merged[name] = value
    return "; ".join("%s=%s" % kv for kv in merged.items())


class Qualities:
    def __init__(self):
        self.quality = {
            "1": "DVD",
            "2": "HCHDRip",
            "3": "CAM",
            "4": "DVD-Mozis hang",
            "5": "TS",
            "6": "TC",
            "7": "Ismeretlen",
            "8": "HD",
        }

    def get(self, quality):
        if isinstance(quality, int):
            quality = str(quality)
        return self.quality.get(quality, "Ismeretlen")


class source:
    def __init__(self):
        self.priority = 1
        self.language = ["hu"]
        self.domains = ["sorozat.cc"]
        self.base_link = "https://sorozat.cc"
        self.update_link = "/livewire/update"
        self.user_agent = client.agent()

    def _fetch(
        self,
        url,
        post=None,
        cookie=None,
        headers=None,
        referer=None,
        livewire=False,
        timeout="15",
    ):
        hdrs = {"User-Agent": self.user_agent}
        if livewire:
            hdrs["Content-Type"] = "application/json"
            hdrs["X-Livewire"] = ""
            hdrs["Origin"] = self.base_link
        if headers:
            hdrs.update(headers)
        last_res = None
        for use_pool in (True, False):
            res = client.request(
                url,
                post=post,
                cookie=cookie,
                headers=hdrs,
                referer=referer or (self.base_link + "/"),
                output="extended",
                error=True,
                decode=True,
                use_pool=use_pool,
                timeout=timeout,
            )
            last_res = res
            if res and res[0] and str(res[1]).startswith("2"):
                low = res[0][:800].lower()
                if "just a moment" not in low and "egy pillanat" not in low:
                    return res
        if last_res:
            log_utils.log(
                "sorozatcc: HTTP %s for %s" % (last_res[1], url),
                log_utils.LOGWARNING,
            )
        else:
            log_utils.log(
                "sorozatcc: empty response for %s" % url,
                log_utils.LOGWARNING,
            )
        return None

    def getURL(self, imdb, title, localtitle, year, searchType, aliases=None):
        try:
            res = self._fetch(self.base_link)
            if not res:
                return
            url_content, _, _, _, cookies = res
            if not url_content:
                return
            csrf_token = self.getCsrfToken(url_content)
            if not csrf_token:
                log_utils.log(
                    "sorozatcc: missing CSRF token on homepage",
                    log_utils.LOGWARNING,
                )
                return

            wire_snapshots = self.getWireSnapshots(url_content)
            wire_snapshot = None
            for ws, ws_content in wire_snapshots:
                if "searchkeyword" in ws_content:
                    wire_snapshot = client.replaceHTMLCodes(ws)
                    break
            if not wire_snapshot:
                log_utils.log(
                    "sorozatcc: search snapshot not found on homepage",
                    log_utils.LOGWARNING,
                )
                return

            clean_title = cleantitle.get(title) if title else ""
            clean_localtitle = cleantitle.get(localtitle) if localtitle else ""
            alias_titles = (
                source_utils.aliases_to_array(aliases) if aliases else []
            )
            searched = set()

            search_queries = []
            for search_title in [localtitle, title] + alias_titles[:4]:
                if not search_title or not str(search_title).strip():
                    continue
                q1 = cleantitle.query(search_title)
                if q1:
                    search_queries.append(q1)
                q2 = " ".join(re.sub(r"[:\-–']+", " ", str(search_title)).split())
                if q2 and q2.lower() != (q1 or "").lower():
                    search_queries.append(q2)

            for query in search_queries:
                q_key = query.strip().lower()
                if not q_key or q_key in searched:
                    continue
                searched.add(q_key)

                post = {
                    "_token": csrf_token,
                    "components": [
                        {
                            "snapshot": wire_snapshot,
                            "updates": {
                                "searchkeyword": query,
                            },
                            "calls": [],
                        }
                    ],
                }
                post_bytes = dumps(post, separators=(",", ":")).encode("utf-8")
                update_res = self._fetch(
                    "%s%s" % (self.base_link, self.update_link),
                    post=post_bytes,
                    cookie=cookies,
                    livewire=True,
                )
                if not update_res:
                    continue
                resp_body, _, _, _, new_cookies = update_res
                cookies = _merge_cookies(cookies, new_cookies)
                if not resp_body:
                    continue
                try:
                    resp_json = loads(resp_body)
                except (JSONDecodeError, ValueError, TypeError):
                    continue
                try:
                    html = resp_json["components"][0]["effects"]["html"]
                except (KeyError, IndexError, TypeError):
                    continue
                if not html:
                    continue

                item_blocks = client.parseDOM(
                    html, "section", attrs={"class": "search-mega-section.*?"}
                )
                item_block_labels = client.parseDOM(
                    html,
                    "section",
                    attrs={"class": "search-mega-section.*?"},
                    ret="aria-label",
                )
                item_block = None
                for blk, lbl in zip(item_blocks, item_block_labels):
                    if searchType == lbl:
                        item_block = blk
                        break
                if item_block is None:
                    log_utils.log(
                        "sorozatcc: section %s missing in %s (query=%s)"
                        % (searchType, item_block_labels, query),
                        log_utils.LOGWARNING,
                    )
                    continue

                items = client.parseDOM(
                    item_block,
                    "a",
                    attrs={"class": "list-group-item list-group-item-action.*?"},
                )
                item_links = client.parseDOM(
                    item_block,
                    "a",
                    attrs={"class": "list-group-item list-group-item-action.*?"},
                    ret="href",
                )
                final_items = []
                for item, item_link in zip(items, item_links):
                    item_link = client.replaceHTMLCodes(item_link).strip()
                    item_link = urljoin(self.base_link, item_link)
                    if not item_link:
                        continue
                    titles = client.parseDOM(
                        item, "h6", attrs={"class": "mb-1"}
                    )
                    if not titles:
                        continue
                    item_title = client.replaceHTMLCodes(titles[0])
                    years = client.parseDOM(
                        item, "p", attrs={"class": "small mb-1"}
                    )
                    item_year = (
                        client.replaceHTMLCodes(years[0]).strip()
                        if years
                        else ""
                    )
                    clean_item = cleantitle.get(item_title)
                    if not clean_item:
                        continue
                    exact = (clean_title and clean_item == clean_title) or (
                        clean_localtitle and clean_item == clean_localtitle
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
                            clean_localtitle
                            and len(clean_localtitle) >= 4
                            and (
                                clean_localtitle in clean_item
                                or (
                                    len(clean_item) >= 4
                                    and clean_item in clean_localtitle
                                )
                            )
                        )
                    )
                    if exact or partial:
                        final_items.append((exact, item_year == str(year or ""), item_link))
                if final_items:
                    final_items.sort(key=lambda x: (x[0], x[1]), reverse=True)
                    return final_items[0][2]
            log_utils.log(
                "sorozatcc: getURL 0 matches (type=%s imdb=%s queries=%s)"
                % (searchType, imdb, list(searched)),
                log_utils.LOGWARNING,
            )
        except Exception:
            log_utils.log(
                ">>>> %s TRACE <<<<\n%s"
                % (
                    __file__.replace("\\", "/").rsplit("/", 1)[-1].split(".")[0],
                    traceback.format_exc(),
                ),
                log_utils.LOGWARNING,
            )
        return

    @staticmethod
    def _imdb_matches(url_content, imdb):
        imdb_id = str(imdb or "").strip()
        if not re.match(r"^tt\d+$", imdb_id, re.I):
            return True
        imdb_links = client.parseDOM(
            url_content,
            "a",
            attrs={"href": r"https?://(?:www\.)?imdb\.com/title/.+?"},
            ret="href",
        )
        if not imdb_links:
            return True
        href = client.replaceHTMLCodes(imdb_links[0])
        return bool(
            re.search(r"/title/%s(?:/|\b|\?|$)" % re.escape(imdb_id), href, re.I)
        )

    def movie(self, imdb, title, localtitle, aliases, year):
        try:
            movie_url = self.getURL(
                imdb, title, localtitle, year, "Filmek", aliases=aliases
            )
            if not movie_url:
                return
            res = self._fetch(movie_url)
            if not res or not res[0]:
                return
            if not self._imdb_matches(res[0], imdb):
                log_utils.log(
                    "sorozatcc: episode imdb mismatch (%s on %s)"
                    % (imdb, season_url),
                    log_utils.LOGWARNING,
                )
                return
            return {"type": "movie", "url": movie_url}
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
        return self.getURL(
            imdb,
            tvshowtitle,
            localtvshowtitle,
            year,
            "Sorozatok",
            aliases=aliases,
        )

    def episode(self, url, imdb, tvdb, title, premiered, season, episode):
        try:
            if not url:
                return
            season_url = "%s/evad/%s" % (url.rstrip("/"), season)
            res = self._fetch(season_url)
            if not res or not res[0]:
                return
            if not self._imdb_matches(res[0], imdb):
                log_utils.log(
                    "sorozatcc: episode imdb mismatch (%s on %s)"
                    % (imdb, season_url),
                    log_utils.LOGWARNING,
                )
                return
            return {
                "type": "episode",
                "url": season_url,
                "episode": str(episode),
            }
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

    def _extract_movie_items(self, movie_url):
        items = []
        res = self._fetch(movie_url)
        if not res:
            return items
        url_content, _, _, _, cookies = res
        if not url_content:
            return items
        csrf_token = self.getCsrfToken(url_content)
        if not csrf_token:
            return items
        wire_snapshots = self.getWireSnapshots(url_content)
        link_snapshot = None
        embed_snapshot = None
        for wire_snapshot, wire_snapshot_content in wire_snapshots:
            if "getLinks()" in wire_snapshot_content:
                link_snapshot = client.replaceHTMLCodes(wire_snapshot)
            elif "getEmbedVideo" in wire_snapshot_content:
                embed_snapshot = client.replaceHTMLCodes(wire_snapshot)

        if link_snapshot:
            try:
                post = {
                    "_token": csrf_token,
                    "components": [
                        {
                            "snapshot": link_snapshot,
                            "updates": {},
                            "calls": [
                                {
                                    "path": "",
                                    "method": "getLinks",
                                    "params": [],
                                }
                            ],
                        }
                    ],
                }
                post_bytes = dumps(post, separators=(",", ":")).encode("utf-8")
                res_links = self._fetch(
                    "%s%s" % (self.base_link, self.update_link),
                    post=post_bytes,
                    cookie=cookies,
                    referer=movie_url,
                    livewire=True,
                )
                if res_links and res_links[0]:
                    cookies = _merge_cookies(cookies, res_links[4])
                    link_data = loads(res_links[0])
                    html = link_data["components"][0]["effects"]["html"]
                    tables = client.parseDOM(
                        html, "div", attrs={"class": "table-responsive.*?"}
                    )
                    if tables:
                        table = tables[0]
                        theads = client.parseDOM(table, "thead")
                        tbodys = client.parseDOM(table, "tbody")
                        if theads and tbodys:
                            ths = client.parseDOM(theads[0], "th")
                            if (
                                "Minőség" in ths
                                and "Nyelv" in ths
                                and "Megnyitás" in ths
                            ):
                                quality_index = ths.index("Minőség")
                                language_index = ths.index("Nyelv")
                                watch_index = ths.index("Megnyitás")
                                max_idx = max(
                                    quality_index, language_index, watch_index
                                )
                                for row in client.parseDOM(tbodys[0], "tr"):
                                    cols = client.parseDOM(row, "td")
                                    if len(cols) <= max_idx:
                                        continue
                                    if (
                                        cols[quality_index]
                                        and cols[language_index]
                                        and cols[watch_index]
                                    ):
                                        hrefs = client.parseDOM(
                                            cols[watch_index], "a", ret="href"
                                        )
                                        if not hrefs:
                                            continue
                                        items.append(
                                            {
                                                "link": client.replaceHTMLCodes(
                                                    hrefs[0]
                                                ).strip(),
                                                "quality": client.replaceHTMLCodes(
                                                    cols[quality_index]
                                                ),
                                                "language": client.replaceHTMLCodes(
                                                    cols[language_index]
                                                ),
                                            }
                                        )
            except Exception:
                log_utils.log(
                    "sorozatcc movie link_snapshot error: %s"
                    % traceback.format_exc(),
                    log_utils.LOGDEBUG,
                )

        if embed_snapshot:
            try:
                post = {
                    "_token": csrf_token,
                    "components": [
                        {
                            "snapshot": embed_snapshot,
                            "updates": {},
                            "calls": [
                                {
                                    "path": "",
                                    "method": "getEmbedVideo",
                                    "params": [],
                                }
                            ],
                        }
                    ],
                }
                post_bytes = dumps(post, separators=(",", ":")).encode("utf-8")
                res_embed = self._fetch(
                    "%s%s" % (self.base_link, self.update_link),
                    post=post_bytes,
                    cookie=cookies,
                    referer=movie_url,
                    livewire=True,
                )
                if res_embed and res_embed[0]:
                    cookies = _merge_cookies(cookies, res_embed[4])
                    embed_data = loads(res_embed[0])
                    html = embed_data["components"][0]["effects"]["html"]
                    iframes = client.parseDOM(html, "iframe", ret="src")
                    if iframes:
                        items.append(
                            {
                                "link": client.replaceHTMLCodes(
                                    iframes[0]
                                ).strip(),
                                "quality": "SD",
                                "language": "hu",
                            }
                        )
            except Exception:
                log_utils.log(
                    "sorozatcc movie embed_snapshot error: %s"
                    % traceback.format_exc(),
                    log_utils.LOGDEBUG,
                )
        return items

    def _extract_episode_items(self, season_url, episode):
        items = []
        res = self._fetch(season_url)
        if not res:
            return items
        url_content, _, _, _, cookies = res
        if not url_content:
            return items
        csrf_token = self.getCsrfToken(url_content)
        wire_snapshot = None
        for ws, ws_content in self.getWireSnapshots(url_content):
            if "getLinks(" in ws_content or "setIframeUrl(" in ws_content:
                wire_snapshot = client.replaceHTMLCodes(ws)
                break
        if not wire_snapshot or not csrf_token:
            log_utils.log(
                "sorozatcc: missing snapshot/csrf on %s" % season_url,
                log_utils.LOGWARNING,
            )
            return items

        tables = client.parseDOM(
            url_content, "table", attrs={"class": "table project-list-table.*?"}
        )
        if not tables:
            log_utils.log(
                "sorozatcc: no project-list-table on %s" % season_url,
                log_utils.LOGWARNING,
            )
            return items
        table = tables[0]
        theads = client.parseDOM(table, "thead")
        tbodys = client.parseDOM(table, "tbody")
        if not theads or not tbodys:
            log_utils.log(
                "sorozatcc: missing thead/tbody on %s" % season_url,
                log_utils.LOGWARNING,
            )
            return items

        ths = client.parseDOM(theads[0], "th")
        if "Rész" not in ths or "Linkek" not in ths or "Lejátszás" not in ths:
            log_utils.log(
                "sorozatcc: unexpected headers %s on %s" % (ths, season_url),
                log_utils.LOGWARNING,
            )
            return items
        # "Borító" renders as a <th> inside <tbody> rows too, so any header
        # after it is shifted by one relative to the <td> list of a row
        borito_index = ths.index("Borító") if "Borító" in ths else None

        def td_index(name):
            idx = ths.index(name)
            if borito_index is not None and idx > borito_index:
                idx -= 1
            return idx

        episode_index = td_index("Rész")
        view_button_index = td_index("Linkek")
        play_button_index = td_index("Lejátszás")

        try:
            target_ep_num = int(str(episode).strip())
        except (ValueError, TypeError):
            target_ep_num = None

        clean_tbody = tbodys[0]
        while True:
            stripped_tbody = re.sub(
                r"<table\b[^>]*>(?:(?!<table\b).)*?</table>",
                "",
                clean_tbody,
                flags=re.S | re.I,
            )
            if stripped_tbody == clean_tbody:
                break
            clean_tbody = stripped_tbody

        matched_ep = False
        rows = client.parseDOM(clean_tbody, "tr")
        for row in rows:
            if "Minőség" in row:
                continue
            cols = client.parseDOM(row, "td")
            if len(cols) <= episode_index:
                continue
            ep_cell = re.sub(
                r"\s+",
                " ",
                re.sub(r"<[^>]+>", "", client.replaceHTMLCodes(cols[episode_index])),
            ).strip()
            ep_m = re.match(r"^0*(\d+)\.\s*rész$", ep_cell, re.I)
            if ep_m and target_ep_num is not None:
                if int(ep_m.group(1)) != target_ep_num:
                    continue
            elif ep_cell != "%s. rész" % episode:
                continue
            matched_ep = True

            if len(cols) > view_button_index:
                try:
                    view_buttons = client.parseDOM(
                        cols[view_button_index],
                        "button",
                        attrs={"wire:click": ".*?"},
                        ret="wire:click",
                    )
                    if view_buttons:
                        m = re.search(
                            r"getLinks\((\d+),\s*(\d+),\s*(\d+)\)",
                            view_buttons[0],
                        )
                        if m:
                            post = {
                                "_token": csrf_token,
                                "components": [
                                    {
                                        "snapshot": wire_snapshot,
                                        "updates": {},
                                        "calls": [
                                            {
                                                "path": "",
                                                "method": "getLinks",
                                                "params": [
                                                    m.group(1),
                                                    m.group(2),
                                                    m.group(3),
                                                ],
                                            }
                                        ],
                                    }
                                ],
                            }
                            post_bytes = dumps(
                                post, separators=(",", ":")
                            ).encode("utf-8")
                            res_ep = self._fetch(
                                "%s%s" % (self.base_link, self.update_link),
                                post=post_bytes,
                                cookie=cookies,
                                referer=season_url,
                                livewire=True,
                            )
                            if res_ep and res_ep[0]:
                                cookies = _merge_cookies(cookies, res_ep[4])
                                ep_json = loads(res_ep[0])
                                snap_str = ep_json["components"][0]["snapshot"]
                                links_data = loads(snap_str)["data"]["links"]
                                if links_data and isinstance(
                                    links_data[0], dict
                                ):
                                    for group in links_data[0].values():
                                        if not group:
                                            continue
                                        for entry in group[0]:
                                            if not entry:
                                                continue
                                            link_obj = entry[0]
                                            if (
                                                isinstance(link_obj, dict)
                                                and link_obj.get("link")
                                                and link_obj.get("quality")
                                                and link_obj.get("language")
                                            ):
                                                items.append(
                                                    {
                                                        "link": client.replaceHTMLCodes(
                                                            str(link_obj["link"])
                                                        ).strip(),
                                                        "quality": str(
                                                            link_obj["quality"]
                                                        ),
                                                        "language": str(
                                                            link_obj["language"]
                                                        ),
                                                    }
                                                )
                except Exception:
                    log_utils.log(
                        "sorozatcc episode getLinks error: %s"
                        % traceback.format_exc(),
                        log_utils.LOGDEBUG,
                    )

            if len(cols) > play_button_index:
                play_button_dub = ""
                play_button_href = ""
                play_button_quality = "SD"
                try:
                    alerts = client.parseDOM(
                        cols[play_button_index], "div", attrs={"role": "alert"}
                    )
                    if alerts:
                        play_button_dub = alerts[0]
                except Exception:
                    pass
                try:
                    hrefs = client.parseDOM(
                        cols[play_button_index], "a", ret="href"
                    )
                    if hrefs:
                        play_button_href = client.replaceHTMLCodes(
                            hrefs[0]
                        ).strip()
                except Exception:
                    pass
                if not play_button_href:
                    try:
                        btns = client.parseDOM(
                            cols[play_button_index],
                            "button",
                            attrs={"wire:click": ".*?"},
                            ret="wire:click",
                        )
                        if btns:
                            m = re.search(r"setIframeUrl\((.*)\)", btns[0])
                            if m:
                                raw_arg = client.replaceHTMLCodes(m.group(1)).strip()
                                rpc_m = re.match(r"^(\d+)\s*,\s*(\d+)$", raw_arg)
                                if rpc_m:
                                    ep_id = int(rpc_m.group(1))
                                    first_link_id = int(rpc_m.group(2))
                                    cur_snap = wire_snapshot
                                    cur_cookies = cookies
                                    queued = [(first_link_id, play_button_quality)]
                                    seen_link_ids = set()
                                    discovered_extra = False
                                    while queued:
                                        lid, lqual = queued.pop(0)
                                        if lid in seen_link_ids:
                                            continue
                                        seen_link_ids.add(lid)
                                        lw_post = dumps(
                                            {
                                                "_token": csrf_token,
                                                "components": [
                                                    {
                                                        "snapshot": cur_snap,
                                                        "updates": {},
                                                        "calls": [
                                                            {
                                                                "path": "",
                                                                "method": "setIframeUrl",
                                                                "params": [ep_id, lid],
                                                            }
                                                        ],
                                                    }
                                                ],
                                            },
                                            separators=(",", ":"),
                                        ).encode("utf-8")
                                        lw_res = self._fetch(
                                            "%s%s" % (self.base_link, self.update_link),
                                            post=lw_post,
                                            cookie=cur_cookies,
                                            referer=season_url,
                                            livewire=True,
                                        )
                                        if not lw_res or not lw_res[0]:
                                            continue
                                        cur_cookies = _merge_cookies(cur_cookies, lw_res[4])
                                        lw_comp = loads(lw_res[0])["components"][0]
                                        cur_snap = lw_comp["snapshot"]
                                        snap_data = loads(cur_snap).get("data") or {}
                                        eff_html = (lw_comp.get("effects") or {}).get("html") or ""
                                        embed_url = (
                                            snap_data.get("iframeVideo")
                                            or snap_data.get("embedUrl")
                                            or ""
                                        ).strip()
                                        if not embed_url and eff_html:
                                            im = re.search(
                                                r'<iframe[^>]+src=[\'"]([^\'"]+)[\'"]',
                                                eff_html,
                                                re.I,
                                            )
                                            if im:
                                                embed_url = client.replaceHTMLCodes(im.group(1)).strip()
                                        if embed_url:
                                            items.append(
                                                {
                                                    "link": client.replaceHTMLCodes(embed_url).strip(),
                                                    "quality": lqual or "SD",
                                                    "language": play_button_dub or "hu",
                                                }
                                            )
                                        if not discovered_extra and eff_html:
                                            discovered_extra = True
                                            for btn_tag in re.findall(
                                                r"<button\b[^>]*setIframeUrl\(%d,\s*\d+\)[^>]*>" % ep_id,
                                                eff_html,
                                                re.I,
                                            ):
                                                cm = re.search(
                                                    r"setIframeUrl\(%d,\s*(\d+)\)" % ep_id,
                                                    btn_tag,
                                                )
                                                if not cm:
                                                    continue
                                                nlid = int(cm.group(1))
                                                if nlid not in seen_link_ids:
                                                    tm = re.search(r'title=[\'"]([^\'"]*)[\'"]', btn_tag, re.I)
                                                    queued.append((nlid, tm.group(1) if tm else "SD"))
                                else:
                                    pb = loads(raw_arg)
                                    for link in pb.get("links") or []:
                                        if link.get("embed"):
                                            play_button_href = (
                                                client.replaceHTMLCodes(
                                                    str(link["embed"])
                                                ).strip()
                                            )
                                            play_button_dub = (
                                                link.get("language") or {}
                                            ).get("name", "")
                                            play_button_quality = Qualities().get(
                                                link.get("quality_id")
                                            )
                                            break
                    except Exception:
                        play_button_href = ""
                if play_button_href:
                    items.append(
                        {
                            "link": play_button_href,
                            "quality": play_button_quality,
                            "language": play_button_dub,
                        }
                    )
            break
        if not items:
            log_utils.log(
                "sorozatcc: _extract_episode_items empty (url=%s ep=%s matched_ep=%s rows=%d)"
                % (season_url, episode, matched_ep, len(rows)),
                log_utils.LOGWARNING,
            )
        return items

    def sources(self, url, hostDict, hostprDict):
        sources = []
        try:
            if not url:
                return sources
            if isinstance(url, dict):
                if url.get("type") == "movie":
                    raw_items = self._extract_movie_items(url.get("url"))
                elif url.get("type") == "episode":
                    raw_items = self._extract_episode_items(
                        url.get("url"), url.get("episode")
                    )
                else:
                    return sources
            elif isinstance(url, list):
                raw_items = url
            else:
                return sources

            seen_links = set()
            for item in raw_items or []:
                try:
                    link = client.replaceHTMLCodes(
                        str(item.get("link") or "")
                    ).strip()
                    if not link:
                        continue
                    if link.startswith("//"):
                        link = "https:" + link
                    if link in seen_links:
                        continue

                    valid, host = source_utils.is_host_valid(link, hostDict)
                    host = client.replaceHTMLCodes(host)
                    source_quality = str(item.get("quality") or "")
                    sq_lower = source_quality.lower()

                    quality = "SD"
                    info_parts = []
                    if "dvd-mozis" in sq_lower or "mozis hang" in sq_lower:
                        quality = "SD"
                        info_parts.append("(mozis hang)")
                    elif "hchdrip" in sq_lower:
                        quality = "HD"
                        info_parts.append("(HC)")
                    elif re.search(
                        r"\b(?:hdcam|hdts|camrip|cam|ts|tc)\b", sq_lower
                    ):
                        quality = "CAM"
                    elif (
                        "4k" in sq_lower
                        or "2160" in sq_lower
                        or "uhd" in sq_lower
                    ):
                        quality = "4K"
                    elif "1440" in sq_lower:
                        quality = "1440p"
                    elif "1080" in sq_lower or "fhd" in sq_lower:
                        quality = "1080p"
                    elif "720" in sq_lower:
                        quality = "720p"
                    elif re.search(r"\bhd\b", sq_lower):
                        quality = "HD"
                    elif "dvd" in sq_lower:
                        quality = "SD"

                    source_language = str(item.get("language") or "")
                    sl_lower = source_language.lower()
                    if "magyar szinkron" in sl_lower:
                        info_parts.append("szinkron")
                    elif "gépi fordítású magyar felirat" in sl_lower:
                        info_parts.append("gépi felirat")
                    elif "külföldi, magyar feliratot nem tartalmaz" in sl_lower:
                        info_parts.append("külföldi")
                    elif "magyar felirat" in sl_lower or "felirat" in sl_lower:
                        info_parts.append("felirat")

                    info = " ".join(info_parts).strip()

                    if (
                        not valid
                        and not source_utils.is_streamplay_host(host)
                        and not source_utils.is_streamplay_host(link)
                    ):
                        try:
                            import resolveurl

                            if resolveurl.HostedMediaFile(link).valid_url():
                                valid = True
                                host = source_utils.top_domain(link) or ""
                        except Exception:
                            pass

                    if (
                        valid
                        or source_utils.is_streamplay_host(host)
                        or source_utils.is_streamplay_host(link)
                    ):
                        if not host:
                            host = (
                                source_utils.top_domain(link) or "streamplay"
                            )
                        seen_links.add(link)
                        sources.append(
                            {
                                "source": client.replaceHTMLCodes(host),
                                "quality": quality,
                                "language": "hu",
                                "info": info,
                                "url": link,
                                "direct": False,
                                "debridonly": False,
                            }
                        )
                except Exception:
                    continue
            if raw_items and not sources:
                log_utils.log(
                    "sorozatcc: %d raw items filtered to 0 sources"
                    % len(raw_items),
                    log_utils.LOGWARNING,
                )
            return sources
        except Exception:
            log_utils.log(
                ">>>> %s TRACE <<<<\n%s"
                % (
                    __file__.replace("\\", "/").rsplit("/", 1)[-1].split(".")[0],
                    traceback.format_exc(),
                ),
                log_utils.LOGWARNING,
            )
            return sources

    def resolve(self, url):
        return source_utils.resolve_streamplay(url)

    def getCsrfToken(self, url_content):
        if not url_content:
            return None
        tokens = client.parseDOM(
            url_content,
            "script",
            attrs={"data-update-uri": self.update_link},
            ret="data-csrf",
        )
        return tokens[0] if tokens else None

    def getWireSnapshots(self, url_content):
        if not url_content:
            return []
        wire_snapshots = client.parseDOM(
            url_content,
            "div",
            attrs={"wire:snapshot": ".*?"},
            ret="wire:snapshot",
        )
        wire_snapshot_contents = client.parseDOM(
            url_content, "div", attrs={"wire:snapshot": ".*?"}
        )
        return list(zip(wire_snapshots, wire_snapshot_contents))
