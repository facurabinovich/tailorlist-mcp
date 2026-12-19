"""Listening history: real play counts from the imported Extended Streaming History, crossed with the
loaded playlists (plans/11-listening-history.md).

A play is a row of 30 s or more; a start is any row; a skip is a row with Spotify's skipped flag or
that ended with the next button. Plays are matched to loaded tracks by, in order: the same track ID
(level 1), the loaded track's `current_id` (level 2, the version Spotify plays now), the same song
name (duplicates.song_key) by one of the track's artists, or a "Various Artists" song with a single
loaded candidate (level 3).
"""
from __future__ import annotations

import re
import sqlite3
import unicodedata
from dataclasses import dataclass

import pandas as pd

from tailorlist_mcp import charts, store
from tailorlist_mcp.analysis.duplicates import song_key
from tailorlist_mcp.history_import import HOW_TO_ASK, MIN_PLAY_MS
from tailorlist_mcp.queries import QueryError, _limit, _table

NO_HISTORY = ("No listening history imported yet. Spotify gives play counts only in the user's own data export. "
              + HOW_TO_ASK + " Then import_listening_history(path) reads it.")
VIEWS = ("summary", "top_tracks", "top_artists", "not_saved", "never_played", "forgotten", "skipped",
         "playlists_ranked", "by_year")
MIN_STARTS_FOR_RATE = 5
FORGOTTEN_MIN_PLAYS = 10
STAT_COLUMNS = ("plays", "starts", "skips", "skip_rate", "minutes", "first_played", "last_played", "match_level")
VARIOUS = "various artists"


def require(conn: sqlite3.Connection) -> None:
    if not store.has_history(conn):
        raise QueryError(NO_HISTORY)


def _norm(text: str | None) -> str:
    text = unicodedata.normalize("NFKD", text or "")
    return "".join(ch for ch in text if not unicodedata.combining(ch)).casefold().strip()


# ---------------------------------------------------------------- matching

@dataclass
class Match:
    to_loaded: dict[str, str]     # played track ID -> loaded track ID
    level: dict[str, int]         # played track ID -> 1, 2 or 3


def match(conn: sqlite3.Connection) -> Match:
    loaded = {r["id"]: r for r in conn.execute(
        "SELECT DISTINCT t.id, t.name, t.current_id FROM tracks t JOIN playlist_tracks pt ON pt.track_id = t.id ORDER BY t.id")}
    if not loaded:
        return Match({}, {})
    artists: dict[str, set[str]] = {}
    for r in conn.execute("SELECT ta.track_id, a.name FROM track_artists ta JOIN artists a ON a.id = ta.artist_id"):
        artists.setdefault(r["track_id"], set()).add(_norm(r["name"]))
    current: dict[str, str] = {}
    by_key: dict[str, list[str]] = {}
    for tid, r in loaded.items():
        if r["current_id"] and r["current_id"] not in current:
            current[r["current_id"]] = tid
        by_key.setdefault(song_key(r["name"]), []).append(tid)
    to, level = {}, {}
    for p in conn.execute("SELECT track_id, name, artist FROM played_tracks"):
        pid = p["track_id"]
        if pid in loaded:
            to[pid], level[pid] = pid, 1
            continue
        if pid in current:
            to[pid], level[pid] = current[pid], 2
            continue
        candidates = by_key.get(song_key(p["name"]), [])
        artist = _norm(p["artist"])
        hit = next((t for t in candidates if artist in artists.get(t, ())), None)
        if hit is None and artist == VARIOUS and len(candidates) == 1:
            hit = candidates[0]
        if hit:
            to[pid], level[pid] = hit, 3
    return Match(to, level)


# ---------------------------------------------------------------- periods and frames

