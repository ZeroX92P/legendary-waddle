# -*- coding: utf-8 -*-

"""
KinoFlux — Logging Helpers
"""

import json

import xbmc
from resources.lib.modules import control
from xbmc import LOGDEBUG, LOGERROR, LOGFATAL, LOGINFO, LOGNONE, LOGWARNING

name = control.addonInfo("name")


def log(msg, level=LOGDEBUG):
    try:
        xbmc.log("[%s] %s" % (name, msg), level)
    except Exception as exc:
        try:
            xbmc.log("Logging Failure: %s" % exc, level)
        except Exception:
            pass


def _is_debugging():
    command = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "Settings.GetSettings",
        "params": {"filter": {"section": "system", "category": "logging"}},
    }
    js_data = execute_jsonrpc(command)
    for item in js_data.get("result", {}).get("settings", []):
        if item.get("id") == "debug.showloginfo":
            return bool(item.get("value"))
    return False


def execute_jsonrpc(command):
    try:
        if not isinstance(command, str):
            command = json.dumps(command)
        response = control.jsonrpc(command)
        return json.loads(response) if response else {}
    except Exception:
        return {}
