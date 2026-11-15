# Design

How ReadableMusic works now, and why. [history.md](history.md) tells how it got here,
round by round; [open-issues.md](open-issues.md) lists what is still wrong;
[deployment.md](deployment.md) covers the server.

## Scope

Decisions by the project owner:

- **Input:** a cappella scores only, as PDFs exported from notation software or as scans
  and phone photos (PDF or images, several pages). Voices on staves of their own or two to
  a staff. Printed music first; handwriting is read where Claude can read it. Percussion
  staves are dropped.
- **Output:** MusicXML and a PDF in one standard, readable form, whatever the original
  looked like: a standard header (title, subtitle, music, words, arrangement), standard
  voice names (Soprano ... Bass, abbreviated S ... B after the first system), lines of 3 or
  4 measures, page numbers, and footnotes for the rest (singers' names from the original,
  notes, copyright). It does not imitate the original's layout.
- **Text:** English lyrics first, Hebrew script too; no niqqud (vowel points are dropped).
  Credits are always looked for on the page and carried into the output. Chord symbols
  (G, D7 above the staff) are kept: from the PDF text on notation-software PDFs, from
  Claude on scans.
- **Correction** happens in the browser, without installing anything; reading lyrics can
  be rough ("quick and dirty") because the correction step follows.
- **Free and open:** the code is public on GitHub under AGPL-3.0 (Audiveris's license),
  managed with uv. The site runs on Railway Hobby; Claude's reading is paid by the key's
  owner and runs only with an access code.

## A conversion, step by step

`pipeline.transcribe` runs these in order; the web app and the command line both call it.

1. **Pages** (`pages.py`). PDF pages are rendered with pypdfium2 at a DPI that puts about
   24 pixels between staff lines, the spacing Audiveris reads best (20 to 30). Images are
   turned upright by their EXIF tag and scaled to the same spacing, one scale for all pages,
   taken from the page with the most staff evidence. Pages stay under Audiveris's
   20-megapixel limit.
2. **Text first** (`pagetext.py`, `ocr.py`). Before recognition, the text on the page is
   sorted: credits for the header, rights and notes for footnotes, furniture (page numbers,
   running titles) to drop, short text just above the first staff as a direction, and
   everything else as music. A notation program's PDF has the text as text; a scan's lines
   above and below the music are read with Tesseract (English, then Hebrew for lines read
   poorly). A PDF whose fonts lost letters (Hebrew final letters) has its credits repaired
   from the page image.
3. **Margins whitened** (`pages.py`). Titles, headers and footers outside the music, and
   the credits and furniture found in step 2, are whitened so that Audiveris does not read
   them as lyrics. Text that belongs to the music is spared.
4. **Recognition** (`audiveris.py`). Audiveris 5.11 in batch mode reads all pages as one
   book (so time signatures and part names carry over), with Tesseract told the resolution
   (else it misses lyric lines) and short staves kept. Where it fails on a page without
   staves, it runs again without such pages. Each system's clef is written where Audiveris
   read the notes under one but wrote none.
5. **What the PDF says for sure** (`pdf.py`, notation-software PDFs only). The PDF's text
   replaces the OCR'd lyrics and words, with whole words; music-font characters correct
   or add accidentals; flat curves add ties, also across system and page breaks. Audiveris
   then exports the corrected project again.
6. **Claude checks the first page** (`vision.py`, with a key). It reads the first system's
   clefs, the key and time signatures, the credits and footnotes, and how legible the page
   is. Where it disagrees with the score, the notes are read again under what it saw
   (`reread.py`). About 5 cents.
7. **The check before paying more** (web app; `--check` on the command line). A scan or
   photo stops, with the reasons and the cost of going on, where its staff lines are under
   7 pixels apart, where Audiveris's reading is too poor to correct, or where Claude finds
   the page poor. The user uploads a better image or reads it anyway.
8. **Claude reads the systems of a scan** (with a key). Each system, cut from the page and
   turned level, goes to Claude with Audiveris's reading as text, one line per voice
   (`reader.py`, about 7 cents a system); where that reading is too poor to be a draft,
   Claude reads the systems alone and names the staves of all systems at once
   (`fresh.py`, about 8 cents a system). Its answer is checked against Audiveris's before
   it replaces it: see "Claude's reading" below. On notation-software PDFs, chord symbols
   come from the PDF text instead (`chords.py`).
9. **Putting the score together.** Audiveris makes a part for every staff it names
   differently; `parts.py` joins them into one part per voice, matching systems that show
   every staff by position and the others by name, clef and pitch, then gives the parts
   standard voice names. `clefs.py` rereads short runs of measures in a misread clef.
   `tidy.py` cleans the lyrics (ligatures, niqqud, words left open, lines of marks read as
   words) and drops Audiveris's own chord symbols and long directions. The header,
   footnotes, directions and chord symbols are written in.
10. **Last touches** (`staves.py`, `engrave.py`). Accidentals are printed where notation's
    rules ask for them, and lines are broken where each comes nearest to 60% full at
    Verovio's natural spacing, preferring to start at a rehearsal mark. The MusicXML holds
    these breaks, so the editor, the PDF and the download agree.
11. **PDF** (`engrave.py`). Verovio lays out A4 pages with 5 mm staves; svglib and
    reportlab write a vector PDF with the David Libre font (Latin and Hebrew), Hebrew put
    in display order with python-bidi, footnotes and page numbers drawn in a bottom margin.

## Claude's reading

Claude (`claude-opus-5-5`, through `claude.py`) runs only with `ANTHROPIC_API_KEY`, and on
the server only for jobs with the access code. Every step that asks it can fail without
harm: the score then stays as Audiveris read it.

- Its answers come back as JSON in a fixed form. A system's reading uses a compact text
  format (`G4+B4 2~ [hamb'|march-], r 4t`), the same one Audiveris's draft is written in.
- A measure replaces Audiveris's only where all its voices add up; a voice that does not
  add up to the time signature is shown to Claude for a second look.
- A measure that adds up to two bars, with an event at the barline, becomes two (a
  barline Audiveris missed).
- Where Claude's note or chord is a step from Audiveris's on the staff, the reading that
  clashes less with the other voices wins; where they clash as much, a lone note on a
  staff of one voice takes Audiveris's pitch, which measures heads against the lines that
  Claude judges by eye.
- On a staff two parts share, a lone note among chords is one both sing and gets a second
  stem. Syllables stay in their voice; words printed in both systems' images go with the
  lower one.
- Claude's readings differ from run to run, and higher effort read handwriting worse at
  more cost (round 8).

## The web app

`readablemusic-web` (`web/`: FastAPI and plain HTML and JavaScript, no build step):

- **Upload:** a PDF or images, or photos taken with the phone's camera, one per page; an
  access code for Claude's reading. 50 MB and 30 pages at most, 10 jobs an hour from one
  address, 5 waiting at once.
- **Job page:** the steps done and the one running, with why it runs; a stop for a poor
  image, with the choice to upload another or read it anyway; a failure with the choice to
  try again.
- **Editor** (`editor.js`, Verovio in the browser, the same layout as the PDF): click a
  note to edit its syllables, one field per verse, `Tab` to the next note; retype a whole
  line of lyrics as text; edit the title, credits and part names; choose each part's clef,
  the key and the time, which reads the notes again on the server (`reread.py`); spread the
  voices over more staves or gather them onto fewer (`staves.py`); save, which engraves a
  new PDF. Downloads: MusicXML and PDF.
- Each job runs in its own process, one at a time, and is deleted after 24 hours.

## Modules

| Module | What it does |
|---|---|
| `pipeline.py` | the steps above, in order |
| `cli.py` | `readablemusic INPUT... -o OUT [--check]` |
| `progress.py` | `Step`, what a conversion is doing and why, for the job page |
| `pages.py` | input files as page images, staff spacing, the music's band, whitening |
| `pagetext.py` | sorting the page's text before recognition; the header and footnotes |
| `ocr.py` | Tesseract for the text around the music of scans |
| `audiveris.py` | running Audiveris; reading and writing its project and `.mxl` files |
| `pdf.py` | a notation program's PDF: its characters, and corrections from its text and drawing |
| `chords.py` | chord symbols from the PDF text, or from Claude |
| `vision.py` | Claude's check of the first page |
| `reader.py` | Claude's reading of each system, with Audiveris's as a draft |
| `fresh.py` | Claude's reading of each system without a draft |
| `claude.py` | what those three share: model, images, answers, cost |
| `parts.py` | one part per voice; standard voice names |
| `clefs.py` | short runs of measures in a misread clef |
| `tidy.py` | cleaning lyrics; dropping chord symbols and long directions Audiveris read |
| `reread.py` | notes read again under another clef, key or time |
| `staves.py` | voices spread over more staves or gathered onto fewer; printed accidentals |
| `musicxml.py` | MusicXML helpers for ElementTree |
| `engrave.py` | line breaks, and the PDF with Verovio |
| `web/` | the web app |

`parts.py`, `clefs.py`, `tidy.py`, the directions of `pagetext.py` and `chords.add_chords`
work on music21's reading of Audiveris's export; the other steps edit the MusicXML with
ElementTree or as text.

## Testing

- `uv run pytest`: unit tests for every module, on small built scores and pages; the web
  app's tests replace recognition with a tiny score.
- `uv run python eval/samples.py [name ...]`: the pipeline on the files in `samples/raw`
  (not in git), into `work/samples/<name>/`, where the user reads the results. Delete a
  sample's PDF there to run it again.
- `uv run python eval/replay.py LABEL [name ...]`: the pipeline again on the Audiveris
  results saved in `work/samples`, without Audiveris or Claude, into `work/replay/LABEL`.
  Two labels compared with `diff -r` show whether a change to the code changes any output.
- `uv run python eval/build_set.py 6` then `uv run python eval/run.py`: six Bach chorales
  from music21 with known answers, rendered as four staves, as two shared staves, and as
  bad scans; scores notes (F1) and lyrics. Last measured in round 5 (notes/lyrics: satb
  98.9/89.6, shared 98.0/95.5, bad 91.6/86.6).
- `scripts/`: `fetch_tools.py` (Audiveris and OCR data for Windows), `try_server.sh` and
  `measure_docker.sh` (a running server or a container), `compare_scores.py` (two
  MusicXML results of one score).

## Decisions and lessons

Each task starts with a short research step that questions the tool or approach first
chosen; the first plan's choices were hypotheses. What was chosen, and what was dropped:

- **Audiveris** for recognition: the only free engine that reads whole multi-staff pages
  with lyrics into MusicXML (homr, SMT and LEGATO read simpler music). It is reliable on
  clean pages and weak on poor scans, handwriting, and two voices on a staff.
- **Rendering pages ourselves**, not letting Audiveris read PDFs: one route for PDFs and
  scans, and the DPI chosen per document. More DPI than about 24 pixels a staff space did
  not help.
- **The PDF's own text and drawing** over recognition wherever a notation program made the
  PDF: lyrics, words, part names, credits, accidentals, ties and chord symbols.
- **Text first, standard output:** separating the text from the music before recognition
  stopped titles and copyright lines from becoming lyrics, and a standard form made every
  score read the same.
- **Verovio** for engraving, not MuseScore: lighter on a server, and the same engine draws
  the score in the browser, keeping MusicXML note ids in its SVG for clicks.
- **Edits on the MusicXML in the browser**, sent back whole, instead of lists of edits
  applied with music21: less code and no lossy round trip.
- **Claude** where Audiveris is weakest (clefs and keys of the first system, credits, the
  notes and words of scans and handwriting), always checked against Audiveris's reading
  and never required.
- **Dropped:** evening out the light of a photo (it made Audiveris fail and changed no
  notes); Audiveris's own chord symbols (few and often wrong); a stop based on pixel counts
  alone (a sharp photo of handwriting reads worse than a blurred print scan); higher
  effort for Claude on handwriting.
- **Hosting:** Railway Hobby, billed by use, with a $10 hard limit; see
  [deployment.md](deployment.md).

## How work is done

- The user reviews a converted song bar by bar against the original and reports each
  mistake. Each is traced to Audiveris's raw reading (the `.mxl` and `.omr` in
  `work/samples/<song>/work/`) or to a later step, and fixed where it arises; only that
  sample is run and regenerated, and each automatic correction is checked against the
  original around it.
- Files for the user go in `work/samples/<song>/`; scratch work stays elsewhere.
- Each round is written up as a new section at the end of [history.md](history.md), and
  this file and [open-issues.md](open-issues.md) are brought up to date with it.
- A push to `master` redeploys the site and loses running jobs, so pushes wait until
  nobody is converting.
