# AGENTS.md

Instructions for AI agents (Claude Code, Codex, Cursor…) working in this repo. **This is the only
source of instructions:** `CLAUDE.md` holds nothing but `@AGENTS.md`. A new or changed convention
goes here.

This file is loaded in every session, so it holds only what an agent can't work out by reading the
code. What changes often (the state of the items) lives in the board, not here.

## What it is

A local stdio MCP server (Python, `mcp` 2.x) that lets Claude read, analyze and reorganize the
user's own Spotify library. Each user brings their own Spotify developer app; the collection is
cached in SQLite (`~/.tailorlist-mcp/cache.db`). It ports the original Streamlit app
(`/mnt/c/Users/facur/Documentos/PROYECTOS/spotify-streamlit`). Open source and public on GitHub;
one maintainer, Facu, who decides what gets built and what gets pushed.

## Where things are

| File or folder | Read it when… |
|---|---|
| `TODO.md` | You are going to prioritize or start an item. It is the board: what is open, one entry per item, and "Done" with dates |
| `plans/` | An item needs a plan, or you want to know why something was built that way. Start at `plans/README.md` (order, what can run in parallel, decisions Facu already approved). Plans are never deleted |
| `PLAN.md` | You are about to make a non-obvious design decision. Its "Decisions" and "What we measured" sections record what was already decided and why |
| `TOOLS.md` | You add, rename or change a tool. It is the approved tool list |
| `DESIGN.md` | You touch any page, chart or text the MCP shows |
| `plans/README.md` § "How the code is laid out" | You need the map of `server.py`, `dashboard.py`, `queries.py`, `drafts.py`, `write.py`… |

Always refer to files by their full path from the repo root.

## Commands

The venvs live on the Linux side (imports from `/mnt/c` are ~7× slower). From the repo root:

```bash
~/.venvs/tailorlist-mcp/bin/python -m pytest -q -p no:cacheprovider          # full suite, Python 3.12
~/.venvs/tailorlist-mcp-py310/bin/python -m pytest -q -p no:cacheprovider    # full suite, Python 3.10 + pandas 2.3 (CI runs both)
~/.venvs/tailorlist-mcp/bin/python -m pytest -q -p no:cacheprovider tests/test_x.py   # one module
```

Real run on a copy of the cache (never on the real one):

```bash
mkdir -p /tmp/tl && cp ~/.tailorlist-mcp/cache.db /tmp/tl/
TAILORLIST_HOME=/tmp/tl TAILORLIST_OPEN_BROWSER=0 ~/.venvs/tailorlist-mcp/bin/python -c "..."
```

Page screenshots: `.claude/design-review/shoot.sh` and `build_samples.py` (untracked, local;
headless Edge from WSL).

## How we work here

- **Spanish** to talk with Facu; **English** for everything in the repo: code, docs, commit
  messages, and all product text (tool docstrings, results, pages).
