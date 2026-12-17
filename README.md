# TV Show - Next Aired (Modern)

A modern replacement for the old Python 2 / TheTVDB v1 `script.tv.show.next.aired`
add-on, built for Kodi 21 (Omega) and Kodi 22 (Piers), stock Estuary included.

This is a clean-room reimplementation, not a fork: no code from the original
add-on is used. It keeps the classic `NextAired.*` window-property names so
skins written for the original can consume its data. Inspired by the original
TV Show - Next Aired; not affiliated with its authors.

## What it does

- Reads your Kodi TV library (title, year, status, art, unique IDs).
- Matches each continuing show to [TVMaze](https://www.tvmaze.com/api) — keyless,
  no account — by IMDb ID first, then TheTVDB ID, then a careful title+year
  search that refuses ambiguous matches instead of guessing.
- Shows **Airing today**, **Next 7 days**, **Next N days** (7–30, default 14),
  **Running, no date announced**, and **All continuing shows** as a native
  Kodi directory listing, so it looks at home in Estuary with no skin mods.
  Selecting an episode opens that show in your library.
- A background service refreshes on login, every N hours (default 8), and
  after library scans/cleans. Requests are paced under TVMaze's
  20-calls-per-10-seconds limit, and one bad show never aborts the update —
  it is listed in the match report with its reason.
- Publishes the classic `NextAired.*` home-window properties
  (`NextAired.TodayTotal`, `NextAired.0.Label`, `NextAired.Next.NextDate`, …)
  and supports the old skin-integration calls:
  `RunScript(script.tv.show.nextaired,backend=true)` and
  `RunScript(script.tv.show.nextaired,tvshowtitle=...)`.
- A **context-menu entry** on any TV show/season/episode item shows that
  show's next episode and opens the guide — works in any skin.
- Settings include a **Match report** showing matched/unmatched counts and
  exactly which shows failed to match and why.

## Install

Download `script.tv.show.nextaired-<version>.zip` from the GitHub Releases
page, then in Kodi: Settings → Add-ons → Install from zip file. The service
builds its cache shortly after login; opening the add-on from Program
add-ons forces the first build immediately if needed. Add it to favourites
for a home-screen entry point in Estuary.

First build takes a while on a large library: roughly one TVMaze request per
continuing show (two for a show matched for the first time), paced at about
two requests per second. Later refreshes are one request per show.

## Notes / limits

- Air dates, times, season/episode numbering and show status come from
  [TVMaze](https://www.tvmaze.com) (data licensed CC BY-SA), converted to
  your local timezone. Data quality is TVMaze's.
- Shows with no IMDb/TheTVDB ID and an ambiguous title match stay unmatched
  (see the match report) rather than risking wrong dates. A mis-scraped show
  in Kodi will show up here — fix the scrape and refresh.
- Ended/cancelled shows are skipped by default; there is a setting to include
  them.
- Stock Estuary cannot display next-episode info inside its TV Shows view
  without a skin modification; this add-on gives you the guide listing,
  favourites/home-menu entry points, and the window properties a skin mod
  would consume.

## Skin integration

Kodi add-ons cannot inject buttons into a skin — the skin decides what its
home screen shows. What this add-on provides for skins:

- **Open the guide** from any menu item, submenu or top-bar button:
  `RunAddon(script.tv.show.nextaired)` or
  `ActivateWindow(Videos,plugin://script.tv.show.nextaired/,return)`.
  Skins using Skin Shortcuts can add either as a custom menu action.
- **Airing-today data** as home-window properties, refreshed by the service:
  `NextAired.TodayTotal`, `NextAired.Total`, `NextAired.UpcomingTotal`, and
  per-show `NextAired.%d.Label` / `.Thumb` / `.NextDate` / `.AirTime` /
  `.Library` (counting from 0), plus `NextAired.Next.*` for the first
  upcoming episode. Example top-bar button with a today badge:

  ```xml
  <control type="button" id="9001">
    <label>$INFO[Window(Home).Property(NextAired.TodayTotal)]</label>
    <onclick>RunAddon(script.tv.show.nextaired)</onclick>
    <visible>System.HasAddon(script.tv.show.nextaired)</visible>
  </control>
  ```

- **Per-show info** in the video library: run
  `RunScript(script.tv.show.nextaired,backend=true)` (or
  `tvshowtitle=<title>`) and read `Window(Home).Property(NextAired.NextDate)`
  etc. for the focused show.

Stock Estuary has no custom-menu support, so there the practical shortcut is
adding the add-on to Favourites and enabling the Favourites main-menu item
(Settings → Interface → Skin → Configure skin → Main menu items).

## Development

- Add-on source is at the repo root (`addon.xml`, `default.py`, `service.py`,
  `resources/`). Pure logic lives in `resources/lib/core.py` (no Kodi imports),
  the TVMaze client in `resources/lib/tvmaze.py`, and the Kodi layer in
  `resources/lib/kodi_api.py`.
- Offline unit tests: `python3 -m unittest discover -s tests -v`
- Build an installable ZIP: `python3 tools/package.py`
  (writes `dist/script.tv.show.nextaired-<version>.zip`)

## Licence

GPL-2.0-or-later — see [LICENSE](LICENSE).
