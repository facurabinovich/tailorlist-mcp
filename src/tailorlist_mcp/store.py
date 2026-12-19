"""Local SQLite cache of the playlists the user loaded.

A cache, not an archive (Spotify Developer Terms IV.3): playlists are re-read when their
snapshot_id changes, and forget() deletes everything.
"""
from __future__ import annotations

import json
import sqlite3
import time
from pathlib import Path

from tailorlist_mcp import settings

_SCHEMA = """
CREATE TABLE IF NOT EXISTS playlists (
    id          TEXT PRIMARY KEY,
    name        TEXT NOT NULL,
    owner_id    TEXT,
    owner_name  TEXT,
    snapshot_id TEXT,
    url         TEXT,
    skipped     INTEGER NOT NULL DEFAULT 0,   -- episodes, local files, unavailable items
    loaded_at   INTEGER NOT NULL,
    followers   INTEGER
);
CREATE TABLE IF NOT EXISTS tracks (
    id           TEXT PRIMARY KEY,
    name         TEXT NOT NULL,
    album        TEXT,
    album_id     TEXT,
    release_date TEXT,
    duration_ms  INTEGER,
    explicit     INTEGER,
    popularity   INTEGER,
    isrc         TEXT,
    url          TEXT,
    -- Popularity-0 tracks: the version Spotify plays instead (relinking, GET tracks?market=from_token).
    relink_checked_at  INTEGER,   -- when Spotify was asked; NULL = not asked yet
    current_id         TEXT,      -- the version Spotify serves now; NULL = same track or none
    current_popularity INTEGER,
    current_album      TEXT,
    current_url        TEXT,
    unavailable        INTEGER,   -- 1 = not playable in the user's country and no replacement
    manual_year        INTEGER,   -- set_year on a live/demo/acoustic take: the year of this recording only
    manual_year_note   TEXT       -- free text: where it came from
);
CREATE TABLE IF NOT EXISTS track_artists (
    track_id  TEXT NOT NULL,
    artist_id TEXT NOT NULL,
    position  INTEGER NOT NULL,
    PRIMARY KEY (track_id, position)
);
CREATE TABLE IF NOT EXISTS artists (
    id         TEXT PRIMARY KEY,
    name       TEXT NOT NULL,
    genres     TEXT,          -- JSON list; NULL = not fetched yet
    popularity INTEGER,
    mb_genres     TEXT,       -- JSON list from MusicBrainz (only looked up when Spotify has none); NULL = not checked
    mb_checked_at INTEGER,    -- when MusicBrainz was last asked (also set when it found nothing)
    mb_source     TEXT,       -- how the MusicBrainz artist was found: 'url' (Spotify link) or 'search' (exact name)
    manual_genres TEXT,       -- JSON list set with set_genre; wins over Spotify's and MusicBrainz's
    manual_source TEXT        -- free text: where the manual genres came from
);
CREATE TABLE IF NOT EXISTS playlist_tracks (
    playlist_id TEXT NOT NULL,
    position    INTEGER NOT NULL,
    track_id    TEXT NOT NULL,
    added_at    TEXT,
    PRIMARY KEY (playlist_id, position)
);
CREATE INDEX IF NOT EXISTS playlist_tracks_track ON playlist_tracks(track_id);
CREATE TABLE IF NOT EXISTS jobs (          -- background jobs, one row each: keeps two server processes apart
    name      TEXT PRIMARY KEY,
    owner     TEXT NOT NULL,
    heartbeat INTEGER NOT NULL,
    error     TEXT
);
CREATE TABLE IF NOT EXISTS cluster_progress (   -- Phase 2b: tracks already organized (the original's user_cluster_progress)
    track_id     TEXT PRIMARY KEY,
    status       TEXT NOT NULL CHECK (status IN ('done', 'manual')),
    cluster_name TEXT,
    updated_at   INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS drafts (              -- Phase 2b: groupings waiting for review (the original's clustering_results)
    id         TEXT PRIMARY KEY,
    seq        INTEGER NOT NULL,
    created_at INTEGER NOT NULL,
    updated_at INTEGER NOT NULL,
    data       TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS original_years (      -- earliest release of a song (MusicBrainz), one row per (artist, song)
    artist     TEXT NOT NULL,                   -- primary artist name, casefolded
    song       TEXT NOT NULL,                   -- the title on letters and digits (musicbrainz.loose_title of the base title)
    year       INTEGER,                         -- NULL = not found
    checked_at INTEGER NOT NULL,
    source     TEXT,                            -- 'search' (title+artist search), 'isrc' (only the ISRC fallback), 'manual' (set_year); NULL = before this was recorded
    note       TEXT,                            -- manual rows: free text, where the correction came from
    PRIMARY KEY (artist, song)
);
CREATE TABLE IF NOT EXISTS audio_features (     -- Phase 4: ReccoBeats, one row per track asked about
    track_id         TEXT PRIMARY KEY,
    status           TEXT NOT NULL,             -- 'ok' or 'missing' (ReccoBeats doesn't have it)
    checked_at       INTEGER NOT NULL,
    via              TEXT,                      -- 'id' (the saved ID) or 'current' (the version Spotify plays now)
    energy REAL, acousticness REAL, valence REAL, danceability REAL, speechiness REAL,
    instrumentalness REAL, liveness REAL, loudness REAL, tempo REAL,
    key INTEGER, mode INTEGER
);
CREATE TABLE IF NOT EXISTS pending_writes (      -- Phase 3: previewed plans waiting for confirm_write (single-use codes)
    code       TEXT PRIMARY KEY,
    created_at INTEGER NOT NULL,
    expires_at INTEGER NOT NULL,
    plan       TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS writes (              -- Phase 3: write log, one row per playlist of a confirmed operation
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    op_id         TEXT NOT NULL,                 -- the confirmation code: rows of one operation share it
    at            INTEGER NOT NULL,
    kind          TEXT NOT NULL,                 -- create, add, remove, replace, undo
    playlist_id   TEXT,
    playlist_name TEXT,
    ops           TEXT NOT NULL,                 -- JSON: what was asked for this playlist
    batches       TEXT NOT NULL DEFAULT '[]',    -- JSON: one entry per Spotify call that went through
    snapshot_id   TEXT,                          -- the snapshot_id Spotify returned for the last batch
    content_hash  TEXT,                          -- hash of the playlist's ordered track IDs after the write (the undo checks it)
    status        TEXT NOT NULL,                 -- running, done, partial, failed
    undone        INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS played_tracks (       -- every track seen in an imported Extended Streaming History
    track_id   TEXT PRIMARY KEY,                 -- Spotify track ID
    name       TEXT NOT NULL,
    artist     TEXT NOT NULL,                    -- the export's album artist (may be "Various Artists")
    album      TEXT
);
CREATE TABLE IF NOT EXISTS plays (               -- one row per play of the user's own export; kept until they delete it
    ts           TEXT NOT NULL,                  -- UTC ISO with Z, when the play ended (as in the file)
    track_id     TEXT NOT NULL,
    ms_played    INTEGER NOT NULL,
    skipped      INTEGER NOT NULL,               -- 1 = skipped flag or ended with the next button
    reason_start TEXT NOT NULL DEFAULT '',
    reason_end   TEXT NOT NULL DEFAULT '',
    shuffle      INTEGER,
    PRIMARY KEY (ts, track_id, ms_played, reason_start, reason_end)   -- the whole play: same-second rows differ in these
);
CREATE INDEX IF NOT EXISTS plays_track ON plays(track_id);
CREATE TABLE IF NOT EXISTS history_imports (     -- one row per import of a listening history
    imported_at INTEGER NOT NULL,
    first_ts    TEXT,
    last_ts     TEXT,
    rows_added  INTEGER,
    rows_dropped TEXT                            -- JSON {reason: count}
);
"""

