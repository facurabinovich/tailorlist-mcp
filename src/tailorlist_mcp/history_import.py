"""Read Spotify's Extended Streaming History (the user's own export) into the local cache.

The user asks for it at spotify.com/account/privacy ("Extended streaming history"); Spotify emails
`my_spotify_data.zip` within about 30 days. It holds `Streaming_History_Audio_*.json` files, each a
JSON list of rows (one per play). Only the fields needed for play counts are kept: never the IP
address, country, device or offline data; episodes, audiobooks and private-session rows are
counted and dropped (plans/11-listening-history.md, decisions of 2026-12-19).

The one-year "Account data" export (`StreamingHistory_music_*.json`) has no track IDs and no
skips: it is refused with a message saying how to ask for the extended one.
"""
from __future__ import annotations

import fnmatch
import json
import os
import re
import sqlite3
import time
import zipfile
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Iterator

from tailorlist_mcp.queries import QueryError

EXTENDED_PATTERN = "Streaming_History_Audio_*.json"
ACCOUNT_PATTERN = "StreamingHistory_music_*.json"
MAX_UNPACKED = 500 * 1024 * 1024      # Facu's 11 years: 99 MB
MIN_PLAY_MS = 30_000                  # a play is 30 s or more (the line Spotify uses to count a stream)

HOW_TO_ASK = ("Ask Spotify for it at spotify.com/account/privacy: tick \"Extended streaming history\" and request "
              "the data. Spotify emails a zip (my_spotify_data.zip) within about 30 days; give its path as it is, "
              "no need to unzip it.")


class HistoryError(QueryError):
    """The file can't be read as an extended streaming history. The message says why and what to do."""


@dataclass
class ReadResult:
    plays: list[tuple] = field(default_factory=list)    # (ts, track_id, ms, skipped, reason_start, reason_end, shuffle)
    tracks: dict[str, tuple] = field(default_factory=dict)   # track_id -> (name, artist, album)
    dropped: Counter = field(default_factory=Counter)
    files: int = 0


# ---------------------------------------------------------------- finding the files

def local_path(raw: str) -> Path:
    """The path as this machine sees it: quotes stripped; a Windows path (C:\\...) mapped to /mnt/c/... under WSL."""
    text = raw.strip().strip('"').strip("'")
    m = re.match(r"^([A-Za-z]):[\\/](.*)$", text)
    if m and os.name != "nt":
        wsl = Path(f"/mnt/{m.group(1).lower()}") / m.group(2).replace("\\", "/")
        if wsl.parent.exists() or wsl.exists():
            return wsl
    return Path(text).expanduser()


def _match(name: str, pattern: str) -> bool:
    return fnmatch.fnmatch(PurePosixPath(name.replace("\\", "/")).name, pattern)


def _safe_member(name: str) -> bool:
    p = PurePosixPath(name.replace("\\", "/"))
    return not p.is_absolute() and ".." not in p.parts and not re.match(r"^[A-Za-z]:", name)


def _sources(path: Path) -> Iterator[tuple[str, bytes]]:
    """(name, raw bytes) of each extended-history file under path (a zip, a folder or one JSON file)."""
    if not path.exists():
        raise HistoryError(f"Nothing at '{path}'. Give the path of the zip Spotify sent (my_spotify_data.zip) or of "
                           "the folder inside it.")
    if path.is_file() and zipfile.is_zipfile(path):
        with zipfile.ZipFile(path) as zf:
            infos = [i for i in zf.infolist() if not i.is_dir()]
            bad = [i.filename for i in infos if not _safe_member(i.filename)]
            if bad:
                raise HistoryError(f"The zip holds an unsafe file name ({bad[0]}); it was not read.")
            wanted = [i for i in infos if _match(i.filename, EXTENDED_PATTERN)]
            _check_found(wanted, [i for i in infos if _match(i.filename, ACCOUNT_PATTERN)])
            if sum(i.file_size for i in wanted) > MAX_UNPACKED:
                raise HistoryError(f"The history files add up to more than {MAX_UNPACKED // 2**20} MB unpacked; not read.")
            for info in sorted(wanted, key=lambda i: i.filename):
                yield info.filename, zf.read(info)
        return
    if path.is_dir():
        wanted = sorted(p for p in path.rglob("*.json") if _match(p.name, EXTENDED_PATTERN))
        _check_found(wanted, [p for p in path.rglob("*.json") if _match(p.name, ACCOUNT_PATTERN)])
        if sum(p.stat().st_size for p in wanted) > MAX_UNPACKED:
            raise HistoryError(f"The history files add up to more than {MAX_UNPACKED // 2**20} MB; not read.")
        for p in wanted:
            yield p.name, p.read_bytes()
        return
    if _match(path.name, ACCOUNT_PATTERN):
        _check_found([], [path])
    if not _match(path.name, EXTENDED_PATTERN):
        _check_found([], [])
    yield path.name, path.read_bytes()


