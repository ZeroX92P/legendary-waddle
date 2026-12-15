# -*- coding: utf-8 -*-

"""
KinoFlux — Kodi View Mode Persistence
"""

import os

from resources.lib.modules import control, db_utils


def addView(content):
    dbcon = None
    try:
        skin = control.get_skin()
        view_id = str(control.getCurrentViewId())
        if not view_id.isdigit():
            return
        record = (skin, content, view_id)
        control.makeFile(control.dataPath)
        with db_utils.get_lock(control.viewsFile):
            dbcon = db_utils.connect(control.viewsFile)
            dbcur = dbcon.cursor()
            dbcur.execute(
                "CREATE TABLE IF NOT EXISTS views ("
                "skin TEXT, "
                "view_type TEXT, "
                "view_id TEXT, "
                "UNIQUE(skin, view_type)"
                ");"
            )
            dbcur.execute(
                "INSERT OR REPLACE INTO views (skin, view_type, view_id) VALUES (?, ?, ?)",
                record,
            )
            dbcon.commit()

        viewName = control.infoLabel("Container.Viewmode")
        skinAddon = control.addon(skin)
        skinName = skinAddon.getAddonInfo("name")
        skinIcon = skinAddon.getAddonInfo("icon")

        control.infoDialog(viewName, heading=skinName, sound=True, icon=skinIcon)
    except Exception:
        return
    finally:
        if dbcon:
            try:
                dbcon.close()
            except Exception:
                pass


def _get_saved_view(skin, content):
    if not os.path.isfile(control.viewsFile):
        return None
    dbcon = None
    try:
        dbcon = db_utils.connect(control.viewsFile)
        dbcur = dbcon.cursor()
        dbcur.execute(
            "SELECT view_id FROM views WHERE skin = ? AND view_type = ?",
            (skin, content),
        )
        row = dbcur.fetchone()
        if row and row[0] is not None and str(row[0]).isdigit():
            return str(row[0])
    except Exception:
        return None
    finally:
        if dbcon:
            try:
                dbcon.close()
            except Exception:
                pass
    return None


def setView(content, viewDict=None):
    skin = control.get_skin()
    saved_view = _get_saved_view(skin, content)
    fallback_view = None
    if isinstance(viewDict, dict) and skin in viewDict:
        candidate = str(viewDict[skin])
        if candidate.isdigit():
            fallback_view = candidate

    target_view = saved_view or fallback_view
    if not target_view:
        return

    monitor = control.get_monitor()
    for _ in range(50):
        if monitor.abortRequested():
            return
        if control.condVisibility("Container.Content(%s)" % content):
            # Brief delay for Kodi skin view initialization (xbmc/xbmc#18576)
            if monitor.waitForAbort(0.25):
                return
            return control.execute("Container.SetViewMode(%s)" % target_view)
        if monitor.waitForAbort(0.1):
            return
