# TODO

Everything that is pending, in the order we plan to do it. Phases and their measurements live in
[PLAN.md](PLAN.md); the tool list in [TOOLS.md](TOOLS.md). Every pending item has its plan in
[plans/](plans/README.md) (written 2026-11-16: the order, what can run in parallel, the rules for
whoever builds it, and the decisions waiting for Facu). Each item still needs Facu's OK before
it is built, unless it is listed under "In progress".

Contents: [In progress](#in-progress) · [Next](#next) · [Phase 4: audio](#phase-4-audio) ·
[Phase 5: launch](#phase-5-launch) · [Later](#later) ·
[After launch: other platforms](#after-launch-other-platforms) · [Done](#done)

## In progress

Nothing running.

## Next

- **Doubtful years: check them on the web with Claude** (the tools are done, see Done). The full
  `fill_years` run finished on 2026-11-16: 2,774 of 2,811 songs dated, 724 tracks moved to an
  earlier year, 41 doubtful tracks left (26 dated by ISRC only, 15 on compilation albums with no
  earlier release found). Try the flow on them in Claude Desktop (current year -> year per
  source, `set_year` after the user's OK).

## Phase 4: audio

Needs its own plan (check the original app first: Enrich page, `audio_dna.py`, `clustering.py`,
already ported and not wired to any tool).

- KMeans mode in `group_tracks` (auto k by elbow/silhouette or manual k, auto-named groups).
- `sequence_tracks(curve)`: order a playlist by an energy/tempo curve.
- **`scikit-learn` as an optional extra** (`tailorlist-mcp[audio]`): it is installed today and
  nothing uses it until this phase; the base install should stay light.

## Phase 5: launch

- **Onboarding friction** (raised by Facu 2026-11-15; proposal, not approved yet). Registering a
  Spotify app is the biggest barrier and can't be avoided for the full product (a shared app
  needs Extended Quota: an organization with ~250k monthly users; Development Mode is 5 users
  per app and the owner needs Premium). Reading a playlist from its link without the user's own
  app is not possible through the API, and scraping the web player breaks the terms. A ladder:
  0. Demo mode (done, `load_demo`): no account at all.
  1. Import mode: analyze a file or a pasted list (Spotify's own "Download your data" export,
     a CSV from an export tool, "Artist - Song" text). Names only, so: duplicates and versions,
     top artists, MusicBrainz genres and years, decades, drafts, text export. No popularity,
     replaced versions or writing. Every result ends with one line saying what connecting adds.
     To check first: the real fields of the Spotify export (Facu's own export).
  2. Connected: everything. The guided setup is done (see Done).
  Also: one registered user can add up to 5 people to their app (README, "use a friend's app").

- **Release**: version is 0.0.1 with no tags or changelog; `uvx` install needs a PyPI release.
- README with the Spotify app walkthrough, Claude Desktop extension (`.mcpb`) if feasible,
  2-minute demo video, post.
- **Plugin with a skill.** Package the MCP with a skill that guides the curation flow.
- **MCP Apps**: retest in Claude Desktop (they did not render from local stdio servers on
  2026-11-09).

## Later

- **Snapshots.** Save a playlist's state before each write: `diff_playlist` and an undo deeper
  than one level. Mind the Spotify "no indefinite storage" clause (expire them).
- **Swap compilation tracks for the original album's version** (left over from `fill_years`),
  after seeing how many tracks come from compilations.
- **Last.fm genres** (optional, needs a per-user API key, noisier tags).

## After launch: other platforms

Researched 2026-11-15. The analysis and curation are nearly independent of Spotify; what changes
per platform is reading and writing playlists. It is also a hedge: in February 2026 Spotify
tightened Development Mode (Premium required, 5 users per app, restricted endpoints).

| Platform | Playlist read/write API | Fits "bring your own app" | Verdict |
|---|---|---|---|
| Tidal | Official, PKCE, scopes `playlists.read` / `playlists.write` | Yes, same model as today | Best second platform |
| YouTube Music | No official API. The YouTube Data API charges 50 units per added track out of 10,000 a day (~200 tracks/day) | Only with `ytmusicapi` (unofficial, browser cookies) | Experimental extra at most; fragile |
| Apple Music | Official, creates playlists and adds tracks | No: every user would need the Apple Developer Program (US$ 99/year per secondary sources) | Not viable with this model |
| Deezer | Exists, but the portal takes no new apps since at least February 2025 | No | Dropped for now |
| Navidrome / Subsonic | Open, `createPlaylist` | Yes, no terms to mind | Small niche, but the open-source MCP crowd |

Not confirmed: whether a personal Tidal app gets the "THIRD_PARTY" access tier its playlist
endpoints ask for, and its rate limits; whether `ytmusicapi` OAuth still works (reports say only
cookies do). Amazon Music and Tencent were not looked at.

What gets harder: popularity, artist genres, replaced versions and ReccoBeats hang on Spotify
IDs (MusicBrainz genres and years are portable: name and ISRC); the preview / undo / "changed
since the preview" logic is built on Spotify's exact behaviour and needs a real check per
platform; every platform doubles the fake client and the real runs.

Plan:
1. Nothing before the launch: finish phases 4 and 5 on Spotify only.
2. A Tidal "step 0" (half a day): can a personal app read and write playlists?
3. If it passes: Tidal as a second source, plus **transfer between platforms** by ISRC
   ("organize on Spotify, write to Tidal").
4. Navidrome third, if there is interest.

## Done

### Sound and listening in the dashboards (2026-12-19)

- **Plan 05**, plus the listening-history section plan 11 left over (Facu's yes, 2026-12-19).
  `show_overview`: "The sound of it" (average profile of the seven 0-1 features, tempo, loudness,
  the sentence, mood shares as one stacked bar; a notice pointing to `fetch_audio_features` when
  there are none) and "What you actually play" (plays, hours, songs, saved share, top 5 songs and
  artists, plays per year, playlists ranked by plays per song). `show_playlist`: "Sound" (paired
  bars against the collection, tempo), "Mood map" (SVG scatter; the web page only, the tool
  result carries the count), "Standouts by sound", "Playlists that sound like this one" (Liked
  Songs left out), "How much you play it". One line each in the summaries Claude reads. Numbers
  shared with the text tools: the collection is the same set as `audio_profile`'s (tests compare
  them), `listening.summary_figures` / `playlist_ranking` feed both the views and the pages, and
  the history's matching runs once per dashboard. `show_playlist` computes once and trims a copy
  for the tool result (it used to compute twice). `listening._aggregate` now takes first/last
  played from sorted times (same values; 2.1 s -> 0.1 s on Facu's 120k rows, every history call
  gains). New theme components `.pairs`, `.stack`, `.scatter` (DESIGN.md). Checked: 661 tests pass
  on 3.12 and 3.10; a real run on a copy of the cache with Facu's history imported and audio
  features fetched into the copy (2,643 of 2,923, 156 s): CPU time on a quiet run, main vs this
  branch, `show_overview` 2.8 -> 3.7 s and `show_playlist` (Alt7, 439 tracks) 1.0 -> 2.4 s;
  structured content 15.9 -> 19.0 KB and 21.0 -> 23.6 KB; screenshots at 1280 and 400 px with and
  without the data; the real cache untouched (last modified 2026-11-16). Open: `show_playlist`
  now builds the whole collection's frame (for the collection column and similar playlists), and
  `parse_release_year` (one `pd.to_datetime` per date) is most of that cost; the real cache has
  no audio features or history yet (run `fetch_audio_features` / `import_listening_history` from
  Claude after the restart).

### Listening history (2026-12-19)

- **Plan 11**, rebuilt on Spotify's Extended Streaming History (the user's own export; the Web
  API top lists were dropped). New `import_listening_history(path)` (`history_import.py`: zip,
  folder or file, Windows paths under WSL, unsafe zip names refused, the one-year account export
  refused with how to ask for the extended one; keeps time, track, ms, skipped, reasons, shuffle;
  never IP, country, device; episodes, audiobooks and private sessions dropped; the key is the
  whole play, so re-imports add only new plays), `listening_history(view, period, playlist,
  limit)` (`listening.py`: summary, top_tracks, top_artists, not_saved, never_played, forgotten,
  skipped, playlists_ranked, by_year; periods all / year / range / last 12 months; matching by
  ID, current version, song name + artist), `forget_listening_history`. Filters `plays_min/max`,
  `played_since`, `not_played_since`, `skip_rate_min`; `find_tracks` sorts `plays`, `skip_rate`,
  `last_played`; `collection_stats` metrics `plays`, `minutes_played`; `group_tracks` filter
  `plays_max`; four fun facts; a menu line and a suggestion; glossary terms plays, skip,
  extended streaming history, match level. Checked: 650 tests pass on 3.12 and 3.10, a real run
  on a copy of the cache with Facu's zip (figures in PLAN.md "What we measured"), every view once,
  then `forget_listening_history`; the real cache untouched. Open: with a history every data
  call adds about 1.5 s (matching runs per call; cache it if it bothers); Mr. Blue Sky shows 480
  plays and 3,928 skips (it starts on app load and gets skipped: real data, not a bug); a
  dashboard section is left for plan 05's owner. Restart the MCP server to see the new tools.

### Phase 4, step 2 (2026-12-07)

- **Audio in the data tools** (plan 03): new `audio_profile(playlists?)` (`audio.py`: coverage,
  profile per feature for the collection and the 8 largest playlists, mood quadrants, strongest
  correlations, one sentence in words; no scikit-learn). Filters `audio`, `mood`, `has_audio`;
  `collection_stats` metrics `avg_<feature>`, `with_audio` and dimensions `mood`, `tempo_bin`,
  `<feature>_bin`; `find_tracks` sorts by features and shows their columns; `compare_playlists`
  audio columns and leaders. Ported the playlist-detail audio helpers for plan 05. Glossary (audio
  features, mood, audio coverage), chart style, menu and `start` prompt, a tour chapter "The sound
  of it", three audio fun facts. Checked: 631 tests pass on 3.12 and 3.10; the plan's queries on
  the filled cache copy answer in 1.2-1.5 s and make musical sense (🎺7 low energy and acoustic,
  🇺🇸7 the most energetic, Mazzy Star and Elliott Smith among the calm 90s songs). Fixed in review:
  mood shares over tracks with features, filter labels ("energy <= 0.3"), one column for a
  single-playlist profile. Open: the leaders line lets a 1-track playlist win (Liked Songs).

### Phase 4, step 1 (2026-12-07)

- **`fetch_audio_features(retry_missing?)`** (plan 02, `audio_fill.py`, `sources/reccobeats.py`
  rewritten): ReccoBeats in the background, 40 Spotify IDs per call, 1 call/s; tracks it lacks are
  asked again under the version Spotify plays now (`via='current'`), 'missing' retried after 30
  days. New `audio_features` table (pruned with the tracks); `records()` carries the features;
  demo features generated per genre family; load hint, menu, health block, glossary term; footer
  and README name ReccoBeats. Checked: 593 tests pass on 3.12 and 3.10; real run on a copy of the
  cache: 2,644 of 2,923 tracks (90%), 137 of them through the current version, 279 not in
  ReccoBeats, about 2.5 min, no errors (the run also resumed after its process was killed); the
  real cache untouched. One track came back as an empty analysis (all zeros, -60 dB): rows with
  tempo and energy both 0 now count as not found (Facu agreed, 2026-12-07).
  Not yet run from Claude on the real cache (needs a server restart).

### Wave 4 (2026-11-16)

- **`assign_tracks(draft, assignments, criteria, filters)`** (`semantic.py`): semantic grouping.
  Claude places tracks in groups by free criteria ("for running", "Sunday morning"), 50 at a
  time, into a normal draft (`mode="semantic"`, label "By Claude: <criteria>"); tracks it doesn't
  recognise stay unplaced instead of being guessed; max 1,500 tracks per draft. Doesn't depend on
  ReccoBeats, so it is also the plan B for the audio mode.
- **`fun_facts(playlists, limit)`** (`facts.py`): up to 14 curiosities, each with its numbers, a
  chart hint and the call that digs deeper; a fact is left out when its data is thin.
- **`tour`** (`tour.py`): a guided story of the collection in 8 chapters, as a prompt and as a
  tool (hosts hide prompts). A test checks that every tool call in the script is registered.
- **Demo mode: `load_demo()`** (`demo.py`): a deterministic synthetic collection (9 playlists
  with Liked Songs, 507 tracks, invented artists and songs; no real catalogue data) with
  duplicates, versions, compilation albums, artists without genres, replaced tracks and orphans
  planted so every tool has something to show. Demo and real data never mix: `load_demo` is
  refused over real playlists and `load_playlists` removes the demo. Write tools refuse it,
  `fill_genres` / `fill_years` / `find_replaced_tracks` make no network calls on it, and the
  dashboards show a "Demo data" badge. Server instructions are now 2,440 characters.
- Checked: tests on Python 3.12 and 3.10, plus `fun_facts` (1.5 s) and an `assign_tracks` round
  on a copy of Facu's cache, and the demo end to end on a temporary cache (with a screenshot of
  its overview). After the server restart Facu tried it in Claude Code and
  confirmed it works (2026-11-16): the instructions arrive whole and the new tools respond.

### Unified design (2026-11-15)

Asked by Facu: one look for everything the MCP produces, like the original app. `ui/theme.css`
(tokens and shared components) and `theme.py` (the head, brand header and footer every page
gets; `simple_page` for one-card pages); the three dashboards, the setup page and the login
result pages all go through it. Plus Jakarta Sans is embedded (`ui/fonts/`, OFL), so pages load
nothing from the network. Chart rules for Claude live in `explain("chart style")` (the server
instructions point to it) with a six-colour series palette checked for colour-blind separation
on the dark surfaces. `DESIGN.md` has the tokens, the page skeleton and the checklist for new
pages. Checked: tests (no raw colours outside theme.css, every page complete) and screenshots of
the six pages with sample data. Confirmed by Facu after a server restart (2026-11-16).

### Wave 3 (2026-11-15)

- **`merge_playlists(playlists, name)` / `split_playlist(playlist, by)`** (`merge_split.py`): both
  only build a draft; `write_draft` creates the playlists. Real run: split preview of one
  playlist (439 tracks, 6 decade groups).
- **`find_orphans(playlists, limit)`** (`orphans.py`): Liked Songs in no loaded playlist, with the
  user's playlist that fits best (share of the playlist in the same genre family + share in the
  same decade, at least 0.5 of 2). Real run: Facu's Liked Songs holds 1 track (already in a
  playlist), so the suggestions were only exercised by the tests.
