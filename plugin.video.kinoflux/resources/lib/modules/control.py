# -*- coding: utf-8 -*-

"""
KinoFlux — Core Kodi Control & Compatibility Layer (Kodi 19–22)
"""

import os
import sys
import threading
import traceback
import urllib.parse

import xbmc
import xbmcaddon
import xbmcgui
import xbmcplugin
import xbmcvfs

addon = xbmcaddon.Addon
addItem = xbmcplugin.addDirectoryItem
item = xbmcgui.ListItem
directory = xbmcplugin.endOfDirectory
content = xbmcplugin.setContent
property = xbmcplugin.setProperty
infoLabel = xbmc.getInfoLabel
condVisibility = xbmc.getCondVisibility
jsonrpc = xbmc.executeJSONRPC
window = xbmcgui.Window(10000)
dialog = xbmcgui.Dialog()
getCurrentDialogId = xbmcgui.getCurrentWindowDialogId
keyboard = xbmc.Keyboard
monitor = xbmc.Monitor


def new_progress_dialog():
    return xbmcgui.DialogProgress()


def new_progress_dialog_bg():
    return xbmcgui.DialogProgressBG()
player = xbmc.Player()
playlist = xbmc.PlayList(xbmc.PLAYLIST_VIDEO)
resolve = xbmcplugin.setResolvedUrl
openFile = xbmcvfs.File
makeFile = xbmcvfs.mkdirs
existsFile = xbmcvfs.exists
deleteFile = xbmcvfs.delete
deleteDir = xbmcvfs.rmdir
listDir = xbmcvfs.listdir
transPath = xbmcvfs.translatePath
makeLegalFilename = xbmcvfs.makeLegalFilename
executebuiltin = xbmc.executebuiltin
lang2 = xbmc.getLocalizedString


def lang(string_id):
    return xbmcaddon.Addon().getLocalizedString(string_id)


def setting(setting_id):
    return xbmcaddon.Addon().getSetting(setting_id)


def setSetting(setting_id, value):
    return xbmcaddon.Addon().setSetting(setting_id, value)


def addonInfo(key):
    return xbmcaddon.Addon().getAddonInfo(key)


def get_skin():
    return xbmc.getSkinDir()


addonPath = xbmcvfs.translatePath(addonInfo("path"))
dataPath = xbmcvfs.translatePath(addonInfo("profile"))

viewsFile = os.path.join(dataPath, "views.db")
bookmarksFile = os.path.join(dataPath, "bookmarks.db")
progressFile = os.path.join(dataPath, "progress.db")
providercacheFile = os.path.join(dataPath, "providers.13.db")
metacacheFile = os.path.join(dataPath, "meta.5.db")
searchFile = os.path.join(dataPath, "search.1.db")
libcacheFile = os.path.join(dataPath, "library.db")
cacheFile = os.path.join(dataPath, "cache.db")

_MONITOR = None
_MONITOR_LOCK = threading.Lock()


def get_monitor():
    global _MONITOR
    with _MONITOR_LOCK:
        if _MONITOR is None:
            _MONITOR = xbmc.Monitor()
        return _MONITOR


def getKodiVersion(full=False):
    ver = xbmc.getInfoLabel("System.BuildVersion")
    if full:
        return ver
    try:
        return int(ver.split(".", 1)[0])
    except Exception:
        return 20


videoStreamDetail = getattr(xbmc, "VideoStreamDetail", None)


def is_plugin_container():
    """Return True when active Kodi container is a plugin directory (including Android TV/Shield)."""
    try:
        plugin_name = infoLabel("Container.PluginName") or ""
        if "plugin" in plugin_name.lower():
            return True
        folder = (infoLabel("Container.FolderPath") or "").lower()
        if folder.startswith("plugin://"):
            return True
    except Exception:
        pass
    return False


def sleep(milliseconds):
    """Abort-aware sleep in milliseconds."""
    if not milliseconds or milliseconds <= 0:
        return
    mon = get_monitor()
    mon.waitForAbort(milliseconds / 1000.0)


