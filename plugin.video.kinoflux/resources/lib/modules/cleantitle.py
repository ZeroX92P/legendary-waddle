# -*- coding: utf-8 -*-

"""
KinoFlux — Title Normalization Helpers
"""

import html
import re
import unicodedata

_RE_GET = re.compile(
    r"\n|(\[.+?\])|(\(.+?\))|\s(?:vs|v\.)\s|[:;\-–\"',_\.\?]|\s"
)
_RE_GET_SIMPLE = re.compile(
    r"\n|\(|\)|\[|\]|\{|\}|\s(?:vs|v\.)\s|[:;\-–\"',_\.\?]|\s"
)
_RE_GET_SEARCH = re.compile(r"[\\/\-–:;*\?\"'<>|]")
_RE_MULTI_DASH = re.compile(r"-{2,}")
_RE_MISSING_SEMI = re.compile(r"(&#[0-9]+)([^;0-9]+)")
_URL_TRANS = str.maketrans("", "", ':*?"\'\\.<>|&!,')


def _unescape(title):
    title = _RE_MISSING_SEMI.sub(r"\1;\2", title)
    return html.unescape(title)


def get(title):
    if title is None:
        return
    title = _unescape(str(title))
    return _RE_GET.sub("", title).lower()


def geturl(title):
    if title is None:
        return
    title = _unescape(str(title)).lower()
    title = title.translate(_URL_TRANS)
    title = title.replace("/", "-").replace(" ", "-")
    return _RE_MULTI_DASH.sub("-", title).strip("-")


def get_simple(title):
    if title is None:
        return
    title = _unescape(str(title)).lower()
    return _RE_GET_SIMPLE.sub("", title)


def getsearch(title):
    if title is None:
        return
    title = _unescape(str(title)).lower()
    return _RE_GET_SEARCH.sub("", title)


def query(title):
    if title is None:
        return
    title = (
        str(title)
        .replace("'", "")
        .rsplit(":", 1)[0]
        .rsplit(" -", 1)[0]
        .replace("-", " ")
    )
    return title


def normalize(title):
    if title is None:
        return title
    try:
        if isinstance(title, bytes):
            title = title.decode("utf-8", errors="replace")
        else:
            title = str(title)
        return "".join(
            c
            for c in unicodedata.normalize("NFKD", title)
            if unicodedata.category(c) != "Mn"
        )
    except Exception:
        return title
