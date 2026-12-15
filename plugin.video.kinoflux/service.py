# -*- coding: utf-8 -*-

"""
KinoFlux — Startup Service (Kodi 19–22)
"""

from resources.lib.modules import control, libtools, log_utils

try:
    addon_version = control.addonInfo("version")
    log_utils.log(
        "### KinoFlux v%s (standalone) started ###" % addon_version,
        log_utils.LOGINFO,
    )
except Exception as exc:
    log_utils.log(
        "### KinoFlux startup version error: %s ###" % exc,
        log_utils.LOGWARNING,
    )

try:
    libtools.libepisodes().service()
except Exception as exc:
    log_utils.log(
        "### KinoFlux service loop error: %s ###" % exc,
        log_utils.LOGWARNING,
    )