# Columns added after the first release: (table, column, type). Applied with ALTER TABLE so existing caches keep their data.
_ADDED_COLUMNS = [
    ("playlists", "followers", "INTEGER"),
    ("artists", "mb_genres", "TEXT"),
    ("artists", "mb_checked_at", "INTEGER"),
    ("artists", "mb_source", "TEXT"),
    ("artists", "manual_genres", "TEXT"),
    ("artists", "manual_source", "TEXT"),
    ("original_years", "source", "TEXT"),
    ("original_years", "note", "TEXT"),
    ("tracks", "relink_checked_at", "INTEGER"),
    ("tracks", "current_id", "TEXT"),
    ("tracks", "current_popularity", "INTEGER"),
    ("tracks", "current_album", "TEXT"),
    ("tracks", "current_url", "TEXT"),
    ("tracks", "unavailable", "INTEGER"),
    ("tracks", "manual_year", "INTEGER"),
    ("tracks", "manual_year_note", "TEXT"),
]


def _migrate(conn: sqlite3.Connection) -> None:
    for table, column, ctype in _ADDED_COLUMNS:
        have = {r[1] for r in conn.execute(f"PRAGMA table_info({table})")}
        if column not in have:
            try:
                conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {ctype}")
            except sqlite3.OperationalError:  # another process added it first
                pass
    conn.commit()