def execute(command):
    xbmc.executebuiltin(command)


def _themed_art(filename, fallback):
    theme = appearance()
    art = artPath(theme)
    if art and theme not in ("-", ""):
        return os.path.join(art, filename)
    return fallback


def addonIcon():
    return _themed_art("icon.png", addonInfo("icon"))


def addonThumb():
    theme = appearance()
    art = artPath(theme)
    if art and theme not in ("-", ""):
        return os.path.join(art, "poster.png")
    if theme == "-":
        return "DefaultFolder.png"
    return addonInfo("icon")


def addonPoster():
    return _themed_art("poster.png", "DefaultVideo.png")


def addonBanner():
    return _themed_art("banner.png", "DefaultVideo.png")


def addonFanart():
    return _themed_art("fanart.jpg", addonInfo("fanart"))


def addonNext():
    return _themed_art("next.png", "DefaultVideo.png")


def addonId():
    return addonInfo("id")


def addonName():
    return addonInfo("name")


def get_plugin_url(queries):
    query = urllib.parse.urlencode(queries)
    return "plugin://%s/?%s" % (addonId(), query)


def artPath(theme=None):
    if theme is None:
        theme = appearance()
    if theme in ("-", ""):
        return None
    local_art = os.path.join(addonPath, "resources", "media", theme)
    if os.path.isdir(local_art):
        return local_art
    if condVisibility("System.HasAddon(script.kinoflux.artwork)"):
        return os.path.join(
            xbmcaddon.Addon("script.kinoflux.artwork").getAddonInfo("path"),
            "resources",
            "media",
            theme,
        )
    fallback_art = os.path.join(addonPath, "resources", "media", "darkglass")
    if os.path.isdir(fallback_art):
        return fallback_art
    return None


def appearance():
    has_local_media = os.path.isdir(os.path.join(addonPath, "resources", "media"))
    if has_local_media or condVisibility("System.HasAddon(script.kinoflux.artwork)"):
        return (setting("appearance.1") or "darkglass").lower()
    return (setting("appearance.alt") or "-").lower()


def artwork():
    execute("RunPlugin(plugin://script.kinoflux.artwork)")


def infoDialog(message, heading=None, icon="", time=3000, sound=False):
    heading = heading or addonInfo("name")
    if icon == "":
        icon = addonIcon()
    elif icon == "INFO":
        icon = xbmcgui.NOTIFICATION_INFO
    elif icon == "WARNING":
        icon = xbmcgui.NOTIFICATION_WARNING
    elif icon == "ERROR":
        icon = xbmcgui.NOTIFICATION_ERROR
    dialog.notification(heading, str(message or ""), icon, time, sound=sound)


def yesnoDialog(line1, line2="", line3="", heading=None, nolabel="", yeslabel=""):
    heading = heading or addonInfo("name")
    lines = [str(x) for x in (line1, line2, line3) if x]
    message = "\n".join(lines)
    return dialog.yesno(heading, message, nolabel=nolabel, yeslabel=yeslabel)


def okDialog(*lines, **kwargs):
    heading = kwargs.get("heading") or addonInfo("name")
    message = "\n".join(str(x) for x in lines if x)
    return dialog.ok(heading, message)


def selectDialog(items_list, heading=None):
    heading = heading or addonInfo("name")
    return dialog.select(heading, items_list)


def convert_type(_type, _value):
    if _value is None or _value == "":
        return None
    try:
        return _type(_value)
    except Exception:
        return None


def to_list(val, split_delims=False):
    if val is None or val == "" or val == "0":
        return []
    if isinstance(val, (list, tuple)):
        return [str(x).strip() for x in val if x is not None and str(x).strip() and str(x).strip() != "0"]
    s = str(val).strip()
    if not s or s == "0":
        return []
    if split_delims:
        if " / " in s:
            return [p.strip() for p in s.split(" / ") if p.strip() and p.strip() != "0"]
        if ", " in s:
            return [p.strip() for p in s.split(", ") if p.strip() and p.strip() != "0"]
    return [s]


