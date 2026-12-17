"""Pure logic for the modern Next Aired replacement.

No xbmc imports here: everything in this module is unit-testable outside Kodi.
"""
import html
import json
import re
import unicodedata
from datetime import datetime, timedelta, timezone

ADDON_ID = "script.tv.show.nextaired"
VERSION = "0.1.0"

_TAG_RE = re.compile(r"<[^>]+>")
_ARTICLES = ("the ", "a ", "an ")


def strip_html(text):
    if not text:
        return ""
    return html.unescape(_TAG_RE.sub("", str(text))).strip()


def normalize_title(title):
    if not title:
        return ""
    text = unicodedata.normalize("NFKD", str(title))
    text = "".join(c for c in text if not unicodedata.combining(c))
    text = text.lower().replace("&", " and ")
    text = re.sub(r"[^a-z0-9]+", " ", text).strip()
    text = re.sub(r"\s+", " ", text)
    for article in _ARTICLES:
        if text.startswith(article):
            text = text[len(article):]
            break
    return text


def parse_airstamp(value):
    """Parse a TVMaze airstamp (ISO 8601 with offset) to an aware local datetime."""
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone()


def episode_from_tvmaze(ep):
    if not ep:
        return None
    dt = parse_airstamp(ep.get("airstamp"))
    return {
        "tvmaze_id": ep.get("id"),
        "season": ep.get("season"),
        "number": ep.get("number"),
        "title": ep.get("name") or "",
        "airdate": ep.get("airdate") or (dt.date().isoformat() if dt else ""),
        "airtime": ep.get("airtime") or "",
        "airstamp": ep.get("airstamp") or "",
        "local_iso": dt.isoformat() if dt else "",
        "runtime": ep.get("runtime"),
        "summary": strip_html(ep.get("summary")),
        "url": ep.get("url") or "",
    }


def episode_code(ep):
    if not ep or ep.get("season") is None or ep.get("number") is None:
        return ""
    return "S%02dE%02d" % (int(ep["season"]), int(ep["number"]))


def kodi_unique_ids(show):
    """Normalise Kodi uniqueid dict + imdbnumber into {imdb, tvdb, tmdb} strings."""
    ids = {}
    unique = show.get("uniqueid") or {}
    if isinstance(unique, dict):
        for key, value in unique.items():
            if value in (None, "", 0, "0"):
                continue
            key = str(key).lower()
            if key in ("imdb", "imdbnumber"):
                ids["imdb"] = str(value)
            elif key in ("tvdb", "thetvdb"):
                ids["tvdb"] = str(value)
            elif key in ("tmdb", "themoviedb"):
                ids["tmdb"] = str(value)
    imdbnumber = show.get("imdbnumber")
    if imdbnumber and "imdb" not in ids:
        ids["imdb"] = str(imdbnumber)
    if "imdb" in ids and not ids["imdb"].startswith("tt"):
        # Some scrapers store bare digits; TVMaze wants the tt form.
        if ids["imdb"].isdigit():
            ids["imdb"] = "tt" + ids["imdb"]
    return ids


def show_signature(show):
    ids = kodi_unique_ids(show)
    payload = {
        "tvshowid": show.get("tvshowid"),
        "title": normalize_title(show.get("title")),
        "year": show.get("year"),
        "ids": ids,
    }
    return json.dumps(payload, sort_keys=True)


def show_year(show):
    year = show.get("year")
    if year:
        try:
            return int(year)
        except (TypeError, ValueError):
            pass
    premiered = str(show.get("premiered") or "")
    match = re.match(r"(\d{4})", premiered)
    return int(match.group(1)) if match else None


def candidate_score(kodi_show, candidate):
    """Score a TVMaze search candidate against a Kodi library show. Higher is better."""
    score = 0
    wanted = {normalize_title(kodi_show.get("title")),
              normalize_title(kodi_show.get("originaltitle"))}
    wanted.discard("")
    got = normalize_title(candidate.get("name"))
    if got and got in wanted:
        score += 100
    elif got and any(got in w or w in got for w in wanted):
        score += 40
    else:
        return 0

    ids = kodi_unique_ids(kodi_show)
    externals = candidate.get("externals") or {}
    if ids.get("imdb") and str(externals.get("imdb") or "") == ids["imdb"]:
        score += 200
    if ids.get("tvdb") and str(externals.get("thetvdb") or "") == ids["tvdb"]:
        score += 200

    year = show_year(kodi_show)
    premiered = str(candidate.get("premiered") or "")
    match = re.match(r"(\d{4})", premiered)
    if year and match:
        diff = abs(year - int(match.group(1)))
        if diff == 0:
            score += 30
        elif diff == 1:
            score += 10
        else:
            score -= 60
    return score


