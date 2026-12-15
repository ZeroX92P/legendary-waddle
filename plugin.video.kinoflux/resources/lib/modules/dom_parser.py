# -*- coding: utf-8 -*-

"""
Based on Parsedom for XBMC plugins
Copyright (C) 2010-2011 Tobias Ussing And Henrik Mosgaard Jensen

This program is free software: you can redistribute it and/or modify
it under the terms of the GNU General Public License as published by
the Free Software Foundation, either version 3 of the License, or
(at your option) any later version.
"""

import re
from collections import namedtuple
from functools import lru_cache

DomMatch = namedtuple("DomMatch", ["attrs", "content"])
re_type = type(re.compile(""))

_RE_TAG_NAME = re.compile(r"<([^\s/>]+)")
_RE_COMMENTS = re.compile(r"<!--.*?-->", re.DOTALL)
_RE_ATTRIBS = re.compile(
    r"""\s+(?P<key>[^\s=]+)\s*=\s*(?:(?P<delim>["'])(?P<value1>.*?)(?P=delim)|(?P<value2>[^"'][^>\s]*))"""
)


_VOID_TAGS = frozenset(
    (
        "area",
        "base",
        "br",
        "col",
        "embed",
        "hr",
        "img",
        "input",
        "link",
        "meta",
        "param",
        "source",
        "track",
        "wbr",
    )
)


@lru_cache(maxsize=128)
def _tag_boundary_re(tag_name):
    escaped = re.escape(tag_name)
    return re.compile(r"<(/?)%s(?=[\s/>])[^>]*>" % escaped, re.I)


def __get_dom_content(html, name, match):
    if match.endswith("/>"):
        return ""

    tag = _RE_TAG_NAME.match(match)
    if tag:
        name = tag.group(1)

    if (name or "").lower() in _VOID_TAGS:
        return ""

    start = html.find(match)
    if start == -1:
        return ""

    content_start = start + len(match)
    depth = 1
    for tok in _tag_boundary_re(name).finditer(html, content_start):
        if tok.group(1):
            depth -= 1
            if depth == 0:
                return html[content_start : tok.start()]
        elif not tok.group(0).endswith("/>"):
            depth += 1

    return html[content_start:]


def __get_dom_elements(item, name, attrs):
    esc_name = re.escape(name)
    if not attrs:
        pattern = r"(<%s(?:\s[^>]*>|/?>))" % esc_name
        return re.findall(pattern, item, re.M | re.S | re.I)

    last_list = None
    for key, value in attrs.items():
        esc_key = re.escape(key)
        value_is_regex = isinstance(value, re_type)
        value_is_str = isinstance(value, str)
        pattern = (
            r"""(<{tag}[^>]*\s{key}\s*=\s*(?P<delim>['"])(.*?)(?P=delim)[^>]*>)""".format(
                tag=esc_name, key=esc_key
            )
        )
        re_list = re.findall(pattern, item, re.M | re.S | re.I)
        if value_is_regex:
            this_list = [r[0] for r in re_list if re.match(value, r[2])]
        else:
            temp_value = value.split() if value_is_str else list(value)
            this_list = [
                r[0] for r in re_list if set(temp_value) <= set(r[2].split())
            ]

        if not this_list:
            has_space = (value_is_regex and " " in value.pattern) or (
                value_is_str and " " in value
            )
            if not has_space:
                pattern = (
                    r"""(<{tag}[^>]*\s{key}\s*=\s*((?:[^\s>]|/>)*)[^>]*>)""".format(
                        tag=esc_name, key=esc_key
                    )
                )
                re_list = re.findall(pattern, item, re.M | re.S | re.I)
                if value_is_regex:
                    this_list = [r[0] for r in re_list if re.match(value, r[1])]
                else:
                    this_list = [r[0] for r in re_list if value == r[1]]

        if last_list is None:
            last_list = this_list
        else:
            last_set = set(last_list)
            last_list = [elem for elem in this_list if elem in last_set]

    return last_list or []


def __get_attribs(element):
    attribs = {}
    for match in _RE_ATTRIBS.finditer(element):
        d = match.groupdict()
        value = d["value1"] if d["value1"] is not None else d["value2"]
        if value is None:
            continue
        attribs[d["key"].lower().strip()] = value
    return attribs


def parse_dom(html, name="", attrs=None, req=False, exclude_comments=False):
    if attrs is None:
        attrs = {}
    name = (name or "").strip()
    if isinstance(html, (str, DomMatch)):
        html = [html]
    elif not isinstance(html, list):
        return []

    if not name or not isinstance(attrs, dict):
        return []

    if req:
        if not isinstance(req, (list, tuple, set)):
            req = [req]
        req = {key.lower() for key in req}

    all_results = []
    for item in html:
        if isinstance(item, DomMatch):
            item = item.content
        if not isinstance(item, str):
            continue

        if exclude_comments:
            item = _RE_COMMENTS.sub("", item)

        results = []
        for element in __get_dom_elements(item, name, attrs):
            attribs = __get_attribs(element)
            if req and not req <= set(attribs.keys()):
                continue
            elem_pos = item.find(element)
            temp = __get_dom_content(item, name, element).strip()
            results.append(DomMatch(attribs, temp))
            if elem_pos != -1:
                after_elem = elem_pos + len(element)
                if temp:
                    temp_pos = item.find(temp, after_elem)
                    item = item[temp_pos + len(temp) :] if temp_pos != -1 else item[after_elem:]
                else:
                    item = item[after_elem:]
        all_results += results

    return all_results
