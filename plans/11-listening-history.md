# 11. Listening history: real play counts from Spotify's Extended Streaming History

TODO.md, "Later". After the launch. Rewritten 2026-12-19 once Facu's own export arrived: the
first version of this plan relied on the Web API's top lists and its last 50 plays, which give
no play counts. The export gives every play since the account began, so this plan is now built
on it. The Web API top lists are an optional part B at the end.

No original (the Streamlit app never read listening data). Independent of the other plans; it
touches `server.py`, `store.py`, `queries.py`, `facts.py`, `menu.py`, `glossary.py` (new
functions, no rewrites). Don't run it in parallel with 07 (both add a "read a user's file"
path to `server.py` and share the zip helpers described below).

## The file (measured on Facu's export, 2026-12-19)

The user asks for it at spotify.com/account/privacy, "Extended streaming history". Spotify
delivers it by email within about 30 days, as `my_spotify_data.zip`. Facu's export:

- Zip 9.2 MB, 99 MB unpacked. A folder `Spotify Extended Streaming History/` with
  `Streaming_History_Audio_<year>.json` (one per year here, 3.7 to 11.7 MB each; when a year
  is big Spotify splits it as `Streaming_History_Audio_2019-2020_3.json`, so match
  `Streaming_History_Audio_*.json`), `Streaming_History_Video_*.json` (video podcasts: ignore)
  and `ReadMeFirst_ExtendedStreamingHistory.pdf` (ignore).
- Each file is a JSON list of rows. Keys: `ts` (UTC, ISO, "2016-02-05T03:23:30Z", the moment
  the play **ended**), `ms_played`, `spotify_track_uri`, `master_metadata_track_name`,
  `master_metadata_album_artist_name`, `master_metadata_album_album_name`,
  `spotify_episode_uri`, `episode_name`, `episode_show_name`, `audiobook_*`, `reason_start`,
  `reason_end`, `shuffle`, `skipped`, `offline`, `offline_timestamp`, `incognito_mode`,
  `platform`, `conn_country`, `ip_addr`.
- 121,377 rows from 2016-02-05 to 2026-12-15: 120,961 tracks, 416 episodes. 83,537 rows with
  30 s or more. 12,166 distinct tracks, 3,451 artists, about 4,830 hours. `skipped` true on
  19,749 rows; `reason_end`: trackdone 59,726, fwdbtn 26,837, endplay 20,110, logout 10,927.
  Plays of 30 s or more per year go from 3,150 (2016) to 10,574 (2019).

The smaller "Account data" export (the one plan 07 reads playlists from) also holds
`StreamingHistory_music_*.json`: only the last year, keys `endTime`, `artistName`,
`trackName`, `msPlayed`, **no URIs**. Supported as a second format, matched by name only
(see "Matching"), and the tool says it covers one year only.

## Confirm with Facu first

1. **What is kept.** Per play: the time, the track, ms played, skipped, `reason_start`,
   `reason_end`, shuffle. Never stored: `ip_addr`, `conn_country`, `platform`, `offline*`,
   episode and audiobook rows (counted, then dropped). Proposed.
2. **Private sessions.** Rows with `incognito_mode` true are dropped: the user asked Spotify
   not to count them. Proposed.
3. **A play is 30 s or more** (the line Spotify itself uses to count a stream). Shorter rows
   count only as "started". A **skip** is a row with `skipped` true or `reason_end` "fwdbtn".
   Proposed.
4. **Kept until the user deletes it.** The file is the user's own data, handed to them by
   Spotify under the GDPR, not content fetched through the Web API, so the Developer Terms'
   "cache only temporarily" clause (IV.3.2) does not govern it. It stays in the local cache
   only; `forget_my_data` deletes it with the rest, and a new `forget_listening_history`
   deletes it alone. The results still go to the AI client like every other tool's output:
   same risk as the rest of the MCP (memory: the "ingest into an AI model" clause), no new
   one. Say so in the README privacy section.
5. **Part B** (the Web API top lists, below): keep it as an optional later step, or drop it.
   Recommendation: drop it for now. The export covers everything except the weeks since it was
   made, and part B costs every user a new login.

## Design (part A)

### Reading the file (`history_import.py`, new)

