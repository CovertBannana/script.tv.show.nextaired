"""Kodi-facing layer: library access, cache, refresh, window properties."""
import json
import os
import time
from datetime import datetime

import xbmc
import xbmcaddon
import xbmcgui
import xbmcvfs

from core import (ADDON_ID, airing_today, choose_candidate, flatten_properties,
                  kodi_unique_ids, normalize_title, record_from, show_signature,
                  unmatched_record, upcoming)
from tvmaze import TVMazeClient, TVMazeError

ADDON = xbmcaddon.Addon(ADDON_ID)
CACHE_FILE = "cache.json"

_PROPERTY_SETS = [
    ["title", "originaltitle", "year", "premiered", "genre", "studio", "status",
     "uniqueid", "imdbnumber", "art", "file", "episode", "watchedepisodes",
     "playcount", "lastplayed", "dateadded"],
    ["title", "originaltitle", "year", "premiered", "genre", "studio",
     "uniqueid", "imdbnumber", "art", "file", "episode", "watchedepisodes"],
    ["title", "year", "art", "file", "episode"],
]


def log(message, level=xbmc.LOGINFO):
    xbmc.log("[%s] %s" % (ADDON_ID, message), level)


def debug(message):
    if get_bool("debug_log", False):
        log(message, xbmc.LOGDEBUG)


def get_bool(setting, default=False):
    try:
        return ADDON.getSettingBool(setting)
    except Exception:
        value = ADDON.getSetting(setting)
        return value.lower() == "true" if value else default


def get_int(setting, default=0):
    try:
        return ADDON.getSettingInt(setting)
    except Exception:
        try:
            return int(ADDON.getSetting(setting))
        except (TypeError, ValueError):
            return default


def profile_dir():
    path = xbmcvfs.translatePath(ADDON.getAddonInfo("profile"))
    if not xbmcvfs.exists(path):
        xbmcvfs.mkdirs(path)
    return path


def cache_path():
    return os.path.join(profile_dir(), CACHE_FILE)


def load_cache():
    path = cache_path()
    if not xbmcvfs.exists(path):
        return {"updated_at": 0, "records": [], "summary": {}}
    try:
        with xbmcvfs.File(path, "r") as handle:
            data = json.loads(handle.read())
        if isinstance(data, dict) and isinstance(data.get("records"), list):
            return data
    except Exception as exc:
        log("Could not read cache, starting fresh: %s" % exc, xbmc.LOGWARNING)
    return {"updated_at": 0, "records": [], "summary": {}}


def save_cache(cache):
    path = cache_path()
    tmp_path = path + ".tmp"
    payload = json.dumps(cache)
    with xbmcvfs.File(tmp_path, "w") as handle:
        handle.write(payload)
    if xbmcvfs.exists(path):
        xbmcvfs.delete(path)
    if not xbmcvfs.rename(tmp_path, path):
        # Some filesystems refuse rename over the target; write directly.
        with xbmcvfs.File(path, "w") as handle:
            handle.write(payload)
        xbmcvfs.delete(tmp_path)


