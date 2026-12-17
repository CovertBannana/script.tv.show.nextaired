"""Entry point: script mode (guide, refresh, report, backend) and plugin
mode (Estuary-native directory listing)."""
import os
import sys
import urllib.parse

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                "resources", "lib"))

import xbmc
import xbmcgui
import xbmcplugin

import kodi_api
from core import (ADDON_ID, airing_today, episode_code, flatten_properties,
                  format_when, next_datetime, running_without_date, upcoming)

PLUGIN_URL = "plugin://%s/" % ADDON_ID


def _progress_dialog():
    dialog = xbmcgui.DialogProgress()
    dialog.create("TV Show - Next Aired", "Updating next-episode data...")

    def progress(percent, title):
        dialog.update(percent, "Checking %s" % title)
        return dialog.iscanceled()

    return dialog, progress


def refresh_with_progress():
    dialog, progress = _progress_dialog()
    try:
        cache, summary, cancelled = kodi_api.refresh(progress=progress)
    finally:
        dialog.close()
    if not cancelled:
        xbmcgui.Dialog().notification(
            "TV Show - Next Aired",
            "%d shows matched, %d unmatched" % (summary["matched"], summary["unmatched"]),
            xbmcgui.NOTIFICATION_INFO, 4000)
    return cache


def _episode_item(dt, record):
    ep = record.get("next_episode") or {}
    label = "%s  •  %s %s" % (format_when(dt), record.get("title"), episode_code(ep))
    item = xbmcgui.ListItem(label=label, label2=ep.get("title") or "")
    art = record.get("art") or {}
    item.setArt({
        "poster": art.get("poster") or "",
        "thumb": art.get("poster") or art.get("thumb") or "",
        "fanart": art.get("fanart") or "",
        "clearlogo": art.get("clearlogo") or "",
        "landscape": art.get("landscape") or "",
        "banner": art.get("banner") or "",
    })
    info = {
        "mediatype": "episode",
        "title": ep.get("title") or "",
        "tvshowtitle": record.get("title") or "",
        "season": ep.get("season") or 0,
        "episode": ep.get("number") or 0,
        "premiered": ep.get("airdate") or "",
        "plot": ep.get("summary") or record.get("summary") or "",
        "studio": record.get("network") or "",
        "genre": record.get("genre") or [],
        "year": record.get("year") or 0,
        "duration": (ep.get("runtime") or record.get("runtime") or 0) * 60,
    }
    item.setInfo("video", info)
    for key, value in flatten_properties(record).items():
        item.setProperty(key, value)
    item.setProperty("NextAired.When", format_when(dt))
    url = "videodb://tvshows/titles/%s/" % record.get("tvshowid")
    return url, item, True


def _show_item(record):
    prev = record.get("previous_episode") or {}
    label = record.get("title") or ""
    label2 = record.get("status") or ""
    if prev.get("airdate"):
        label2 = "%s • last %s %s" % (label2, episode_code(prev), prev["airdate"])
    item = xbmcgui.ListItem(label=label, label2=label2)
    art = record.get("art") or {}
    item.setArt({"poster": art.get("poster") or "",
                 "thumb": art.get("poster") or art.get("thumb") or "",
                 "fanart": art.get("fanart") or "",
                 "clearlogo": art.get("clearlogo") or ""})
    item.setInfo("video", {
        "mediatype": "tvshow",
        "title": record.get("title") or "",
        "tvshowtitle": record.get("title") or "",
        "plot": record.get("summary") or "",
        "studio": record.get("network") or "",
        "genre": record.get("genre") or [],
        "year": record.get("year") or 0,
        "premiered": record.get("premiered") or "",
    })
    for key, value in flatten_properties(record).items():
        item.setProperty(key, value)
    url = "videodb://tvshows/titles/%s/" % record.get("tvshowid")
    return url, item, True


def _category_item(handle, category, label, count=None):
    text = label if count is None else "%s (%d)" % (label, count)
    item = xbmcgui.ListItem(label=text)
    item.setArt({"icon": "DefaultTVShows.png", "thumb": "DefaultTVShows.png"})
    url = "%s?category=%s" % (PLUGIN_URL, category)
    xbmcplugin.addDirectoryItem(handle, url, item, True)


