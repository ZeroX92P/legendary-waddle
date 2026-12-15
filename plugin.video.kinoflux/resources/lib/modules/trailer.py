# -*- coding: utf-8 -*-

"""
KinoFlux — Trailer Resolver (IMDb + YouTube)
"""

import json
import re
import urllib.parse
from sys import argv

from resources.lib.modules import client, control, keystore

_YT_ID_RE = re.compile(r"(?:v=|youtu\.be/|embed/|shorts/)([A-Za-z0-9_-]{11})")


class trailer:
    def __init__(self):
        self.base_link = "https://www.youtube.com"
        self.youtubei_search_url = (
            "https://youtubei.googleapis.com/youtubei/v1/search"
            "?key=%s&prettyPrint=false" % keystore.get_key("yt_innertube")
        )
        self.youtubei_headers = {
            "Connection": "keep-alive",
            "User-Agent": "com.google.ios.youtube/19.09.3 (iPhone14,3; U; CPU iOS 15_6 like Mac OS X)",
            "Accept": "application/json",
            "Content-Type": "application/json",
            "X-Youtube-Client-Name": "5",
            "X-Youtube-Client-Version": "19.09.3",
            "Origin": "https://www.youtube.com",
        }

    def youtubei_search(self, query):
        return json.dumps(
            {
                "context": {
                    "client": {
                        "clientName": "IOS",
                        "clientVersion": "19.09.3",
                        "deviceModel": "iPhone14,3",
                        "userAgent": "com.google.ios.youtube/19.09.3 (iPhone14,3; U; CPU iOS 15_6 like Mac OS X)",
                        "hl": "en",
                        "timeZone": "UTC",
                        "utcOffsetMinutes": 0,
                    }
                },
                "query": query,
                "params": "EgIQAfABAQ==",
            }
        ).encode("utf-8")

    def play(self, name, url=None, windowedtrailer=0, imdb=None):
        try:
            resolved_url = self.worker(name, url, imdb)
            if not resolved_url:
                return

            title = control.infoLabel("listitem.title") or control.infoLabel("listitem.label") or (name or "")
            icon = control.infoLabel("listitem.icon") or ""

            item = control.item(path=resolved_url, offscreen=True)
            if icon:
                item.setArt({"icon": icon, "thumb": icon})
            control.set_info(item, {"title": title, "mediatype": "video"})

            try:
                handle = int(argv[1]) if len(argv) > 1 else -1
                if handle >= 0:
                    control.directory(handle, cacheToDisc=False)
            except Exception:
                pass

            control.player.play(resolved_url, item, bool(windowedtrailer))
            if windowedtrailer == 1:
                monitor = control.get_monitor()
                if monitor.waitForAbort(1.0):
                    return
                while control.player.isPlayingVideo() and not monitor.abortRequested():
                    if monitor.waitForAbort(1.0):
                        return
                dialog_id = control.getCurrentDialogId()
                if dialog_id and dialog_id != 9999:
                    control.execute("Dialog.Close(%s, true)" % dialog_id)
        except Exception:
            pass

    @staticmethod
    def _extract_yt_id(url):
        if not url:
            return None
        s = str(url).strip()
        if re.fullmatch(r"[A-Za-z0-9_-]{11}", s):
            return s
        m = _YT_ID_RE.search(s)
        if m:
            return m.group(1)
        qs = urllib.parse.parse_qs(urllib.parse.urlparse(s).query)
        if qs.get("v"):
            return qs["v"][0]
        return None

    def _youtube(self, name, url):
        vid_id = self._extract_yt_id(url)
        if vid_id:
            return self.resolve(vid_id)
        if name:
            return self.search(str(name) + " trailer")
        return None

    def _imdb(self, imdb):
        if not imdb or str(imdb) in ("0", ""):
            return None
        try:
            from resources.lib.modules import imdb as imdb_mod

            return imdb_mod.title_trailer(imdb)
        except Exception:
            return None

    def worker(self, name, url, imdb=None):
        imdb_url = self._imdb(imdb)
        if imdb_url:
            choice = control.selectDialog(["IMDb", "YouTube"], control.lang(32633))
            if choice == 0:
                return imdb_url
            if choice == 1:
                return self._youtube(name, url)
            return None
        return self._youtube(name, url)

    def search(self, query):
        try:
            raw = client.request(
                self.youtubei_search_url,
                post=self.youtubei_search(query),
                headers=self.youtubei_headers,
                decode=True,
                timeout="15",
            )
            if not raw:
                return None
            result = json.loads(raw)

            section_contents = (
                (result.get("contents") or {})
                .get("sectionListRenderer", {})
                .get("contents")
                or []
            )
            if not section_contents:
                return None
            items = (
                (section_contents[-1] or {})
                .get("itemSectionRenderer", {})
                .get("contents")
                or []
            )
            for i in items:
                try:
                    vid_id = (
                        i.get("elementRenderer", {})
                        .get("newElement", {})
                        .get("type", {})
                        .get("componentType", {})
                        .get("model", {})
                        .get("compactVideoModel", {})
                        .get("compactVideoData", {})
                        .get("onTap", {})
                        .get("innertubeCommand", {})
                        .get("coWatchWatchEndpointWrapperCommand", {})
                        .get("watchEndpoint", {})
                        .get("watchEndpoint", {})
                        .get("videoId")
                    )
                    if vid_id:
                        return self.resolve(vid_id)
                except Exception:
                    continue
        except Exception:
            return None
        return None

    def resolve(self, vid_id):
        if not vid_id:
            return None
        return "plugin://plugin.video.youtube/play/?video_id=%s" % urllib.parse.quote_plus(str(vid_id))