def _check_found(extended: list, account: list) -> None:
    if extended:
        return
    if account:
        raise HistoryError("This is the one-year history of Spotify's \"Account data\" export (StreamingHistory_music_*.json). "
                           "It has no track IDs and no skips, so Tailorlist can't count plays reliably from it. "
                           "What it reads is the Extended streaming history. " + HOW_TO_ASK)
    raise HistoryError("No Extended streaming history found (files named Streaming_History_Audio_*.json). " + HOW_TO_ASK)


# ---------------------------------------------------------------- reading the rows

def _row(r: dict, out: ReadResult) -> None:
    uri = r.get("spotify_track_uri")
    if not uri:
        kind = ("episode" if r.get("spotify_episode_uri") or r.get("episode_name")
                else "audiobook" if r.get("audiobook_uri") or r.get("audiobook_title") else "no track")
        out.dropped[kind] += 1
        return
    if r.get("incognito_mode"):
        out.dropped["private session"] += 1
        return
    name, artist = r.get("master_metadata_track_name"), r.get("master_metadata_album_artist_name")
    ts, ms = r.get("ts"), r.get("ms_played")
    if not name or not artist or not ts or not isinstance(ms, (int, float)):
        out.dropped["no name or time"] += 1
        return
    track_id = str(uri).rsplit(":", 1)[-1]
    reason_end = r.get("reason_end") or ""
    skipped = 1 if (r.get("skipped") is True or reason_end == "fwdbtn") else 0
    shuffle = None if r.get("shuffle") is None else int(bool(r.get("shuffle")))
    out.plays.append((str(ts), track_id, int(ms), skipped, r.get("reason_start") or "", reason_end, shuffle))
    out.tracks.setdefault(track_id, (name, artist, r.get("master_metadata_album_album_name")))


def read_export(path: Path) -> ReadResult:
    out = ReadResult()
    for name, raw in _sources(path):
        try:
            rows = json.loads(raw.decode("utf-8-sig"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise HistoryError(f"{name} is not valid JSON ({exc.__class__.__name__}); is the export complete?") from exc
        if not isinstance(rows, list):
            raise HistoryError(f"{name} is not a list of plays; it doesn't look like an Extended streaming history file.")
        out.files += 1
        for r in rows:
            if isinstance(r, dict):
                _row(r, out)
            else:
                out.dropped["not a play"] += 1
    return out


# ---------------------------------------------------------------- storing

@dataclass
class ImportResult:
    rows_read: int
    rows_added: int
    dropped: dict[str, int]
    first_ts: str | None
    last_ts: str | None
    files: int


def store_history(conn: sqlite3.Connection, read: ReadResult, now: int | None = None) -> ImportResult:
    """Merge the plays into the cache: a play already there (same time, track, ms and reasons) is ignored."""
    with conn:
        conn.executemany("INSERT OR IGNORE INTO played_tracks (track_id, name, artist, album) VALUES (?, ?, ?, ?)",
                         [(tid, *meta) for tid, meta in read.tracks.items()])
        mark = conn.total_changes
        conn.executemany("INSERT OR IGNORE INTO plays (ts, track_id, ms_played, skipped, reason_start, reason_end, shuffle) "
                         "VALUES (?, ?, ?, ?, ?, ?, ?)", read.plays)
        added = conn.total_changes - mark
        dropped = dict(read.dropped)
        ignored = len(read.plays) - added
        if ignored:
            dropped["already imported or exact copies"] = ignored
        first = min((p[0] for p in read.plays), default=None)
        last = max((p[0] for p in read.plays), default=None)
        conn.execute("INSERT INTO history_imports (imported_at, first_ts, last_ts, rows_added, rows_dropped) VALUES (?, ?, ?, ?, ?)",
                     (int(now or time.time()), first, last, added, json.dumps(dropped)))
    return ImportResult(len(read.plays) + sum(read.dropped.values()), added, dropped, first, last, read.files)


def import_history(conn: sqlite3.Connection, path: Path, now: int | None = None) -> ImportResult:
    return store_history(conn, read_export(path), now)
