# -*- coding: utf-8 -*-

"""
KinoFlux — Dynamic Source Provider Loader
"""

import importlib
import os
import pkgutil

from resources.lib.modules import log_utils

_SOURCES_DIR = os.path.dirname(__file__)

__all__ = [
    entry.name
    for entry in os.scandir(_SOURCES_DIR)
    if entry.is_dir() and not entry.name.startswith("__")
]


def sources():
    sourceDict = []
    try:
        for lang_code in __all__:
            lang_dir = os.path.join(_SOURCES_DIR, lang_code)
            for _, module_name, is_pkg in pkgutil.iter_modules([lang_dir]):
                if is_pkg:
                    continue
                try:
                    module = importlib.import_module(
                        "resources.lib.sources.%s.%s" % (lang_code, module_name)
                    )
                    sourceDict.append((module_name, module.source()))
                except Exception as exc:
                    log_utils.log(
                        'Could not load "%s": %s' % (module_name, exc),
                        log_utils.LOGWARNING,
                    )
    except Exception as exc:
        log_utils.log("sources loader error: %s" % exc, log_utils.LOGWARNING)
    return sourceDict


def get_source(provider_name):
    """Lazy-load a single provider instance by name (avoids importing all scrapers on resolve)."""
    if not provider_name:
        return None
    for lang_code in __all__:
        lang_dir = os.path.join(_SOURCES_DIR, lang_code)
        mod_file = os.path.join(lang_dir, provider_name + ".py")
        if os.path.isfile(mod_file):
            try:
                module = importlib.import_module(
                    "resources.lib.sources.%s.%s" % (lang_code, provider_name)
                )
                return module.source()
            except Exception as exc:
                log_utils.log(
                    'Could not load "%s": %s' % (provider_name, exc),
                    log_utils.LOGWARNING,
                )
                return None
    return None