_ALLOWED_META_KEYS = frozenset(
    (
        "genre",
        "country",
        "year",
        "episode",
        "season",
        "sortepisode",
        "sortseason",
        "episodeguide",
        "showlink",
        "top250",
        "setid",
        "tracknumber",
        "rating",
        "userrating",
        "watched",
        "playcount",
        "overlay",
        "cast",
        "castandrole",
        "director",
        "mpaa",
        "plot",
        "plotoutline",
        "title",
        "originaltitle",
        "sorttitle",
        "duration",
        "studio",
        "tagline",
        "writer",
        "tvshowtitle",
        "premiered",
        "status",
        "set",
        "setoverview",
        "tag",
        "imdbnumber",
        "code",
        "aired",
        "credits",
        "lastplayed",
        "album",
        "artist",
        "votes",
        "path",
        "trailer",
        "dateadded",
        "mediatype",
        "dbid",
    )
)


def metadataClean(metadata):
    if not metadata:
        return metadata
    return {k: v for k, v in metadata.items() if k in _ALLOWED_META_KEYS}


def _clean_str(val):
    if val is None:
        return None
    s = str(val)
    return None if s in ("", "0", "None") else s


def _build_actors(cast_data):
    actors = []
    if not cast_data:
        return actors
    for entry in cast_data:
        try:
            if isinstance(entry, dict):
                name = entry.get("name")
                if not name:
                    continue
                role = str(entry.get("role") or "")
                thumb = entry.get("thumbnail")
                kwargs = {"name": str(name), "role": role}
                if thumb and str(thumb) != "0":
                    kwargs["thumbnail"] = str(thumb)
                actors.append(xbmc.Actor(**kwargs))
            elif isinstance(entry, (list, tuple)) and len(entry) >= 1:
                name = entry[0]
                if not name:
                    continue
                role = str(entry[1]) if len(entry) > 1 and entry[1] is not None else ""
                kwargs = {"name": str(name), "role": role}
                if len(entry) > 2 and entry[2] and str(entry[2]) != "0":
                    kwargs["thumbnail"] = str(entry[2])
                actors.append(xbmc.Actor(**kwargs))
            elif isinstance(entry, str) and entry.strip():
                actors.append(xbmc.Actor(name=entry.strip(), role=""))
        except Exception:
            continue
    return actors


def set_video_stream(list_item, width=None, height=None, codec=None, aspect=None):
    """Kodi 19–22 compatible stream detail setter (no deprecated addStreamInfo on Kodi 20+)."""
    try:
        if getKodiVersion() >= 20 and videoStreamDetail is not None:
            kwargs = {}
            if width:
                kwargs["width"] = int(width)
            if height:
                kwargs["height"] = int(height)
            if codec:
                kwargs["codec"] = str(codec)
            if aspect:
                kwargs["aspect"] = float(aspect)
            if kwargs:
                list_item.getVideoInfoTag().addVideoStream(videoStreamDetail(**kwargs))
        else:
            info = {}
            if width:
                info["width"] = int(width)
            if height:
                info["height"] = int(height)
            if codec:
                info["codec"] = str(codec)
            if aspect:
                info["aspect"] = float(aspect)
            if info:
                list_item.addStreamInfo("video", info)
    except Exception:
        pass