def plugin_main(handle, query):
    params = dict(urllib.parse.parse_qsl(query.lstrip("?")))
    category = params.get("category", "root")

    if category == "refresh":
        refresh_with_progress()
        category = "root"
    elif category == "report":
        xbmcgui.Dialog().textviewer("Next Aired match report", kodi_api.report_text())
        category = "root"

    cache = kodi_api.load_cache()
    if not cache.get("records") or kodi_api.cache_is_stale(cache):
        # First run (or long-stale): build the cache before listing anything.
        cache = refresh_with_progress()
    records = cache.get("records", [])
    days = max(kodi_api.get_int("days_ahead", 14), 1)

    if category == "root":
        _category_item(handle, "today", "Airing today", len(airing_today(records)))
        _category_item(handle, "week", "Next 7 days", len(upcoming(records, days=7)))
        _category_item(handle, "upcoming", "Next %d days" % days,
                       len(upcoming(records, days=days)))
        _category_item(handle, "running", "Running, no date announced",
                       len(running_without_date(records)))
        _category_item(handle, "all", "All continuing shows",
                       len([r for r in records if r.get("tvmaze_id")]))
        _category_item(handle, "refresh", "Refresh now")
        _category_item(handle, "report", "Match report")
        xbmcplugin.setContent(handle, "tvshows")
    elif category in ("today", "week", "upcoming"):
        limit = {"today": 0, "week": 7, "upcoming": days}[category]
        pairs = airing_today(records) if category == "today" else upcoming(records, days=limit)
        if not pairs:
            item = xbmcgui.ListItem(label="Nothing scheduled in this period")
            xbmcplugin.addDirectoryItem(handle, PLUGIN_URL, item, False)
        for dt, record in pairs:
            url, item, is_folder = _episode_item(dt, record)
            xbmcplugin.addDirectoryItem(handle, url, item, is_folder)
        xbmcplugin.setContent(handle, "episodes")
    elif category in ("running", "all"):
        if category == "running":
            shows = running_without_date(records)
        else:
            shows = sorted((r for r in records if r.get("tvmaze_id")),
                           key=lambda r: (r.get("title") or "").lower())
        if not shows:
            item = xbmcgui.ListItem(label="No shows here yet -- try Refresh now")
            xbmcplugin.addDirectoryItem(handle, PLUGIN_URL, item, False)
        for record in shows:
            url, item, is_folder = _show_item(record)
            xbmcplugin.addDirectoryItem(handle, url, item, is_folder)
        xbmcplugin.setContent(handle, "tvshows")

    xbmcplugin.endOfDirectory(handle, cacheToDisc=False)


def script_main(args):
    params = {}
    for arg in args:
        if "=" in arg:
            key, value = arg.split("=", 1)
            params[key.strip().lower()] = value.strip()
        elif arg.strip():
            params[arg.strip().lower()] = "true"

    if "backend" in params:
        kodi_api.backend_loop()
    elif "tvshowtitle" in params:
        records = kodi_api.load_cache().get("records", [])
        kodi_api.set_focused_properties(
            kodi_api.find_record(records, title=params["tvshowtitle"]))
    elif "report" in params:
        xbmcgui.Dialog().textviewer("Next Aired match report", kodi_api.report_text())
    elif "force" in params or "reset" in params or "updateshow" in params:
        refresh_with_progress()
        xbmc.executebuiltin('ActivateWindow(Videos,"%s",return)' % PLUGIN_URL)
    else:
        xbmc.executebuiltin('ActivateWindow(Videos,"%s",return)' % PLUGIN_URL)


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[0].startswith("plugin://"):
        plugin_main(int(sys.argv[1]), sys.argv[2] if len(sys.argv) > 2 else "")
    else:
        # RunScript passes arguments comma-separated in sys.argv[1] or as
        # separate argv entries depending on the caller; handle both.
        raw = sys.argv[1:]
        args = []
        for entry in raw:
            args.extend(part for part in entry.split(",") if part.strip())
        script_main(args)