`read_export(path) -> Iterator[dict]`: `path` is the zip, the folder inside it, or one JSON
file. Zips are read with `zipfile` without unpacking to disk; files are matched by name
(`Streaming_History_Audio_*.json` for the extended format, `StreamingHistory_music_*.json` for
the short one), anywhere in the archive. Each file is parsed with `json.load` (12 MB at most
per file; fine). A row becomes `{ts, track_id, name, artist, album, ms, skipped, reason_start,
reason_end, shuffle}`; `track_id` is the URI's last part, None in the short format. Rows that
are not tracks, have no name, or are private-session rows are counted under `dropped` by reason.
Anything that is not one of the two formats: a clear error naming the files expected and where
to ask for them.

A user's path is read, never executed; the zip is not trusted: reject members whose name has
`..` or an absolute path, and stop past 500 MB unpacked (Facu's is 99 MB over 11 years).

### Store (`store.py`)

```sql
CREATE TABLE IF NOT EXISTS played_tracks (      -- every track seen in an imported listening history
    key        TEXT PRIMARY KEY,                -- Spotify track ID, or "n:" + normalized artist|name (short format)
    track_id   TEXT,                            -- NULL in the short format until matched
    name       TEXT NOT NULL,
    artist     TEXT NOT NULL,
    album      TEXT
);
CREATE TABLE IF NOT EXISTS plays (              -- one row per play from the user's own export; kept until they delete it
    ts           TEXT NOT NULL,                 -- UTC, when the play ended
    key          TEXT NOT NULL,                 -- played_tracks.key
    ms_played    INTEGER NOT NULL,
    skipped      INTEGER NOT NULL,              -- 1 = skipped (see glossary "skip")
    reason_start TEXT,
    reason_end   TEXT,
    shuffle      INTEGER,
    PRIMARY KEY (ts, key)
);
CREATE INDEX IF NOT EXISTS plays_key ON plays (key);
CREATE TABLE IF NOT EXISTS history_imports (    -- one row per import, for "what is imported"
    imported_at INTEGER NOT NULL, source TEXT NOT NULL,   -- 'extended' or 'account'
    first_ts TEXT, last_ts TEXT, rows_added INTEGER, rows_dropped TEXT  -- JSON {reason: n}
);
```

Importing again merges (`INSERT OR IGNORE` on `(ts, key)`): a newer export overlaps the old
one and only adds the new weeks. 121k rows go in one transaction with `executemany`. `_prune`
does not touch these tables: unloading playlists keeps the history. `store.forget` deletes the
whole file, so the history goes with it; `store.forget_history(conn)` drops the three tables'
rows.

### Matching plays to the loaded collection (`listening.py`, new)

A loaded track gets its plays through, in order:

1. the same track ID;
2. its `current_id` (the version Spotify plays now), and the reverse: a played ID that is the
   `current_id` of a loaded track. Relinked and remastered versions are the usual reason the
   same song has two IDs;
3. the same normalized artist + name (lowercase, accents and "- Remastered 2011" style suffixes
   removed: `analysis/duplicates.song_key`, the key `find_duplicates` uses; reuse it, don't write
   another).

The match level is kept per track; `summary` says how many loaded tracks matched at each level,
so a bad match rate shows. The short format only has level 3.

`play_stats(conn, period) -> DataFrame` per loaded track: `plays` (30 s or more), `starts`,
`skips`, `skip_rate` (skips / starts, None under 5 starts), `minutes`, `first_played`,
`last_played`. The data tools merge it into their frame (`queries._frame`) only when a history
is imported, so nothing changes for users without one.

`period`: "all" (default), a year "2019", a range "2016-2019", or "last_12_months" (counted back
from the last play in the history, not from today: the export is always weeks old).

### Tool `import_listening_history(path: str)`

Reads, stores, answers: the dates covered, plays and hours, distinct tracks and artists, rows
dropped by reason, how many loaded tracks matched, and what to ask next ("your most played
songs", "saved but never played"). Ends with `Chart:` plays per year (bar). With no `path` or a
wrong one: how to request the export (the privacy page, "Extended streaming history", up to 30
days) and that the zip can be given as is. Works in every mode (connected, demo, import), since
it reads the user's own file; it touches no playlist.

### Tool `listening_history(view="summary", period="all", playlist=None, limit=25)`

Needs an imported history; without one, answers with how to get it.

- `summary`: dates covered, plays, hours, top 5 tracks and artists of the period, share of plays
  that are of saved tracks (in a loaded playlist or Liked Songs), the most played playlist.
- `top_tracks` / `top_artists`: by plays, each row with minutes and "in playlists: A, B" or
  "not saved".
- `not_saved`: the most played tracks that are in no loaded playlist nor Liked Songs: candidates
  for `add_tracks` (only tracks with an ID).
- `never_played`: loaded tracks with zero plays in the period, per playlist with counts, and the
  list for one `playlist`. The wording is exact: "no play of 30 s or more in your history
  (2016-02 to 2026-12)".
- `forgotten`: tracks with 10 or more plays overall and none in the last 12 months of the
  history: candidates for a "rediscover" playlist.
- `skipped`: tracks with at least 5 starts, by skip rate; and per playlist, its skip rate.
- `playlists_ranked`: loaded playlists by plays per track in the period ("the playlists you
  actually listen to") and by share of tracks never played.
- `by_year`: per year plays, hours, distinct artists, new artists (first ever play that year),
  top artist and top track.

Each view ends with a `Chart:` hint (bars for rankings, a line for `by_year`). Liked Songs counts
as saved only when loaded; when it is not, the answer says so once.

### Tool `forget_listening_history()`

Deletes the imported history only; answers how many plays were deleted.

### Around it

- `queries.Filters`: `plays_min`, `plays_max` (plays in the whole history), `played_since`,
  `not_played_since` (YYYY or YYYY-MM-DD, by `last_played`), `skip_rate_min`. A filter on plays
  without a history: `QueryError` saying how to import one. This makes `find_tracks`,
  `collection_stats`, `group_tracks` and `export_tracks` able to cross plays with genre, year and
  audio ("my most played 90s rock", "group the tracks I never play").
- `collection_stats(group_by=...)` gets `plays` and `minutes` as measures when a history exists.
- `facts.py`: "your most played song of all time, N plays", "N% of your saved songs have never
  been played", "your most skipped song", "the year you listened most", "an artist you played
  N times and never saved". Each returns None without a history.
- `menu.py`: one line, shown with a history ("Ask about your plays: top songs, never played,
  most skipped") and one without ("Import your Spotify listening history for real play counts").
- `glossary.py`: "play" (30 s or more), "skip", "extended streaming history" (what it is, how to
  ask for it, what is kept and what is dropped), "match level".
- Dashboards: out of scope; a "Listening" section in `show_overview` is a follow-up for plan 05's
  owner once this lands.

## Part B (optional, only if Facu keeps it): Web API top lists

What the old version of this plan proposed, for users without an export or for the weeks since
it: `user-top-read` and `user-read-recently-played` scopes, `connect_spotify(reconnect=true)`,
`GET /v1/me/top/{tracks,artists}` and `/v1/me/player/recently-played` (last 50 only), stored in a
`listening` table refreshed every 24 h and never accumulated (Developer Terms IV.3). Step 0
first: check the endpoints answer in Development Mode (restricted since February 2026); if they
are refused, part B is dropped. It would add a view `spotify_top` to `listening_history`. It does
not give play counts and is never mixed into the counts of part A.

## Steps

1. `history_import.py` with both formats and the zip checks; tests on small synthetic fixtures
   (an extended zip with a split year file, an episode, a private row, a short-format file, a
   bad member name). Never Facu's file in the repo.
2. Store tables, merge on re-import, `forget_history`.
3. `listening.py`: matching and `play_stats`.
4. `import_listening_history`, `listening_history`, `forget_listening_history` in `server.py`.
5. Filters, `collection_stats` measures, facts, menu, glossary.
6. Docs: TOOLS.md, README (what it reads, what it keeps, privacy), PLAN.md "What we measured"
   (the figures above).

## Verification

Both suites; the tests use temp caches only (never the real `cache.db`, check it is untouched
after the run). Real run with Facu: import
`C:\Users\facur\Documentos\PROYECTOS\my_spotify_data.zip` (time it; expect seconds, not
minutes), import it a second time (zero rows added), each view once with his playlists loaded,
check the match levels look right on a few known songs, then `forget_listening_history`.