# Liked Songs is cached like a playlist under this fixed ID (Spotify gives it none).
LIKED_ID = "liked"
LIKED_NAME = "Liked Songs"
LIKED_URL = "https://open.spotify.com/collection/tracks"


def connect(path: Path | None = None) -> sqlite3.Connection:
    conn = sqlite3.connect(path or settings.cache_path(), timeout=30)
    conn.row_factory = sqlite3.Row
    conn.executescript(_SCHEMA)
    _migrate(conn)
    return conn


def loaded_snapshots(conn: sqlite3.Connection) -> dict[str, str]:
    return {r["id"]: r["snapshot_id"] for r in conn.execute("SELECT id, snapshot_id FROM playlists")}


def save_playlist(conn: sqlite3.Connection, playlist: dict, rows: list[dict], skipped: int) -> None:
    """Replace one playlist's contents. rows: parsed tracks in playlist order (see parse_item)."""
    pid = playlist["id"]
    with conn:
        conn.execute("DELETE FROM playlist_tracks WHERE playlist_id = ?", (pid,))
        conn.execute(
            "INSERT OR REPLACE INTO playlists (id, name, owner_id, owner_name, snapshot_id, url, skipped, loaded_at, "
            "followers) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                pid,
                playlist.get("name") or "",
                (playlist.get("owner") or {}).get("id"),
                (playlist.get("owner") or {}).get("display_name"),
                playlist.get("snapshot_id"),
                (playlist.get("external_urls") or {}).get("spotify"),
                skipped,
                int(time.time()),
                followers_of(playlist),
            ),
        )
        for position, row in enumerate(rows):
            t = row["track"]
            # Upsert, not REPLACE: keeps the relink columns of a track that is still at popularity 0.
            conn.execute(
                "INSERT INTO tracks (id, name, album, album_id, release_date, duration_ms, explicit, "
                "popularity, isrc, url) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT(id) DO UPDATE SET "
                "name = excluded.name, album = excluded.album, album_id = excluded.album_id, "
                "release_date = excluded.release_date, duration_ms = excluded.duration_ms, "
                "explicit = excluded.explicit, isrc = excluded.isrc, url = excluded.url, "
                "relink_checked_at = CASE WHEN excluded.popularity = 0 THEN relink_checked_at END, "
                "popularity = excluded.popularity",
                (t["id"], t["name"], t["album"], t["album_id"], t["release_date"], t["duration_ms"],
                 t["explicit"], t["popularity"], t["isrc"], t["url"]),
            )
            conn.execute("DELETE FROM track_artists WHERE track_id = ?", (t["id"],))
            for apos, (aid, aname) in enumerate(row["artists"]):
                conn.execute(
                    "INSERT OR REPLACE INTO track_artists (track_id, artist_id, position) VALUES (?, ?, ?)",
                    (t["id"], aid, apos),
                )
                conn.execute(
                    "INSERT INTO artists (id, name) VALUES (?, ?) ON CONFLICT(id) DO UPDATE SET name = excluded.name",
                    (aid, aname),
                )
            conn.execute(
                "INSERT INTO playlist_tracks (playlist_id, position, track_id, added_at) VALUES (?, ?, ?, ?)",
                (pid, position, t["id"], row["added_at"]),
            )
        _prune(conn)  # tracks a reload dropped


def followers_of(playlist: dict) -> int | None:
    total = (playlist.get("followers") or {}).get("total")
    return int(total) if isinstance(total, (int, float)) else None


def update_followers(conn: sqlite3.Connection, playlist: dict) -> None:
    """Refresh the follower count of a cached playlist (it changes without a new snapshot)."""
    followers = followers_of(playlist)
    if followers is not None:
        with conn:
            conn.execute("UPDATE playlists SET followers = ? WHERE id = ?", (followers, playlist["id"]))