- **`set_year` / `set_genre`** (`corrections.py`): manual corrections that win over MusicBrainz,
  Spotify and the album year; `fill_years` never overwrites them. Live, demo and acoustic takes
  get a per-recording year (`tracks.manual_year`). `original_years.source` records how each year
  was found ("search", "isrc", "manual").
- **Doubtful years list**: `find_tracks(filters={"doubtful_year": true})` with a "Why" column
  (compilation album / ISRC only); `library_health` uses the same definition. Real run before the
  full fill: 158 tracks.
- **`what_can_i_do()`** (`menu.py`): the menu (single source, also renders the `start` prompt)
  plus up to 3 suggestions from the cache. A test fails when a tool is missing from the menu.
  Real run: 1.1 s on 2,923 tracks.

### Guided setup (2026-11-15)

`connect_spotify` without a configured app starts a local setup page on the redirect URI's port
(`setup_guide.py`, `sources/spotify_setup.py`, `ui/setup.html`): the steps, a copy button for the
redirect URI, a box for the Client ID that saves it to `.env` and goes straight to the Spotify
login on the same server. The tool returns the same steps as text for Claude to walk the user
through, and takes the Client ID from the chat too (`connect_spotify(client_id=...)`);
`tailorlist-mcp setup` does it from a terminal. Checked: 30 tests, the page served and opened
from a temporary home. Not checked yet: a full first-time pass against Spotify (paste a new
Client ID, approve, land back on the page), and how the page looks.