def period_bounds(conn: sqlite3.Connection, period: str | None) -> tuple[str | None, str | None, str]:
    """(start, end) as ISO text bounds on `ts` (end exclusive; None = open) and a label."""
    p = (period or "all").strip().casefold().replace(" ", "_")
    if p in ("all", "all_time"):
        return None, None, "all time"
    if p in ("last_12_months", "last_year", "12_months"):
        last = conn.execute("SELECT MAX(ts) FROM plays").fetchone()[0]
        end = pd.Timestamp(last)
        start = end - pd.DateOffset(years=1)
        return (start.strftime("%Y-%m-%dT%H:%M:%SZ"), None,
                f"the last 12 months of the history ({start:%Y-%m-%d} to {end:%Y-%m-%d})")
    m = re.fullmatch(r"(\d{4})(?:_*-_*(\d{4}))?", p)
    if m:
        a, b = sorted((int(m[1]), int(m[2] or m[1])))
        return f"{a}-01-01", f"{b + 1}-01-01", str(a) if a == b else f"{a}-{b}"
    raise QueryError(f"Unknown period '{period}'. Use \"all\", a year (\"2019\"), a range (\"2016-2019\") or \"last_12_months\".")


def raw_plays(conn: sqlite3.Connection, start: str | None = None, end: str | None = None) -> pd.DataFrame:
    sql, args = "SELECT ts, track_id, ms_played, skipped FROM plays", []
    where = []
    if start:
        where.append("ts >= ?")
        args.append(start)
    if end:
        where.append("ts < ?")
        args.append(end)
    if where:
        sql += " WHERE " + " AND ".join(where)
    df = pd.read_sql_query(sql, conn, params=args)
    df["real"] = df["ms_played"] >= MIN_PLAY_MS
    return df


def _aggregate(df: pd.DataFrame, key: str) -> pd.DataFrame:
    g = df.groupby(key)
    out = pd.DataFrame({
        "plays": g["real"].sum().astype(int),
        "starts": g.size().astype(int),
        "skips": g["skipped"].sum().astype(int),
        "minutes": g["ms_played"].sum() / 60000,
    })
    # first/last of the sorted ISO times = min/max, without the slow per-group min/max over text (2 s -> 0.1 s on 120k rows)
    real = df[df["real"]].sort_values("ts", kind="stable").groupby(key)["ts"]
    out["first_played"] = real.first()
    out["last_played"] = real.last()
    out["skip_rate"] = (out["skips"] / out["starts"]).where(out["starts"] >= MIN_STARTS_FOR_RATE)
    return out


def play_stats(conn: sqlite3.Connection, period: str | None = "all", m: Match | None = None) -> pd.DataFrame:
    """Per loaded track ID (only those with any row in the period): STAT_COLUMNS; first/last played as UTC timestamps."""
    m = m or match(conn)
    start, end, _ = period_bounds(conn, period)
    df = raw_plays(conn, start, end)
    df["loaded"] = df["track_id"].map(m.to_loaded)
    df = df.dropna(subset=["loaded"])
    if df.empty:
        return pd.DataFrame(columns=list(STAT_COLUMNS)).rename_axis("track_id")
    out = _aggregate(df, "loaded").rename_axis("track_id")
    levels: dict[str, int] = {}
    for pid, lid in m.to_loaded.items():
        levels[lid] = min(levels.get(lid, 9), m.level[pid])
    out["match_level"] = out.index.map(levels)
    for col in ("first_played", "last_played"):
        out[col] = pd.to_datetime(out[col], utc=True)
    return out


def merge_into(conn: sqlite3.Connection, df: pd.DataFrame) -> pd.DataFrame:
    """The track frame with the play columns of the whole history (0 plays for tracks never played)."""
    stats = play_stats(conn, "all")
    out = df.merge(stats, how="left", left_on="track_id", right_index=True)
    for col in ("plays", "starts", "skips"):
        out[col] = out[col].fillna(0).astype(int)
    out["minutes"] = out["minutes"].fillna(0.0)
    return out


