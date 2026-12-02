# ReadableMusic

A free, open-source web app that turns sheet music for a cappella choir, a PDF from
notation software or a poor scan or phone photo, into a clean **MusicXML** file and a
**PDF** in one standard, readable form, with Hebrew and English lyrics and chord symbols.
The music is recognised by Audiveris; Claude, where a key is given, checks and rereads what
Audiveris reads poorly. Lyrics, titles, part names, clefs, keys and the number of staves
can be corrected in the browser before downloading.

Live at https://readablemusic-production.up.railway.app. Early development.

## Docs

- [docs/design.md](docs/design.md): what it does, how a conversion runs, and why.
- [docs/open-issues.md](docs/open-issues.md): what is still wrong.
- [docs/history.md](docs/history.md): every phase and round of work, oldest first.
- [docs/deployment.md](docs/deployment.md): the server on Railway and the Docker image.
- [CLAUDE.md](CLAUDE.md): how work on the project is done, the owner's rules and routine.

## Development

The project is managed with [uv](https://docs.astral.sh/uv/).

```
uv sync
uv run python scripts/fetch_tools.py      # Windows: Audiveris + OCR data into tools/
uv run readablemusic score.pdf -o out/    # writes out/score.musicxml and out/score.pdf
uv run readablemusic-web                  # web app at http://127.0.0.1:8000
uv run python eval/samples.py             # every file in samples/raw -> work/samples/
uv run pytest
```

With an Anthropic API key, Claude reads where Audiveris is weak; without one these steps
are skipped:

- it counts each page's systems, staves and measures while Audiveris reads, and a page
  Audiveris read short is read again (about 2½ cents a page; `structure.py`);
- it checks the first system's clefs, key and time and reads the credits (about 5 cents a
  score; `vision.py`), and the clefs of a later system that shows staves the first hides
  (about 2 cents, only for such a page);
- on scans it reads every system again, with Audiveris's reading as a draft, lyrics, chord
  symbols and hairpins included (about 7 cents a system; `reader.py`), or alone where Audiveris
  read too little (about 8 cents a system; `fresh.py`);
- where its reading of a system and Audiveris's have other notes, it looks at them enlarged
  (about 1 cent a place, nothing where they agree; `disputes.py`);
- on a notation program's PDF it reads again only the systems with measures that do not
  add up, for at most 20 cents a song (`reader.py`).

Put `ANTHROPIC_API_KEY=...` in a `.env` file, which git ignores, and add `--env-file .env`
after `uv run`.

## License

AGPL-3.0-or-later. See [LICENSE](LICENSE).
