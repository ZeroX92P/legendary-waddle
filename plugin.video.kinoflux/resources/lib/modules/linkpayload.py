# -*- coding: utf-8 -*-
# Ported from plugin.video.netmozi (linkpayload.py) for KinoFlux.

import base64
import json
import re

M = 0xFFFFFFFF

_SCRIPT_RE = re.compile(r"<script\b([^>]*)>(.*?)</script>", re.I | re.S)
_CTX_RE = re.compile(r"""data-content-context\s*=\s*["']([^"']+)["']""", re.I)
_DIV_TOKEN_RE = re.compile(r"<(/?)div\b[^>]*>", re.I)


def _seed_str(value):
    state = 2166136261
    for ch in value:
        state ^= ord(ch)
        state = (
            state
            + (state << 1)
            + (state << 4)
            + (state << 7)
            + (state << 8)
            + (state << 24)
        ) & M
    return state


def _seed_bytes(value):
    state = 2166136261
    for b in value:
        state ^= b
        state = (
            state
            + (state << 1)
            + (state << 4)
            + (state << 7)
            + (state << 8)
            + (state << 24)
        ) & M
    return state


def _generator(state):
    s = [state]

    def nxt():
        x = (s[0] ^ (s[0] << 13)) & M
        x ^= x >> 17
        x = (x ^ (x << 5)) & M
        s[0] = x
        return x

    return nxt


def _unpack_v1(value, token):
    order = _generator(_seed_str(token + "|" + value["n"] + "|order") or 1)
    parts = value["p"]
    chunks = []
    for r in value["r"]:
        position = (r ^ order()) & M
        chunks.append(parts[position % 3][position // 3])
    raw = bytearray(base64.b64decode("".join(chunks)))
    nxt = _generator(_seed_str(token + "|" + value["n"]) or 1)
    return bytearray(b ^ (nxt() & 255) for b in raw)


def _unpack_v2(value, token):
    manifest = bytearray(base64.b64decode(value["m"]))
    if len(manifest) % 4 != 0:
        raise ValueError("linkPayload truncated v2 manifest")
    order = _generator(_seed_str(token + "|" + value["s"] + "|v2/positions") or 1)
    data = value["d"]
    chunks = []
    for i in range(0, len(manifest), 4):
        entry = (
            (manifest[i] << 24)
            | (manifest[i + 1] << 16)
            | (manifest[i + 2] << 8)
            | manifest[i + 3]
        )
        position = (entry ^ order()) & M
        chunks.append(data[position % 4][position // 4])
    raw = bytearray(base64.b64decode("".join(chunks)))
    state = _seed_str("v2|" + value["s"] + "|" + token) or 1
    previous = state & 255
    nxt = _generator(state)
    plain = bytearray()
    for i, cipher in enumerate(raw):
        plain.append(((cipher ^ (nxt() & 255)) - previous - i % 251) & 255)
        previous = cipher
    return plain


def unpack(value, token):
    plain = (
        _unpack_v2(value, token)
        if value.get("v") == 2
        else _unpack_v1(value, token)
    )
    if ("%08x" % _seed_bytes(plain))[-8:] != value["h"]:
        raise ValueError("linkPayload hash mismatch")
    return json.loads(bytes(plain).decode("utf-8"))


def _replace_scope_div(html, scope, replacement):
    open_re = re.compile(
        r"""<div\b[^>]*data-content-scope\s*=\s*["']%s["'][^>]*>"""
        % re.escape(scope),
        re.I | re.S,
    )
    m = open_re.search(html)
    if not m:
        return html
    depth = 1
    pos = m.end()
    for tok in _DIV_TOKEN_RE.finditer(html, pos):
        if tok.group(1):
            depth -= 1
            if depth == 0:
                return html[: m.start()] + replacement + html[tok.end() :]
        elif not tok.group(0).endswith("/>"):
            depth += 1
    return html


def resolveContent(html):
    """Decode data-content-payload scripts and inject into data-content-scope divs."""
    if not html or not isinstance(html, str):
        return html
    for _ in range(3):
        if "data-content-payload" not in html:
            break
        changed = False
        for m in list(_SCRIPT_RE.finditer(html)):
            attrs = m.group(1)
            if "data-content-payload" not in attrs.lower():
                continue
            ctx_m = _CTX_RE.search(attrs)
            if not ctx_m:
                continue
            try:
                payload = json.loads(m.group(2))
                decoded = "".join(unpack(payload["value"], ctx_m.group(1)))
                html = _replace_scope_div(html, payload["scope"], decoded)
                html = html.replace(m.group(0), "", 1)
                changed = True
            except Exception:
                continue
        if not changed:
            break
    return html