### Visual analysis, layers 1-3 (2026-11-15)

Asked by Facu: the analysis should be visual and fun, with many charts, in any host.
`charts.py`: `collection_stats`, `compare_playlists` and `find_tracks` end with a one-line
`Chart:` hint (what to draw from that table); `collection_stats` without a split has a text
`bar` column for hosts that can't draw; the server instructions say to chart every table of 3+
rows, one chart per answer. Confirmed after a server restart (2026-11-16, with the instructions at 2,440 characters).

### Wave 2 (2026-11-15)

- **`sort_playlist(playlist, by, descending)`** and **`dedupe_playlist(playlist, kind, keep,
  versions_rule)`**, with preview, `confirm_write` and undo. Real run on a scratch playlist:
  sort by name (one replace call), its undo, a sort with a duplicate (reorder path, 3 moves), a
  block move of two items, a dedupe (one replace call, the earliest date stays) and its undo
  (both copies back), all exact and with every added date kept. Open: `most_popular`
  ranks by the live popularity of the saved ID, so a replaced album version (popularity 0) loses.
- Liked Songs no longer counts as an exact duplicate unless it is named in `playlists`
  (overview, `find_duplicates`, `library_health`); "gold", "platinum" and "singles" left the
  compilation pattern.

### Wave 1 (2026-11-15)