def played_frame(conn: sqlite3.Connection, period: str | None = "all", m: Match | None = None) -> pd.DataFrame:
    """Per played track ID with any row in the period: STAT_COLUMNS (but match_level) plus name, artist, album, saved_as."""
    m = m or match(conn)
    start, end, _ = period_bounds(conn, period)
    df = raw_plays(conn, start, end)
    if df.empty:
        return pd.DataFrame(columns=["plays", "starts", "skips", "minutes", "first_played", "last_played", "skip_rate",
                                     "name", "artist", "album", "saved_as"])
    out = _aggregate(df, "track_id")
    meta = pd.read_sql_query("SELECT track_id, name, artist, album FROM played_tracks", conn).set_index("track_id")
    out = out.join(meta)
    out["saved_as"] = out.index.map(m.to_loaded)
    return out


# ---------------------------------------------------------------- views

def _playlists_by_track(conn: sqlite3.Connection) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for r in conn.execute("SELECT DISTINCT pt.track_id, p.name FROM playlist_tracks pt JOIN playlists p ON p.id = pt.playlist_id "
                          "ORDER BY p.name"):
        out.setdefault(r["track_id"], []).append(r["name"])
    return out


def _saved_in(saved_as, where: dict[str, list[str]]) -> str:
    if not isinstance(saved_as, str):
        return "not saved"
    pls = where.get(saved_as, [])
    return ", ".join(pls[:3]) + (f" +{len(pls) - 3}" if len(pls) > 3 else "")


def _span(conn: sqlite3.Connection) -> tuple[str, str]:
    first, last = conn.execute("SELECT MIN(ts), MAX(ts) FROM plays").fetchone()
    return first[:10], last[:10]


def _liked_note(conn: sqlite3.Connection) -> str | None:
    loaded = conn.execute("SELECT COUNT(*) FROM playlists").fetchone()[0]
    if not loaded:
        return "No playlists are loaded, so every song counts as not saved: load playlists (and Liked Songs) to cross them."
    if not conn.execute("SELECT 1 FROM playlists WHERE id = ?", (store.LIKED_ID,)).fetchone():
        return "Liked Songs is not loaded, so songs saved only there count as not saved (load_playlists([\"liked\"]))."
    return None


def _date(v) -> str:
    return "" if v is None or (isinstance(v, float) and pd.isna(v)) or v is pd.NaT else str(v)[:10]


def _loaded_frame(conn: sqlite3.Connection) -> pd.DataFrame:
    """One row per playlist entry: track_id, playlist_name, name, artist, album, added_at."""
    return pd.read_sql_query(
        "SELECT pt.track_id, p.name AS playlist_name, t.name, t.album, pt.added_at, "
        "(SELECT a.name FROM track_artists ta JOIN artists a ON a.id = ta.artist_id WHERE ta.track_id = t.id "
        " ORDER BY ta.position LIMIT 1) AS artist "
        "FROM playlist_tracks pt JOIN playlists p ON p.id = pt.playlist_id JOIN tracks t ON t.id = pt.track_id", conn)


def summary_figures(conn: sqlite3.Connection, played: pd.DataFrame, stats: pd.DataFrame, limit: int = 5) -> dict:
    """The numbers of the summary view (shared with the dashboards). played: played_frame; stats: play_stats,
    both for the same period and Match."""
    first, last = _span(conn)
    plays = int(played["plays"].sum())
    top = played.sort_values(["plays", "minutes"], ascending=False).head(limit)
    arts = played.groupby("artist")["plays"].sum().sort_values(ascending=False, kind="stable").head(limit)
    out = {"span": [first, last], "plays": plays, "starts": int(played["starts"].sum()),
           "hours": float(played["minutes"].sum() / 60), "songs": int((played["plays"] > 0).sum()),
           "artists": int(played.loc[played["plays"] > 0, "artist"].nunique()),
           "top_tracks": [{"name": r.name, "artist": r.artist, "plays": int(r.plays), "saved_as": r.saved_as
                           if isinstance(r.saved_as, str) else None} for r in top.itertuples()],
           "top_artists": [{"name": a, "plays": int(n)} for a, n in arts.items()],
           "saved_share": None, "top_playlist": None, "match_levels": None}
    if _playlists_by_track(conn):
        saved_plays = int(played.loc[played["saved_as"].notna(), "plays"].sum())
        out["saved_share"] = saved_plays / plays * 100 if plays else 0.0
        entries = _loaded_frame(conn)
        entries = entries[entries["playlist_name"] != store.LIKED_NAME].drop_duplicates(["playlist_name", "track_id"])
        per = entries.assign(p=entries["track_id"].map(stats["plays"]).fillna(0)).groupby("playlist_name")["p"].sum()
        if len(per) and per.max() > 0:
            out["top_playlist"] = {"name": per.idxmax(), "plays": int(per.max())}
        levels = pd.Series(stats["match_level"]).value_counts()
        out["match_levels"] = {"loaded": int(_loaded_frame(conn)["track_id"].nunique()), "matched": len(stats),
                               **{str(k): int(levels.get(k, 0)) for k in (1, 2, 3)}}
    return out