- **Commits:** commit locally, without asking, once an item has passed its checks (step 8 below).
  One commit per feature, message in English, **no `Co-Authored-By` or any AI attribution line**
  (this overrides the tool's default). **Never push, tag or publish**: propose it with the
  evidence (test results, real runs, what is still unverified) and wait for Facu's yes.
- **One branch per item** (`feat/<item>` or `fix/<item>`) from `main`. `git add` by name, never
  `-A` or `.`.
- **What was built beats what was written before.** If an old plan or TODO entry contradicts what
  is implemented, the implementation wins: record why and carry the consequences through the docs.
- **Ideas of your own wait for a yes.** What Facu asked for, or what directly fixes it, gets done.
  Extra limits, defaults, features or trade-offs you come up with: propose them with the
  trade-off and wait. Silence is not a yes.

## Technical rules

Each one exists because the mistake it prevents doesn't show in a review.

- **Check the original first.** Before a metric or feature, look at how the Streamlit app did it
  (`core/`, `pages/`, `app_state/`) and port that logic; `src/tailorlist_mcp/analysis/` is the
  ported core. Many inconsistencies (versions of the same song, primary artists) were already
  solved there.
- **Tests never touch the real cache.** Use `store.connect(tmp_path / "cache.db")`. Code that opens
  its own connection takes the file from the caller's connection (`genre_fill._file_of`) or an
  explicit argument, never the default path. After tests that run a background job or add a
  table, compare the real cache's row counts before and after.
- **No network in tests.** HTTP clients take an injectable session (`tests/test_musicbrainz.py`:
  `FakeSession`, `FakeResponse`, `Clock`) or are patched (`tests/test_reccobeats.py`). No
  `conftest.py` blocks requests: a forgotten fake really calls out.
- **A new tool is not done until:** it is registered in `server.py`; it is in `menu.MENU`
  (`tests/test_menu.py`); `TOOLS.md` and the README tool list have it; new terms are in
  `glossary.TERMS`; it behaves on the demo collection (no network, writes refused: see `demo.py`);
  it returns aggregates or capped listings, never the raw collection; listings of 3+ rows end
  with a `Chart:` hint (`charts.py`).
- **Server instructions budget.** `server.INSTRUCTIONS` must stay under 2,450 characters
  (`tests/test_demo.py`; Claude Code truncated a longer version). Pay for any addition by
  trimming, and keep the phrases other tests look for.
- **Design.** Every page or chart goes through `src/tailorlist_mcp/theme.py` /
  `src/tailorlist_mcp/ui/theme.css` and `DESIGN.md`: tokens only (`tests/test_theme.py` rejects
  raw colours), brand header and footer, nothing loaded from the network. Design calls are the
  agent's to make; a page is not done until you have looked at a screenshot at desktop width and
  at about 400 px.
- **Schema changes** go in `store._SCHEMA` (new tables) and `store._ADDED_COLUMNS` (new columns),
  so existing caches migrate. `store._prune` and `store.forget` must cover any new per-track data:
  the cache is not an archive (Spotify Developer Terms IV.3).
- **Writes to Spotify only through `confirm_write`.** Every write tool previews and returns a code;
  nothing else writes. Never delete a playlist.

## How an item is worked — from the board to done

Facu chooses *what* to do; the agent decides *how*. The process scales with the size of the item:
ceremony on a small item spends tokens and adds nothing.

1. **Prioritize when asked.** Order what is open in `TODO.md` by the current scope and today's
   date, one line of reason per item. Don't start an item until Facu picks one.
2. **Size the item before planning:**
   - **Trivial** (a typo, a log line, a rename, a doc fix): no plan. Do it, run the check that
     applies and show the evidence.
   - **Normal:** a short plan in `plans/` (or the existing one, if `plans/` already has it), then
     implement.
   - **Risky:** anything under **Ask first**; the write path (`src/tailorlist_mcp/write.py`,
     `confirm_write`, undo); auth and tokens (`src/tailorlist_mcp/sources/spotify_auth.py`,
     `src/tailorlist_mcp/sources/spotify_setup.py`, `src/tailorlist_mcp/settings.py`); the cache schema, `_prune` and `forget`
     (`src/tailorlist_mcp/store.py`); `server.INSTRUCTIONS`; and anything that contradicts a
     decision in `PLAN.md` or `plans/README.md`. Plan, and before implementing it is reviewed by
     someone **who didn't write it** (step 4).
3. **Every plan names its definition of done:** the exact commands from **Commands** that must
   pass for this item (both venvs, plus the real run when the change is user-visible), and the
   `PLAN.md` decisions and `TOOLS.md` entries it touches. A plan without a check that can be run is
   not finished.
4. **Reviewing a plan or a diff means checking it against the real code.** Report only what would
   make the result wrong, break something that worked, contradict a recorded decision or fail a
   check, ordered by severity. **"No blocking problems" is a valid and expected answer.** No style,
   no "it would be nice". Rereading your own plan is not a review: use a read-only subagent that
   didn't write it, or `/code-review` for a diff.
5. **The session that made the plan implements it.** It already has the context. Don't hand a
   sequential item to an executor subagent: it has to rebuild that context and the result is no
   better. Subagents only for: independent items in parallel, each in its own worktree (see
   `plans/README.md` § Worktrees); noisy output you want summarized (a long test run, a broad
   search; mechanical jobs can go to a smaller model); an independent review (step 4).
6. **If the same fix fails twice, stop.** Summarize what was learned and what you would try next,
   instead of a third attempt in the same direction.
7. **Clean up after yourself.** Before calling an item done, `git status` must show only what the
   item needs:
   - Delete the temporary files you created: test scripts, outputs, logs, copies, screenshots.
     Better, create them outside the repo from the start (the scratchpad or `/tmp`).
   - Remove debug prints and logs, commented-out code, unused imports and TODOs you added and
     resolved.
   - Stop the processes you started (servers, watchers) by their PID, and remove worktrees and
     temporary branches you no longer need.
   - Only what you created in this item. If you find leftovers that aren't yours, say so and don't
     delete them.
8. **Evidence, not claims.** "Done" is: the commands that were run and their results, **after**
   cleaning up, so the checks run on the code that stays. Don't call something good because you
   read your own code. Keep it proportionate: the suite in both venvs plus one real run when the
   change is user-visible. No fake harnesses, spy modules or fake databases.
9. **Close the item:** move it to "Done" in `TODO.md` with the date, what was built and what was
   checked (and what isn't verified yet); update `TOOLS.md`, the README and `PLAN.md` if they
   changed; record a non-obvious decision in `PLAN.md` § Decisions. Then commit (see **How we work
   here**) and tell Facu if the MCP server needs a restart to show new tools.

## Ask first

- Writing to Spotify. Checks use only the scratch playlist `test-tailorlist-scratch`; ask before
  recreating it (Facu deletes it by hand).
- Long jobs against outside services (a full `fill_years` or `fill_genres` run, ~1 h on
  MusicBrainz at 1 req/s): say how many calls and how long before starting.
- Touching secrets or local config (`~/.tailorlist-mcp/.env`, `token.json`, the Claude Desktop or
  Claude Code MCP config): give Facu the command instead of running it.
- Adding a dependency.
- Reading or changing the real cache (`~/.tailorlist-mcp/cache.db`) beyond copying it for a real
  run.
- Pushing, tagging, publishing to PyPI or an MCP directory.
- Sending Facu's data (playlist names, track lists, his email) to any outside service beyond what
  the tool itself is built to send.

## Known traps

- **New tools don't show up in Claude Code or Desktop.** The MCP server only reloads on restart:
  tell Facu to restart it after any change to the tool list.
- **A test passes on 3.12 and fails in CI.** CI also runs Python 3.10, where pip installs pandas
  2.3 / numpy 2.2, which treat missing dates differently. Run the suite in
  `~/.venvs/tailorlist-mcp-py310` too.
- **`from mcp.server.fastmcp import FastMCP` fails.** `mcp` is 2.x: `from mcp.server.mcpserver
  import MCPServer`. Anaconda has no `mcp`; use the venvs.
- **Agent worktrees start from `origin/main`, not local `HEAD`.** If local `main` is ahead
  (commits not pushed yet), fast-forward the worktree first.
- **MCP Apps don't render in Claude Desktop from a local stdio server** (host bug, checked
  2026-11-09): the dashboards also open as a browser page, which is the working path.
- **Spotify creates API playlists public** whatever you ask; `search` with `market=from_token`
  answers 403 (no `user-read-private` scope): use `tracks?market=from_token` to check playability.
- **MusicBrainz answers 503** above ~1 req/s and wants a descriptive User-Agent
  (`tailorlist-mcp/<ver> ( https://app.tailorlist.app )`, never a personal email).
- **Playwright doesn't work in this WSL.** Real-page checks use headless Edge from WSL
  (`.claude/design-review/shoot.sh`).

<!-- Each time something costs a debugging session, add a line: what happens, how it shows, what to do. If a rule can't have exceptions, a hook or a permission rule is better than a line here. -->