- **README and CI**: status line and grouped tool list brought up to date, "Writing is safe"
  section; `.github/workflows/tests.yml` runs pytest on Python 3.10 and 3.12.
- **Liked Songs as a source**: the pseudo-playlist `liked` in `list_my_playlists` /
  `load_playlists` (`"liked"`, `"Liked Songs"` or its link). Spotify gives it no snapshot, so
  "<total>:<newest added date>" stands in. Read-only: the write tools refuse it and the
  whole-library `replace_versions` skips it; it can feed new playlists. Real run: listed and
  loaded, unchanged on the second load.
- **`library_health`** (`health.py`): ten checks, cache only. Real run on Facu's library
  (15 playlists, 2,923 tracks): 0.3 s, 21 lines. Open: with a playlist subset the genre and year
  checks stay library-wide (the report says so).

### Superseded versions (popularity 0)

Spotify gives popularity 0 to album versions that were replaced by a newer release of the same
album (e.g. "One Headlight" from *Bringing Down The Horse*, "Luka" from *Solitude Standing*).
195 of 2,923 tracks in Facu's collection have popularity 0 (2026-11-09).

Done 2026-11-10 (read-only part): load_playlists asks Spotify with the user's market, which
relinks a replaced track to the version it plays now (188 of 195; the other 7 aren't playable
in Argentina). Stats use the current version's popularity; `find_replaced_tracks` lists both
kinds, with search alternatives for the unavailable ones.