def _summary(conn, period, label, played, m, limit) -> list[str]:
    f = summary_figures(conn, played, play_stats(conn, period, m), limit)
    first, last = f["span"]
    out = [f"Listening history, {label} (the history covers {first} to {last}): {f['plays']:,} plays of 30 s or more "
           f"({f['starts']:,} started), {f['hours']:,.0f} hours, {f['songs']:,} songs, {f['artists']:,} artists."]
    where = _playlists_by_track(conn)
    out += ["", "Top songs:", _table(["#", "Track", "Artist", "Plays", "Saved in"],
                                    [[i, t["name"], t["artist"], t["plays"], _saved_in(t["saved_as"], where)]
                                     for i, t in enumerate(f["top_tracks"], 1)])]
    out += ["", "Top artists:", _table(["#", "Artist", "Plays"], [[i, a["name"], a["plays"]] for i, a in enumerate(f["top_artists"], 1)])]
    if f["saved_share"] is not None:
        out += ["", f"{f['saved_share']:.0f}% of these plays were of songs saved in your loaded playlists."]
        if f["top_playlist"]:
            out.append(f"Most played playlist (plays of its songs): \"{f['top_playlist']['name']}\", {f['top_playlist']['plays']:,} plays.")
        lv = f["match_levels"]
        out.append(f"Matched to your {lv['loaded']:,} loaded songs: {lv['1']:,} by the same Spotify ID, "
                   f"{lv['2']:,} through the version Spotify plays now, {lv['3']:,} by song name and "
                   f"artist; {lv['loaded'] - lv['matched']:,} have no play in this period.")
    note = _liked_note(conn)
    out += ([note] if note else []) + [charts.listening_hint("summary", len(f["top_tracks"]))]
    return out


def _top_tracks(conn, label, played, limit) -> list[str]:
    where = _playlists_by_track(conn)
    top = played[played["plays"] > 0].sort_values(["plays", "minutes"], ascending=False)
    shown = top.head(limit)
    rows = [[i, r.name, r.artist, int(r.plays), f"{r.minutes / 60:.1f}", int(r.skips), _date(r.last_played),
             _saved_in(r.saved_as, where)] for i, r in enumerate(shown.itertuples(), 1)]
    out = [f"Most played songs, {label}: {len(top):,} songs played; showing {len(shown)}.",
           _table(["#", "Track", "Artist", "Plays", "Hours", "Skips", "Last played", "Saved in"], rows)]
    note = _liked_note(conn)
    return out + ([note] if note else []) + [charts.listening_hint("top_tracks", len(rows))]


