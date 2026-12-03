# Design

How ReadableMusic works now, and why. [history.md](history.md) tells how it got here,
round by round; [open-issues.md](open-issues.md) lists what is still wrong;
[deployment.md](deployment.md) covers the server; `CLAUDE.md` says how work on it is done.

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
  Claude on scans. Words printed above the systems as lines of verse, one line for each
  verse, as some hymn sheets print them, go under the melody's notes as verses 1, 2, ...
  (2026-11-16); Claude places the syllables, which may need correcting.
- **Correction** happens in the browser, without installing anything; reading lyrics can
  be rough ("quick and dirty") because the correction step follows.
- **Free and open:** the code is public on GitHub under AGPL-3.0 (Audiveris's license),
  managed with uv. The site runs on Railway Hobby; Claude's reading is paid by the key's
  owner and runs for every account whose mark allows it, which is all of them unless the
  owner turns one off.
- **Accounts and kept songs** (steps 26 and 27): a Google account, 10 pages a day, every
  upload and correction kept; see "The web app". **Songs uploaded in parts** (2026-12-03):
  planned, step by step; see "Planned: accounts, kept songs and parts" below.

## A conversion, step by step

`pipeline.transcribe` runs these in order; the web app and the command line both call it.

1. **Pages** (`pages.py`). PDF pages are rendered with pypdfium2 at a DPI that puts about
   24 pixels between staff lines, the spacing Audiveris reads best (20 to 30). Images are
   turned upright by their EXIF tag and scaled to the same spacing, one scale for all pages,
   taken from the page with the most staff evidence. Pages stay under Audiveris's
   20-megapixel limit. Pages without any staff lines stop here, with a message that says
   so. A picture enlarged twice or more (a screenshot pasted into a
   document, a scan at about 100 DPI) has its thin lines firmed (`firm_lines`): a line that
   fell between two rows of pixels comes out pale and twice as thick, and Audiveris drops a
   staff with such a line. Each short run of ink across a line (staff lines, ledger lines and
   ties along the rows, barlines and stems down the columns) becomes a black run holding as
   much ink; noteheads, dots, letters and accidentals are left as they are.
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
5. **Claude counts the systems** (`structure.py`, with a key). While Audiveris reads,
   Claude counts each page's systems, their staves and their measures, about 2½ cents a
   page. Where Audiveris found fewer, the page is changed where a change is known to help,
   the book is read again, and the second reading is kept if it agrees better with the
   count on some page and worse on none:
   - a staff missing: its lines are firmed as in step 1 (on white paper only);
   - measures missing, where barlines are drawn only in the gaps between the staves
     (Renaissance style): those lines are drawn through the staves too.
   A barline that Audiveris found but put inside a measure (it missed the time signature)
   is left to Claude's reading of the system (step 9). Each difference goes to the log.
6. **What the PDF says for sure** (`pdf.py`, notation-software PDFs only). The PDF's text
   replaces the OCR'd lyrics and words, with whole words, and adds as lyrics the words
   under a staff that Audiveris did not detect at all, each on the chord above it;
   music-font characters correct or add accidentals; flat curves add ties, also across
   system and page breaks, and slurs, and a slur of Audiveris's on no curve is removed.
   Audiveris then exports the corrected project again.
7. **Claude checks the first page** (`vision.py`, with a key). It reads the first system's
   clefs, the key and time signatures, the credits and footnotes, whether the words are
   printed above the systems as lines of verse, and how legible the page is. Where it
   disagrees with the score, the notes are read again under what it saw (`reread.py`).
   About 5 cents. Where a later system of the page shows staves the first hides (a solo
   that enters later, voices over a piano's opening), the start of that system is asked
   about in a request of its own, its clefs and labels, which go to those staves: about 2
   cents, and only for such a page.
8. **The check before paying more** (web app; `--check` on the command line). A scan or
   photo stops, with the reasons and the cost of going on, where its staff lines are under
   7 pixels apart (without Claude only, which reads pages of 4.4), where Audiveris's reading
   is too poor to correct, or where Claude finds
   the page poor. The user uploads a better image or reads it anyway.
9. **Claude reads the systems of a scan** (with a key). Each system, cut from the page and
   turned level, goes to Claude with Audiveris's reading as text, one line per voice
   (`reader.py`, about 7 cents a system), and Claude writes it out again with its hairpins,
   which take the place of Audiveris's; a chord whose notes are not all tied writes "~"
   after each tied pitch ("G4+B4~ 2"). Where that reading is too poor to be a draft,
   Claude reads the systems alone and names the staves of all systems at once
   (`fresh.py`, about 8 cents a system). Its answer is checked against Audiveris's before
   it replaces it: see "Claude's reading" below. A part Audiveris writes on two staves (a
   melody over chords, braced) is read as one part a staff (`musicxml.one_staff_parts`).
   Where the words are lines of verse above the systems, each system is cut from below the
   system above, and Claude puts line *k* under the melody as verse *k*. On
   notation-software PDFs, chord symbols come from the PDF text instead (`chords.py`), and
   Claude reads only the systems with a measure whose notes on some staff do not add up to
   the time signature (Fair Phyllis, bar 9: the alto's C missed), those with the most such
   measures first, for at most 20 cents a song (`reader.CAP`); every such system is read
   once before any second look, and the systems left at the cap are logged. Only
   those measures take its notes, in Audiveris's octaves (it can miss the 8 under a tenor's
   clef, which step 7 puts right in the whole part later); their words, the PDF's syllables
   (where Claude sings as many), endings and repeat signs stay. Last, the notes where
   Claude's reading and the draft have other pitches, and ties over a barline that both may
   have missed, are cut from the page, one staff of a measure each, and shown to Claude
   enlarged, all in one request (`disputes.py`, about 1 cent a place).
10. **Putting the score together.** Audiveris makes a part for every staff it names
    differently; `parts.py` joins them into one part per voice, matching systems that show
    every staff by position and the others by name, clef and pitch, then gives the parts
    standard voice names. `clefs.py` rereads short runs of measures in a misread clef.
    `tidy.py` cleans the lyrics (ligatures, niqqud, words left open, lines of marks read as
    words) and drops Audiveris's own chord symbols and its long directions. The header,
    footnotes, directions and chord symbols are written in. A first measure shorter than the
    bar, a pickup, is numbered 0, as printed scores number it (`parts.number_pickup`).
11. **Last touches** (`staves.py`, `engrave.py`). Accidentals are printed where notation's
    rules ask for them, and lines are broken where each comes nearest to 60% full at
    Verovio's natural spacing, preferring to start at a rehearsal mark. The MusicXML holds
    these breaks, so the PDF, the download and the editor on a wide screen agree; a
    narrower screen has lines of its own (see "The web app").
12. **PDF** (`engrave.py`). Verovio lays out A4 pages with 5 mm staves; svglib and
    reportlab write a vector PDF with the David Libre font (Latin and Hebrew), Hebrew put
    in display order with python-bidi, footnotes and page numbers drawn in a bottom margin.
    The note of a tempo mark ("♩ = 100"), in Verovio's music font, which reportlab lacks,
    is drawn from Verovio's outline of it.

## Claude's reading

Claude (`claude-opus-5-5`, through `claude.py`) runs only with `ANTHROPIC_API_KEY`, and on
the server for the jobs of accounts whose mark allows it (all, unless the owner turns one
off). Every step that asks it can fail without harm: the score then stays as Audiveris read
it. So when the key's monthly cap is reached, conversions go on without Claude.

- Its answers come back as JSON in a fixed form. A system's reading uses a compact text
  format (`G4+B4 2~ [hamb'|march-], r 4t`), the same one Audiveris's draft is written in
  (`notation.py`).
- A measure replaces Audiveris's only where all its voices add up; a voice that does not
  add up to the time signature is shown to Claude for a second look.
- Where nearly every note on a letter, all over a system, has an accidental that neither
  the key signature nor the draft gives it, Claude has misread the key, or Audiveris a new
  one: the system gets a second look too, and Claude's word then stands (`reader.off_key`).
- Where Claude's notes and the draft's surely correspond and differ in pitch, neither is
  taken for right: Claude sees the staff of that measure enlarged and says which of two
  readings it shows, A or B, not knowing which is its own (`disputes.py`); where neither is,
  it writes the notes it sees, which are taken where they are as many notes and differ from
  both. Where the two readings' rhythms part (the draft's C in triplets beside Claude's B in
  eighths), the notes of each of Claude's voices are matched in order with the draft's, a
  step or two apart, and a pair of other pitches is asked about the same way (step 23). The
  same is asked
  where a note with an accidental the key lacks ends a measure and the next begins on its
  line or space without one: a tie may be missed; where it is, a slur Claude read on the
  same curve is dropped. A note tied to one before it keeps that note's alteration, and is
  never asked about, as its accidental is not printed.
- Two short measures, the last of a system and the first of the next, that are a bar
  together on every staff are one bar, which the break cuts in two; they are no mistake, and
  are joined (`reader.broken`, `mend`).
- A measure that adds up to two bars, with an event at the barline, becomes two (a
  barline Audiveris missed). A whole bar that Claude wrote as a measure of its own, with a
  number the draft lacks, is put after the one before, and so parted again
  (`reader.join_extra`); one that cannot be is left out, and the log says so.
- Where Claude's note or chord is a step from Audiveris's on the staff, the reading that
  clashes less with the other voices wins; where they clash as much, a lone note on a
  staff of one voice takes Audiveris's pitch, which measures heads against the lines that
  Claude judges by eye. Only notes that are surely the same are compared, and a tied note
  keeps Claude's pitch, as Audiveris reads a head with a tie under it a step low.
- On a staff two parts share, a lone note among chords is one both sing and gets a second
  stem. Syllables stay in their voice; words printed in both systems' images go with the
  lower one.
- Claude's readings differ from run to run, and higher effort read handwriting worse at
  more cost (round 8).
- Its count of a page's measures is a check, not an answer: on Fair Phyllis it miscounted
  one system of 16. So a second reading by Audiveris is kept for agreeing better with the
  count, not for matching it.

## The web app

`readablemusic-web` (`web/`: FastAPI and plain HTML and JavaScript, no build step):

- **Accounts** (step 27, `accounts.py`): uploading needs signing in with a Google account
  whose email Google has verified, through Google's own page and back (Authlib; no Google
  script on the site's pages). A signed cookie keeps the account's number, for 30 days
  after the last visit; its key is made on the first start and kept on the volume. A SQLite file there,
  `accounts.db`, holds each account (Google's number for it, email, name, the day it joined,
  whether Claude reads for it, its pages a day) and each job it started (when, its pages,
  the first file's name, the day its pages count on).
  - **10 pages a day** for each account, unless the owner gives it another number. A day
    runs from midnight to midnight in Israel; pages count when a conversion is accepted, and
    an upload that would pass the day's number is refused, saying how many are left. A
    failure gives them back, but where the pages hold no music; trying again counts them
    again. A page stopped as poor stays counted, and reading it anyway does not count it
    twice. Also 10 jobs an hour from one address and 5 waiting at once, as before.
  - A job opens only for the account that started it (`job_dir`, which every route calls);
    others are told there is no such job. Jobs from before accounts belong to no one and
    open by their address, as they did.
  - **My songs** (`/songs`) lists the account's conversions, newest first, named by the
    score's title as last saved, else by the file uploaded.
  - `readablemusic-accounts` is the owner's command: list the accounts, turn Claude off or
    on for one, give one another number of pages a day, delete one. Deleting removes the
    person (name, email, Google's number) and the count of their pages; their songs stay,
    linked to no one, and open for no one.
- **Upload:** a PDF or images, or photos taken with the phone's camera, one per page. 50 MB
  and 30 pages at most. The page says that what is uploaded and corrected is kept, and that
  the results are under My songs.
- **Job page:** the steps done and the one running, with why it runs; a stop for a poor
  image, with the choice to upload another or read it anyway; a failure with the choice to
  try again.
- **Editor** (`editor.js`, Verovio in the browser). On a screen about 850 pixels wide or more it
  shows the PDF's page and lines, scaled to the screen. On a narrower one (a phone, a tablet
  held upright) the page is as wide as the screen, at 28% of Verovio's natural size (staves
  20 pixels high, lyrics 14); Verovio breaks its lines, with more room between words, and
  the credits are centred one under another (step 25). The edit box stays inside the
  screen, and only a change of width lays the score out again. Click a
  note to edit its syllables, one field per verse, `Tab` to the next note; retype a whole
  line of lyrics as text; edit the title, credits and part names; choose each part's clef,
  the key and the time, which reads the notes again on the server (`reread.py`); spread the
  voices over more staves or gather them onto fewer (`staves.py`); save, which engraves a
  new PDF. Downloads: MusicXML and PDF, named after the title as last saved ("All My
  Loving.pdf", `score` without one); a download with changes not yet saved saves them
  first, since the files are made on the server (step 24).
- Each job runs in its own process, one at a time.
- **Everything is kept** (step 26), on a Railway volume, so that users' corrections show
  where the conversion misses. A job's folder holds:
  - `input/`, the upload as sent;
  - `work/`, the run: its logs, Audiveris's reading (`.omr`, `.mxl`) and Claude's answers
    (`claude/`); not the page images (`.tif`), which the upload makes again for free;
  - `converted.musicxml`, the conversion's own result, never changed;
  - `score.musicxml` and `score.pdf`, the score as last saved;
  - `versions/`, every score saved, numbered, with the time (`001 2026-12-03 11.13.01
    UTC.musicxml`);
  - `read anyway`, where the user chose to read pages the check found poor.
- **Restarts:** jobs waiting or running when the site stops (an update) are queued again
  when it starts, in the order they came, five at most (those beyond are marked failed,
  to try again); Claude's answers kept in the run are given again for the very same
  requests, so that nothing is paid twice. A job page open meanwhile says the site is
  restarting and waits.
- With less than 500 MB free, uploads are turned away. The upload page says what is kept
  and why, and links to a privacy page (`/privacy`): what is kept of an account and its
  songs, who sees them, Google's part and Claude's, the one cookie, deleting an account.

## Planned: accounts, kept songs and parts (2026-12-03)

Decided by the owner, item by item, and built one step at a time. As each step is built,
its part moves into the sections above. Built: step 26, everything kept, and step 27,
accounts (see "The web app").

- **Accounts, later:** converting more for a payment that covers costs (not for profit),
  and an admin page for the owner.
- **Songs in parts:**
  - each conversion is a song with a title the user gives, and its pages may be uploaded
    in parts;
  - a later part is converted with what the song's earlier parts showed, as the user last
    saved them: the time signature, part names, credits, the clefs where the staves are
    the same, whether the PDF is a notation program's, and the bar numbers (what
    `eval/later.py` does for tests);
  - it is joined to the end of the song, staff by staff, matched by name where the staves
    differ;
  - the user sees, edits and downloads only the whole song; replacing a part replaces its
    measures, and the edits made in them.
- **What the site says** (step 26 put up the upload page's words and a first privacy page;
  each later step adds its part to them):
  - that uploads and corrections are kept and used to improve the conversion, with no
    opting out;
  - that uploaders must have the right to copy what they upload;
  - a privacy page: what is kept and why, who sees it (the user and the owner), where
    (Railway, with a copy on Cloudflare), and the contact for questions, removal requests
    and deleting an account: amitrappel@gmail.com.
- **Deleting:** an account is deleted with the owner's command (step 27); a single song is
  not deleted, for now.
- **Storage:**
  - a Railway volume holds the files and a small SQLite database beside them: under $1 a
    month up to Hobby's 5 GB, about 5,000 pages at about 1 MB a page;
  - a nightly copy to Cloudflare R2 (free up to 10 GB) survives anything that happens to
    Railway;
  - dropped: R2 alone, where every file is copied up and down and the database needs a
    home of its own.

The steps, each proposed in detail before it is built:

| Step | What |
|---|---|
| 26 | Keep everything on a Railway volume; restart stopped jobs; the upload page says what is kept and why; a first privacy page (built) |
| 27 | Google sign-in and "My songs"; 10 pages a day; the access code goes; the command that deletes an account (built) |
| 28 | The nightly copy to Cloudflare R2, and a restore tried |
| 29 | Songs with titles; each job kept before then becomes a song of one part |
| 30 | A later part converted with what the earlier ones showed: `eval/later.py`'s facts become an input of the conversion, and `later.py` uses that same code |
| 31 | Parts joined into one song, in the editor and the downloads |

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
| `structure.py` | Claude's count of each page's systems, staves and measures; a page read again where Audiveris found fewer |
| `vision.py` | Claude's check of the first page |
| `reader.py` | Claude's reading of each system of a scan, and of the systems of a notation program's PDF whose measures do not add up, with Audiveris's as a draft, checked against Audiveris's |
| `notation.py` | the text notation Claude reads and writes a system in: Audiveris's reading written in it, and Claude's written back into the MusicXML |
| `fresh.py` | Claude's reading of each system without a draft |
| `disputes.py` | the notes where Claude's reading and the draft differ, shown to Claude enlarged |
| `claude.py` | what the steps that ask Claude share: model, images, answers, cost; each answer kept for the replay |
| `parts.py` | one part per voice; standard voice names |
| `clefs.py` | short runs of measures in a misread clef |
| `tidy.py` | cleaning lyrics; dropping chord symbols and long directions Audiveris read |
| `reread.py` | notes read again under another clef, key or time |
| `staves.py` | voices spread over more staves or gathered onto fewer; printed accidentals |
| `musicxml.py` | MusicXML helpers for ElementTree |
| `engrave.py` | line breaks, and the PDF with Verovio |
| `web/` | the web app |
| `accounts.py` | the web app's accounts, their jobs and pages a day, in SQLite; the owner's command `readablemusic-accounts` |

`parts.py`, `clefs.py`, `tidy.py`, the directions of `pagetext.py` and `chords.add_chords`
work on music21's reading of Audiveris's export; the other steps edit the MusicXML with
ElementTree or as text.

## Testing

- `uv run pytest`: unit tests for every module, on small built scores and pages; the web
  app's tests replace recognition with a tiny score.
- `uv run python eval/samples.py [--inputs DIR] [name ...]`: the pipeline on the files in
  `samples/raw` (not in git), into `work/samples/<name>/`, where the user reads the results.
  Delete a sample's PDF there to run it again. `--inputs samples/pages-1-2` takes the first
  two pages of each sample instead (`<sample> - pages 1-2.pdf`; a sample of one or two
  pages as it is), the set run with Claude on 2026-11-29; the runs before are in
  `work/samples-before-2026-11-29`.
- `uv run python eval/replay.py LABEL [--inputs DIR] [name ...]`: the pipeline again on the
  Audiveris results saved in `work/samples`, without Audiveris or Claude, into
  `work/replay/LABEL`. Two labels compared with `diff -r` show whether a change to the code
  changes any output. It takes each sample's reading named as its input in `--inputs`
  (`samples/raw` unless given), and never asks Claude. Every run keeps Claude's answers
  (`work/claude/`, named for what was asked and by a fingerprint of the request) and
  Audiveris's reading before Claude changed it
  (`work/<input> - audiveris.mxl`); from those, since 2026-11-29, the steps that ask Claude
  run again with the answers kept, so the steps after them are checked too, and a request
  the code now makes differently gets no answer, which shows. Older runs replay without
  Claude, from the `.mxl` as Claude left it. It does not run the check before paying more
  (step 8) nor Audiveris's second attempt without blank pages (step 4), which have unit
  tests of their own. With `--send` (and the key) it sends the requests the code now makes
  differently, only those, and keeps their answers beside the others: a change to what is
  asked costs what is new (2026-12-02).
- `uv run --env-file .env python eval/later.py [--dry] [name ...]`: a later page of a sample
  (`samples/page-3/<sample> - page 3.pdf`) as the run of its first pages left the song, into
  `work/samples/<sample> - page 3, after pages 1-2/`: the earlier run tells whether the PDF
  is a notation program's, gives its credits, Claude's reading of the first page in place
  of a new one (its clefs where this page's first system has the same staves), the last
  meter and the part names, and the bars go on from its last. The
  answers a run of the page alone kept are used again; `--dry` sends nothing and says which
  requests would be sent. The app does none of this: an upload is a song of its own (the
  owner's choice, 2026-12-02).
- `uv run python eval/build_set.py 6` then `uv run python eval/run.py`: six Bach chorales
  from music21 with known answers, rendered as four staves, as two shared staves, and as
  bad scans; scores notes (F1) and lyrics. Last measured in round 5 (notes/lyrics: satb
  98.9/89.6, shared 98.0/95.5, bad 91.6/86.6).
- **The site in a browser:** the pages are looked at in headless Edge (Playwright, run with
  `uv run --no-project --with playwright`), 1280 and 390 pixels wide, on a local server
  (`READABLEMUSIC_DATA` set to a scratch folder) whose job folders hold finished samples and
  hand-written `status.json` files for the other states: free, nothing converted (step 24).
- `scripts/`: `fetch_tools.py` (Audiveris and OCR data for Windows), `try_server.sh` and
  `measure_docker.sh` (a running server or a container), `signin_cookie.py` (a sign-in for
  a local server, without Google), `compare_scores.py` (two MusicXML results of one score).

## Choices

What was chosen, and what was dropped. Each was a hypothesis, and each task questions the
ones it touches (see `CLAUDE.md`).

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
- **On a phone, the score laid out for the screen** (step 25), not the PDF's page shrunk
  onto it (12% of its size, lyrics 6 pixels high). The editor's lines there differ from the
  PDF's, which nobody compares on a phone. Dropped: pinch-zoom and the page at a readable
  size scrolled sideways, which both make the reader pan along every line and back.
- **Claude** where Audiveris is weakest (clefs and keys of the first system, credits, the
  notes and words of scans and handwriting), always checked against Audiveris's reading
  and never required.
- **Both readers, not Claude alone** (measured 2026-12-01 on האדון הרופא, a clean printed
  scan; see history.md): Claude without Audiveris's draft got 86% of the notes right system
  by system and 91% page by page, with the draft 98%, Audiveris alone 83%. Claude's rhythms
  and words were nearly all right without the draft, its pitches a step off over whole
  staves; Audiveris measures pitches and misses rhythms, ties and words. So on scans with a
  key, work on Audiveris's rhythms and words is wasted, and its pitches are worth weighing
  against Claude's.
- **Claude and Audiveris in turn** (round 10, the owner's idea): Claude counts what
  Audiveris should find, and a page Audiveris read short is changed and read again, once.
  Audiveris reads the same image the same way every time, so each turn needs a change to
  the page that is known to help.
- **On a notation program's PDF, Claude reads only the measures that do not add up**, for at
  most 20 cents a song: cheap, and a measure that adds up is never looked at (see
  open-issues.md).
- **Dropped:** evening out the light of a photo (it made Audiveris fail and changed no
  notes); Audiveris's own chord symbols (few and often wrong); a stop based on pixel counts
  alone; higher effort for Claude on handwriting (it read worse, at more cost).
- **Hosting:** Railway Hobby, billed by use, with a $10 hard limit; see
  [deployment.md](deployment.md).

## Principles

What the rounds taught, as rules for the next. The round in brackets is where the story is
told in [history.md](history.md). The routine and checklist that apply them are in
`CLAUDE.md`.

### Finding faults

- **Structure first, then notes** (round 9). Count the bars before comparing notes: an
  output once lost 11 of 67 bars unnoticed. Structure is mended in Audiveris's reading,
  since Claude corrects only the systems and barlines Audiveris found; dots, accidentals and
  stray marks are better left to Claude.
- **Look at the printed page beside the original** (tidy-up, rounds 14 and 15). A run that
  ends without an error, or replays the same, is not a right score: a kept answer replays
  its mistakes, and marks right in the MusicXML came out as black boxes in print.
- **New pages teach more than known ones** (rounds 15 and 17). Every round tries a page not
  seen before; and where a step takes something from the first page (title, names, meter,
  bar numbers), a page from the middle too.
- **Say what a sample is before drawing on it** (round 14): a notation program's PDF, a
  drawn PDF, a scan, a photo, a preview. A clean reading of a drawn PDF proves nothing of
  scans.

### Finding the cause

- **Score each step, not only the result** (rounds 9 and 13). The original written down as
  text is an answer key that scores every step in a minute; with one, nine of a song's 22
  wrong notes turned out to be added by our own steps after Claude's answer. Where the
  other readings agree against the key, the key is looked at again (2026-12-01).
- **One song's fault or a kind?** (round 12). A gap seen in one song is looked for in all
  (one system's missing words were 1,538 syllables over 9 samples); a large count is drawn
  on the page before it is called noise.
- **A check must know the good reasons for what it finds** (rounds 10 and 15). A guard
  against noise drops real things too: list what it drops on every sample. A bar cut in two
  by a system break is short and right. What was dropped because nobody checked it is
  worth checking (round 12: Audiveris's slurs, mostly right).
- **A retry needs a known cause** (rounds 9 and 10). Reading a page again helps only where a
  change to it is known to help; the project file (`.omr`) shows that before a run is spent.
  Audiveris's reading flips with small changes to the image, so tuning the image against one
  page's notes chases noise.
- **Use what is already known before asking for more** (tidy-up, rounds 13 and 15): a kept
  answer, the first page, the other reader; and Claude's answer is held against what is
  already agreed (the key, settled three times). Where two readers differ, ask about the
  difference, showing both readings blind: Claude judged all 45 such places right, where
  rules for which reader to believe were right and wrong by turns.
- **Carry a fact only to what it describes** (rounds 15 and 17). Page 1's clefs belong to
  its first system's staves, not to page 3's; a mark that only tidies the output, given
  early, misleads a later step, so such changes go at the very end.

### Building

- **Never drop part of an answer in silence** (tidy-up). What is left out is logged; a
  failed paid request loses its own piece, not what was already paid for; a check says what
  it skipped.
- **A threshold belongs to the reader it was measured with** (round 15). When a step gets a
  new reader, measure its limits again.
- **Before moving code the replay does not run, write its test and run it on the old code**
  (tidy-up).
- **Size the page for the screen it is read on, and keep everything inside it** (step 25).
  A layout made for paper is kept for paper and for screens wide enough to show it at a
  readable size. On a phone, anything that runs past the screen's edge makes the browser
  zoom out and fire a resize: the edit box near the right edge did, and the redraw closed it.
- **What the site keeps outlives the site's process** (step 26). Data lives on a volume,
  not in the container; work a restart stops starts again from what it kept, paying for
  nothing twice; and the pages a user has open wait through the restart instead of taking
  the host's error for the end of their job.
- **Check who may open a thing where it is found** (step 27). Every route finds its job
  through `job_dir`, so the check of its owner went there, and no route can forget it; one
  that is turned away hears that there is no such job, not whose it is.

### Testing

- **Every rule on every sample before it is proposed** (rounds 11, 13 and 14). The replay
  of the kept readings shows in minutes what a rule changes, right and wrong; pick a paid
  test page by where the step will act.
- **Only a real run finds some bugs** (tidy-up): the replay starts from readings that once
  worked.
- **Test a safety net by taking away the fix it backs up** (round 10).
- **Look at the site as a newcomer meets it, at a phone's width too** (step 24). The
  server's tests pass while a panel runs off a phone's screen and a download leaves out the
  edits just made; only the pages in a browser show it.

### Paying

- **Stop before paying** (tidy-up): a check that can end a run comes before the first
  request that costs money.
- **Prove a saving before counting on it** (round 17), with a run that sends nothing; and
  set beforehand the result that decides (2026-12-01).
- **Ask for something new in a request of its own where it can be** (step 19). A change to a
  request that is sent for every system has every system read again, and Claude reads
  differently each run: the new readings of ten scans mended four known mistakes and made
  about as many new ones in songs read right before. The clefs of a staff the first system
  hides were asked apart, and nothing else changed.
- **Keep what was paid for** (tidy-up, round 17). Answers are kept by their request, which
  makes later checks free; a test tool that emptied its folder once deleted $0.56 of them.
- **Under a cap, read every case once before any twice** (round 11).
- **Judge a disputed note at full zoom** (round 11).

### Reporting

- **Add up the figures, and say what was not checked** (tidy-up).
- **Read a song's open issues against its output before reporting them** (round 16).
- **Say what a failure does only after reading where it is caught** (step 27). The proposal
  said that a used-up Claude key would fail every conversion; every step that asks Claude
  catches its errors, and the conversion goes on without it.