Done 2026-11-10 (Phase 3): `replace_versions` swaps the saved IDs for the current versions in the same positions, with preview, confirmation and `undo_last_write`.

### Original release year (compilations and reissues skew the years)

Spotify's `release_date` is the album's date. Remasters of the original album keep the original
date (*Abbey Road (Remastered 2009)* is 1969-09-26, fine), but compilations and later editions
don't: "Hey Jude", "Day Tripper", "I Feel Fine" saved from *1 (Remastered 2015)* count as
**2000**; *Love* as 2006, *Yellow Submarine Songtrack* as 1999, *Past Masters* as 1988. That
moves the decade chart, the median era and the listening age.

Plan agreed 2026-11-10, measured on Facu's library:
- Looking up by ISRC alone fails where it matters: MusicBrainz files new remasters/remixes as
  separate recordings, so "Hey Jude - Remastered 2015" gets 2015. Spotify's own search is weak
  too (Beatles "Super Deluxe" 2026 editions, Dinah Washington missing).
- MusicBrainz recording search by title (version suffixes and "feat." removed) + primary
  artist, earliest first-release-date among the matching recordings (titles compared on letters
  and digits only; recordings marked live/demo/remix/instrumental skipped), ISRC as fallback:
  Hey Jude 1968, Day Tripper 1965, Baby You're a Rich Man 1967, Rapper's Delight 1979. 25 random
  tracks: 22 same as the album year, 4 corrected, 1 not found. Some stay late (Dinah Washington
  1983, really 1959).
- Safety rule: the original year can only move a track EARLIER than its album year.
- One lookup per (primary artist, song), cached in its own table; "not found" retried after
  30 days. ~1.6 s per song at MusicBrainz's 1 request/s: about 80 minutes for 2,923 tracks the
  first time, in the background like fill_genres.
- Decisions: (1) one year everywhere: the original when known, else the album's (overview,
  collection_stats, find_tracks, group_tracks by decade, show_playlist); find_tracks shows
  "Album year" when it differs and sorts by the gap. (2) Live, demo and acoustic tracks keep
  their album year (they are other recordings). (3) Swapping a track for the version on the
  original album: later, after seeing how many tracks come from compilations.
- Tool: `fill_years()`, background, offered by Claude, started only with the user's OK.

Done 2026-11-10: `fill_years`, years.py, the original year in dashboard.records, `find_tracks`
"Album year" column and sort "year_gap". Left: swapping tracks for the original album's version
(see Later).

### Curator role, `start` menu and `explain`

Done 2026-11-10. The server instructions are now the curator role (2,169 characters, down from
6,875 that Claude Code cut off), the metric definitions moved to `explain(term)`
(`glossary.py`), and the `start` MCP prompt lists what Tailorlist can do. No skill for now:
revisit in Phase 5 if we package a plugin (MCP + skill). Add audio items to `start` in Phase 4.
