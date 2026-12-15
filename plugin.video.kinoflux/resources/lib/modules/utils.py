# -*- coding: utf-8 -*-

"""
KinoFlux — General Utility Helpers
"""

import json
import re

_ARTICLES = frozenset(("the", "a", "an", "az", "egy"))
_ARTICLE_RE = re.compile(r"^((\w+)\s+)")


def json_load_as_str(file_handle):
    return json.load(file_handle)


def json_loads_as_str(json_text):
    return json.loads(json_text)


def byteify(data, ignore_dicts=False):
    return data


def title_key(title):
    try:
        if title is None:
            return ""
        cleaned = str(title).strip().lower()
        match = _ARTICLE_RE.match(cleaned)
        if match and match.group(2) in _ARTICLES:
            return cleaned[len(match.group(1)) :]
        return cleaned
    except Exception:
        return str(title or "").lower()
