"""Context-menu entry: next-episode summary for the focused TV show,
with a shortcut into the full guide. Registered in addon.xml under
kodi.context.item, visible on tvshow/season/episode library items."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                "resources", "lib"))

import xbmc
import xbmcaddon
import xbmcgui

import kodi_api
from core import ADDON_ID, context_message


def main():
    addon = xbmcaddon.Addon(ADDON_ID)
    dbtype = xbmc.getInfoLabel("ListItem.DBTYPE")
    title = (xbmc.getInfoLabel("ListItem.TVShowTitle")
             or xbmc.getInfoLabel("ListItem.Label"))
    # DBID is the show id only on a tvshow item; on season/episode items it
    # is that item's own id, so match those by show title instead.
    tvshowid = xbmc.getInfoLabel("ListItem.DBID") if dbtype == "tvshow" else None
    records = kodi_api.load_cache().get("records", [])
    record = kodi_api.find_record(records, tvshowid=tvshowid, title=title)
    heading = title or addon.getLocalizedString(32300)
    open_guide = xbmcgui.Dialog().yesno(
        heading,
        context_message(record, title=title),
        nolabel=addon.getLocalizedString(32302),
        yeslabel=addon.getLocalizedString(32301),
    )
    if open_guide:
        xbmc.executebuiltin(
            'ActivateWindow(Videos,"plugin://%s/",return)' % ADDON_ID)


if __name__ == "__main__":
    main()
