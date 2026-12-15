# -*- coding: utf-8 -*-

"""
KinoFlux — Source & Host Helper Utilities
"""

import re
import urllib.parse

from resources.lib.modules import client, log_utils, tmdb, trakt

_MULTI_PART_TLDS = frozenset(
    (
        "co.uk",
        "org.uk",
        "com.au",
        "com.br",
        "co.jp",
        "co.nz",
        "co.za",
        "com.mx",
        "com.tr",
        "com.ua",
        "com.pl",
        "co.hu",
        "org.hu",
    )
)

STREAMPLAY_DOMAINS = ("sbot.cf", "streamplay.pw", "streambot.click")


def is_anime(content, id_type, type_id):
    try:
        if trakt.hasApiKey():
            r = trakt.getGenre(content, id_type, type_id) or []
        elif content == "movie":
            r = tmdb.movie_genres(type_id if id_type == "imdb" else None) or []
        else:
            r = tmdb.tv_genres(type_id if id_type == "tmdb" else None) or []
        return "anime" in r or "animation" in r
    except Exception:
        return False


def getFileType(url):
    try:
        url = str(url or "").lower()
    except Exception:
        return ""
    tags = []
    if "bluray" in url:
        tags.append("BLURAY")
    if ".web-dl" in url or ".web." in url:
        tags.append("WEB-DL")
    if "hdrip" in url:
        tags.append("HDRip")
    if "bd-r" in url or "bd.r" in url or "bdr" in url:
        tags.append("BD-R")
    if "bd-rip" in url or "bd.rip" in url or "bdrip" in url:
        tags.append("BD-RIP")
    if "atmos" in url:
        tags.append("ATMOS")
    if "truehd" in url:
        tags.append("TRUEHD")
    if ".dd" in url:
        tags.append("DolbyDigital")
    if "5.1" in url:
        tags.append("5.1")
    if ".xvid" in url:
        tags.append("XVID")
    if ".mp4" in url:
        tags.append("MP4")
    if ".avi" in url:
        tags.append("AVI")
    if "ac3" in url:
        tags.append("AC3")
    if "h.264" in url:
        tags.append("H.264")
    if ".x264" in url:
        tags.append("x264")
    if ".x265" in url or "hevc" in url:
        tags.append("HEVC")
    out = " / ".join(tags)
    if "subs" in url:
        out = (out + " - WITH SUBS") if out else "SUBS"
    return out


def label_to_quality(label):
    try:
        s = str(label or "").strip().lower()
        if any(k in s for k in ("4k", "uhd", "2160")):
            return "4K"
        if "1440" in s:
            return "1440p"
        if "1080" in s or "fhd" in s:
            return "1080p"
        if "720" in s:
            return "720p"
        if re.search(r"\b(?:hdcam|hdts|camrip|cam|ts|telesync)\b", s):
            return "CAM"
        if re.search(r"\b(?:scr|dvdscr|r5|r6)\b", s):
            return "SCR"
        m = re.search(r"(\d+)", s)
        num = int(m.group(1)) if m else 0
        if num >= 2160:
            return "4K"
        if num >= 1440:
            return "1440p"
        if num >= 1080:
            return "1080p"
        if num >= 720:
            return "720p"
        return "SD"
    except Exception:
        return "SD"


def strip_domain(url):
    try:
        if url.lower().startswith("http") or url.startswith("/"):
            matches = re.findall(r"(?://.+?|)(/.+)", url)
            if matches:
                url = matches[0]
        return client.replaceHTMLCodes(url)
    except Exception:
        return None


def __top_domain(url):
    if not url:
        return ""
    raw = str(url).strip()
    elements = urllib.parse.urlparse(raw if "://" in raw else "http://" + raw.lstrip("/"))
    domain = (elements.netloc or elements.path or "").split("@")[-1].split(":")[0].lower().strip(".")
    if domain.startswith("www."):
        domain = domain[4:]
    parts = [p for p in domain.split(".") if p]
    if len(parts) >= 3 and ".".join(parts[-2:]) in _MULTI_PART_TLDS:
        return ".".join(parts[-3:])
    if len(parts) >= 2:
        return ".".join(parts[-2:])
    return domain


top_domain = __top_domain


def is_host_valid(url, domains):
    try:
        if not url or not domains:
            return False, ""
        host = __top_domain(url)
        if not host:
            return False, ""

        domain_set = {d.lower() for d in domains if d}
        if host in domain_set:
            matched = host
        else:
            matches = [
                d
                for d in domain_set
                if d == host
                or d.endswith("." + host)
                or host.endswith("." + d)
                or ("." not in host and d.split(".")[0] == host)
            ]
            if not matches:
                return False, ""
            matched = matches[0]

        if "." not in host:
            host = matched
        if any(h in host for h in ("google", "picasa", "blogspot")):
            host = "gvideo"
        elif any(h in host for h in ("akamaized", "ocloud")):
            host = "CDN"
        return True, host
    except Exception:
        return False, ""


def aliases_to_array(aliases, filter=None):
    try:
        if not filter:
            filter = []
        if isinstance(filter, str):
            filter = [filter]
        return [
            x.get("title")
            for x in aliases
            if isinstance(x, dict) and x.get("title") and (not filter or x.get("country") in filter)
        ]
    except Exception:
        return []


def append_headers(headers):
    if not headers:
        return ""
    return "|%s" % urllib.parse.urlencode(headers)


def is_streamplay_host(url):
    """Return True if URL belongs to a known StreamPlay redirector domain."""
    if not url:
        return False
    host = __top_domain(url)
    return host in STREAMPLAY_DOMAINS or any(
        host.endswith("." + d) for d in STREAMPLAY_DOMAINS
    )


def resolve_streamplay(url):
    """Unpack StreamPlay/StreamBot Hunter-obfuscated interstitial page to target URL."""
    if not is_streamplay_host(url):
        return url
    try:
        html_doc = client.request(url, decode=True, timeout="15")
        if not html_doc:
            return url
        from resolveurl.lib import jsunhunt

        if jsunhunt.detect(html_doc):
            unpacked = jsunhunt.unhunt(html_doc)
            match = re.search(r'setAttribute\("src"\s*,\s*"([^"]+)"', unpacked)
            if match:
                new_url = urllib.parse.urljoin(url, match.group(1))
                resolved = client.request(new_url, output="geturl", timeout="15")
                if resolved:
                    return resolved
    except Exception as exc:
        log_utils.log("resolve_streamplay error: %s" % exc, log_utils.LOGDEBUG)
    return url