def _top_artists(conn, label, played, limit) -> list[str]:
    g = played.groupby("artist")
    arts = pd.DataFrame({"plays": g["plays"].sum(), "minutes": g["minutes"].sum(),
                         "songs": g["plays"].apply(lambda s: int((s > 0).sum())),
                         "saved": g["saved_as"].apply(lambda s: int(s.notna().sum()))})
    arts = arts[arts["plays"] > 0].sort_values(["plays", "minutes"], ascending=False)
    shown = arts.head(limit)
    rows = [[i, a, int(r.plays), f"{r.minutes / 60:.1f}", int(r.songs), int(r.saved)]
            for i, (a, r) in enumerate(shown.iterrows(), 1)]
    out = [f"Most played artists, {label}: {len(arts):,} artists played; showing {len(shown)}. The artist is the one the "
           "export names (the album's artist: compilations show as \"Various Artists\").",
           _table(["#", "Artist", "Plays", "Hours", "Songs played", "Songs saved"], rows)]
    return out + [charts.listening_hint("top_artists", len(rows))]


def _not_saved(conn, label, played, limit) -> list[str]:
    cand = played[(played["plays"] > 0) & played["saved_as"].isna()].sort_values(["plays", "minutes"], ascending=False)
    shown = cand.head(limit)
    rows = [[i, r["name"], r["artist"], r["album"] or "", int(r["plays"]), _date(r["last_played"]), tid]
            for i, (tid, r) in enumerate(shown.iterrows(), 1)]
    out = [f"Played but not saved in any loaded playlist, {label}: {len(cand):,} songs; showing the {len(shown)} most played. "
           "Candidates for add_tracks (use the track IDs).",
           _table(["#", "Track", "Artist", "Album", "Plays", "Last played", "Track ID"], rows)]
    note = _liked_note(conn)
    return out + ([note] if note else []) + [charts.listening_hint("not_saved", len(rows))]


def _never_played(conn, period, label, m, playlist, limit) -> list[str]:
    from tailorlist_mcp import dashboard
    entries = _loaded_frame(conn)
    if entries.empty:
        raise QueryError("Nothing loaded yet. Use list_my_playlists, ask which playlists to load, then load_playlists.")
    stats = play_stats(conn, period, m)
    entries["plays"] = entries["track_id"].map(stats["plays"]).fillna(0).astype(int)
    first, last = _span(conn)
    meaning = f"no play of 30 s or more in your history ({first[:7]} to {last[:7]}" + ("" if label == "all time" else f", {label}") + ")"
    if playlist:
        name = dashboard.find_playlist(conn, playlist)["name"]
        rows_df = entries[(entries["playlist_name"] == name)].drop_duplicates("track_id")
        never = rows_df[rows_df["plays"] == 0].sort_values("added_at", na_position="first")
        shown = never.head(limit)
        rows = [[i, r.name, r.artist or "", r.album or "", _date(r.added_at), r.track_id]
                for i, r in enumerate(shown.itertuples(), 1)]
        return [f"\"{name}\": {len(never):,} of {len(rows_df):,} songs have {meaning}; showing {len(shown)}, oldest added first.",
                _table(["#", "Track", "Artist", "Album", "Added", "Track ID"], rows)]
    uniq = entries.drop_duplicates(["playlist_name", "track_id"])
    per = uniq.groupby("playlist_name").agg(songs=("track_id", "size"), never=("plays", lambda s: int((s == 0).sum())))
    per["share"] = per["never"] / per["songs"] * 100
    per = per.sort_values(["share", "songs"], ascending=False)
    shown = per.head(limit)
    total = entries.drop_duplicates("track_id")
    rows = [[n, int(r.songs), int(r.never), f"{r.share:.0f}"] for n, r in shown.iterrows()]
    return [f"Saved songs with {meaning}: {int((total['plays'] == 0).sum()):,} of {len(total):,} unique songs. Per playlist, "
            "most never-played share first (listening_history(view=\"never_played\", playlist=...) lists one):",
            _table(["Playlist", "Songs", "Never played", "Never played %"], rows),
            charts.listening_hint("never_played", len(rows))]


