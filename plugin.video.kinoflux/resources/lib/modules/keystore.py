# -*- coding: utf-8 -*-

"""
KinoFlux — Obfuscated Default Credential Store (Kodi 19–22)
"""

import base64

_MASK = (0x5A, 0x3C, 0x71, 0x9E, 0x24, 0x6D, 0xB3, 0x4F)

_VAULT = {
    "tmdb": "=4HhfVkrCtQO+JtWWg/Fe5mLCyVF4PEBrtH0fNx+S8lb",
    "tvdb": "9DxXrd31VdhqJ11OiZ9DCZKXf5mKHCEFqiED3lCgcxx+XkVb",
    "fanart": "=oyiaFEqTolY2FdWG1PFJsjfKuwRse0DvZHgPUhrJVga",
    "yt_innertube": "QzScnfkViwCxa8WqdMGF9F/DWtPB3JzJnngVOfwDsJW8Uc3/LU3G",
}

_CACHE = {}


def get_key(name):
    """Return decoded default API key for *name*, or empty string."""
    cached = _CACHE.get(name)
    if cached is not None:
        return cached
    token = _VAULT.get(name)
    if not token:
        return ""
    raw = base64.b64decode(token[::-1])
    value = bytes(b ^ _MASK[i % len(_MASK)] for i, b in enumerate(raw)).decode("utf-8")
    _CACHE[name] = value
    return value
