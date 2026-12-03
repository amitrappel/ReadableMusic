# Working on ReadableMusic

How work on this project is done: the owner's rules and the routine that follows from them.
Claude Code reads this file at the start of every session. Where an older note anywhere
says otherwise, this file holds.

## Where knowledge lives

| File | Holds | Rules for it |
|---|---|---|
| `CLAUDE.md` | how work is done: the owner's rules, the routine, the checklist | changed only with the owner's approval |
| [docs/design.md](docs/design.md) | what the app does and why: scope, the conversion step by step, choices, principles | brought up to date with every change |
| [docs/open-issues.md](docs/open-issues.md) | what is wrong now | checked against the outputs each round; fixed items removed |
| [docs/history.md](docs/history.md) | what happened, round by round | append only; a record, never where a rule lives |
| [docs/deployment.md](docs/deployment.md) | the server | |

Claude's private memory keeps only what cannot go into this public repository (the
accounts on the owner's computer). Decisions the owner makes go into the file the table
names for them, in the same change.

## The owner's rules

- **Language:** answer in English only, even when the owner writes in Hebrew (2026-12-02).
- **One step at a time:** describe the problem and the proposal exactly, and wait for the
  owner's approval before doing it. Each approved step is one commit on the working branch
  (now `tidy-up`), ending with the line `Co-Authored-By: Claude Opus 5.5
  <noreply@anthropic.com>`. A large reorganisation is planned first.
- **Never push without asking.** A push to `master` redeploys the site on Railway: it is
  down for a short while, and the jobs running then start again (step 26).
- **Never commit `.env`:** it holds the API key.
- **Question the choice before building:** each task starts with a short research step
  that treats the recorded choices (Audiveris, Tesseract, Verovio, Claude's requests) as
  hypotheses. Prefer quick and simple solutions, lyrics above all: the browser corrects them.
- **Make the app catch what can be seen.** When a mistake can be seen by eye, ask why the
  app's own steps did not catch it, and make them; never correct an output by hand.
- **A song is uploaded in parts under its title** (2026-12-03, in place of "each upload a
  song of its own"): a later part is converted with what the song's earlier parts showed,
  as the user last saved them, and joined to the song; only the whole song is shown. Until
  steps 30 and 31 are built, the test tools do this (`eval/later.py`) and the app does not.
- **Keep everything users upload, convert and correct** (2026-12-03): their corrections
  show where the conversion misses. See "Planned: accounts, kept songs and parts" in
  `docs/design.md`, built one step at a time.

## Money

Claude's requests are paid by the owner.

- Before any run that asks Claude, say which pages of which songs, and what it will cost;
  ask which pages to run. The standard set is the first two pages of each sample
  (`samples/pages-1-2`, 2026-11-29); a later page is tested after the earlier ones
  (`eval/later.py`), so that only what is new on it is paid for.
- Learn everything possible for free first: unit tests, `eval/replay.py` over the kept
  answers, a run with `--dry`. A saving counted on (answers used again) is shown by a run
  that sends nothing; it counts the first requests, not those their answers lead to.
- Set beforehand the result that decides and the one that rejects; look at what a request
  will show before sending it.
- When the cost will pass what was said, stop and ask.
- Nothing paid for is deleted. Claude's answers are kept, named by their request
  (`work/claude/`); a folder is cleared only of what can be made again for free.

## A round

The owner reviews converted songs bar by bar against the originals and reports each
mistake; or asks for a comparison, which is done the same way.

1. **Start:** read the checklist below, and the open issues of the songs in hand against
   their current output.
2. **Trace** each mistake to where it arose: Audiveris's reading (the `.mxl` and `.omr` in
   `work/samples/<song>/work/`), Claude's answer (`work/claude/`), or a step after it; the
   run's `log.txt` says which steps ran and why others did not. Fix it there.
3. **Test:** `uv run pytest`; then every sample replayed (`eval/replay.py`, free) and every
   change in the outputs listed and explained. Runs that ask Claude or Audiveris are made
   only on the sample being fixed, with the owner's say on scope (see Money).
4. **Look at the printed page** beside the original for each kind of change.
5. **Files for the owner** go in `work/samples/<song>/`, regenerated after each fix; old ones
   move to `work/samples-before-step-<n>/`. Scratch work stays out of the project. Every
   run's files are named for what they hold (`<song> - pages 1-2`, `<song> - page 3, after
   pages 1-2`), and code and people pick a file by its name, never by which comes first.
6. **End:** write the round as a new section at the end of `docs/history.md`; bring
   `docs/design.md` and `docs/open-issues.md` up to date; write what the round taught as a
   principle in `docs/design.md` (a rule for next time, not a story), and change the
   checklist if it should; report what was not checked. All without being asked.

## Checklist

Before choosing what to fix:
- Is it one song's fault or a kind? Count it over all outputs; a rule that would change
  anything wrongly is replaced before it is written.
- Trace it to the step that made it, and score that step.
- Is the answer already known: a kept answer, the first page, the other reader?
- What else would explain it? Is a check asking for a wrong correction?
- Say what the sample is (notation program's PDF, drawn PDF, scan, photo, preview) before
  drawing on it.

Before paying:
- Everything free comes first: kept answers, replays, `--dry`.
- The cost said, the pages agreed, the deciding result set.
- What the request will show looked at, and what would be lost if it fails.

Before committing:
- Every sample replayed, every change listed and each explained; what was skipped counted.
- The printed page looked at, beside the original, for each kind of change.
- A failure in the new step leaves everything else as it was; nothing is dropped in silence.

After a round:
- Figures added up; what was not checked said.
- The open issues of each song compared read against its output; stale ones removed.
- An unseen page tried, and a page from the middle of a song when a step takes something
  from the first page.

## Commands

- `uv run pytest`
- `uv run --env-file .env python -X utf8 eval/samples.py --inputs samples/pages-1-2 [name ...]`
  (asks Claude: paid)
- `uv run python -X utf8 eval/replay.py LABEL --inputs samples/pages-1-2 [name ...]` (free;
  set `ANTHROPIC_BASE_URL` to an unused local port and unset the key to be sure); with
  `--send` and `uv run --env-file .env`, it sends only the requests that changed (paid)
- `uv run --env-file .env python -X utf8 eval/later.py [--dry] [name ...]` (a later page
  after the earlier ones)
- `uvx ruff check --select F,E4,E7,E9 <files>`

More in `docs/design.md`, "Testing".