def _forgotten(conn, played, m, limit) -> list[str]:
    start, _, recent_label = period_bounds(conn, "last_12_months")
    where = _playlists_by_track(conn)
    old = played[(played["plays"] >= FORGOTTEN_MIN_PLAYS) & (played["last_played"] < start)]
    old = old.sort_values(["plays", "minutes"], ascending=False)
    shown = old.head(limit)
    rows = [[i, r["name"], r["artist"], int(r["plays"]), _date(r["last_played"]), _saved_in(r["saved_as"], where), tid]
            for i, (tid, r) in enumerate(shown.iterrows(), 1)]
    return [f"Forgotten favourites: {len(old):,} songs with {FORGOTTEN_MIN_PLAYS} or more plays and none in {recent_label}; "
            f"showing {len(shown)}. Material for a \"rediscover\" playlist.",
            _table(["#", "Track", "Artist", "Plays", "Last played", "Saved in", "Track ID"], rows),
            charts.listening_hint("forgotten", len(rows))]


def _skipped(conn, period, label, played, m, limit) -> list[str]:
    where = _playlists_by_track(conn)
    rated = played[played["skip_rate"].notna()].sort_values(["skip_rate", "starts"], ascending=False)
    shown = rated.head(limit)
    rows = [[i, r.name, r.artist, int(r.starts), int(r.skips), f"{r.skip_rate * 100:.0f}", _saved_in(r.saved_as, where)]
            for i, r in enumerate(shown.itertuples(), 1)]
    out = [f"Most skipped songs, {label} (at least {MIN_STARTS_FOR_RATE} starts): {len(rated):,} songs; showing {len(shown)}.",
           _table(["#", "Track", "Artist", "Starts", "Skips", "Skip %", "Saved in"], rows)]
    if where:
        stats = play_stats(conn, period, m)
        entries = _loaded_frame(conn).drop_duplicates(["playlist_name", "track_id"])
        entries = entries.join(stats[["starts", "skips"]], on="track_id")
        per = entries.groupby("playlist_name")[["starts", "skips"]].sum()
        per = per[per["starts"] >= MIN_STARTS_FOR_RATE]
        per["rate"] = per["skips"] / per["starts"] * 100
        per = per.sort_values("rate", ascending=False)
        out += ["", "Skip rate per playlist (skips of its songs / starts):",
                _table(["Playlist", "Starts", "Skips", "Skip %"],
                       [[n, int(r.starts), int(r.skips), f"{r.rate:.0f}"] for n, r in per.head(limit).iterrows()])]
    return out + [charts.listening_hint("skipped", len(rows))]


def playlist_ranking(entries: pd.DataFrame, stats: pd.DataFrame) -> pd.DataFrame:
    """Per playlist (index): songs, plays, never, per_song, never_pct; most played per song first. entries:
    _loaded_frame; stats: play_stats. A song in two playlists counts for both; Liked Songs is one more playlist."""
    uniq = entries.drop_duplicates(["playlist_name", "track_id"])
    uniq = uniq.assign(plays=uniq["track_id"].map(stats["plays"]).fillna(0))
    per = uniq.groupby("playlist_name").agg(songs=("track_id", "size"), plays=("plays", "sum"),
                                            never=("plays", lambda s: int((s == 0).sum())))
    per["per_song"] = per["plays"] / per["songs"]
    per["never_pct"] = per["never"] / per["songs"] * 100
    return per.sort_values(["per_song", "plays"], ascending=False)


def _playlists_ranked(conn, period, label, m, limit) -> list[str]:
    entries = _loaded_frame(conn)
    if entries.empty:
        raise QueryError("Nothing loaded yet. Use list_my_playlists, ask which playlists to load, then load_playlists.")
    per = playlist_ranking(entries, play_stats(conn, period, m))
    shown = per.head(limit)
    rows = [[i, n, int(r.songs), int(r.plays), f"{r.per_song:.1f}", f"{r.never_pct:.0f}"]
            for i, (n, r) in enumerate(shown.iterrows(), 1)]
    return [f"The playlists you actually listen to, {label}: plays of their songs per song (a song in two playlists counts for both).",
            _table(["#", "Playlist", "Songs", "Plays", "Plays per song", "Never played %"], rows),
            charts.listening_hint("playlists_ranked", len(rows))]


