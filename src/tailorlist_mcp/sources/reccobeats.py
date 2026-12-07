"""ReccoBeats audio features (free, no account).

GET https://api.reccobeats.com/v1/audio-features?ids=<spotify id>,<spotify id>,...
takes Spotify track IDs directly, up to 40 per call. IDs it doesn't know are left out of the
answer; the rows are matched back by the Spotify ID at the end of each row's `href`. The docs
give no rate numbers (429 with Retry-After, "avoid spam requests"): one call per second here.
"""
from __future__ import annotations

import re
import time
from collections.abc import Callable

import requests

from tailorlist_mcp import __version__
from tailorlist_mcp.sources.musicbrainz import PROJECT_URL, Throttle

API = "https://api.reccobeats.com/v1/audio-features"
USER_AGENT = f"tailorlist-mcp/{__version__} ( {PROJECT_URL} )"

BATCH = 40                  # IDs per call (45 gives a 400)
MIN_INTERVAL = 1.0          # seconds between calls
_MAX_TRIES = 5
_DEFAULT_RETRY_AFTER = 5.0
_MAX_BACKOFF = 60.0
_TIMEOUT = 10

_HREF_ID = re.compile(r"track/([A-Za-z0-9]{22})")
_METRICS = ("danceability", "energy", "loudness", "speechiness", "acousticness",
            "instrumentalness", "liveness", "valence", "tempo")


class ReccoBeatsError(RuntimeError):
    """ReccoBeats kept failing or refusing (after backoff). Nothing was learned about these tracks."""


def map_audio_features(data: dict) -> dict | None:
    """One ReccoBeats row -> the feature columns (floats, ints, None when absent).

    None when the row has no audio metric at all, or tempo and energy are both 0 (an empty analysis):
    either counts as not found."""
    def _num(key: str, cast):
        val = data.get(key)
        if val is None:
            return None
        try:
            return cast(val)
        except (TypeError, ValueError):
            return None

    mapped = {m: _num(m, float) for m in _METRICS}
    mapped["key"] = _num("key", int)
    mapped["mode"] = _num("mode", int)
    if all(mapped[m] is None for m in _METRICS):
        return None
    if mapped["tempo"] == 0 and mapped["energy"] == 0:   # an empty analysis (all zeros, -60 dB): no real data
        return None
    return mapped


class ReccoBeatsClient:
    def __init__(
        self,
        session: requests.Session | None = None,
        throttle: Throttle | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ):
        self._http = session or requests.Session()
        self._throttle = throttle or Throttle(MIN_INTERVAL)
        self._sleep = sleep

    def _get(self, ids: list[str]) -> dict:
        for attempt in range(_MAX_TRIES):
            self._throttle.wait()
            try:
                resp = self._http.get(
                    API, params={"ids": ",".join(ids)},
                    headers={"User-Agent": USER_AGENT, "Accept": "application/json"}, timeout=_TIMEOUT,
                )
            except requests.RequestException:
                self._sleep(min(2 ** (attempt + 1), _MAX_BACKOFF))
                continue
            if resp.status_code == 429:
                try:
                    wait = float(resp.headers.get("Retry-After", ""))
                except ValueError:
                    wait = _DEFAULT_RETRY_AFTER
                self._sleep(min(wait, _MAX_BACKOFF))
                continue
            if resp.status_code >= 500:
                self._sleep(min(2 ** (attempt + 1), _MAX_BACKOFF))
                continue
            if resp.status_code >= 400:
                raise ReccoBeatsError(f"ReccoBeats audio-features -> {resp.status_code}")
            try:
                body = resp.json()
            except ValueError as exc:
                raise ReccoBeatsError("ReccoBeats audio-features returned invalid JSON") from exc
            if not isinstance(body, dict):
                raise ReccoBeatsError("ReccoBeats audio-features returned an unexpected answer")
            return body
        raise ReccoBeatsError(f"ReccoBeats audio-features kept failing after {_MAX_TRIES} tries.")

    def audio_features(self, ids: list[str]) -> dict[str, dict]:
        """One call for up to 40 Spotify IDs -> {spotify_id: features} for the ones ReccoBeats has."""
        if not ids:
            return {}
        if len(ids) > BATCH:
            raise ValueError(f"at most {BATCH} IDs per call")
        asked = set(ids)
        found: dict[str, dict] = {}
        content = self._get(ids).get("content")
        for row in content if isinstance(content, list) else []:
            if not isinstance(row, dict):
                continue
            match = _HREF_ID.search(str(row.get("href") or ""))
            if not match or match.group(1) not in asked:
                continue
            mapped = map_audio_features(row)
            if mapped:
                found[match.group(1)] = mapped
        return found
