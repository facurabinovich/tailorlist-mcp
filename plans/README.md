# Plans for everything left in TODO.md

Written 2026-11-16 by the planning session (Fable 5.2). One file per item of
[TODO.md](../TODO.md). Each plan is self-contained: read this README first, then the plan, then
the files it names. The design decisions are already made in
the plan; where a decision is Facu's, the plan says so under "Confirm with Facu first".

## Order and what can run in parallel

| # | Plan | Needs | Size | Kind |
|---|---|---|---|---|
| 01 | [Doubtful years, checked on the web](01-doubtful-years-web-check.md) | nothing | 1 h | a session with Facu, little code |
| 02 | [Audio: fetch features from ReccoBeats](02-audio-fetch.md) | nothing | large | code |
| 03 | [Audio in the data tools](03-audio-data-tools.md) | 02 | large | code |
| 04 | [Audio: KMeans mode in group_tracks](04-audio-kmeans.md) | 03 | medium | code |
| 05 | [Audio sections in the dashboards](05-audio-dashboards.md) | 03 | medium | code + design |
| 06 | [sequence_tracks](06-sequence-tracks.md) | 02 | medium | code |
| 07 | [Import mode](07-import-mode.md) | nothing (Facu's export helps) | large | code |
| 08 | [Release: version, changelog, PyPI, README](08-release.md) | 02-06 done or cut | medium | infra + docs |
| 09 | [.mcpb, plugin with a skill, MCP Apps retest](09-packaging-mcpb-plugin-skill.md) | 08 | medium | packaging |
| 10 | [Demo video, post, MCP directories](10-launch-content.md) | 08 | small | writing |
| 11 | [Listening history (Extended Streaming History import)](11-listening-history.md) | after launch; Facu's export is in hand | large | code |
| 12 | [Snapshots, diff, deeper undo](12-snapshots.md) | after launch | medium | code |
| 13 | [Swap compilation tracks for the original album's](13-swap-compilation-tracks.md) | after launch | medium | code |
| 14 | [Last.fm genres](14-lastfm-genres.md) | after launch | small | code |
| 15 | [Tidal step 0](15-tidal-step0.md) | after launch | half a day | spike with Facu |
| 16 | [Tidal: transfer, then a second source](16-tidal-source-and-transfer.md) | 15 passed | large | code |
| 17 | [Navidrome / Subsonic](17-navidrome.md) | 16, and interest | medium | code |

Parallel runs (separate worktrees, see "Worktrees" below):

- 01 and 07 are independent of the audio work and of each other.
- 02 goes alone and first. 03 goes alone after it.
- After 03: **04, 05 and 06 can run at the same time.** 04 owns `drafts.py`, `ui/draft.html` and
  the `group_tracks` function in `server.py`; 05 owns `dashboard.py`, `ui/overview.html`,
  `ui/playlist.html`; 06 owns `write.py` plus one new function in `server.py`. They collide only
  in `server.py` (different functions), `menu.py` and the docs.
- 11, 12, 13 and 14 are independent of each other, but 12 and 13 both edit `write.py`: run them
  one after the other.

In a parallel run the executors do NOT edit `TODO.md`, `TOOLS.md`, `README.md` or `PLAN.md`: each
returns the doc lines in its report and whoever integrates applies them once.

## Rules for whoever builds a plan

The working rules (environment, tests, design, git, the steps from plan to done) are in
[AGENTS.md](../AGENTS.md); they apply to every plan. Two rules specific to these plans:

1. **Facu's OK.** Every plan still needs Facu's yes before it is built (TODO.md says so). Anything
   under "Confirm with Facu first" that he has not answered (see the list below), ask before
   coding that part.
2. **Read `PLAN.md`, `TOOLS.md` and `DESIGN.md` once** before the first plan of a session; each
   plan names the original Streamlit code it follows.

## Worktrees

Agent worktrees are created from `origin/main`, not from local `HEAD`: make sure local `main` is
pushed or fast-forward the worktree first. To collect a worktree's work: `git add -A` inside it,
then in the main tree `git -C <worktree> diff --cached | git apply --3way`.

## How the code is laid out (what the plans assume)

- `server.py`: every tool. Dashboards are `@apps.tool(resource_uri=...)` and return
  `_dashboard_result(data, ...)`; data tools are `@mcp.tool()` and go through `_answer(fn, ...)`;
  write tools go through `_write_tool`.
- `dashboard.records(conn)` is the single reading of the cache: one dict per playlist entry.
  `dashboard.tracks_frame(recs)` turns it into the frame every analysis uses (`track_id`,
  `track_name`, `artist_name` = primary artist, `popularity_raw`, `duration_raw`, `release_year`,
  `decade`, `artist_genres`, `playlist_name`...). `queries._frame(conn)` adds `_tags` and `_added`.
- `queries.py`: `Filters`, `apply_filters`, `collection_stats`, `find_tracks`, `compare_playlists`.
- `drafts.py`: pool, grouping, the draft JSON (`drafts` table), cards for `ui/draft.html`.
- `write.py`: previews store a plan (`pending_writes`), `confirm` runs it, `writes` logs it, the undo
  inverts the ops (`set`, `move`, `add`, `remove`, `replace`, `dedupe`).
- `genre_fill.BackgroundFill`: the background-job machinery (thread, lock row in `jobs`, resume);
  `GenreFill` and `years.YearFill` are its two users.
- `analysis/`: the ported core of the Streamlit app. `analysis/audio_dna.py` and
  `analysis/clustering.py` are ported and not wired to any tool yet.
- `demo.py`: the synthetic collection; `demo.is_demo(conn)`.
- `menu.py`: `MENU` (renders `what_can_i_do` and the `start` prompt) and `CHECKS` (suggestions).

## Decisions collected from the plans: all approved by Facu on 2026-11-16

The "Confirm with Facu first" items listed here are answered: yes to each as proposed. Other points
under that heading in a plan (step-0 results, numbers to share, things he must provide) still need him.

1. 02: `fetch_audio_features` takes no `playlists` argument and has no cancel (the batch endpoint
   makes a whole library a 2-minute job). TOOLS.md had both.
2. 02: the footer and README must now say that track IDs go to ReccoBeats.
3. 03: a new data tool `audio_profile(playlists?)` (the Audio DNA page in one call).
4. 04: KMeans groups always get descriptive names (the original numbered them when k > 5); k is 2-10.
5. 05: the playlist page compares with paired bars instead of a radar chart.
6. 06: `sequence_tracks` works on an existing playlist (previewed write) and on a draft group.
7. 07: imported data behaves like the demo: it never mixes with playlists loaded from Spotify.
8. 08: first public version number 0.1.0; PyPI publishing through GitHub trusted publishing.
9. 12: snapshots expire after 30 days and 10 per playlist.
10. 16: do the transfer to Tidal before Tidal as a source.