def _by_year(conn, period) -> list[str]:
    start, end, label = period_bounds(conn, period)
    df = raw_plays(conn, start, end)
    df = df[df["real"]]
    if df.empty:
        return [f"No plays in {label}."]
    meta = pd.read_sql_query("SELECT track_id, name, artist FROM played_tracks", conn).set_index("track_id")
    df = df.join(meta, on="track_id")
    df["year"] = df["ts"].str[:4].astype(int)
    all_real = raw_plays(conn)
    all_real = all_real[all_real["real"]].join(meta, on="track_id")
    first_year = all_real.assign(year=all_real["ts"].str[:4].astype(int)).groupby("artist")["year"].min()
    rows = []
    for year, g in df.groupby("year"):
        top_artist = g["artist"].value_counts().index[0]
        top_track = g.groupby("track_id").size().sort_values(ascending=False, kind="stable").index[0]
        new = int((first_year[g["artist"].unique()] == year).sum())
        rows.append([year, f"{len(g):,}", f"{g['ms_played'].sum() / 3.6e6:,.0f}", f"{g['artist'].nunique():,}", f"{new:,}",
                     top_artist, f"{meta.at[top_track, 'name']} ({meta.at[top_track, 'artist']})"])
    return [f"Your listening by year, {label} (plays of 30 s or more; a new artist is one played for the first time that year):",
            _table(["Year", "Plays", "Hours", "Artists", "New artists", "Top artist", "Top song"], rows),
            charts.listening_hint("by_year", len(rows))]


def _join(lines: list) -> str:
    return "\n".join(x for x in lines if x is not None)


def listening_history(conn: sqlite3.Connection, view: str = "summary", period: str = "all", playlist: str | None = None,
                      limit: int | None = None) -> str:
    require(conn)
    view = (view or "summary").strip().casefold()
    if view not in VIEWS:
        raise QueryError(f"Unknown view '{view}'. Use one of: {', '.join(VIEWS)}.")
    limit = _limit(limit or (25 if view != "summary" else 5))
    _, _, label = period_bounds(conn, period)
    if view == "by_year":
        return _join(_by_year(conn, period))
    m = match(conn)
    if view == "never_played":
        return _join(_never_played(conn, period, label, m, playlist, limit))
    if view == "playlists_ranked":
        return _join(_playlists_ranked(conn, period, label, m, limit))
    played = played_frame(conn, "all" if view == "forgotten" else period, m)
    if played.empty:
        return f"No plays in {label}."
    if view == "summary":
        return _join(_summary(conn, period, label, played, m, limit))
    if view == "top_tracks":
        return _join(_top_tracks(conn, label, played, limit))
    if view == "top_artists":
        return _join(_top_artists(conn, label, played, limit))
    if view == "not_saved":
        return _join(_not_saved(conn, label, played, limit))
    if view == "forgotten":
        return _join(_forgotten(conn, played, m, limit))
    return _join(_skipped(conn, period, label, played, m, limit))


# ---------------------------------------------------------------- dashboard blocks

DASHBOARD_TOP = 5
DASHBOARD_PLAYLISTS = 8


def plays_by_year(conn: sqlite3.Connection) -> list[dict]:
    """Plays of 30 s or more per calendar year (the by_year view's Plays column)."""
    df = raw_plays(conn)
    df = df[df["real"]]
    counts = df["ts"].str[:4].astype(int).value_counts().sort_index()
    return [{"year": int(y), "plays": int(n)} for y, n in counts.items()]


