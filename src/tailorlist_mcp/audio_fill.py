"""fetch_audio_features: each track's audio features (energy, mood, tempo...) from ReccoBeats.

Same background-job machinery as fill_genres and fill_years (one thread, resumable, one run at a
time across processes), but ReccoBeats takes 40 Spotify track IDs per call, so a whole library is
a couple of minutes. A track ReccoBeats doesn't know is stored as 'missing' and asked again only
after 30 days; a failed call saves nothing, so those tracks stay pending for the next run.
Tracks Spotify relinked to another version are asked a second time under the version Spotify plays
now; the features are stored under the SAVED track ID (via = 'current').
"""
from __future__ import annotations

import sqlite3

from tailorlist_mcp import charts, store
from tailorlist_mcp.genre_fill import RETRY_AFTER, BackgroundFill
from tailorlist_mcp.sources import reccobeats
from tailorlist_mcp.sources.reccobeats import ReccoBeatsClient, ReccoBeatsError

JOB = "audio_fill"
_MAX_PLAYLIST_ROWS = 15


class AudioFill(BackgroundFill):
    JOB = JOB
    WHAT = "batches"
    ERRORS = (ReccoBeatsError,)
    SECONDS_PER_ITEM = 0.03          # per track: one call of 40 per second

    def _counts(self, conn, now):
        return store.audio_counts(conn, now, self.RETRY_AFTER)

    def _candidates(self, conn, now):
        rows = store.audio_candidates(conn, now, self.RETRY_AFTER)
        return [rows[i:i + reccobeats.BATCH] for i in range(0, len(rows), reccobeats.BATCH)]

    def _weight(self, row):
        return len(row)

    def _process(self, client, conn, chunk, now):
        found = client.audio_features([r["id"] for r in chunk])
        results = {r["id"]: ({**found[r["id"]], "via": "id"} if r["id"] in found else None) for r in chunk}
        # The ones left out: ask again under the version Spotify plays now.
        again: dict[str, list[str]] = {}
        for r in chunk:
            if results[r["id"]] is None and r["current_id"] and r["current_id"] != r["id"]:
                again.setdefault(r["current_id"], []).append(r["id"])
        if again:
            for current, features in client.audio_features(list(again)).items():
                for saved in again[current]:
                    results[saved] = {**features, "via": "current"}
        store.save_audio(conn, [
            {"track_id": tid, "status": "ok" if f else "missing", **(f or {})} for tid, f in results.items()
        ], now)
        return sum(1 for f in results.values() if f)


def coverage(conn: sqlite3.Connection) -> list[dict]:
    """Per playlist: {name, tracks, with_audio}, the worst coverage first."""
    rows = conn.execute(
        "SELECT p.name, COUNT(DISTINCT pt.track_id) AS tracks, "
        "COUNT(DISTINCT CASE WHEN af.status = 'ok' THEN pt.track_id END) AS with_audio "
        "FROM playlists p JOIN playlist_tracks pt ON pt.playlist_id = p.id "
        "LEFT JOIN audio_features af ON af.track_id = pt.track_id GROUP BY p.id"
    ).fetchall()
    out = [{"name": r["name"], "tracks": r["tracks"], "with_audio": r["with_audio"]} for r in rows]
    return sorted(out, key=lambda r: (r["with_audio"] / r["tracks"] if r["tracks"] else 1, -r["tracks"], r["name"]))


def describe(status: dict, per_playlist: list[dict] | None = None) -> str:
    """Text for Claude. Never claims anything is on screen."""
    total, found, checked = status["total"], status["found"], status["checked"]
    if not total:
        return "Nothing to fetch: no tracks loaded."
    pct = round(100 * found / total)
    sentence = f"{found:,} of {total:,} tracks have audio features ({pct}%)"
    if checked - found:
        sentence += f"; {checked - found:,} are not in ReccoBeats"
    sentence += "."
    if status["running"]:
        minutes = max(1, round((status["seconds_left"] or 0) / 60))
        return (f"Fetching audio features from ReccoBeats in the background ({status['where']}): {checked:,} of "
                f"{total:,} tracks checked. About {minutes} min left. {sentence} Call fetch_audio_features again "
                "to see progress; the other tools use the features as they arrive.")
    if status["pending"]:
        return (f"Not running. {sentence} {status['pending']:,} tracks left."
                + (f" The last run stopped early: {status['error']}" if status["error"] else "")
                + " Call fetch_audio_features to resume.")
    lines = [f"Done. {sentence}"]
    if per_playlist:
        lines += ["", "| Playlist | Tracks | With audio | % |", "|---|---|---|---|"]
        for r in per_playlist[:_MAX_PLAYLIST_ROWS]:
            share = round(100 * r["with_audio"] / r["tracks"]) if r["tracks"] else 0
            lines.append(f"| {r['name']} | {r['tracks']} | {r['with_audio']} | {share}% |")
        if len(per_playlist) > _MAX_PLAYLIST_ROWS:
            rest = len(per_playlist) - _MAX_PLAYLIST_ROWS
            lines.append(f"({rest} more playlist{'s' if rest > 1 else ''} with better coverage not shown.)")
        hint = charts.coverage_hint(len(per_playlist))
        if hint:
            lines.append(hint)
    return "\n".join(lines)


#: The one fill of this server process.
FILL = AudioFill(client_factory=ReccoBeatsClient)