def artists_missing_details(conn: sqlite3.Connection) -> list[str]:
    return [r["id"] for r in conn.execute("SELECT id FROM artists WHERE genres IS NULL")]


def tracks_to_relink(conn: sqlite3.Connection) -> list[str]:
    """Tracks at popularity 0 that Spotify hasn't been asked about yet."""
    return [r["id"] for r in conn.execute("SELECT id FROM tracks WHERE popularity = 0 AND relink_checked_at IS NULL")]


def save_relinks(conn: sqlite3.Connection, results: dict[str, dict | None], now: int) -> None:
    """Store what Spotify said about popularity-0 tracks.

    results: original track ID -> {"current_id", "current_popularity", "current_album",
    "current_url", "unavailable"}, or None when Spotify returned nothing for it (left
    unchecked, asked again on the next load).
    """
    with conn:
        for tid, r in results.items():
            if r is None:
                continue
            conn.execute(
                "UPDATE tracks SET relink_checked_at = ?, current_id = ?, current_popularity = ?, current_album = ?, "
                "current_url = ?, unavailable = ? WHERE id = ?",
                (now, r.get("current_id"), r.get("current_popularity"), r.get("current_album"), r.get("current_url"),
                 int(bool(r.get("unavailable"))), tid),
            )


def save_artist_details(conn: sqlite3.Connection, artists: list[dict]) -> None:
    with conn:
        for a in artists:
            conn.execute(
                "UPDATE artists SET genres = ?, popularity = ? WHERE id = ?",
                (json.dumps(a.get("genres") or []), a.get("popularity"), a["id"]),
            )


# ---------------------------------------------------------------- MusicBrainz genres

# Primary artists whose Spotify genres came back empty: the only ones MusicBrainz is asked about
# (genres are read from the primary artist only; see dashboard.records).
# An artist with manual genres (set_genre) is not one of them: nothing to look up.
_NO_SPOTIFY_GENRES = (
    "a.genres = '[]' AND (a.manual_genres IS NULL OR a.manual_genres = '[]') "
    "AND a.id IN (SELECT artist_id FROM track_artists WHERE position = 0)"
)


def _tags(raw: str | None) -> list[str]:
    try:
        value = json.loads(raw) if raw else []
    except ValueError:
        return []
    return [str(t) for t in value] if isinstance(value, list) else []


def genres_with_source(spotify: str | None, musicbrainz: str | None, manual: str | None) -> tuple[list[str], str | None]:
    """The genres to use for an artist and where they come from: manual > Spotify > MusicBrainz.

    Takes the raw JSON of the three columns. The one place this precedence lives."""
    for raw, source in ((manual, "manual"), (spotify, "Spotify"), (musicbrainz, "MusicBrainz")):
        tags = _tags(raw)
        if tags:
            return tags, source
    return [], None


def effective_genres(spotify: str | None, musicbrainz: str | None, manual: str | None) -> list[str]:
    return genres_with_source(spotify, musicbrainz, manual)[0]


def mb_candidates(conn: sqlite3.Connection, now: int, retry_after: int) -> list[sqlite3.Row]:
    """Artists still to look up, the ones with the most tracks first.

    Anything asked recently is skipped, including "found nothing": that is asked again only
    after retry_after seconds. Artists that got genres are never asked again.
    """
    return conn.execute(
        f"SELECT a.id, a.name, COUNT(ta.track_id) AS tracks FROM artists a "
        f"JOIN track_artists ta ON ta.artist_id = a.id AND ta.position = 0 "
        f"WHERE {_NO_SPOTIFY_GENRES} AND (a.mb_checked_at IS NULL "
        f"OR ((a.mb_genres IS NULL OR a.mb_genres = '[]') AND a.mb_checked_at < ?)) "
        f"GROUP BY a.id ORDER BY tracks DESC, a.name",
        (now - retry_after,),
    ).fetchall()


def save_mb_result(conn: sqlite3.Connection, artist_id: str, genres: list[str], source: str | None, now: int) -> None:
    with conn:
        conn.execute(
            "UPDATE artists SET mb_genres = ?, mb_checked_at = ?, mb_source = ? WHERE id = ?",
            (json.dumps(genres), now, source if genres else None, artist_id),
        )