def overview_block(conn: sqlite3.Connection, m: Match) -> dict | None:
    """The overview's "What you actually play" section: the summary figures for the whole history,
    plays per year and the playlists ranked by plays per song. None without plays."""
    played = played_frame(conn, "all", m)
    if played.empty:
        return None
    stats = play_stats(conn, "all", m)
    f = summary_figures(conn, played, stats, DASHBOARD_TOP)
    where = _playlists_by_track(conn)
    for t in f["top_tracks"]:
        t["saved_in"] = _saved_in(t.pop("saved_as"), where)
    f["hours"] = round(f["hours"])
    f["saved_share"] = None if f["saved_share"] is None else round(f["saved_share"], 1)
    f.pop("match_levels")
    f["by_year"] = plays_by_year(conn)
    entries = _loaded_frame(conn)
    ranked = playlist_ranking(entries, stats).head(DASHBOARD_PLAYLISTS) if len(entries) else pd.DataFrame()
    f["playlists"] = [{"name": n, "songs": int(r.songs), "plays": int(r.plays), "per_song": round(float(r.per_song), 1),
                       "never_pct": round(float(r.never_pct), 1)} for n, r in ranked.iterrows()]
    return f


def playlist_block(conn: sqlite3.Connection, name: str, m: Match) -> dict | None:
    """One playlist's "How much you play it": its row of the playlist ranking, last played and its most played songs."""
    entries = _loaded_frame(conn)
    mine = entries[entries["playlist_name"] == name]
    if mine.empty:
        return None
    stats = play_stats(conn, "all", m)
    row = playlist_ranking(mine, stats).iloc[0]
    ids = mine.drop_duplicates("track_id").set_index("track_id")
    played = stats[stats.index.isin(ids.index) & (stats["plays"] > 0)]
    last = played["last_played"].max() if len(played) else None
    top = played.sort_values(["plays", "minutes"], ascending=False).head(DASHBOARD_TOP)
    return {"plays": int(row.plays), "songs": int(row.songs), "per_song": round(float(row.per_song), 1),
            "never_pct": round(float(row.never_pct), 1), "last_played": _date(last) or None,
            "top_tracks": [{"name": ids.at[tid, "name"], "artist": ids.at[tid, "artist"], "plays": int(r.plays)}
                           for tid, r in top.iterrows()]}


# ---------------------------------------------------------------- the import answer

def import_summary(conn: sqlite3.Connection, result) -> str:
    """What import_listening_history answers after storing."""
    total = conn.execute("SELECT COUNT(*), SUM(ms_played >= ?), SUM(ms_played) FROM plays", (MIN_PLAY_MS,)).fetchone()
    first, last = _span(conn)
    m = match(conn)
    played = played_frame(conn, "all", m)
    real = played[played["plays"] > 0]
    dropped = ", ".join(f"{n:,} {k}" for k, n in sorted(result.dropped.items(), key=lambda kv: -kv[1])) or "none"
    out = [f"Imported {result.files} file{'s' if result.files != 1 else ''}: {result.rows_read:,} rows, {result.rows_added:,} new "
           f"plays stored. Left out: {dropped}.",
           f"The history now covers {first} to {last}: {int(total[1] or 0):,} plays of 30 s or more ({total[0]:,} started), "
           f"{(total[2] or 0) / 3.6e6:,.0f} hours, {len(real):,} songs, {real['artist'].nunique():,} artists.",
           "Kept on this computer only: time, track, ms played, skipped and how each play started and ended. Never the IP "
           "address, country or device. forget_listening_history deletes it."]
    loaded = _loaded_frame(conn)["track_id"].nunique()
    if loaded:
        stats = play_stats(conn, "all", m)
        lv = pd.Series(stats["match_level"]).value_counts()
        out.append(f"Of your {loaded:,} loaded songs, {len(stats):,} have plays ({int(lv.get(1, 0)):,} by the same Spotify ID, "
                   f"{int(lv.get(2, 0)):,} through the version Spotify plays now, {int(lv.get(3, 0)):,} by song name and artist).")
    else:
        out.append("Load playlists to cross the history with them (saved but never played, played but not saved).")
    years = raw_plays(conn)
    years = years[years["real"]].groupby(years["ts"].str[:4]).size()
    out += ["", _table(["Year", "Plays"], [[y, f"{n:,}"] for y, n in years.items()]),
            "Next: listening_history() for the summary; views top_tracks, never_played, not_saved, skipped, forgotten, "
            "playlists_ranked, by_year.", charts.listening_hint("import", len(years))]
    return _join(out)