def set_info(list_item, meta, setUniqueIDs=None, resumetime="", fileNameandPath=None):
    if not isinstance(meta, dict):
        meta = {}
    if getKodiVersion() >= 20:
        try:
            meta_get = meta.get
            info_tag = list_item.getVideoInfoTag()

            mediatype = _clean_str(meta_get("mediatype"))
            if mediatype:
                info_tag.setMediaType(mediatype)

            clean_ids = None
            if isinstance(setUniqueIDs, dict):
                clean_ids = {
                    str(k): str(v)
                    for k, v in setUniqueIDs.items()
                    if v is not None and str(v) not in ("", "0", "None")
                }
                if clean_ids:
                    info_tag.setUniqueIDs(clean_ids)

            if fileNameandPath:
                unquoted_path = urllib.parse.unquote(str(fileNameandPath))
                info_tag.setPath(unquoted_path)
                info_tag.setFilenameAndPath(unquoted_path)

            info_title = meta_get("title")
            if info_title is None:
                info_title = list_item.getLabel()
            if info_title is not None:
                info_tag.setTitle(str(info_title))

            for key, setter in (
                ("sorttitle", info_tag.setSortTitle),
                ("originaltitle", info_tag.setOriginalTitle),
                ("plot", info_tag.setPlot),
                ("dateadded", info_tag.setDateAdded),
                ("premiered", info_tag.setPremiered),
                ("mpaa", info_tag.setMpaa),
                ("lastplayed", info_tag.setLastPlayed),
                ("album", info_tag.setAlbum),
                ("trailer", info_tag.setTrailer),
                ("tagline", info_tag.setTagLine),
            ):
                val = _clean_str(meta_get(key))
                if val is not None:
                    setter(val)

            plotoutline = _clean_str(meta_get("plotoutline")) or _clean_str(meta_get("plot"))
            if plotoutline is not None:
                info_tag.setPlotOutline(plotoutline)

            year_val = convert_type(int, meta_get("year"))
            if year_val is not None and year_val > 0:
                info_tag.setYear(year_val)

            rating_val = convert_type(float, meta_get("rating"))
            if rating_val is not None and rating_val > 0.0:
                info_tag.setRating(rating_val)

            dur_raw = meta_get("duration")
            if dur_raw is not None and dur_raw != "" and str(dur_raw) != "0":
                dur_val = convert_type(int, convert_type(float, dur_raw))
                if dur_val is not None and dur_val > 0:
                    info_tag.setDuration(dur_val)

            pc_val = convert_type(int, meta_get("playcount"))
            if pc_val is not None:
                info_tag.setPlaycount(pc_val)

            votes_raw = meta_get("votes")
            if votes_raw is not None and votes_raw != "":
                votes_val = convert_type(int, str(votes_raw).replace(",", ""))
                if votes_val is not None and votes_val > 0:
                    info_tag.setVotes(votes_val)

            genres = to_list(meta_get("genre"), split_delims=True)
            if genres:
                info_tag.setGenres(genres)
            countries = to_list(meta_get("country"), split_delims=True)
            if countries:
                info_tag.setCountries(countries)
            tags = to_list(meta_get("tag"))
            if tags:
                info_tag.setTags(tags)
            studios = to_list(meta_get("studio"), split_delims=True)
            if studios:
                info_tag.setStudios(studios)
            writers = to_list(meta_get("writer"), split_delims=True)
            if writers:
                info_tag.setWriters(writers)
            directors = to_list(meta_get("director"), split_delims=True)
            if directors:
                info_tag.setDirectors(directors)

            imdb_num = None
            if clean_ids and clean_ids.get("imdb"):
                imdb_num = clean_ids["imdb"]
            else:
                imdb_num = _clean_str(meta_get("imdbnumber") or meta_get("imdb"))
            if imdb_num:
                info_tag.setIMDBNumber(imdb_num)

            if resumetime:
                rt = convert_type(float, resumetime)
                if rt is not None and rt > 0:
                    info_tag.setResumePoint(rt)

            if mediatype in ("tvshow", "season"):
                tvshowtitle = _clean_str(meta_get("tvshowtitle"))
                if tvshowtitle:
                    info_tag.setTvShowTitle(tvshowtitle)
                status = _clean_str(meta_get("status"))
                if status:
                    info_tag.setTvShowStatus(status)
                if mediatype == "season":
                    s_val = convert_type(int, meta_get("season"))
                    if s_val is not None:
                        info_tag.setSeason(s_val)

            if mediatype in ("episodes", "episode"):
                tvshowtitle = _clean_str(meta_get("tvshowtitle"))
                if tvshowtitle:
                    info_tag.setTvShowTitle(tvshowtitle)
                ep_val = convert_type(int, meta_get("episode"))
                if ep_val is not None:
                    info_tag.setEpisode(ep_val)
                s_val = convert_type(int, meta_get("season"))
                if s_val is not None:
                    info_tag.setSeason(s_val)

            actors = _build_actors(meta_get("cast"))
            if actors:
                info_tag.setCast(actors)
        except Exception:
            from resources.lib.modules import log_utils

            log_utils.log(
                "set_info error: %s" % traceback.format_exc(), log_utils.LOGERROR
            )
    else:
        if isinstance(setUniqueIDs, dict):
            clean_ids = {
                str(k): str(v)
                for k, v in setUniqueIDs.items()
                if v is not None and str(v) not in ("", "0", "None")
            }
            if clean_ids:
                list_item.setUniqueIDs(clean_ids)
        cast_legacy = meta.get("castandart", []) + meta.get("guest_stars", [])
        if cast_legacy:
            list_item.setCast(cast_legacy)
        cleaned = metadataClean(meta)
        cleaned.pop("cast", None)
        list_item.setInfo("video", cleaned)
        if resumetime:
            list_item.setProperties(
                {"ResumeTime": str(resumetime), "TotalTime": str(meta.get("duration", 2700))}
            )
    return list_item