def mb_counts(conn: sqlite3.Connection, now: int, retry_after: int) -> dict:
    """Where the MusicBrainz fill stands. total = primary artists Spotify left without genres."""
    row = conn.execute(
        f"SELECT COUNT(*) AS total, "
        f"COALESCE(SUM(a.mb_checked_at IS NOT NULL), 0) AS checked, "
        f"COALESCE(SUM(a.mb_genres IS NOT NULL AND a.mb_genres != '[]'), 0) AS found, "
        f"COALESCE(SUM(a.mb_checked_at IS NULL OR ((a.mb_genres IS NULL OR a.mb_genres = '[]') "
        f"AND a.mb_checked_at < ?)), 0) AS pending "
        f"FROM artists a WHERE {_NO_SPOTIFY_GENRES}",
        (now - retry_after,),
    ).fetchone()
    return {k: int(row[k]) for k in ("total", "checked", "found", "pending")}


# ---------------------------------------------------------------- ReccoBeats audio features

AUDIO_COLUMNS = ("energy", "acousticness", "valence", "danceability", "speechiness",
                 "instrumentalness", "liveness", "loudness", "tempo", "key", "mode")

_AUDIO_PENDING = "(af.track_id IS NULL OR (af.status = 'missing' AND af.checked_at < ?))"


def audio_candidates(conn: sqlite3.Connection, now: int, retry_after: int) -> list[sqlite3.Row]:
    """Tracks still to ask ReccoBeats about: no row yet, or 'missing' for longer than retry_after.

    Columns id and current_id (the version Spotify plays now, if the relink check found one).
    The tracks held by the most playlists come first."""
    return conn.execute(
        "SELECT t.id, t.current_id FROM tracks t LEFT JOIN audio_features af ON af.track_id = t.id "
        f"WHERE {_AUDIO_PENDING} "
        "ORDER BY (SELECT COUNT(*) FROM playlist_tracks pt WHERE pt.track_id = t.id) DESC, t.id",
        (now - retry_after,),
    ).fetchall()


def save_audio(conn: sqlite3.Connection, rows: list[dict], now: int) -> None:
    """Store ReccoBeats' answer. rows: {"track_id", "status": 'ok'|'missing', "via"?, and the feature columns}."""
    with conn:
        for r in rows:
            ok = r["status"] == "ok"
            conn.execute(
                f"INSERT OR REPLACE INTO audio_features (track_id, status, checked_at, via, "
                f"{', '.join(AUDIO_COLUMNS)}) VALUES (?, ?, ?, ?, {', '.join('?' * len(AUDIO_COLUMNS))})",
                (r["track_id"], r["status"], now, r.get("via") if ok else None,
                 *[r.get(c) if ok else None for c in AUDIO_COLUMNS]),
            )


def audio_counts(conn: sqlite3.Connection, now: int, retry_after: int) -> dict:
    """Where the audio fill stands. total = tracks in the cache."""
    row = conn.execute(
        "SELECT COUNT(*) AS total, "
        "COALESCE(SUM(af.track_id IS NOT NULL), 0) AS checked, "
        "COALESCE(SUM(af.status = 'ok'), 0) AS found, "
        f"COALESCE(SUM({_AUDIO_PENDING}), 0) AS pending "
        "FROM tracks t LEFT JOIN audio_features af ON af.track_id = t.id",
        (now - retry_after,),
    ).fetchone()
    return {k: int(row[k]) for k in ("total", "checked", "found", "pending")}


# ---------------------------------------------------------------- background job lock

def acquire_job(conn: sqlite3.Connection, name: str, owner: str, now: int, stale_after: int,
                owner_alive=None) -> bool:
    """Take the lock row of a background job unless another live owner holds it.

    A row whose heartbeat is older than stale_after is dead (its process went away) and is
    taken over, and so is one whose owner process is gone (owner_alive(owner) is False), e.g. a
    server that was killed. The owner may re-acquire its own row.
    """
    conn.execute("BEGIN IMMEDIATE")
    try:
        row = conn.execute("SELECT owner, heartbeat FROM jobs WHERE name = ?", (name,)).fetchone()
        if row and row["owner"] != owner and row["heartbeat"] and now - row["heartbeat"] < stale_after \
                and (owner_alive is None or owner_alive(row["owner"])):
            conn.execute("ROLLBACK")
            return False
        conn.execute(
            "INSERT OR REPLACE INTO jobs (name, owner, heartbeat, error) VALUES (?, ?, ?, NULL)", (name, owner, now)
        )
        conn.execute("COMMIT")
        return True
    except BaseException:
        conn.execute("ROLLBACK")
        raise


