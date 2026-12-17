"""Background service: keep the next-episode cache fresh and publish
NextAired.* home-window properties."""
import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                "resources", "lib"))

import xbmc
import xbmcgui

import kodi_api
from core import airing_today

INITIAL_DELAY_SECONDS = 20
LIBRARY_CHANGE_DEBOUNCE_SECONDS = 60


class Monitor(xbmc.Monitor):
    def __init__(self):
        super().__init__()
        self.library_changed_at = 0.0

    def onNotification(self, sender, method, data):
        if method in ("VideoLibrary.OnScanFinished", "VideoLibrary.OnUpdate",
                      "VideoLibrary.OnCleanFinished"):
            self.library_changed_at = time.time()
            kodi_api.debug("Library change noted (%s), refresh scheduled" % method)


def maybe_notify_today(cache):
    if not kodi_api.get_bool("notify_today", False):
        return
    today_key = time.strftime("%Y-%m-%d")
    state_path = os.path.join(kodi_api.profile_dir(), "last_notify.txt")
    try:
        with open(state_path, "r") as handle:
            if handle.read().strip() == today_key:
                return
    except OSError:
        pass
    today = airing_today(cache.get("records", []))
    if today:
        names = ", ".join(r.get("title") or "" for _dt, r in today[:4])
        if len(today) > 4:
            names += " +%d more" % (len(today) - 4)
        xbmcgui.Dialog().notification("Airing today", names,
                                      xbmcgui.NOTIFICATION_INFO, 6000)
    try:
        with open(state_path, "w") as handle:
            handle.write(today_key)
    except OSError:
        pass


def main():
    monitor = Monitor()
    kodi_api.log("Service starting")
    if monitor.waitForAbort(INITIAL_DELAY_SECONDS):
        return
    while not monitor.abortRequested():
        try:
            cache = kodi_api.load_cache()
            library_due = (monitor.library_changed_at and
                           time.time() - monitor.library_changed_at
                           >= LIBRARY_CHANGE_DEBOUNCE_SECONDS)
            if library_due or not cache.get("records") or kodi_api.cache_is_stale(cache):
                monitor.library_changed_at = 0.0
                cache, _summary, _cancelled = kodi_api.refresh()
                maybe_notify_today(cache)
            else:
                # Keep home properties populated even when the cache is fresh
                # (e.g. right after a Kodi restart).
                kodi_api.set_home_properties(cache.get("records", []))
        except Exception as exc:
            kodi_api.log("Service refresh failed: %s" % exc, xbmc.LOGERROR)
        if monitor.waitForAbort(60):
            break
    kodi_api.log("Service stopping")


if __name__ == "__main__":
    main()
