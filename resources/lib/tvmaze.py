"""TVMaze API client: keyless, paced under the 20 calls / 10 seconds limit."""
import json
import time
import urllib.error
import urllib.parse
import urllib.request

from core import VERSION

BASE_URL = "https://api.tvmaze.com"
USER_AGENT = "script.tv.show.nextaired/%s (Kodi add-on)" % VERSION
MIN_INTERVAL = 0.55  # seconds between requests: safely under 20 per 10s


class TVMazeError(Exception):
    pass


class TVMazeClient:
    def __init__(self, min_interval=MIN_INTERVAL, timeout=15, sleeper=time.sleep,
                 opener=None, clock=time.monotonic):
        self.min_interval = min_interval
        self.timeout = timeout
        self._sleep = sleeper
        self._clock = clock
        self._opener = opener or urllib.request.urlopen
        self._last_request = 0.0
        self.request_count = 0

    def _pace(self):
        wait = self.min_interval - (self._clock() - self._last_request)
        if wait > 0:
            self._sleep(wait)

    def get(self, path, params=None):
        """GET a TVMaze endpoint. Returns parsed JSON, or None on 404."""
        query = ""
        if params:
            query = "?" + urllib.parse.urlencode(params, doseq=True)
        url = BASE_URL + path + query
        attempts = 0
        while True:
            attempts += 1
            self._pace()
            self._last_request = self._clock()
            self.request_count += 1
            request = urllib.request.Request(
                url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
            try:
                with self._opener(request, timeout=self.timeout) as response:
                    body = response.read()
                return json.loads(body.decode("utf-8"))
            except urllib.error.HTTPError as exc:
                if exc.code == 404:
                    return None
                if exc.code == 429 and attempts < 3:
                    retry_after = exc.headers.get("Retry-After") if exc.headers else None
                    try:
                        delay = min(float(retry_after), 30.0)
                    except (TypeError, ValueError):
                        delay = 5.0 * attempts
                    self._sleep(delay)
                    continue
                if exc.code >= 500 and attempts < 3:
                    self._sleep(2.0 * attempts)
                    continue
                raise TVMazeError("TVMaze HTTP %s for %s" % (exc.code, path))
            except (urllib.error.URLError, TimeoutError, OSError) as exc:
                if attempts < 3:
                    self._sleep(2.0 * attempts)
                    continue
                raise TVMazeError("TVMaze request failed for %s: %s" % (path, exc))
            except ValueError as exc:
                raise TVMazeError("TVMaze returned invalid JSON for %s: %s" % (path, exc))

    def lookup(self, source, external_id):
        """Resolve an IMDb ('tt...') or TheTVDB id to a TVMaze show, or None."""
        return self.get("/lookup/shows", {source: external_id})

    def search(self, title):
        results = self.get("/search/shows", {"q": title}) or []
        return [item.get("show") or {} for item in results]

    def show_with_episodes(self, tvmaze_id):
        return self.get("/shows/%s" % tvmaze_id,
                        {"embed[]": ["nextepisode", "previousepisode"]})