def choose_candidate(kodi_show, candidates):
    """Pick a search candidate only when it is a clear, unambiguous match."""
    scored = sorted(
        ((candidate_score(kodi_show, c), c) for c in candidates or []),
        key=lambda pair: pair[0], reverse=True,
    )
    if not scored or scored[0][0] < 90:
        return None
    if len(scored) > 1 and scored[1][0] >= 90 and scored[0][0] - scored[1][0] < 15:
        return None  # ambiguous: two plausible shows, do not guess
    return scored[0][1]


def record_from(kodi_show, tvmaze_show, matched_by):
    embedded = (tvmaze_show or {}).get("_embedded") or {}
    network = (tvmaze_show.get("network") or tvmaze_show.get("webChannel") or {})
    schedule = tvmaze_show.get("schedule") or {}
    art = kodi_show.get("art") or {}
    return {
        "tvshowid": kodi_show.get("tvshowid"),
        "title": kodi_show.get("title") or tvmaze_show.get("name") or "",
        "originaltitle": kodi_show.get("originaltitle") or "",
        "year": show_year(kodi_show),
        "kodi_status": kodi_show.get("status") or "",
        "genre": kodi_show.get("genre") or tvmaze_show.get("genres") or [],
        "studio": kodi_show.get("studio") or [],
        "file": kodi_show.get("file") or "",
        "art": art,
        "episode_count": kodi_show.get("episode"),
        "watched_episodes": kodi_show.get("watchedepisodes"),
        "unique_ids": kodi_unique_ids(kodi_show),
        "signature": show_signature(kodi_show),
        "matched_by": matched_by,
        "tvmaze_id": tvmaze_show.get("id"),
        "tvmaze_name": tvmaze_show.get("name") or "",
        "status": tvmaze_show.get("status") or "",
        "premiered": tvmaze_show.get("premiered") or "",
        "network": network.get("name") or "",
        "country": ((network.get("country") or {}).get("name") or ""),
        "schedule_days": schedule.get("days") or [],
        "schedule_time": schedule.get("time") or "",
        "runtime": tvmaze_show.get("averageRuntime") or tvmaze_show.get("runtime"),
        "rating": ((tvmaze_show.get("rating") or {}).get("average")),
        "summary": strip_html(tvmaze_show.get("summary")),
        "externals": tvmaze_show.get("externals") or {},
        "next_episode": episode_from_tvmaze(embedded.get("nextepisode")),
        "previous_episode": episode_from_tvmaze(embedded.get("previousepisode")),
    }


def unmatched_record(kodi_show, reason):
    return {
        "tvshowid": kodi_show.get("tvshowid"),
        "title": kodi_show.get("title") or "",
        "originaltitle": kodi_show.get("originaltitle") or "",
        "year": show_year(kodi_show),
        "kodi_status": kodi_show.get("status") or "",
        "genre": kodi_show.get("genre") or [],
        "studio": kodi_show.get("studio") or [],
        "file": kodi_show.get("file") or "",
        "art": kodi_show.get("art") or {},
        "episode_count": kodi_show.get("episode"),
        "watched_episodes": kodi_show.get("watchedepisodes"),
        "unique_ids": kodi_unique_ids(kodi_show),
        "signature": show_signature(kodi_show),
        "matched_by": "",
        "tvmaze_id": None,
        "status": "",
        "network": "",
        "next_episode": None,
        "previous_episode": None,
        "unmatched_reason": reason,
    }


def next_datetime(record):
    ep = record.get("next_episode") or {}
    return parse_airstamp(ep.get("airstamp")) or (
        datetime.fromisoformat(ep["local_iso"]) if ep.get("local_iso") else None
    )


def upcoming(records, now=None, days=14):
    """Records with a next episode airing from start of today through `days` ahead."""
    now = now or datetime.now().astimezone()
    start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    end = start + timedelta(days=days + 1)
    result = []
    for record in records:
        dt = next_datetime(record)
        if dt and start <= dt < end:
            result.append((dt, record))
    result.sort(key=lambda pair: (pair[0], normalize_title(pair[1].get("title"))))
    return result


def airing_today(records, now=None):
    now = now or datetime.now().astimezone()
    return [(dt, r) for dt, r in upcoming(records, now=now, days=0)
            if dt.date() == now.date()]