def jsonrpc(method, params=None):
    request = {"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}}
    response = json.loads(xbmc.executeJSONRPC(json.dumps(request)))
    if "error" in response:
        raise RuntimeError("%s failed: %s" % (method, response["error"]))
    return response.get("result") or {}


def get_library_shows():
    last_error = None
    for properties in _PROPERTY_SETS:
        try:
            result = jsonrpc("VideoLibrary.GetTVShows", {"properties": properties})
            return result.get("tvshows") or []
        except RuntimeError as exc:
            last_error = exc
            debug("GetTVShows property set rejected, retrying smaller: %s" % exc)
    raise RuntimeError("Could not read TV library: %s" % last_error)


def _is_ended(show):
    return str(show.get("status") or "").strip().lower() in (
        "ended", "canceled", "cancelled")


def _is_unwatched(show):
    watched = show.get("watchedepisodes")
    playcount = show.get("playcount")
    return not watched and not playcount


def _match_show(client, show, allow_title_fallback):
    """Return (tvmaze_show_with_episodes, matched_by) or (None, reason)."""
    ids = kodi_unique_ids(show)
    for source, key in (("imdb", "imdb"), ("thetvdb", "tvdb")):
        if ids.get(key):
            found = client.lookup(source, ids[key])
            if found and found.get("id"):
                full = client.show_with_episodes(found["id"])
                if full:
                    return full, source
    if allow_title_fallback and show.get("title"):
        candidates = client.search(show["title"])
        chosen = choose_candidate(show, candidates)
        if chosen and chosen.get("id"):
            full = client.show_with_episodes(chosen["id"])
            if full:
                return full, "title"
        return None, "no confident title match"
    return None, "no IMDb/TheTVDB id in library"


def refresh(progress=None, client=None):
    """Refresh the cache from the Kodi library + TVMaze. One bad show never
    aborts the whole run; it is recorded as unmatched with its reason."""
    client = client or TVMazeClient()
    old_cache = load_cache()
    old_by_signature = {r.get("signature"): r for r in old_cache.get("records", [])}

    include_ended = get_bool("include_ended", False)
    include_unwatched = get_bool("include_unwatched", True)
    allow_title_fallback = get_bool("title_fallback", True)

    shows = get_library_shows()
    records = []
    summary = {"library_shows": len(shows), "matched": 0, "unmatched": 0,
               "skipped_ended": 0, "skipped_unwatched": 0, "errors": 0,
               "matched_by": {}}

    for index, show in enumerate(shows):
        if progress is not None:
            percent = int(100 * index / max(len(shows), 1))
            if progress(percent, show.get("title") or ""):
                log("Refresh cancelled by user at %s/%s" % (index, len(shows)))
                return old_cache, summary, True
        if _is_ended(show) and not include_ended:
            summary["skipped_ended"] += 1
            continue
        if _is_unwatched(show) and not include_unwatched:
            summary["skipped_unwatched"] += 1
            continue
        try:
            previous = old_by_signature.get(show_signature(show))
            if previous and previous.get("tvmaze_id"):
                full = client.show_with_episodes(previous["tvmaze_id"])
                if full:
                    record = record_from(show, full, previous.get("matched_by") or "cached")
                else:
                    record = unmatched_record(show, "cached TVMaze id no longer resolves")
            else:
                full, matched_by = _match_show(client, show, allow_title_fallback)
                if full:
                    record = record_from(show, full, matched_by)
                else:
                    record = unmatched_record(show, matched_by)
        except TVMazeError as exc:
            summary["errors"] += 1
            log("TVMaze error for %r: %s" % (show.get("title"), exc), xbmc.LOGWARNING)
            previous = old_by_signature.get(show_signature(show))
            record = previous or unmatched_record(show, "TVMaze error: %s" % exc)
        except Exception as exc:  # keep going: one show must not kill the update
            summary["errors"] += 1
            log("Unexpected error for %r: %s" % (show.get("title"), exc), xbmc.LOGERROR)
            record = unmatched_record(show, "error: %s" % exc)

        records.append(record)
        if record.get("tvmaze_id"):
            summary["matched"] += 1
            by = record.get("matched_by") or "?"
            summary["matched_by"][by] = summary["matched_by"].get(by, 0) + 1
        else:
            summary["unmatched"] += 1

    cache = {"updated_at": int(time.time()), "records": records, "summary": summary}
    save_cache(cache)
    set_home_properties(records)
    log("Refresh complete: %(matched)s matched, %(unmatched)s unmatched, "
        "%(skipped_ended)s ended skipped, %(errors)s errors "
        "(%(library_shows)s library shows, %(requests)s TVMaze requests)"
        % dict(summary, requests=client.request_count))
    return cache, summary, False


def cache_is_stale(cache):
    interval_hours = max(get_int("update_interval_hours", 8), 1)
    return time.time() - float(cache.get("updated_at") or 0) > interval_hours * 3600


def set_home_properties(records):
    window = xbmcgui.Window(10000)
    today = airing_today(records)
    days = max(get_int("days_ahead", 14), 1)
    soon = upcoming(records, days=days)

    for index in range(50):
        for key in list(flatten_properties({"title": ""},
                                           prefix="NextAired.%d" % index)):
            window.clearProperty(key)
    for index, (_dt, record) in enumerate(today[:50]):
        for key, value in flatten_properties(record, prefix="NextAired.%d" % index).items():
            window.setProperty(key, value)

    window.setProperty("NextAired.Total", str(len([r for r in records if r.get("tvmaze_id")])))
    window.setProperty("NextAired.TodayTotal", str(len(today)))
    window.setProperty("NextAired.TodayShow",
                       ", ".join(r.get("title") or "" for _dt, r in today))
    window.setProperty("NextAired.UpcomingTotal", str(len(soon)))
    if soon:
        for key, value in flatten_properties(soon[0][1], prefix="NextAired.Next").items():
            window.setProperty(key, value)


def find_record(records, tvshowid=None, title=None):
    if tvshowid:
        for record in records:
            if str(record.get("tvshowid")) == str(tvshowid):
                return record
    if title:
        wanted = normalize_title(title)
        for record in records:
            if normalize_title(record.get("title")) == wanted:
                return record
    return None


def set_focused_properties(record):
    window = xbmcgui.Window(10000)
    if record is None:
        for key in flatten_properties({"title": ""}):
            window.clearProperty(key)
        return
    for key, value in flatten_properties(record).items():
        window.setProperty(key, value)


def backend_loop():
    """Skin-integration mode: publish NextAired.* for the focused library item
    until the video window (10025) closes. Compatible with old Next Aired skins."""
    records = load_cache().get("records", [])
    monitor = xbmc.Monitor()
    last_key = None
    while not monitor.abortRequested():
        if not xbmc.getCondVisibility("Window.IsVisible(10025)"):
            break
        dbid = xbmc.getInfoLabel("ListItem.DBID")
        title = xbmc.getInfoLabel("ListItem.TVShowTitle") or xbmc.getInfoLabel("ListItem.Label")
        key = (dbid, title)
        if key != last_key:
            last_key = key
            set_focused_properties(find_record(records, tvshowid=dbid, title=title))
        if monitor.waitForAbort(0.5):
            break


def report_text(cache=None):
    cache = cache or load_cache()
    records = cache.get("records", [])
    summary = cache.get("summary") or {}
    updated = cache.get("updated_at") or 0
    updated_text = (datetime.fromtimestamp(updated).strftime("%Y-%m-%d %H:%M")
                    if updated else "never")
    lines = [
        "TV Show - Next Aired (Modern) match report",
        "Last refresh: %s" % updated_text,
        "Library shows: %s" % summary.get("library_shows", "?"),
        "Matched: %s  Unmatched: %s  Ended skipped: %s  Errors: %s" % (
            summary.get("matched", "?"), summary.get("unmatched", "?"),
            summary.get("skipped_ended", "?"), summary.get("errors", "?")),
        "Matched by: %s" % (summary.get("matched_by") or {}),
        "",
    ]
    unmatched = [r for r in records if not r.get("tvmaze_id")]
    if unmatched:
        lines.append("Unmatched shows (%d):" % len(unmatched))
        for record in sorted(unmatched, key=lambda r: normalize_title(r.get("title"))):
            lines.append("- %s (%s) ids=%s -- %s" % (
                record.get("title"), record.get("year") or "?",
                record.get("unique_ids") or {},
                record.get("unmatched_reason") or "unknown"))
        lines.append("")
    today = airing_today(records)
    lines.append("Airing today (%d):" % len(today))
    for dt, record in today:
        ep = record.get("next_episode") or {}
        lines.append("- %s %s %s (%s)" % (
            dt.strftime("%H:%M"), record.get("title"),
            ep.get("title") or "", record.get("network") or ""))
    return "\n".join(lines)