def job_heartbeat(conn: sqlite3.Connection, name: str, owner: str, now: int) -> None:
    with conn:
        conn.execute("UPDATE jobs SET heartbeat = ? WHERE name = ? AND owner = ?", (now, name, owner))


def release_job(conn: sqlite3.Connection, name: str, owner: str, error: str | None = None) -> None:
    """Free the lock. The row stays (heartbeat 0) so the last error can still be reported."""
    with conn:
        conn.execute("UPDATE jobs SET heartbeat = 0, error = ? WHERE name = ? AND owner = ?", (error, name, owner))


def job_state(conn: sqlite3.Connection, name: str, now: int, stale_after: int) -> dict:
    row = conn.execute("SELECT owner, heartbeat, error FROM jobs WHERE name = ?", (name,)).fetchone()
    if not row:
        return {"running": False, "owner": None, "error": None}
    return {"running": bool(row["heartbeat"]) and now - row["heartbeat"] < stale_after, "owner": row["owner"], "error": row["error"]}


def remove_playlists(conn: sqlite3.Connection, playlist_ids: list[str]) -> None:
    """Drop playlists from the cache, then tracks and artists no playlist uses any more."""
    with conn:
        for pid in playlist_ids:
            conn.execute("DELETE FROM playlist_tracks WHERE playlist_id = ?", (pid,))
            conn.execute("DELETE FROM playlists WHERE id = ?", (pid,))
        _prune(conn)


def _prune(conn: sqlite3.Connection) -> None:
    conn.execute("DELETE FROM tracks WHERE id NOT IN (SELECT track_id FROM playlist_tracks)")
    conn.execute("DELETE FROM track_artists WHERE track_id NOT IN (SELECT id FROM tracks)")
    conn.execute("DELETE FROM audio_features WHERE track_id NOT IN (SELECT id FROM tracks)")
    conn.execute("DELETE FROM artists WHERE id NOT IN (SELECT artist_id FROM track_artists)")


def forget(path: Path | None = None) -> bool:
    """Delete the whole cache file. Returns whether there was one."""
    path = path or settings.cache_path()
    existed = path.exists()
    for p in (path, path.with_name(path.name + "-journal"), path.with_name(path.name + "-wal")):
        if p.exists():
            p.unlink()
    return existed


def has_history(conn: sqlite3.Connection) -> bool:
    return conn.execute("SELECT 1 FROM plays LIMIT 1").fetchone() is not None


def forget_history(conn: sqlite3.Connection) -> int:
    """Delete the imported listening history only. Returns how many plays were deleted."""
    n = conn.execute("SELECT COUNT(*) FROM plays").fetchone()[0]
    with conn:
        conn.execute("DELETE FROM plays")
        conn.execute("DELETE FROM played_tracks")
        conn.execute("DELETE FROM history_imports")
    return n


def parse_item(row: dict) -> dict | None:
    """One row of GET playlists/{id}/items -> {"track", "artists", "added_at"}, or None to skip.

    Skips episodes, local files and unavailable tracks (no Spotify ID).
    """
    item = row.get("item") or row.get("track")
    if not item or item.get("type", "track") != "track" or item.get("is_local") or not item.get("id"):
        return None
    album = item.get("album") or {}
    return {
        "track": {
            "id": item["id"],
            "name": item.get("name") or "",
            "album": album.get("name"),
            "album_id": album.get("id"),
            "release_date": album.get("release_date"),
            "duration_ms": item.get("duration_ms"),
            "explicit": int(bool(item.get("explicit"))),
            "popularity": item.get("popularity"),
            "isrc": (item.get("external_ids") or {}).get("isrc"),
            "url": (item.get("external_urls") or {}).get("spotify"),
        },
        "artists": [(a["id"], a.get("name") or "") for a in item.get("artists") or [] if a.get("id")],
        "added_at": row.get("added_at"),
    }