def running_without_date(records):
    result = [r for r in records
              if r.get("tvmaze_id") and r.get("status") in ("Running", "To Be Determined")
              and not r.get("next_episode")]
    result.sort(key=lambda r: normalize_title(r.get("title")))
    return result


def format_when(dt, now=None, use_24h=False):
    if dt is None:
        return ""
    now = now or datetime.now().astimezone()
    delta_days = (dt.date() - now.date()).days
    if delta_days == 0:
        day = "Today"
    elif delta_days == 1:
        day = "Tomorrow"
    elif delta_days == -1:
        day = "Yesterday"
    elif 0 < delta_days < 7:
        day = dt.strftime("%a")
    else:
        day = dt.strftime("%a %d %b")
    if use_24h:
        time_text = dt.strftime("%H:%M")
    else:
        time_text = dt.strftime("%I:%M %p").lstrip("0")
    return "%s %s" % (day, time_text)


def flatten_properties(record, prefix="NextAired"):
    """Old Next Aired-compatible Window(Home) properties for one record."""
    ep = record.get("next_episode") or {}
    prev = record.get("previous_episode") or {}
    dt = next_datetime(record)
    art = record.get("art") or {}
    values = {
        "Label": record.get("title") or "",
        "Thumb": art.get("poster") or art.get("thumb") or "",
        "Fanart": art.get("fanart") or "",
        "Art(poster)": art.get("poster") or "",
        "Art(banner)": art.get("banner") or "",
        "Art(fanart)": art.get("fanart") or "",
        "Art(clearlogo)": art.get("clearlogo") or "",
        "Art(landscape)": art.get("landscape") or "",
        "Path": record.get("file") or "",
        "Library": "videodb://tvshows/titles/%s/" % record.get("tvshowid"),
        "Status": record.get("status") or record.get("kodi_status") or "",
        "Network": record.get("network") or "",
        "Premiered": str(record.get("year") or ""),
        "Genre": ", ".join(record.get("genre") or []),
        "Runtime": str(record.get("runtime") or ""),
        "AirDay": ", ".join(record.get("schedule_days") or []),
        "ShortTime": record.get("schedule_time") or "",
        "AirsToday": "True" if dt and dt.date() == datetime.now().astimezone().date() else "False",
        "NextDate": dt.date().isoformat() if dt else (ep.get("airdate") or ""),
        "NextDay": format_when(dt) if dt else "",
        "NextTitle": ep.get("title") or "",
        "NextNumber": episode_code(ep),
        "NextEpisodeNumber": ("%02d" % ep["number"]) if ep.get("number") is not None else "",
        "NextSeasonNumber": ("%02d" % ep["season"]) if ep.get("season") is not None else "",
        "LatestDate": prev.get("airdate") or "",
        "LatestTitle": prev.get("title") or "",
        "LatestNumber": episode_code(prev),
        "LatestEpisodeNumber": ("%02d" % prev["number"]) if prev.get("number") is not None else "",
        "LatestSeasonNumber": ("%02d" % prev["season"]) if prev.get("season") is not None else "",
    }
    return {"%s.%s" % (prefix, key): str(value) for key, value in values.items()}


def context_message(record, title=""):
    """Human-readable next-episode summary for the context-menu dialog."""
    if record is None:
        return ("No Next Aired data for %s yet.\n\n"
                "Open the guide to build/refresh the data, then try again."
                % (title or "this show"))
    lines = []
    if not record.get("tvmaze_id"):
        lines.append("This show could not be matched on TVMaze.")
        if record.get("unmatched_reason"):
            lines.append(record["unmatched_reason"])
        lines.append("")
        lines.append("Check the match report in the guide for details.")
        return "\n".join(lines)
    ep = record.get("next_episode") or {}
    prev = record.get("previous_episode") or {}
    if ep:
        heading = "Next episode: %s" % episode_code(ep)
        if ep.get("title"):
            heading += " \u2014 %s" % ep["title"]
        lines.append(heading)
        when = format_when(next_datetime(record)) or ep.get("airdate") or ""
        if when:
            lines.append("Airs: %s" % when)
    else:
        lines.append("No next episode announced.")
    if record.get("status"):
        lines.append("Status: %s" % record["status"])
    if record.get("network"):
        lines.append("Network: %s" % record["network"])
    if prev:
        last = "Last episode: %s" % episode_code(prev)
        if prev.get("title"):
            last += " \u2014 %s" % prev["title"]
        if prev.get("airdate"):
            last += " (%s)" % prev["airdate"]
        lines.append(last)
    return "\n".join(lines)