def metaFile():
    local_meta = os.path.join(addonPath, "resources", "data", "meta.db")
    if os.path.isfile(local_meta):
        return local_meta
    if condVisibility("System.HasAddon(script.kinoflux.metadata)"):
        return os.path.join(
            xbmcaddon.Addon("script.kinoflux.metadata").getAddonInfo("path"),
            "resources",
            "data",
            "meta.db",
        )
    return None


_LANG_2 = {
    "Bulgarian": "bg",
    "Chinese": "zh",
    "Croatian": "hr",
    "Czech": "cs",
    "Danish": "da",
    "Dutch": "nl",
    "English": "en",
    "Finnish": "fi",
    "French": "fr",
    "German": "de",
    "Greek": "el",
    "Hebrew": "he",
    "Hungarian": "hu",
    "Italian": "it",
    "Japanese": "ja",
    "Korean": "ko",
    "Norwegian": "no",
    "Polish": "pl",
    "Portuguese": "pt",
    "Romanian": "ro",
    "Russian": "ru",
    "Serbian": "sr",
    "Slovak": "sk",
    "Slovenian": "sl",
    "Spanish": "es",
    "Swedish": "sv",
    "Thai": "th",
    "Turkish": "tr",
    "Ukrainian": "uk",
}

_LANG_3 = {
    "Afrikaans": "afr",
    "Arabic": "ara",
    "Belarusian": "bel",
    "Bosnian": "bos",
    "Bulgarian": "bul",
    "Catalan": "cat",
    "Chinese": "zho",
    "Croatian": "hrv",
    "Czech": "ces",
    "Danish": "dan",
    "Dutch": "nld",
    "English": "eng",
    "Estonian": "est",
    "Finnish": "fin",
    "French": "fra",
    "German": "deu",
    "Greek": "ell",
    "Hebrew": "heb",
    "Hindi": "hin",
    "Hungarian": "hun",
    "Icelandic": "isl",
    "Indonesian": "ind",
    "Italian": "ita",
    "Japanese": "jpn",
    "Korean": "kor",
    "Latvian": "lav",
    "Lithuanian": "lit",
    "Norwegian": "nor",
    "Persian": "fas",
    "Polish": "pol",
    "Portuguese": "por",
    "Romanian": "ron",
    "Russian": "rus",
    "Serbian": "srp",
    "Slovak": "slk",
    "Slovenian": "slv",
    "Spanish": "spa",
    "Swedish": "swe",
    "Thai": "tha",
    "Turkish": "tur",
    "Ukrainian": "ukr",
    "Vietnamese": "vie",
}

_TRAKT_LANGS = frozenset(_LANG_2.values())
_IMDB_LANGS = frozenset(_LANG_2.values())
_TVDB_LANGS = frozenset(_LANG_3.values())
_YT_LANGS = frozenset(_LANG_2.values())

_LANG_2_REV = {v: k for k, v in _LANG_2.items()}
_LANG_3_REV = {v: k for k, v in _LANG_3.items()}


def apiLanguage(ret_name=None):
    name = (setting("api.language") or "AUTO").strip()
    if name.upper() == "AUTO":
        try:
            kodi_lang = xbmc.getLanguage(xbmc.ENGLISH_NAME) or "English"
            name = kodi_lang.split("(")[0].strip()
            if name not in _LANG_2 and name not in _LANG_3:
                name = kodi_lang.split(" ")[0].strip()
        except Exception:
            name = "English"

    code_2 = _LANG_2.get(name, "en")
    code_3 = _LANG_3.get(name, "eng")

    result = {
        "trakt": code_2 if code_2 in _TRAKT_LANGS else "en",
        "imdb": code_2 if code_2 in _IMDB_LANGS else "en",
        "tvdb": code_3 if code_3 in _TVDB_LANGS else "eng",
        "youtube": code_2 if code_2 in _YT_LANGS else "en",
    }

    if ret_name:
        result["trakt"] = _LANG_2_REV.get(result["trakt"], "English")
        result["imdb"] = _LANG_2_REV.get(result["imdb"], "English")
        result["tvdb"] = _LANG_3_REV.get(result["tvdb"], "English")
        result["youtube"] = _LANG_2_REV.get(result["youtube"], "English")

    return result


def version():
    return getKodiVersion()


def openSettings(query=None, id=None):
    try:
        idle()
        target_id = id or addonId()
        execute("Addon.OpenSettings(%s)" % target_id)
        if query is None:
            return
        c, f = query.split(".")
        execute("SetFocus(%i)" % (int(c) - 100))
        execute("SetFocus(%i)" % (int(f) - 80))
    except Exception:
        return


def getCurrentViewId():
    win = xbmcgui.Window(xbmcgui.getCurrentWindowId())
    return str(win.getFocusId())


def refresh():
    return execute("Container.Refresh")


_busy_lock = threading.RLock()
_busy_dialog = None
_busy_heading = None
_busy_message = None


def busy(heading=None, message=None, percent=10):
    global _busy_dialog, _busy_heading, _busy_message
    with _busy_lock:
        _busy_heading = heading or addonInfo("name")
        _busy_message = lang(32010) if message is None else message
        try:
            if _busy_dialog is None:
                _busy_dialog = xbmcgui.DialogProgressBG()
                _busy_dialog.create(_busy_heading, _busy_message)
            _busy_dialog.update(int(percent), _busy_heading, _busy_message)
        except Exception:
            if _busy_dialog is not None:
                try:
                    _busy_dialog.close()
                except Exception:
                    pass
            _busy_dialog = None


def busy_active():
    with _busy_lock:
        return _busy_dialog is not None


def busy_update(percent, heading=None, message=None):
    global _busy_heading, _busy_message
    with _busy_lock:
        if _busy_dialog is None:
            return
        if heading is not None:
            _busy_heading = heading
        if message is not None:
            _busy_message = message
        try:
            _busy_dialog.update(
                int(percent),
                _busy_heading or addonInfo("name"),
                _busy_message or "",
            )
        except Exception:
            pass


def idle():
    global _busy_dialog, _busy_heading, _busy_message
    with _busy_lock:
        if _busy_dialog is not None:
            try:
                _busy_dialog.close()
            except Exception:
                pass
            _busy_dialog = None
            _busy_heading = None
            _busy_message = None


def queueItem():
    return execute("Action(Queue)")
