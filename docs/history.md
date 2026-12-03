# History

What was built, tried and found, phase by phase and round by round, oldest first. Each
round started from the user's review of real samples. [design.md](design.md) describes the
result as it is now, and [open-issues.md](open-issues.md) what is still wrong.

Module names are as they were at the time. Since 2026-11-15, `textlayer.py` and
`symbols.py` are `pdf.py`; `scale.py` and `cleanup.py` are in `pages.py`; and `lyrics.py`
is in `tidy.py`. `credits.py` (round 2) became `pagetext.py` in round 3. There is no
round 4 write-up: `work/samples-round4` was the run kept for comparison before round 5.


## Phase 0 findings (2026-10-27)

### Samples

Five arrangements, 86 pages (`samples/raw/`, not in git). All are clean PDFs
exported from notation software, not scans. Large modern a cappella scores:
8-12 staves per system (solo, divided SATB, often two voices per staff), plus a
vocal percussion staff and chord symbols. Lyrics are English or transliterated
Hebrew in Latin letters. Most PDFs contain the lyrics as real text with
positions; some pages have them as outlines (no text).

Decisions after review:
- Inputs: both clean PDFs and real scans/photos.
- Lyrics: English (Latin script) first; Hebrew script later.
- Percussion staves and chord symbols: ignored.

### Engine research

Audiveris remains the choice. As of October 2026 it is the only free engine
that handles full multi-staff pages, writes MusicXML and reads lyrics. Neural
alternatives do not fit 10-staff vocal scores: homr (pitch and rhythm only, simple
music), SMT (piano, outputs **kern), LEGATO (outputs ABC; weights unclear).
Latest Audiveris is **5.11.0** (July 2026).

Setup notes:
- The Windows console MSI can be unpacked without installing:
  `msiexec /a <msi> /qn TARGETDIR=<dir>`; run `Audiveris/Audiveris.exe -batch -transcribe -export -output <dir> -- <image>`.
- No OCR languages are bundled in that package. Download `eng.traineddata` from
  `tesseract-ocr/tessdata` and set `TESSDATA_PREFIX` to its folder, otherwise
  lyrics are silently skipped.

### Results on clean pages (one page per sample)

- 20-70 s per page on this PC, depending on resolution.
- All systems, staves and measures found on all five pages. Full-measure rests correct.
- Stemmed notes, beams, 16ths and lyrics: mostly correct. Lyrics need fixing
  (OCR typos like `tlf`/`tif`, `D00n`/`Doon`; some syllables with extender lines missed).
- Hurricane: whole notes often read as rests. Not seen in the other samples.
- Part names from OCR are unreliable on later pages (`SI`, `82`, `BZ`); take them from page 1.
- Two-note chords on one staff: second note sometimes dropped.
- Staff spacing ("interline") matters most. Target **about 20-30 px**: 300 DPI gave
  13-17 px on the densest scores, and 450 DPI did not improve results further.

### Results on synthetic bad scans

Pages were degraded to 200 DPI, skewed 1.8°, given a shadow, grain, specks,
blur and JPEG compression, then compared with the clean-page result.

| Page | Interline | Notes matching clean result |
|---|---|---|
| נועדת לי p4, as is | 14 px | 61-98% per part |
| נועדת לי p4, upscaled 2x | 28 px | 84-100% per part |
| Michtav p2, as is | 11 px | collapses (wrong part count) |
| Michtav p2, upscaled 2x | 23 px | still collapses (15 parts instead of 9) |

Michtav has 1 px staff lines, which almost vanish after degrading. Upscaling alone
is not enough there; real cleanup (binarisation, line repair) is needed.

### Consequences for Phase 1

1. Two input routes:
   - **Clean PDF**: render at a DPI chosen so the interline is about 20-25 px, and take lyrics
     from the PDF text layer where present (exact, no OCR). OCR only for outlined pages.
   - **Scan/photo**: measure interline, upscale to target, then cleanup. Michtav-degraded
     is the benchmark page for cleanup work.
2. Evaluation needs ground truth. Exact MusicXML exported from the arrangers'
   notation files would be ideal; otherwise hand-corrected pages.
3. Lyrics correction in the browser stays essential: OCR lyrics are about 60-90% right.
4. Process the whole PDF as one Audiveris book, not page by page, so that time and key
   signatures and part names carry over.

## Phase 1 progress (2026-10-27)

### Pipeline (`uv run readablemusic INPUT... -o OUT`)

1. **Pages** (`pages.py`): PDFs rendered with pypdfium2 at a DPI chosen so staff lines
   are about 24 px apart; scans rescaled to the same target, with one scale per document
   taken from the page with the most staff evidence. Pages capped below Audiveris's
   20-megapixel limit. All pages go to Audiveris as one multi-page TIFF (one "book"), so
   time signatures and part names carry over.
2. **OMR** (`audiveris.py`): Audiveris 5.11.0 batch mode. `scripts/fetch_tools.py` puts
   Audiveris and the English OCR data in `tools/` on Windows.
3. **Part merge** (`parts.py`): Audiveris joins staves across systems only when their
   OCR'd names match exactly, so a 9-staff score came out as 46 parts. Each system's
   visible staves are now aligned, in order, to one list of voices with a fuzzy name match
   ("B l" = "Bl" = "B1", "Tenorl" = "T1", unnamed staves follow order). Percussion
   staves are dropped. Clef and key are restated only where they change.
4. **Lyrics clean-up** (`lyrics.py`): Unicode normalisation (OCR ligatures like "ﬁ")
   and niqqud removal.
5. **PDF** (`engrave.py`): Verovio lays out A4 pages with 5 mm staves, svglib/reportlab
   writes a vector PDF.

### Decisions taken after research

- Audiveris reads PDFs itself, but rendering ourselves lets one route serve PDFs and
  scans and lets us choose the DPI per document.
- Engraver: Verovio, not MuseScore. Lighter on a server, and the same engine runs in
  the browser for the correction screen. Verovio keeps MusicXML note ids in its SVG,
  so a clicked syllable can be traced to its note.
- Lyrics from the PDF text layer: postponed. OCR is already 90-99% on clean pages and the
  correction screen covers the rest.

### Evaluation (`eval/`)

Answer keys come from six Bach chorales bundled with music21, rendered with Verovio as
four staves, as two shared staves (S+A, T+B), and as synthetic bad scans.

| Variant | Notes F1 | Lyrics |
|---|---|---|
| Clean, 4 staves | 98.6% | 89.9% |
| Shared staves | 98.1% | 88.8% |
| Bad scans | 90.8% | 80.2% |

Lyric averages are pulled down by one piece (bwv104.6) whose verse numbering differs
between halves; the recognised text itself is good. Run with
`uv run python eval/build_set.py 6` then `uv run python eval/run.py`.

### Known issues

- Staff labels are not printed in the PDF; merged part names can be raw OCR (`T11`).
- Page header text is sometimes OCR'd as a text direction inside the music.
- Mostly empty, noisy scanned pages are still weak (bwv10.7 bad scan: 61% notes).
- Two-note chords on one staff sometimes lose a note.
- About 50 s per page on this PC.

## Phase 2 progress: web MVP (2026-10-27)

Run with `uv run readablemusic-web` and open http://127.0.0.1:8000.

### What it does

1. **Upload** (`/`): a PDF or page images. Limits: 50 MB, PDF and common image types.
2. **Wait** (`/jobs/<id>`): the page polls the job status. One conversion runs at a time.
   Results are deleted after 24 hours.
3. **Correct the lyrics** in the browser:
   - Click a note or syllable: a small box opens with one field per verse.
     `Tab`/`Shift+Tab` move to the next/previous note of the same voice, `Enter` closes,
     `Esc` cancels. A trailing `-` means the word continues on the next note.
     An empty field removes the syllable; typing under a note without one adds it.
   - "Edit a line as text": the lyrics of one part, voice and verse as plain text
     (`Hel-lo world`), for fast retyping. The syllable count must match the notes
     that already have lyrics, and a live counter shows it.
4. **Save**: the edited MusicXML goes to the server, which engraves a new PDF.
   The MusicXML and PDF downloads then include the corrections.

### Decisions taken after research

- **FastAPI + plain HTML/JS, no build step.** Verovio's browser build (6.3.0, the same
  version as the Python package) loads from jsDelivr as one script.
- **Edits happen in the browser, on the MusicXML itself.** The page parses the file with
  `DOMParser`, edits `<lyric>` elements, and sends the whole file back. This replaced
  the first idea (send edit lists, apply them with music21): less code, and no lossy
  round-trip. To map clicks to notes, the page numbers the `<note>` elements of the copy
  it renders (`n0`, `n1`, ...); Verovio keeps those ids in its SVG.
- **Job runner: one worker thread inside the server**, with status in a JSON file per job.
  Audiveris uses all cores, so running jobs one at a time loses nothing. A real queue
  (Redis/RQ) waits for the deployment phase.

### Fixed along the way

- Verovio sets its font path only in the thread that imports it, so engraving failed in
  worker threads. `engrave.py` now sets the path on each toolkit.

### Testing

- `tests/test_web.py`: upload, status, downloads, saving an edit, bad input, failed jobs
  (with recognition replaced by a tiny generated score).
- Checked by hand in Edge, driven by Playwright, on a 2-page chorale: click edit, `Tab`,
  line edit, save, and the saved MusicXML and new PDF.

### Known issues

- Part names are often the placeholder "Voice" when OCR missed the staff labels.
- The edit box can cover the staff below the clicked note.
- The line editor cannot add syllables that OCR missed; add those by clicking the note.
- No CAPTCHA yet. Size, page and rate limits came with hosting; see
  [deployment.md](deployment.md).

## Real samples, round 1 (2026-10-28)

17 PDFs in `samples/raw` (140 pages): 12 clean exports from notation software, 1 scan
with no text layer, several hymnal-style scans; 5 with Hebrew titles or lyrics.
Run with `uv run python eval/samples.py`; compare the output PDFs with the originals.

### Failures fixed

| Problem | Cause | Fix |
|---|---|---|
| Hebrew-named files failed in seconds | Audiveris's Windows launcher garbles non-ASCII paths; Verovio cannot open them either | Audiveris works on an ASCII copy in a temp folder; Verovio gets the text, not the path |
| Hurricane crashed after recognition | music21 re-notation on write trips over voice numbering | Write with `makeNotation=False`; Audiveris output is already notated |
| A lyrics-only page failed the whole book | Audiveris stops at a page without staves | On failure, retry without pages with almost no staff evidence (not before: noisy music pages look the same) |
| Audiveris hung for hours on one file | — | Time limit of 60 s + 180 s per page |
| Re-export failed on one PDF | Control character in the PDF text | Keep printable characters only; on failure keep the OCR'd lyrics |
| Off-by-one in binarisation | Otsu's threshold belongs to the dark class | `<=` instead of `<`; pure black-and-white pages were invisible before |

### Quality fixes

- **Titles, headers and footers** became lyrics or text directions (copyright lines
  as Bass lyrics). `cleanup.py` now whitens the page above the first and below the last
  staff line, beyond the first band of 3 empty interlines, capped at 6 interlines above
  and 10 below. Staff lines are found column by column (five lines one interline apart),
  so skewed scans and black banners do not mislead it, and pages with too few matches
  are left alone.
- **Chord symbols and long text directions** are removed (`tidy.py`), including chord
  names read as plain text.
- **Lyrics from the PDF text layer** (`textlayer.py`): Audiveris keeps each syllable's
  box in its project file; the PDF characters inside that box replace the OCR'd value,
  then the project is re-exported (5 s). Music-font characters (some programs draw
  notes as text) are ignored. Clean English PDFs were already about 95% right
  (Lida Rose: 19 of 457 syllables changed, e.g. `A11` -> `All`, `'10..` -> `no.`); a
  Hebrew PDF got 353 of its syllables replaced by real Hebrew.
- **Hebrew in the PDF**: bundled David Libre (OFL), which has Latin and Hebrew letters;
  purely Hebrew text is reversed for reportlab, which draws left to right.

The answer-key evaluation did not regress (clean 98.9% notes / 89.8% lyrics,
shared staves 98.0% / 88.7%, bad scans 91.9% / 82.0%).

### Still open

- **Hebrew lyrics need Hebrew OCR in Audiveris.** With the English model, Audiveris
  splits Hebrew lyrics wrongly (items spanning several syllables, syllables a note off);
  the text layer fixes the letters but not the split.
- Fair Phyllis draws barlines between the staves only (Renaissance style); Audiveris
  finds 12 of about 40 measures.
- Irish Blessing: some lyric lines are not detected as text at all.
- Garbage text directions remain where symbols are OCR'd as text (`UL LL u u`).
- Part names are often the placeholder "Voice".

## Real samples, round 2 (2026-11-01)

Driven by feedback on "Mamma Mia 2.0": five voices came out as twelve parts, and the
credits (composer, arranger, ...) were lost.

### Parts

The first system names the singers (Shani, Yael, Salit, Guy, Doron) and the later ones
the voices (S, Mezzo, A, T, B). Audiveris joins staves of different systems only when
their names match, and it misread some names ("hdezzo", "13"), so it made 19 parts;
our merge, which matched names, still left 12.

- Systems that show as many staves as the fullest system are now matched **by position**,
  whatever their names. Names only place the staves of systems with hidden staves, matched
  against every name a voice has had so far.
- The name on the first system becomes the part name and the most common other name the
  abbreviation, which engravers print on the later systems: `Shani` / `S`.
- In PDFs with text, the part names come from the text layer too (`hdezzo` -> `Mezzo`).
  Audiveris exports names from its book-level part list, so that is renamed as well.

Other samples gained full names with abbreviations (`Tenor 1` / `T1`), and האדון הרופא,
which shows 3 staves in every system, now has 3 parts instead of 4.

### Credits

The page is blanked above the music before recognition, so credits are read from the PDF
text layer (`credits.py`): runs of text above the first staff of page 1 are classified by
their label (Music by, Words, arr., מילים, לחן, עיבוד, ...), the largest centred line is the
title, other centred lines are subtitles, an unlabeled name on the right is the composer.
Just above the first staff only labeled lines count, since tempo marks and section names
sit there. Copyright lines anywhere below the first staff go to `<rights>`.

They are written as MusicXML data (`work-title`, `creator`, `rights`) and as `credit`
lines, which Verovio prints in the page header (title in bold, enlarged). Text directions
or lyrics that repeat a credit (running titles on later pages) or a copyright are removed.

Scans have no text layer and get no credits yet: that needs Tesseract, which we do not
ship (Audiveris bundles it inside Java).

### Lyrics

- In PDFs with text, a lyric syllable with no text under it is a symbol read as text
  (double sharps as `x`) and is removed.
- Words that OCR left open (`pa...` marked as the start of a word) are closed; they were
  drawn as a row of hyphens up to the next syllable, sometimes measures later.
- Text drawn invisibly (the OCR layer scanners add) is no longer taken as the PDF's text;
  האדון הרופא had its lyrics "corrected" with that layer's OCR errors.

### Still open

- Lyrics a staff away: "tum" under Doron at the bottom of a system became directions above
  the next system's top staff.
- Syllables split differently from the PDF (`pa m-pa` for `pa oom-pa`).
- Credits for scans (Tesseract), and Hebrew PDFs with broken final letters (ם read as a
  control character).

## Text first, standard output (round 3, 2026-11-06)

Two decisions by the project owner: separating text from music is a preliminary step, and
the output does not imitate the original's layout but restructures every score into one
readable standard form.

### Text first

`pagetext.py` runs before recognition and sorts every line in a PDF's text layer:

| Group | What | Where it goes |
|---|---|---|
| Credits | title, subtitle, composer, lyricist, arranger, unlabeled names | standard header |
| Rights and notes | copyright, text under the music of page 1, `*` footnotes | footnotes on page 1 |
| Furniture | page numbers, dates, versions, catalogue numbers, running titles | dropped |
| Music | tempo marks, `Verse 2`, `cresc.`, lyrics | left on the page for recognition |

Text outside the music on later pages is furniture only if it repeats a credit or recurs
from page to page; otherwise it is music. Blanking the margins used to delete such text
(`Chorus 3`, `Bridge`), so it now spares those boxes, and whitens credits and furniture
inside the band it keeps ("Music by: ABBA", "©2011" right under a system).

Scans have no text layer: they still get only the geometric blanking, and no credits,
until Tesseract is added.

### Standard form

- **Header:** title (bold) and subtitles centred; `Music:`, `Words and music:` and
  `Arrangement:` on the right; `Words:` and unlabeled names on the left.
- **Part names:** standard voice names only (Soprano, Mezzo-soprano, Alto, Tenor, Baritone,
  Bass), numbered when a type occurs twice, abbreviated after the first system (S, Mz, A,
  T, Bar, B). Roles such as Lead and Solo stay. A part with no voice type anywhere gets
  one from its clef and range (a guess), and a staff holding two voices in at least a
  quarter of its measures is named for both (`Soprano, Alto`). Four staves with no names
  at all are S, A, T, B from the top, and a lone unnamed staff is just `Voice`. Names on
  two lines (`Tenor` over `Lead`) come from the PDF text, since Audiveris reads only the
  lower line. `Piano` is Audiveris's default for any braced pair, so it stays only on
  parts with chords of three or more notes.
- **Footnotes on page 1:** `Original part names: Soprano – Shani, ...`, notes, copyright.
  They are `miscellaneous-field` and `rights` in the MusicXML. Verovio cannot print them,
  so the PDF step draws them in a bottom margin, and the browser editor shows them under
  the score.
- **Page numbers:** drawn by the PDF step from page 2 on.
- **Mixed Hebrew and Latin text** is ordered with `python-bidi`, replacing the reversal of
  purely Hebrew text.

### Results

All 18 samples run. Note counts match round 2 on the 17 samples it covered, and the Bach
evaluation is unchanged (notes/lyrics: satb 98.9/89.8, shared 98.0/88.7, bad 91.9/82.0).
Lyric syllables mostly rise, for example +149 on You Will Be Found.

Part names were then checked against the originals and fixed by recomputing them from
saved recognition output, with one full run (Irish Blessing).

### Still open

- **Scans** have no credits and keep guessed names. Dr. Doolittle comes out as `Soprano,
  Alto`, `Soprano`, `Baritone` where the page says `S. A.`, `T.`, `B.`.
- **ניגע אל החלום:** its PDF loses final letters in the credits. (Its solo staff, on two
  systems only, used to push every voice down a part. Clef and pitch now align such
  systems when names say nothing.)
- **Somethin' Stupid:** the octave-treble clefs are read as plain treble, so the two
  voices are named Soprano and sound an octave high.
- **Michtav le-achi:** a solo staff with no label is a guessed `Tenor`.
- **אתה הצבת:** the handwritten treble clef is read as a bass clef in places, and the
  pitches there are wrong.

Unlabeled names in the header are now printed as they are, with no role: a name on the
right was assumed to be the composer, which gave `Music: Billy Strange` on Somethin' Stupid.

## OCR resolution, stray lyric lines, misread clefs (round 5, 2026-11-07)

### Changes

- **Credits on scans** are read with Tesseract (`tesserocr`, `eng` and `heb` data in
  `tools/tessdata`); letters a PDF's text layer loses are repaired the same way.
- **Title, credits and part names** can be edited in the browser ("Edit title and parts").
- **OCR resolution:** Audiveris now tells Tesseract the scans are 300 dpi. Left unset,
  Tesseract works as at 70 dpi and misses whole lyric lines (Irish Blessing: 24 of 62
  syllables).
- **Marks read as lyrics:** at that resolution fermatas come out as an `m` on a lyric line
  of their own, which pushed the real words to verse 2 in that system. A system's lyric
  line of at most two lone Latin letters is dropped and the verses renumbered from 1.
  A lone Hebrew letter is a sung syllable and stays.
- **Misread clefs:** a run of at most 12 measures in a clef other than its part's main
  one is reread under the main clef when that brings its notes at least 3 semitones
  nearer the rest of the part, or when it is an octave-up treble clef. Longer runs are
  real changes (Lida Rose's treble pages) and stay.

### Results

All 18 samples run; note counts are unchanged. Evaluation (notes/lyrics):

| Set | Round 3 | Round 5 |
|---|---|---|
| satb | 98.9 / 89.8 | 98.9 / 89.6 |
| shared | 98.0 / 88.7 | 98.0 / 95.5 |
| bad | 91.9 / 82.0 | 91.6 / 86.6 |

Clefs were reread in 13 stretches: All My Loving (5), Dr. Doolittle (6), נועדת לי (1),
אתה הצבת (1).

### Still open

- **A clef misread on every system** cannot be found this way, since there is nothing to
  compare with. Dr. Doolittle's tenor staff is read as treble (it is octave treble), and
  אתה הצבת's handwritten treble clef as bass, so the whole song is a 13th low. Its one
  system read as octave treble now follows the rest. Both need a clef choice per part in
  the browser, which the editor does not have yet.
- **Scans:** אתה הצבת has no credits, Siyahamba's footnote is a fragment, and Dr.
  Doolittle's title reads `Doglittle`.
- **Dr. Doolittle names:** `Soprano, Alto`, `Soprano`, `Baritone` where the page says
  `S. A.`, `T.`, `B.`; fixable in the browser.

### Next steps

1. **Clef per part in the browser.** Add a clef choice (treble, octave treble, bass, …) to
   each part row of the "Edit title and parts" panel. Changing it rereads the part's notes
   on the same staff positions, as `readablemusic.clefs.moved` does in Python. This fixes
   אתה הצבת (bass → treble) and Dr. Doolittle's tenor (treble → octave treble).
2. **Hosting.** The `hosting` branch's Dockerfile must fetch `heb.traineddata` (and
   `eng.traineddata`) into `tools/tessdata`, as `scripts/fetch_tools.py` does locally;
   without it credits on scans are not read. Merge `master` into `hosting` after that.
3. **Smaller fixes:** credits on אתה הצבת, Siyahamba's footnote fragment, the title
   `Doglittle`.
4. **Lyric coverage** below 75% of letters remains on Michtav, ניגע and Hurricane; measure
   again with this round's OCR resolution before choosing what to try.

### How this round was checked

- `uv run pytest -q` (43 tests).
- `uv run python eval/run.py`: the Bach evaluation above.
- `uv run python eval/samples.py [name ...]` into `work/samples` (delete a sample's PDF to
  rerun it). `work/samples-round4` holds the run before this round for comparison.
- The local server must be restarted to pick up pipeline changes.

## Hosting on Railway (2026-11-07)

The web app went live on Railway, built from the `hosting` branch, which was then merged
into `master`; Railway now deploys from `master`. The setup, the sizing and the limits
against abuse are in [deployment.md](deployment.md). After the merge with round 5, the
Docker image was compared with results on Windows:

- Irish Blessing matched `master` on Windows, except that the image kept the last lyric
  line ("hand. May God hold in the palm of His hand."), which Windows missed.
- Siyahamba matched an earlier Windows result exactly.
- ניגע אל החלום (3 pages) matched an earlier Windows result in notes, title and Hebrew
  credits (repaired from the page), with one more lyric syllable. `master` on Windows
  crashed on it (see "The server and the command line" in [open-issues.md](open-issues.md)).
  On Railway it took 110 s and matched the local image exactly.

The three samples together peaked at 1.5 GB.

## Bar-by-bar review: accidentals, ties and lyrics from the PDF drawing (round 6, 2026-11-08)

The user reads Fly Me to the Moon against the original from bar 1 and reports every
difference. Each one is traced to Audiveris's own reading (the `.mxl` in `work/`) or to a
later step, and fixed where it arises.

### Findings

| Bars | Mistake | Cause |
|---|---|---|
| 1 | `(swing)` missing | Audiveris did not read it, and page-text sorting left short text just above the first staff in the picture without keeping it |
| 7 alto | lyric `doo` missing | the sharp touches the lyric; OCR boxed `oo` and took it for a verse number, which is linked to no note |
| 7 alto | sharp missing | the same collision: Audiveris took the sharp into the text |
| 11–12 tenor | tie missing | a long flat tie along the top staff lines; Audiveris found no curve |
| 13–14 tenor | tie missing | the tie crosses a page break and is drawn in two halves; Audiveris found neither |

### Changes

- **Accidentals and ties from the PDF drawing** (`symbols.py`). Notation programs print
  accidentals as characters of a music font, with the origin at the height of the note,
  and draw ties as flat filled curves. Each accidental is matched to the notehead to its
  right at that height; a missing one is added to Audiveris's project and a misread one
  gets the printed shape. A curve whose ends land on two noteheads of one staff and pitch,
  with no notehead between, becomes a tie. Half a tie at the end of a staff is paired with
  the half at the start of the next system in the same part and pitch; on one page the
  halves are linked as Audiveris links them, across pages Audiveris joins them on export.
  The project is then exported again. Fonts read: Finale's Maestro and fonts laid out like
  it (`œ` notehead, `#` sharp), and SMuFL fonts (Leland, Finale Maestro).
- **Whole words from the text layer.** A syllable takes the letters next to it in the
  PDF's text order, so a letter that OCR lost to a touching symbol comes back (`iss` →
  `kiss`, `foun` → `found`); a space ends the word.
- **Words read as verse numbers.** Audiveris reads `o`, `oo`, `lo`, `l` and Hebrew `ו` as
  numbers and drops them from the lyrics. Where the text layer has letters there, the item
  becomes a syllable of the chord above it, unless that chord already has one in the line.
- **Directions above the staves.** Short text just above a page's first staff (at most 4
  words, not chord symbols) is whitened like the credits and printed above the measure
  under it, placed with the measure widths Audiveris exports. Text-layer PDFs only: on
  scans OCR there can be high notes.
- **Spacing** (user's request): staves 16 units apart instead of 12, systems 16 instead
  of 4, lyric word space 2.0 instead of 1.2. Fly Me to the Moon keeps 4 pages, with 4
  systems a page instead of 5.

- **Clef, key and time in the browser** (`reread.py`, "Clef, key and time" in the editor).
  A clef or key misread for a whole part spoils every note, and on a handwritten score
  Audiveris cannot be relied on for either (אתה הצבת: treble read as bass, 3 flats and 3/8
  not read). The user picks the clef of each one-staff part, the key and the time; the
  notes keep their staff places and are read again on the server, their alterations
  worked out from printed accidentals, earlier ones in the measure, ties and the key.

- **Claude checks the first system** (`vision.py`, only with `ANTHROPIC_API_KEY`). Claude
  Opus 5.5 gets the first page and, enlarged, the start of its first system, and returns
  each staff's clef, the key, the time and the credits as JSON. Where it differs from the
  recognised score, the score is read again as above: clefs when its staves match the
  score's one for one (percussion staves left out), key and time only when the score does
  not change them later. On scans its credits replace the OCR's.

  Measured on page 1 of all 18 samples before building it (no answer key: every
  difference checked by eye). On the whole page alone it found the 3 real mistakes and
  miscounted Mamma Mia's 6 sharps as 7; with the enlargement it made no mistake. About
  10,000 tokens in and 200 out: 4.5 cents a score.

  | Sample | Corrected |
  |---|---|
  | אתה הצבת | bass → treble, key 0 → 3 flats, no time → 3/8; title, subtitle, composer where OCR had none |
  | Fair Phyllis | tenor treble → treble-8 |
  | Dr. Doolittle | tenor treble → treble-8; credits `Dr. Doglittle`, `Lyrics & wmusic` → `Dr. Doolittle`, `Words and music` |
  | the other 15 | nothing: Claude agreed |

### Results

All 18 samples run. Every added accidental and tie was cropped from the original and
checked by eye; none was wrong.

| Sample | Accidentals | Ties | Syllables no longer verse numbers | Words completed |
|---|---|---|---|---|
| Fly Me to the Moon | 9 | 9 | 3 | 4 |
| Irish Blessing | 5 | 0 | 0 | 0 |
| Lida Rose | 10 | 0 | 2 | 0 |
| Hurricane | 0 | 15 | 47 | 9 |
| Mamma Mia | 0 | 3 | 10 | 0 |
| Michtav le-achi | 0 | 10 | 47 | 5 |
| Somethin' Stupid | 0 | 21 | 3 | 0 |
| VCT Radioactive | 0 | 1 | 23 | 0 |
| You Will Be Found | 0 | 44 | 12 | 17 |
| נועדת לי | 2 | 5 | 39 | 2 |
| ניגע אל החלום | 0 | 0 | 102 | 2 |
| Fair Phyllis | 0 | 0 | 18 | 4 |

Directions printed: `(swing)` (Fly Me to the Moon) and `Intro` (Irish Blessing). The
answer-key evaluation is unaffected: its pages are images, which have no text layer or
drawing to read.

### Still open

- **אתה הצבת (handwritten)** after choosing treble, 3 flats and 3/8 has the right pitches
  but: eighths whose flags were missed are quarters, so most bars are too long; some notes
  sit a step off (the C upbeat as D) and naturals are missed; the canon entry marks ②→
  and ③→ are read as notes; the hand-lettered lyrics are garbled; title and credits are
  missing (all but the rhythm can be fixed in the editor).

- **Part names on scans:** Dr. Doolittle's `T.` and `B.` are not read, so its parts are
  named from their range (tenor as Soprano, bass as Baritone). Claude returns the labels;
  they are not used yet.
- **Syllables Audiveris did not detect at all** are still missing, though the text layer
  has them (Fly Me to the Moon, alto bar 15: `me`).
- **Fonts not read:** MuseScore 2 (`MScore-20`, Somethin' Stupid) and LilyPond
  (`Emmentaler`, Fair Phyllis) use their own codes for accidentals; Ave verum corpus draws
  every symbol as a path. Their ties are read.
- **Slurs** are not added, only ties.
- **Fair Phyllis** draws barlines between the staves only; Audiveris finds 12 of about 40
  measures.

## Claude reads scans again; chord symbols (round 7, 2026-11-10)

The user read Siyahamba against the original. Siyahamba is a scan at 118 DPI (802 × 1249
pixels for the page): a staff space is about 6 pixels and the staff lines are thick and
blurred.

### Findings

| Bars | Mistake | Cause |
|---|---|---|
| all | chord symbols (G, D7, C) missing | dropped on purpose until now (scope decision of 27 Oct, reversed) |
| 0 | the alto's second D missing | Audiveris: the alto voice read as one quarter for two eighths |
| 1 | no tie; the second chord an A instead of G and B | Audiveris: tie missed, chord a step off with a note lost |
| 2 | no triplet in the upper staff, the tied D missing; the staves out of step | Audiveris: triplet bracket missed; in the lower staff an eighth read as a 16th |

None of them comes from our later steps, and the PDF has no text layer or drawing to
correct them from.

### Changes

- **Claude reads each system of a scan again** (`reader.py`). It gets the system cut from
  the page and Audiveris's reading as text, one line per voice (`G4+B4 2~, G4+B4 8, F#4+A4 8`),
  and writes the system out again in the same form, with its chord symbols. A measure whose
  voices all add up replaces Audiveris's; lyrics stay in their voice at their onset, and
  directions at theirs. Accidentals are printed where the key and the measure do not give
  them; rewritten measures are beamed by music21. Runs only on scans (the pipeline's
  `scanned`: no credits in the PDF's text) and with `ANTHROPIC_API_KEY`.
- **Chord symbols** (`chords.py`). Audiveris reads few (2 of 9 on the first system of נועדת
  לי) and misreads some, so its own stay dropped. On a notation program's PDF they come from
  the text above each system's top staff, placed on the measure and time slot of Audiveris's
  project under them; a score with chord names in fewer than a quarter of its measures has
  rehearsal letters (A, B, C in You Will Be Found), not chords. On scans they come from
  Claude. The PDF prints them as on the page, with b and # for the flat and sharp signs
  the text font lacks.
- **Chord names read as text with ♭ or ♯** are now dropped like the others (`B♭m7/A♭` was
  printed as a direction in נועדת לי).
- **Long credits beside the title** are wrapped (Claude's reading of Siyahamba's credits
  ran into the title).

### Results

Measured before building, on Siyahamba and two chorales with known answers ($0.82):

| Score | Audiveris | With Claude |
|---|---|---|
| Siyahamba | bars 0–2 wrong as reported; 3 of 14 chords | bars 0–2 right; 14 of 14 chords |
| BWV 101.7, shared staves, 118 DPI | 98.3% of notes | 100% |
| BWV 10.7, degraded scan | 61.1% | 64.3% |

BWV 10.7 stays low because Audiveris missed a barline (21 measures for 22), which shifts
every later measure; Claude keeps Audiveris's measures. Inside them it filled four empty
measures and removed invented notes. Lyrics were unchanged once they were kept in their
voice. A system costs about 5 cents; Siyahamba's page $0.21, plus $0.04 for the first-page
check.

Chords from the text: נועדת לי 139, matching the original on page 1 (B♭m, B♭m7/A♭, Gm7♭5,
G♭, F7 on the third beat). No other notation-software sample prints chord symbols.

### Second reading of Siyahamba

| Bars | Mistake | Cause |
|---|---|---|
| 2 | `V1` printed under the notes, `God,` missing | Audiveris's OCR: a lyric line of its own for a misread word |
| 3 | `ll D` and `c1` instead of the first and second endings | Audiveris's OCR of the brackets and chord names; its first ending was lost by `merge_parts`, which copied measures and not the part's brackets |
| all | a note both parts sing has one stem, not two | Claude wrote such measures as one voice of chords |
| 7, 8 | the alto's beamed eighths overlap the soprano's | music21's `makeBeams` also turns stems, and turned the alto's up |
| all | words missing, the footnote and `Tune:` read as lyrics | Audiveris's OCR |

Claude, asked separately, put the two stems of bar 2 on the wrong notes: at 118 DPI it
cannot see them. Audiveris had them, as a second voice.

Changes:

- **Claude reads the text too.** Each event carries its syllables, one slot per line of
  words under the staff (`D4 8 [Si-|We]`); the answer lists the other words printed in the
  music (dynamics become dynamics), the first and second endings and the repeat signs.
  In the measures Claude read these replace Audiveris's. Words that the images of two
  systems both show are printed once, with the lower system.
- **A lone note on a staff two parts share** (most of its notes chords on one stem) is
  written in both voices, which prints its second stem as on the page.
- Beams no longer turn stems; a tie over the barline ends on its pitch in whichever voice
  holds it, and a tie with nothing to end on is dropped (one drew a line over four bars).
- The second voice's triplet bracket is not printed over the first voice's.
- `merge_parts` keeps a first or second ending that every part has over the same
  measures. Audiveris's own, on notation-program PDFs, are in a part or two over measures
  far apart (Hurricane 15, Mamma Mia 27) and stay dropped. The last ending is left open.
- A word that goes on in another voice ends in a printed hyphen: Verovio draws hyphens
  only within a voice, and drew one to the end of the system (15 syllables in 5 samples).
- The first-page check reads the footnotes, which replace OCR's on scans; on a scan its
  clef and key corrections are made before Claude reads the systems, and `fix_clefs` then
  changes clef signs only. Claude's pitches are as printed: moving them under the corrected
  clef put `01 - אתה הצבת` two octaves high.

| Score | Lyrics before | Lyrics now |
|---|---|---|
| BWV 101.7, 118 DPI | 88.0% | 100% |
| BWV 10.7, degraded | 92.8% | 98.7% |

Notes stay at 100% and 64.3%. A system now costs about 7 cents ($1.07 for 17 systems).
Siyahamba matches the original in bars 0–11 but for the open questions below.

### אתה הצבת

A handwritten canon, scanned at 151 DPI. The PDF draws it at 288 DPI, and it is turned by
about one degree. The comparison was made bar by bar against the original, before the user's
review; bars are numbered as in the output, the pickup as 1. Audiveris reads it with the wrong clefs, a 3/8 eighth as a quarter, and lyrics
garbled; Claude's second reading (round 7) had most of it right.

| Bars | Mistake | Cause |
|---|---|---|
| 25 | the last system (one bar, centred) missing | Audiveris: a staff that short is no staff, and once kept, its indent starts a score of its own |
| 13–16, 25 | Audiveris's draft two octaves and a third high | Audiveris: no clef found on staff 4 (and 7), so it reads the notes as treble but writes no clef, and the bass clef before seems to go on |
| 12, 16, 20, 24 | notes a step high, at the right end of the systems | Claude judges notes against level lines; the staff lines rise by about a staff space over a system |
| 9, 10, 23 | single notes a step off (another run) | Claude: in every such case Audiveris had the head right |
| 21 | two bars as one measure | Audiveris: a barline missed |
| 1 | the C on a ledger line as D | the hand drew it close to the staff (Audiveris and Claude) |
| 11, 25 | a quarter for an eighth, an eighth for a sixteenth | Claude, in one run of two: the flags are faint or missing |
| all | slurs, fermatas missing; ①②③ as text or missing | slurs: never kept by `merge_parts`; the rest not asked for |

Changes:

- **Audiveris keeps short staves and does not start a new score at an indented system**
  (`LinesRetriever.minStaffLength=10`, `ProcessingSwitches.indentations=false`; for all
  inputs, not checked on the other samples).
- **The clef each system's notes were read in is written at its start** where Audiveris
  wrote none (`audiveris.header_clefs`, after every export). It changes a score only where
  a staff had no clef and the clef before was another.
- **Each system is turned level** before Claude sees it, by the slope of its staff lines in
  Audiveris's project.
- **Claude marks fermatas (`^`) and slurs (`(` `)`)** in its events; slurs are numbered
  over barlines and systems, and kept by `merge_parts` where Claude rewrote the measures
  (Audiveris's own slurs on notation programs' PDFs are still dropped). Circled numbers
  print as the number in a circle; syllables keep their accents (híz, jéw).
- **A measure that adds up to two bars**, with an event ending at the barline, becomes two.
- **Claude looks again** at a system where a voice does not add up to the time signature
  (the first and last measures may be short): one more request, which in the test fixed
  both measures it was asked about.
- **Audiveris's pitch is kept** for a lone note one step from Claude's lone note, on the
  staff (not on ledger lines), where the voice has as many events in both. Asked to look
  again at such a note, Claude kept its C for the D on the second line.

Result: all 25 measures as on the page but bar 6 (A natural for A flat) and a fermata in
bar 9 that belongs to the "(Finis 𝄐)" under it, which Claude puts on the system above
despite being told. Claude's readings differ from run to run; the second run had other
notes a step off, which the kept pitches mended. $0.30 for the 7 systems, one read twice.

### Layout and staves

Verovio put as many measures on a line as fit (14 of אתה הצבת) on margins of 3.5 mm. Now
the margins are 20 mm at the sides, 15 at top and bottom, and the lines are broken where
together they come nearest to each taking 60% of the line at Verovio's natural spacing
(`engrave.line_breaks`, written into the MusicXML, so the editor, the PDF and the download
agree). A first version put 4 measures on a line, or 3 where crowded: אתה הצבת's 3/8
measures then took 11% to 30% of a line, stretched to three to nine times their width; now
it has lines of 8, 8 and 9, האדון הרופא and Siyahamba 3 or 4. A line also tends to start at
a rehearsal mark or a canon's entry (①②③ of אתה הצבת, every 8 measures). In the editor, **Staves** spreads the voices over more staves or gathers them onto
fewer (`staves.py`): SATB on two staves is S A | T B, on three S | A | T B. Tried on
Siyahamba and האדון הרופא, the only samples here with several voices.

### האדון הרופא (page 1)

A clean scan, SATB on three staves (S A shared, T in the treble 8, B), with a lyrics page
after the music. Only page 1 was run, to save money: $0.68, then $0.49 after the clef fix.

| Bars | Mistake | Cause |
|---|---|---|
| all | the tenor an octave high on some systems and right on others, named Alto | Audiveris read the tenor's treble 8 as treble, two C clefs and a treble with an 8 above, and the bass as a treble 8va on systems 3 and 4; it made system 4's top staff a part of its own ("TI]"), so the first measure had four parts for three staves and Claude's first-page clefs (right: treble, treble-8, bass) were not used |
| 7 | the segno a box; the boxed A and B missing | the text font has no segno; tidy drops "A" and "B" as chord names |
| — | the bass named Baritone | its range; Audiveris read no part names |

Changes:

- **On a scan, Claude's first-system clefs go to every system** (`vision.system_clefs`):
  staves are matched by their place among those Audiveris shows in each system, and a part
  that is the same staff everywhere is read in that clef throughout.
- **Boxed letters are rehearsal marks, the segno and coda signs marks of their own**; the
  prompt now names them (the second run did not report the segno; not run again).
- **An unnamed lowest voice is the bass**, whatever its range.
- **Staves:** where two voices put on one staff sing other words at the same time, the
  lower's own go on lines below (the bass's "sha-ru" in bars 11–12).

### האדון הרופא, the user's reading of bars 1–11

| Bars | Mistake | Cause |
|---|---|---|
| 2, 4 | the alto's G flat and the bass's C flat without their flat on the second eighth | the flat was printed only before the tie into the bar, by Audiveris and in Claude's measures; the rule asks for it again on the next note |
| 4–5 | the alto's E flat and G natural as D natural and F | Claude, a step low; Audiveris had them, but its pitches were taken only for lone notes on a staff of one voice |
| 7 | no segno | Claude did not report it, before the prompt named it |
| 7–18 | flats printed on the tenor's and the bass's E, D, A and B flats | Audiveris missed the key signature of the tenor on system 2 and of the bass on systems 3 and 4; Claude's measures were given accidentals against that key |
| 8 | the tenor's last E flat as D, without its tie | Audiveris read the head a step low (a tie under it), and its pitch was taken |
| 11 | no diminuendo in the bass | Audiveris read it; `merge_parts` dropped it, as it did slurs |

Changes:

- **Accidentals are printed where notation's rules ask for them** (`staves.print_accidentals`,
  for every score and after Staves): a note tied over the barline keeps its alteration
  without one, but the notes after it in the measure do not.
- **On a scan, Claude's key holds throughout** where the parts change key apart from each
  other.
- **Audiveris's pitches a step from Claude's** are now weighed for chords and on staves of
  two voices, paired by onset: the reading that clashes less with the notes sounding then (a
  semitone, or a seventh or ninth that is one) wins; where they clash as much, a lone note on
  a staff of one voice takes Audiveris's pitch, as before. Bar 4: Claude's D clashed with
  the sopranos' and tenors' E flat; bar 8: Audiveris's D flat with the altos' C.
- **Hairpins are kept** where slurs are.

Tried without new questions, with Claude's answers from before; then system 2 was asked
again for the segno ($0.09), which also moved the mf of bar 10 onto bar 9's last rest, where
the page prints it.

### Still open

- **Barlines Audiveris missed** are not mended; Claude could split a measure that adds up to
  two.
- **`01 - אתה הצבת`:** bar 9's fermata (above). Run again on 2026-11-11 ($0.36): bar 6 is
  now right, but bars 10 and 12 have E flat for the first D of their sixteenths, where
  Audiveris's reading of the system (in bass clef, with chords) could not correct Claude.
  "Kanon" above the first staff is missing.
- **Claude reads differently each run.** Thinking, or two readings compared, may steady it,
  at two to three times the cost.
- No sample scan has lyrics in Hebrew script, so Claude's reading of them is untested.
- **האדון הרופא:** the diminuendo prints under the bass staff, not above it: music21 reads
  Audiveris's `placement="above"` on a wedge as below.
- **Memory:** the second reader loads the pages again for its crops; on the server, with a
  key, that doubles the pages held for a moment.

## Claude reads a phone photo itself (round 8, 2026-11-11)

נערה במשקפים, page 1: a phone photo (JPEG, 1338 × 1916 pixels, a staff space of about 14
pixels) of a handwritten arrangement, at a slight angle, its left edge with the part labels
cut off. Six staves on the first system, then two (treble and bass), with words in Hebrew
letters under both: the first sample with Hebrew lyrics.

### Audiveris alone

Audiveris found 11 of the 12 staves (not the bass staff of the last system) and the
measures of the first two systems, but only 61 of some 250 noteheads; the score was nearly
all rests, 14 measures for 21. Claude's reading of each system did not run: Audiveris's
score had 3 systems for the 4 on the page.

### Changes

- **Claude reads the systems itself** (`fresh.py`) where Audiveris's reading is too poor to
  correct: its systems are not those on the page, or it holds more rests than notes. Each
  system is cut from the full width of the page down to the next, so that it holds a staff
  Audiveris missed; Claude writes out its staves (label, clef, key, time) and its measures,
  numbered on from the system before, in the format of the draft reading. The score is
  built as Audiveris exports one, a part for each staff of each system, shown only in its
  own, and `merge_parts` gives the staves to voices.
- **Hebrew syllables** are copied in Hebrew letters, without vowel points, with "-" at the
  end where the word goes on, whichever side the hand drew it.

### Result ($0.35, plus $0.05 for the first-page check)

All 12 staves, with their clefs (the tenor's treble 8 included), and 21 measures, the
systems starting at measures 1, 5, 10 and 16 as numbered on the page; 104 syllables.

| Where | Mistake | Cause |
|---|---|---|
| from 5 | the lower staff given to the tenor, whose first system then went into bass clef | the labels are cut off; without them `merge_parts` matched the staves by range |
| title | "נערה ברושקניירים" | Claude's reading of the handwriting (another run: "נערה בחשקנורים") |
| 5–9 | some notes a step or two off; "אי" for "א-", "סח" for "עם" | Claude, on a staff space of 14 pixels |
| all | no hairpins | not asked for |

Not yet compared with the page bar by bar.

### A check before paying for Claude's reading

The web app now stops a scan or photo that looks too poor to read well before Claude reads
its systems, says why, and offers to upload a better image or to read it anyway; the
command line does so with `--check`. A run stopped keeps Claude's first-page reading, so
that reading it anyway does not pay for it twice. It stops where:

- an uploaded image has fewer than 7 pixels between staff lines, before Audiveris runs
  (the scans read well had 8 and more);
- Audiveris's reading is too poor to correct (`poor`), the case that sends the systems to
  Claude to read itself; or
- Claude, in its first-page check, finds the page "poor" ("clear", "partly" or "poor",
  with what in the image makes it hard).

Pixels alone do not tell the photo from the scans that were read well:

| Sample | Kind | Interline at its own size | Gray share of the ink | Read |
|---|---|---|---|---|
| אתה הצבת | scan, 151 dpi | 12.3 px | 0.42 | well |
| Siyahamba | scan, 118 dpi | 8.3 px | 0.59 | well |
| האדון הרופא | scan, 300 dpi | 17.3 px | 0.20 | well |
| נערה במשקפים | phone photo | 14.4 px | 0.60 | Audiveris little of it |

On נערה במשקפים the check stopped at $0.04: Audiveris read little, and Claude found the
page "partly" legible (part names cut off at the left edge, a slight angle); it put
reading it anyway at $0.32 (8 cents a system; $0.35 when it ran).

Evening out the light (dividing by the paper's brightness) left the notes as they were
and made Audiveris fail on the page, so there is no such step; pages are only scaled to an
interline of 24 pixels, as before.

### A sharper photo, and the user's corrections

A second photo, 3000 × 4000 pixels, with 29 pixels between staff lines: the check stopped it
again (Audiveris lost a system of the handwriting), Claude reading the page "partly".

| Report | Cause | Change |
|---|---|---|
| parts are S1 S2 A1 A2 T B; from bar 5 the lower staff went to the tenor | the edge cut the labels ("p1", "o2", "nor", "ss"); read one system at a time, Claude named them "" or now Alto 2, now Soprano 2 | Claude names the staves of all systems at once, from their left ends side by side (3 cents) |
| the tenor's clef is treble-8 | the bass staff, given to the tenor, gave it its clef | as above |
| no crescendo in bar 1, no diminuendo in bar 4 | Claude was not asked for hairpins; a start in the middle of a note, which music21 hangs on the next note, reversed one | hairpins are asked for, and start on the note sounding, or on the next measure's first where they start on a measure's last note and reach the barline |
| "דו" for "או" in bars 1–4; credits misread | the hand writes Hebrew in cursive | the prompts say so; the first-page check sees the top of the page enlarged, in two halves |
| many notes wrong from bar 5 | Claude's reading of the handwriting | none found (below) |

On 40 notes of bars 5–8 and 10–12 checked against the photo line by line, five readings of
systems 2 and 3 got 24 to 34 right, mostly a step or a third off, in other places each time.
Higher effort read worse (24) at more cost; the system cut in two enlarged halves (32) got
bars 5–8 right but not 10–11. The title now reads right; the composer's name, in small
cursive, is still missed or misread.


## Camera, access code, steps (2026-11-12 to 2026-11-14)

- **Photographing pages:** on a phone or tablet the upload page offers to photograph a
  page with the back camera, one photo for each page, listed in order with a preview and a
  way to remove it, together with any files chosen. A phone often stores a portrait photo
  on its side with a tag saying how to turn it, which the pages were read without; they
  are now turned upright first (`pages._load_image`).
- **Access code:** on Railway, without a key, every photo of handwriting was stopped as
  too poor, however sharp: Audiveris alone cannot read it. Where `READABLEMUSIC_CODE` is
  set, the key reads only the jobs of those who type the code on the upload page; a wrong
  code counts as a conversion. The stop message says that Claude reads only with the code.
  See [deployment.md](deployment.md).
- **Steps:** the job page lists the steps done and the one running, with why it runs now
  (Claude reading system 2 of 4 because recognition read little of the image), instead of
  a seconds counter (`progress.Step`). A failed job offers to try again or to upload other
  pages, and says whether Audiveris, memory or another error failed it; a job that is gone
  is a page, not JSON. On a narrow screen the editor's tools fold into a menu beside Save.

## Order in the project (2026-11-15)

No change to what the pipeline produces; the docs and the code were put in order.

- **Docs:** the phase and round write-ups were joined into this file. `PLAN.md`, which
  still listed the first plan's hypotheses, became [design.md](design.md), and every
  round's "Still open" list, checked against the code and the later rounds, became
  [open-issues.md](open-issues.md).
- **Modules joined:** `textlayer.py` and `symbols.py` (both correct Audiveris's project
  from a notation program's PDF, and always run together) into `pdf.py`; `scale.py` and
  `cleanup.py` into `pages.py`; `lyrics.py` into `tidy.py`. Their tests were joined the
  same way.
- **Code written once:** reading and writing Audiveris's files (its project's sheets, the
  `.mxl` it exports) had been written out in 8 modules and is now in `audiveris.py`; the
  MusicXML helpers that `reread.py`, `reader.py` and `staves.py` lent each other as
  private names are in `musicxml.py`; the model, images, answers and cost of the three
  steps that ask Claude are in `claude.py`. Two small changes came with it: a system's
  image over 3.5 MB is now sent as JPEG, as the first page's already was, and where Claude
  does not finish naming the staves, the log says why and the cost is counted.
- **Removed:** the `pymupdf` dev dependency, which nothing used, and the old runs and
  prototype scripts in `work/` (not in git).
- **Checked** by `uv run pytest` (122 tests) and by `eval/replay.py`, which ran the
  pipeline on the saved Audiveris results of all 19 samples before and after: every
  MusicXML file, PDF, Audiveris project and log came out the same.

## Agni Parthene: a picture at 100 DPI (round 9, 2026-11-16)

Agni Parthene is a Word document holding one picture a page, at 102 and 100 DPI, posterised
to 8 levels of gray: a staff space of about 10 pixels, enlarged 2.4 times for Audiveris. A
melody on a treble staff over held chords on a bass staff, braced, the barlines drawn
through both. Four lines of words stand above each system, one line of each of four verses,
not under the notes.

### Findings

Before the user's reading, the sample was run and compared with the original by eye.

| Bars | Mistake | Cause |
|---|---|---|
| 12–22 | missing; every later bar number 11 short | Audiveris found 3 of the 4 systems of page 1. In the picture the top line of each staff of system 2 fell between two rows of pixels; enlarged, it was a pale band twice as thick as the other lines, which Audiveris's binarisation made 7 to 8 pixels thick instead of 3 to 4, and dropped: a staff of four lines is no staff |
| all | each bar number one ahead of the original's | the pickup was numbered 1 |
| — | the 24 lines of words lost, but for two of them as footnotes, misread | the text between the systems goes to Audiveris, which drops it; only the lines above the first staff are read by OCR, and taken for notes |
| 3, 14, 34, 39, 47, 58 | staccato dots, a mordent, *p*, *pp* | letters, commas and accents of the words just above the staff read as symbols (as on 7 Nov) |
| — | Claude does not read the systems again | Audiveris writes the braced pair as one part on two staves, which `reader.read_again` leaves alone |

### Changes

- **Lines firmed in enlarged pictures** (`pages.firm_lines`). A picture enlarged twice or
  more (a PDF page that is a picture at under half the rendering DPI, or an uploaded image)
  has each short run of ink across a line replaced by a black run holding as much ink,
  centred where it was, with the fainter ink up to 0.15 interline on either side: every
  line comes out as thick as its ink, 1 to 3 pixels. Lines along the rows (ink that goes on
  for 2 interlines: staff lines, ledger lines, ties) are firmed first, then lines down the
  columns (3.1 interlines: barlines, stems). Each limit came from a failed try:
  - firming every short run of ink lost dots and halved stems that fell between two
    columns: only lines are firmed;
  - firming a run that a dot or a notehead touches swallowed the dot, and leaving the pale
    band of fainter ink beside a firmed line made stubs that Audiveris read as tenutos: the
    fainter ink goes with the line, up to the next ink;
  - firming only the staff lines left pale barlines, which Audiveris broke into dashes next
    to the black lines, losing 4 barlines: barlines and stems are firmed too;
  - firming every upright stroke of 2 interlines changed naturals: one was read as a sharp,
    one was missed. Measured in this picture, accidentals are 2.0 to 3.0 interlines tall and stems
    with their head 3.2 to 3.9, so 3.1.
- **The pickup is numbered 0** (`parts.number_pickup`), with `implicit="yes"`, as printed
  scores number it, after the directions are placed (they are placed by Audiveris's
  numbers).

### Result

All 4 systems of page 1 and 67 measures of 67, numbered as the original. Compared with the
original bar by bar:

| | 7 Nov (no change) | now |
|---|---|---|
| bars | 56 (12–22 missing) | 67 |
| melody bars wrong | 1 (bar 10) | 1 (bar 65: the quarter C missing) |
| bass bars wrong | 13 (a dotted half without its dot) | 16 (14 without the dot; a whole rest added in bar 14; a double dot in bar 58) |
| stray marks | 5 bars | 6 bars |

The same pictures read differently with each small change to the firming (page 2's first
bars, the naturals of bars 27 and 30), so these counts hold for this reading only.
Siyahamba, a scan at 118 DPI enlarged 3 times, is firmed too; it was not run again.

### Claude reads the braced pair, and the verses go under the notes

The user decided that the verses go under the notes as verses 1 to 4, and asked why the
app makes mistakes that are known. They were known from reading the original by eye, bar
by bar; the app has that step, Claude checking Audiveris's reading against each system's
image, but it did not run here. So:

- **A part on two staves is read as one part a staff** (`musicxml.one_staff_parts`):
  `reader.read_again` gave up on Audiveris's braced part. Each measure keeps its staff's
  notes, directions, clef and key, and the barlines and prints of both.
- **Verses above the systems.** The first-page check also says whether the words are
  printed above the systems as lines of verse (`vision.Reading.verses`). Then each system
  is cut from 4 interlines below the system above (from the top of its page for the first),
  and the prompt says to sing line *k* above it to the melody as verse *k*, holding a
  syllable over notes where the line has fewer, stressed syllables on strong beats where
  the tune leaves a choice. The first page's verse lines are no longer kept as footnotes.
- **Tempo marks:** Claude's "♩ = 100" is written as a metronome mark, not words; its note,
  in Verovio's music font, which reportlab lacks (a box, then a black square), is drawn in
  the PDF from Verovio's outline of the glyph.

Result ($0.67 for the 6 systems, $0.07 for the first page): all 67 measures of both parts
right, no stray marks; 23 of the 24 lines of verse word for word (`Uranion` for
`Uraníon`). The syllables are Claude's guess. The first run, without the hint on stress,
put each line's 23 syllables one a note from the start and left its last notes without;
the second holds syllables within the line and ends it on its last half note.

### Lessons

Recorded in [design.md](design.md), "Decisions and lessons": a mistake that can be seen
should be caught by the app; read the log of a run (`eval/samples.py` now keeps it);
structure from Audiveris, details from Claude; check the measure count first; write the
original down before tuning.

### Still open

- A line of verse that starts on a pickup at the end of the system above (system 2's
  `Par-thé-ne`, its stress on the downbeat, most likely on bar 11's last quarter) starts on
  its own system's first note: Claude reads one system at a time.
- Without a key, the verses are lost, the words just above the staff are read as symbols,
  and 14 dotted halves of the bass lose their dot.
- The melody, C4 to D5, is named Mezzo-soprano.

## Claude counts, Audiveris reads again (round 10, 2026-11-17)

The owner proposed a ping-pong between Claude and Audiveris. Until now the exchange went one
way: Audiveris read, Claude corrected the measures Audiveris had found, and nothing went
back to Audiveris, so a lost system or barline stayed lost (round 9's lesson: structure from
Audiveris, details from Claude). Two limits shaped the loop. Audiveris reads the same image
the same way every time, so a second reading needs a changed page. And Claude counts
differently from run to run, so "until they agree" could go on forever: there is one second
reading, kept only if it agrees better.

### What was built

`structure.py`. While Audiveris reads, Claude counts each page's systems, staves and
measures (one request a page, four at a time, in the background). Its count is compared
with Audiveris's project: staves per system, and stacks (measures) per system, with
"mid-barlines", barlines Audiveris found but put inside a merged measure. Where Audiveris
found fewer:

- **a staff missing:** the page's lines are firmed (`pages.firm_lines`, round 9), where the
  paper is white;
- **measures missing:** lines that run down at least half the gaps of a system, from one
  staff's bottom line to the next one's top line, and are not at Audiveris's barlines, are
  drawn through the staves. Lyrics, hyphens and stems fill a gap only in part.

The book is read again with the changed pages, and the second reading is kept if, against
the count, it is better on some page and worse on none (staves first, then measures). Every
difference goes to the log.

### Tests

Each case was chosen because its answer was known, and only the reading of the structure
was run (Claude's reading of the systems was left out of the second and third):

| Sample | Claude counts | Audiveris first | Changed | Audiveris again |
|---|---|---|---|---|
| Fair Phyllis (LilyPond PDF, barlines only between the staves) | 6+5+5+3, 4+4+7+8 | 2+2+1+2, 1+1+1+2 | 32 barlines drawn | 6+5+5+4, 4+4+8+8 |
| Agni Parthene, line firming switched off (as before round 9) | 4 systems on page 1 | 3 systems | page 1 firmed | 4 systems, 12+11+11+11 |
| BWV 10.7, degraded scan | 6+7+6 | 6+7+5, one mid-barline | nothing: the barline was found | — |

- **Fair Phyllis:** 43 measures of 43 in every part, where there were 14; the PDF in
  `work/samples/Fair Phyllis SATB/` reads measure by measure, with its repeat and first and
  second endings. Claude miscounted one system (3 for bars 17–20); Audiveris's 8 in the
  third system of page 2 counts a courtesy time signature after the last barline, which the
  export drops. 306 s, $0.05 for the count and $0.06 for the first-page check.
- **Agni Parthene:** 67 measures of 67 without the firming of round 9: the count found the
  lost system and the loop brought it back. Firming stays on for enlarged pictures, so that
  the system is not lost without a key.
- **BWV 10.7:** Audiveris found the barline between bars 14 and 15, missed the "C" time
  signature, merged the two bars, and dropped bar 14's fermata chord. Drawing the barline
  again would change nothing, so no second reading was spent; the log names the
  mid-barline.

Counting cost $0.045 to $0.055 for two pages and added no time, as it runs while Audiveris
reads; a second reading took about a minute a page.

### The owner's first reading of Fair Phyllis

| Bars | Mistake | Cause |
|---|---|---|
| 7, 8 (and 42, 43) | the first and second endings missing | Audiveris read them, over the soprano, where they are printed; `merge_parts` keeps only endings that every part has (round 6, against Audiveris's stray brackets) |
| 9 | the alto's C4 (`The`) missing, the bar a quarter short | Audiveris found no notehead there, before and after the second reading |

- **Endings:** a first ending over measures in a row that ends on a repeat sign, with a
  second from the next measure, is kept from any one part (`parts._paired`). On the saved
  readings of all samples this adds the real endings of Fair Phyllis, Ave verum corpus
  (43, 44), Mamma Mia (50, 51) and נועדת לי (4, 5), each checked in the original, and none
  of Audiveris's stray brackets (Hurricane, You Will Be Found, Michtav le-achi, fly me to
  the moon, All My Loving): those span measures far apart, or lack the repeat sign or the
  second ending.
- **The second ending is left open** on every score, as on scans Claude read since round 6
  (`reader.open_endings`); three of the four print it open, נועדת לי closed.
- Tested on page 1 only, at the owner's choice: `Fair Phyllis SATB - page 1.pdf` has the
  brackets over bars 7 and 8; alto bar 9 still lacks its C.

### Lessons

Recorded in [design.md](design.md), "Decisions and lessons": a second reading needs a known
cause; test a safety net by taking away the fix it backs up; a guard against noise drops
real things too, so list what it drops on every saved sample. And in "Claude's reading":
the count is a check, not an answer.

### Still open

- Fair Phyllis has not been read by the owner: its bars in 3 are read under 2/2 (the lone
  "3" is not read), and some rhythms are misread.
- The second reading reads the whole book, not only the pages changed, and knows two
  changes only.
- A mid-barline (BWV 10.7) is left to Claude's reading of a scan; on a notation program's
  PDF nothing mends it.

## Claude rereads the bars that do not add up on notation PDFs (round 11, 2026-11-18)

The owner found the alto's C missing in Fair Phyllis bar 9. Image processing would not
help: the page is drawn from the PDF, sharp and black on white, and Audiveris recorded no
notehead, stem or ledger line there. The bar is a quarter short, though, and on the saved
readings of the 13 notation-software samples 93 of 230 systems have such a bar (about 5
cents a page if each were read, from nothing on Mamma Mia to $1.33 on Michtav le-achi).
The owner set a cap of 20 cents a song.

### What was built

- `reader.unsure` finds the measures whose notes on some staff, as Audiveris read them,
  end before or after the time signature's measure; the first and last may be short.
- `read_again(printed=True)` sends Claude those systems, the most such measures first,
  each with a note of which measures do not add up, until the next would pass `reader.CAP`
  (reckoned at the costliest system so far, at least 8 cents). Every system is read once
  before any second look. The measures left are logged.
- `apply(only=...)` takes Claude's notes in those measures only. It reads them in
  Audiveris's octaves where most notes that pair off are an octave apart: Audiveris can
  miss the 8 under a tenor's clef, which the first-page check puts right later in the whole
  part, so Claude's sounding pitches would have been moved twice. The measure's words stay;
  Claude's syllables give way to the draft's (the PDF's) on each line where it sings as
  many; its endings, repeat signs and chord symbols are not taken. Slurs and the clef
  handling stay as for a notation PDF (`pipeline.whole`: only a scan read whole by Claude
  keeps Claude's slurs).

### Tests

5 new unit tests (144 in all): the measures found, the syllables kept, the octaves, only
the measures that do not add up rewritten, and the cap with the order of reading.

| Run (page 1 only, at the owner's choice) | Systems read | Cost of the step | Result |
|---|---|---|---|
| Lida Rose | none: every measure adds up | 0 | the step not tested; 11 cents for the count and the first-page check |
| Fair Phyllis | system 3 (bars 12–14), twice | $0.18 | bars 12–14 right in all four voices; bar 9 left at the cap |
| Irish Blessing (the whole song) | systems 2 and 3 (bars 4, 10), once each | $0.14 | both right: notes, voices and words as printed |

- **All My Loving** was asked for first, but it is a scan (no text in the PDF), where
  Claude reads every system already; the saved readings showed which notation PDFs have
  such bars on page 1, and the owner chose Irish Blessing.
- **Irish Blessing, bars 4 and 10** (printed 5 and 11; the pickup is printed as bar 1):
  in bar 4 Audiveris read the tenor's and the lead's two eighths as one sixteenth chord in
  the tenor, in bar 10 split the lead in two voices and gave the tenor a quarter for its
  dotted quarter. Claude's reading matches the original at five times the zoom; only those
  two staff measures changed.

- **Fair Phyllis, bars 12–14:** the soprano's dotted C crossing the barline (Mensurstrich)
  is now a quarter tied to an eighth, the alto's half-note F likewise, and the bass's
  "teraf" (the PDF's text, garbled) is "af-ter" again. At page size the soprano's "but"
  looked level with the alto's and Claude's a beat late; at ten times the zoom the
  soprano's rest is a whole rest, and Claude is right.
- **The order of reading:** Claude's first reading of bars 12–14 did not add up, and its
  second look used the money bar 9 needed. Second looks now wait until every system has
  had its first; not yet run on the page.

### Lessons

Recorded in [design.md](design.md), "Decisions and lessons": pick the test page by where
the step will act; under a cap, read every case once before reading any twice; judge a
disputed note at full zoom.

### Still open

- Fair Phyllis bar 9 not yet reread: page 1 again would show it, with the new order.
- The cap covers about two systems of Fair Phyllis's five; its bars in 3 (33–41) would be
  read under 2/2.
- The PDF's text can garble a word ("teraf"); Claude mends it only in the measures it reads.
- Irish Blessing's last system lacks the tenor and lead's words (before this round too).

## The PDF's words that Audiveris missed (round 12, 2026-11-29)

The owner's last open item of round 11: Irish Blessing's last system had no words under
the tenor and lead staff. Audiveris's project showed no text at all in that line (the
bass's high notes, a slur and a triplet's "3" reach into it), and "you" read as a *pp*,
which was printed. The step that takes the words from the PDF only corrected the words
Audiveris had found.

### What was built

- `pdf._add_lyrics`, run after the PDF's text corrects Audiveris's words: the PDF's
  characters are grouped into lines and words (a hyphen between two words makes them
  syllables of one; Hebrew keeps its letters in text order). A word that no text item of
  Audiveris covers, under a staff (above the next staff of its system, or under the last
  staff nearer to it than to the next system), becomes a lyric syllable on the chord above
  it: of the chords nearest it across, the lowest, as Audiveris links them (the lower
  voice of a shared staff). It joins the lyric line at its height, or, two or more such
  words, makes a new line. A dynamic read in its letters is removed.
- The log says how many syllables were added.

### Tests

4 new unit tests (147 in all): a new lyric line with its chords and syllabics and the *pp*
removed, a syllable joining Audiveris's line, a Hebrew word split by a hyphen.

The replay of the saved readings (no Audiveris, no Claude) showed the step adding words on
9 of 16 samples, 1,538 syllables in all; drawn on the pages, every one checked was a word
printed under its staff that the output had lacked.

| Song | Added | What was missing |
|---|---|---|
| Irish Blessing (a run with Claude, the whole song) | 11 | "hand. May God hold you in the palm of His hand." under the tenor and lead, bars 17–20; the stray *pp* gone |
| Fly Me to the Moon | 46 | the tenor's "true… In oth er words… I love", the alto's "toot toot dap doo da oh bop" |
| Hurricane | 216 | whole lines: "take it a-ll and leave the world be-hind" in both mezzos |
| Michtav le-achi | 689 | the vocal percussion ("drn", "jn", "dn", "j dt j g") of whole staves |
| נועדת לי, ניגע אל החלום | 181, 151 | syllables here and there, in Latin letters and in Hebrew |
| You Will Be Found, Radioactive, Mamma Mia, Somethin' Stupid | 144, 99, 8, 4 | scat syllables and words |

### Slurs

The owner then reported that slurs were still missing (Irish Blessing, bar 12). Audiveris
had read all four of that bar's slurs, and those of bars 8–9 and 18; `merge_parts` kept
slurs only for Claude's reading of a whole scan, and had dropped Audiveris's on notation
PDFs since phase 1 because nobody had checked them.

- Checked against the PDFs' drawing (flat filled curves) on the 12 notation PDFs: most of
  Audiveris's slurs lie on a curve; those on none were lyric hyphens (ניגע אל החלום),
  beam fragments in a percussion staff (Michtav le-achi) and other small marks. The curves
  with no slur or tie were mostly ties at system breaks or to notes Audiveris did not read.
- `pdf._fix_slurs` (in `fix_symbols`): on a page that draws curves, a curve from one chord
  of a staff to another that no slur or tie lies on becomes a slur, and a slur of
  Audiveris's on no curve at all is removed: 7 added and 24 removed on the saved readings.
  A page without curves (Irish Blessing) keeps Audiveris's slurs.
- `merge_parts` keeps slurs and hairpins on notation PDFs, and a copied slur keeps its
  side of the notes: Irish Blessing's slur over the top voice in bar 8 had come out under
  the lower one.

2 new unit tests (149 in all): a curve over three notes made a slur and a mark on no curve
removed; a slur keeping its side.

### Still open

- Irish Blessing bar 20: the long slur is read only at its end, and the tenor's whole
  note is missing.
- Words printed above a staff for its upper voice (Irish Blessing bar 20) are read as a
  direction and dropped.
- A word the PDF prints without a hyphen stays two words ("oth er"), and words it prints
  without spaces stay one ("Welcometothenew").
- Letters a font maps to control characters are lost (ניגע אל החלום: "זמ" for "זמן").

## Order in the project again (2026-11-29 to 2026-12-01)

Twelve rounds had left the code and the checks untidy. The owner asked for a review, then
took its points one at a time, each described and approved before it was done, with its
own commit on the branch `tidy-up`.

### The checks

- **The replay had skipped three samples** since round 10 (Fair Phyllis, Irish Blessing,
  Lida Rose): it took the first `.mxl` of a sample's work folder, there a run of page 1
  alone, found no input of that name and went on. The replays ran on 16 samples, not 19.
  It now takes the reading named as its input.
- **Claude's answers are kept** with each run (`work/claude/`), and Audiveris's reading
  before Claude changes it. The replay gives each request its kept answer, so the steps
  after Claude are checked too, at no cost; a request the code makes differently gets no
  answer, which shows. Irish Blessing, run with Claude ($0.23) and replayed, came out byte
  for byte the same.
- **The old outputs were set aside** (`work/samples-before-2026-11-29`), and the first two
  pages of every sample were run with Claude (`samples/pages-1-2`), the whole songs being
  too long a run.

### The run of pages 1-2 (2026-11-29, 37 minutes, $4.53)

Eleven of the 19 samples came out whole: 01 אתה הצבת, Agni Parthene, Ave verum corpus,
Siyahamba, Fair Phyllis, Fly Me to the Moon, Hurricane, Mamma Mia, Somethin' Stupid,
Radioactive and You Will Be Found. Lida Rose lacks only Claude's count. The other seven:

| Song | What is missing | Why |
|---|---|---|
| All My Loving | the whole output | crash: measures missing from a part |
| Irish Blessing | the first-page check, Claude's second reading | the network |
| Michtav le-achi | Claude's second reading | crash: percussion in the draft |
| האדון הרופא | Claude's reading of the systems | the credit ran out at system 7 |
| נועדת לי | all of Claude | the credit, and the percussion crash |
| ניגע אל החלום, נערה במשקפים | all of Claude | the credit |

### Bugs found and fixed

- **One request that failed lost every system** (found by the run): six systems of האדון
  הרופא, $0.58, were thrown away when the seventh found no credit. A failed request now
  loses its own system, and a page Claude did not count is logged with the reason.
- **Audiveris left measures out of one part** (the run; All My Loving, 13 measures for 15):
  every later step takes a measure by its place, and joining the parts crashed.
  `audiveris.complete_parts` writes a rest there.
- **A key written again counted as a key change** (the replay of that fix), so a key
  misread in one part stayed although Claude had read the right one.
- **A percussion staff's notes crashed Claude's draft** (the run): since round 11, no
  notation PDF with such a staff had its wrong measures read again.
- **A blank page failed the whole book**, also as one page among others. Where no page has
  any staff lines, the run now stops with a message that says so, before the paid count.
- **Hebrew credits ended the command line on Windows** where its output was redirected.

### The code

No change to what the pipeline produces:

- `audiveris.sheet_systems` reads a sheet's systems, staves and staff lines, which six
  modules had read with patterns of their own.
- `claude.available()` and `claude.client()` replace the key checks and clients written out
  in four modules and the pipeline; a pitch is spelled in one place.
- `notation.py` (529 lines), split out of `reader.py` (now 748), holds the text notation of
  Claude's reading both ways. Its 82 definitions and the reader's moved as they were.
- `pipeline.transcribe`, one function of 155 lines, calls a function for each step of
  [design.md](design.md), marked with the steps' numbers; a `Book` holds what they share.

### Tests

161 unit tests (149 before). The replay of the 19 samples was identical before and after
each change of the code's order, requests to Claude included. At the end it gives again 17
of the run's 18 MusicXML files (part ids and the date aside); the other, האדון הרופא, now
keeps the six systems that were paid for.

The replay does not run the stop before paying more, nor Audiveris's second attempt without
the pages that hold no staves. Each got a unit test, which the code before and after the
split of the pipeline passes.

### The eight songs again (2026-12-01, 22 minutes, $3.33)

Run with the code as it now is, after the credit was topped up: all eight came out whole, no
request failed, and the replay gives again the MusicXML of all 19 samples. The fixes met
real songs: All My Loving's two bars were written as rests and then read by Claude (4 parts,
17 bars, as counted), Michtav le-achi and נועדת לי had a system read again, and all ten
systems of האדון הרופא are Claude's. The outputs of the first run are in
`work/samples-incomplete-2026-11-29`.

Looked at beside the original, page 1 of All My Loving showed what no check had: Claude took
the key of two systems for five sharps and wrote every A as A♯; the tempo mark is dropped
for its five words; a bass bar is a third low. Only that page was compared.

### All My Loving's key and tempo (2026-12-01)

- `reader.off_key` finds a letter that Claude gives, nearly all over a system, an accidental
  that neither the key nor the draft has, and has Claude look again, as at measures that do
  not add up. It is not overruled, as Audiveris may have missed a new key. On the kept
  answers it spoke up in this song's two systems only.
- The limit of four words on directions holds for Audiveris's only (`tidy.mark_words`), and
  words before a metronome mark are words, the mark a mark: the text font has no "♩".
- 4 unit tests more (165). The replay of the 19 samples changed this song only.
- All My Loving run again ($0.68) and both pages compared with the original: Claude made the
  mistake in systems 4 and 5 this time, both were caught and put right, and the two sharps
  left there are printed; the tempo mark is there. But bar 10 was lost: Claude wrote it as a
  measure the draft does not have. The run before is in `work/samples-before-step-15`.

### A bar lost without a word (2026-12-01)

- Audiveris had missed a barline on All My Loving's page 2. Claude is asked to write both
  bars into the draft's measure, and the run before had done so; this time it wrote the
  second as measure 9, which the system's draft lacks, and `apply` passed over it in
  silence. Once in 68 kept answers. `reader.join_extra` puts such a measure where it was
  asked for, with its words, chords, endings and repeat signs, and `split` parts it again.
- 2 unit tests more (167). The replay of the 19 samples, from the kept answers, changed this
  song only: 17 bars, numbered as the original's boxes number them. The second tenor's bar 9
  came out right with it: Audiveris's pitches, weighed against Claude's by order across
  another rhythm, had moved two notes.

### Still open

- The mistakes seen in these runs are in [open-issues.md](open-issues.md).
- Redirected output has not been tried in PowerShell.

### On the site (2026-12-01)

Merged into `master` and pushed; Railway switched over about a minute later. A blank page was
stopped with the new message, and a page of 48 notes engraved for the check came back with
all of them, no access code given. The `hosting` branch was deleted from GitHub.

## Does Claude need Audiveris? (2026-12-01)

The owner asked whether the work on Audiveris's reading is worth it, as Claude can read the
notes itself. Measured on האדון הרופא, pages 1-2 (a clean printed scan, three staves, 41
bars, 799 notes): the same crops and the prompt of `fresh.py` without a draft, system by
system ($1.13), and each page whole in one request ($0.60); one run of each, at the effort
the app uses. With the draft the systems had cost $0.95.

| Reading | Notes | Pitches | Rhythms | Ties | Words |
|---|---|---|---|---|---|
| Audiveris, after clefs and key | 83.5% | 93.7% | 86.9% | 54.4% | 66.8% |
| Claude alone, a system at a time | 85.7% | 85.7% | 100% | 83.0% | 98.4% |
| Claude alone, a page at a time | 91.4% | 92.1% | 99.7% | 83.0% | 96.3% |
| Claude with Audiveris's draft | 98.4% | 98.4% | 100% | 95.2% | 100% |

A note is right with its pitch, onset and length. The answer key is Claude's reading with the
draft, corrected by eye against the page, so a mistake not seen counts as right for that
reading; every difference of the two readings without a draft was looked at, at full zoom
where both disagreed with the key (bars 14, 21, 39), and the key was right each time.
Alone, Claude read whole staves a step off (system 1: soprano and tenor F for E flat, bass A
flat for C). Found everywhere: the systems, staves and measures.

Agreed before the run: 98% and Claude alone would replace the draft on scans; under 96% the
draft pays. It pays. The answers and the scripts are in `work/experiments` (not in git).

Not measured: another song, another run, higher effort, handwriting (where Audiveris reads
next to nothing and Claude reads alone already).

## האדון הרופא, all 41 bars (round 13, from 2026-12-01)

Both pages compared with the original, every bar of every staff, before the owner's own
reading. Most of it is right. The mistakes:

| Bars | Mistake | Cause |
|---|---|---|
| 1 | no soprano, and no words | Claude listed staff 3 twice, the soprano as five voices of one note each; the last listing was kept, and a short voice in the first measure passes as a pickup |
| 2 | the alto's third and sixth eighths F and A flat for G flat and B flat | Audiveris's pitches taken by onset from a voice whose rhythm it misread (a triplet for three eighths) |
| 26–27 | the sopranos' and altos' ties over the system break missing | Audiveris has their staff in its first part in one system and its third in the next, and a tie that does not go on in its own part is dropped |
| 34 | the mf three beats before the bar | music21 writes an offset of 35,280, which Verovio reads as a 16-bit number |
| 23 | "D.S." after the barline | it stands over the second half of the last rest, and was put after it |
| 1–2, 3–4, 38–39 | ties of the alto and bass over the repeat barlines missing, and the flat of the first note after | Claude |
| 9 | the bass's C as A flat, twice | Claude; the draft had C |
| 35 | the alto's G as A flat, the tenors' D flat and F as C and E flat | Claude; the draft was right |
| 39–40 | the alto's E flat as E natural | Claude, the natural being the G's; the draft was right |
| 20 | "doo" without its hyphen | Claude |
| 11, 34 | hairpins missing | Audiveris read one; Claude is not asked for them with a draft |
| 17 | falls after the last notes | not supported |

### What was built (step 17: the first five)

- `reader.whole_voices`: each staff once in a measure, and a voice cut into three notes or
  more whole again; a measure whose voices do not last equally long gets a second look, the
  first and last included.
- `reader._pairs`: the draft's pitch is weighed by time only in a voice that has kept to
  Claude's rhythm until then, and by order only where both sing as many notes, tied ones
  counted once. A tied note keeps Claude's pitch: Audiveris reads a head with a tie under
  it a step low (bar 8 here, and All My Loving's bars 4 and 6, which a first version of this
  change got wrong and the replay showed).
- Ties go on, and are closed, in the part that has the staff in the next system.
- `musicxml.inline_offsets`: a direction or chord symbol whose offset is over 32,767 is put
  before its note. Words within a measure's last note go with it.

5 unit tests more (172). The replay of the 19 samples, from the kept answers, changed this
song only, the notes listed above; אתה הצבת's bar 9, where the draft's D is right, is kept.
The output has 786 of the 799 notes right, as many as Claude's answer; before, 777.

### Where the two readings differ (step 18)

- `disputes.py`: a place is where Claude and the draft have as many notes at the same time,
  the draft's voice having kept to Claude's rhythm until then, or in the same order on a
  staff of one voice, of other pitches; or where a tie over a barline may be missed. Each
  staff of a measure with places is cut from the page at three times its size (Audiveris's
  project says where), and all go to Claude in one request with the names of the staff's
  lines, the key, and the two readings as A and B, Claude's own now one, now the other.
- `carry`: a note tied to one before it takes its alteration; two flats of bar 39 came right
  by that alone.
- The kept answers stayed, and only the new request was sent:

| Song | Places | Changed | Right | Cost |
|---|---|---|---|---|
| האדון הרופא | 16 | 9 | 16 | $0.18 |
| All My Loving (printed) | 14 | 1 | 14 | $0.15 |
| אתה הצבת (handwriting) | 14 | 0 | 14 | $0.12 |
| Siyahamba | 1 | 0 | 1 | $0.03 |

  Each place was checked against the page. On האדון הרופא all 13 wrong
  notes came right: 799 of 799, by the answer key above. Where the draft was the noisy one
  (bar 7, moved by a rest it missed) Claude kept its own. On All My Loving it saw that the
  curve from D natural to D sharp over bar 8's barline is a slur, not a tie.
- All My Loving was asked twice ($0.11 before, without the system of its joined bar).
- 7 unit tests more (179). The replay of the 19 samples changed האדון הרופא and the one note
  of All My Loving.

## Ave verum corpus, bars 1–30 (round 14, 2026-12-01)

Compared with the original by eye, every bar of the four voices: all 321 notes right, pitch
and rhythm. It is no scan but a notation program's PDF whose symbols are drawn, so it says
little of scans. What was wrong, and step 20:

| Bars | Mistake | What was built |
|---|---|---|
| 12–13 | the tenor's tie over the system break missing: Claude wrote a slur that nothing ends | `disputes.curves`: a slur from a note to the next of the same pitch, which has no syllable, is a tie; over a system break also where its end was missed |
| 18–19 | the alto's "un da" without its hyphen, printed only on the next system | `tidy.join_words`: a word is hyphenated where the song has the whole word so, twice at least and more often than not |
| 17–18 | the soprano's "ra tum" | left: the word is in the song too seldom to be sure |
| title | "Arrangement: Harry Boulton" for "Edited by" | `vision.Reading.items`: an editor's credit is printed as it is |
| 9, 19 | the natural and flat that remind after another sign | `staves.print_accidentals`: a reminder where a note has the key's alteration again after another in the measure before, for every score (the owner's choice) |

4 unit tests more (183). The replay of the 19 samples added 31 reminders on
7 songs and hyphens on 16 syllables of 5, each checked against its original (Ave, Fair
Phyllis, Mamma Mia, האדון הרופא, ניגע אל החלום). A first version of the hyphen rule compared
pairs of syllables, and would have joined "pigí athanasías" in Agni Parthene.

## Siyahamba, and five pages never seen (round 15, 2026-12-01)

**Siyahamba** (a scan at 118 DPI) compared with the original: every note and word right. Its
bar 5, cut in two by a system break, came out as two bars half empty, and the alto and tenor
were tied into bar 6 where only one note of each chord is.

**Five previews from publishers' sites**, 257 to 500 pixels wide, added by the owner; run
without the check ($1.50):

| Page | Pixels between lines | Audiveris | Result |
|---|---|---|---|
| Imagine | 4.4 | 8 of 9 bars, then 9 | all 180 notes right |
| Poor Wayfaring Stranger | 4.4 | 8 of 9 bars | 4 of 150 notes wrong |
| All Star | 6 | 6 of 16 bars | all bars, rhythms and nearly all words; wrong pitches in many bars, not counted |
| Secure | about 4, judged 8 | none: spacing not reliable | failed |
| Eternal Hope | about 3 | no staves | failed |

Ties of Poor Wayfaring Stranger were not checked. The check would have stopped four of them
for their pixels, the two best included.

### What was built (step 21)

- `reader.broken`, `mend`, `drop_second_parts`: a bar that a system break cuts in two is not
  asked about again, and is one bar.
- `parts.name_staves`: on a scan the staves have the names Claude read beside the first
  system, two on a staff included (All Star: Tenor, Lead and Baritone, Bass).
- `musicxml.begin_parts`: a part the first system does not show begins with its clef, key and
  time.
- `notation.metronomes`: a tempo with a range or "ca." is a mark, not words with a box for the
  note; `engrave._tempo` draws words before the note.
- A boxed number that is the measure's is not printed; a note with a syllable of its own is
  not tied to the one before; footnotes that need more margin than Verovio allows get what it
  allows.
- The check does not count pixels where Claude reads (the owner's choice).

8 unit tests more (191). The replay of the 22 samples with a result changed ten, each line
of it one of these. It first showed two faults of the change itself: "①" is a digit to Python
but not to `int()`, which lost all of אתה הצבת's reading, and a clef given to a hidden voice
before the first-page check moved Michtav's solo an octave. The tempo marks, right in the
file, were black boxes in print until looked at.

## Agni Parthene and אתה הצבת compared again (round 16, 2026-12-02)

Both as their run of 2026-11-29 and the replay of step 21 left them; nothing was sent.

**Agni Parthene** (a Word document holding a picture of each page at 100 DPI, two pages):
all 67 bars right, the melody's 151 notes and the lower staff's 68 chords with their 26
ties. The four verses are right word by word, but in systems 3 and 6 Claude left out their
commas and full stops. Where the syllables go is Claude's guess, the verses being printed
above the systems: systems 1 and 2 have the same tune and end their lines on other notes,
and the second line starts in bar 12, not on the last quarter of bar 11, which is its
pickup at the end of the system above.

**אתה הצבת** (handwriting, scanned, one page): all 61 notes and 61 syllables right, with
①②③, "sostenuto" and "(Finis)". The E flats listed as open for the first sixteenths of
bars 10 and 12 (9 and 11 now that the pickup is bar 0) have been D since the run of
2026-11-29. Still wrong: a fermata in bar 8, where Audiveris puts it too (the "(Finis 𝄐)"
between the systems belongs to bar 12, under it); "Kanon" above the first staff; and three
slurs that go on over a system break, which end at it.

Each of these is one place in one song. The fermata would need a rule that drops one of
two fermatas at the same place in two systems, which a chorale can have, so nothing was
built. Two lines of the open issues were found stale and corrected.

## Page 3 of thirteen songs (round 17, 2026-12-02)

Pages never run with the current code. האדון הרופא was run with pages 1-3, to keep page 1's
context, and the answers kept for pages 1-2 were to be reused; but a third page added a part
to Audiveris's reading, every request changed, and none was reused ($1.47). The other twelve
were run as page 3 alone ($2.46), as a page photographed on its own would be. $3.93 in all.

| Page | Checked | Found |
|---|---|---|
| האדון הרופא, pages 1-3 | every note of page 3 (228); pages 1-2 against round 13's | page 3 right; pages 1-2 one note wrong of 799 (bar 28, E for E flat); an "A" and segno on bar 2's bass; the hairpin of bar 11 read |
| Ave verum corpus | system 1 note by note, the rest by eye | right; no beams, no meter, bars from 1 |
| All My Loving | every bar | two notes wrong where the draft had none to set against Claude's (bars 2 and 8); named SATB, a men's choir |
| fly me to the moon | every bar | right |
| ניגע אל החלום | system 1 | final letters lost; lyric lines 2-4; bar 46's 2/4 left at the cap; marks Audiveris made up (accents, commas) |
| Lida Rose | the clefs | the women's five bars an octave low; names "Soprano, Alto" for men |
| Mamma Mia, Hurricane, Michtav, Somethin' Stupid, VCT, You Will Be Found, נועדת לי | by eye | Somethin' Stupid's voices an octave high; names; no beams on five |

Faults of a kind, by page: no meter at the start on all twelve; bars from 1 on all twelve;
not one beam on seven; read as a scan on five of ten notation-program PDFs; wrong names on
six. These are listed under "A page from the middle of a song" in the open issues.

### Later pages, as the first ones left the song (step 22)

The owner's guidance: what the first page taught saves work and money on the pages after
it. Most faults of the lone page 3 were ones page 1 answers, and about $1.45 of the $2.46
went to asking again what page 1 told. `eval/later.py` (the test tools only) runs page 3
with what the run of pages 1-2 knew. Run without sending anything, on the twelve:

- the bars go on from pages 1-2 and match the printed numbers on every page (31, 18, 13,
  29, 37 ...); every page has its meter, and the beams came back;
- the part names are those of pages 1-2 on all twelve (Tenor 1, Tenor 2, Bass 1, Bass 2 on
  All My Loving; Male Solo, Female Solo on You Will Be Found);
- the five notation-program PDFs taken for scans are read as what they are, with page 1's
  credits; no first-page request is sent;
- 18 answers kept by the runs of the page alone were used again; 8 requests are new, for
  the measures that, with a meter, no longer add up, which a run of the whole song sends.

A fault of the whole upload was mended in the app: words between two systems that hide a
staff were given to both (האדון הרופא, pages 1-3: an "A" and a segno on bar 2's bass); the
rule now compares the staves each system shows. 1 unit test more (192); the replay of the
22 samples changed nothing.

Then 8 requests were sent ($0.81, as estimated; All My Loving's answer led to one more). The
pages after pages 1-2 against the pages alone: the same notes on most; where the two differ,
the measures that add up on a notation program's PDF are Audiveris's, Claude no longer
reading them (VCT bar 9: a D for a C sharp, the tie lost; Somethin' Stupid's last rest a
half for a half double dotted), and Michtav's bar 7 was left at the cap. The tool first
left page 1's clefs out, and two bars of All My Loving's third staff came out an octave
high: on a scan a run gives each part the clef of its first system in every system that
shows it, so the tool now carries them, and the notes are as on the page alone.

A run with `--dry` to check that change deleted the answers paid for on five pages ($0.56),
as the tool emptied its folder before each run; it now keeps them. Those five pages are left
as Audiveris read them until sent again.

They were sent again ($0.61). Carrying page 1's clefs had meanwhile put Michtav le-achi's
staves wrong: its page 1 hides the solo staff that begins page 3, so the clefs went one staff
off (the solo an octave high, the alto an octave low). The tool now carries them only where
page 3's first system has page 1's staves, by the clefs Claude read on the page alone. And
text that repeats a credit is a running title, as on a later page of a whole run (Michtav's
"Michtav le-achi" was printed over bar 13). Then nothing was left to send, and the twelve
pages are as above. The round cost $5.35: $3.93 for
the pages run alone and האדון הרופא's pages 1-3, $0.81 and $0.61 after pages 1-2.

## Step 19: what waited for a change to Claude's requests (2026-12-02)

Four things, done together because a change to the request for a system has every scan read
again:

- **Hairpins on scans:** the request for a scanned system asks for them, as the reading
  without a draft did; they take the place of Audiveris's in the measures Claude rewrites.
- **Ties note by note:** "G4+B4~ 2" ties the B and not the G, in Claude's reading, in the
  draft written for it and in the request about disputed notes.
- **"Neither":** where both readings of a place are wrong, Claude writes the notes it sees,
  taken where they are as many notes and differ from both.
- **Staves the first system hides:** where a later system of the first page has more staves,
  a request of its own asks for that system's clefs and labels (Somethin' Stupid, Imagine).

A notation program's PDF keeps its request, so its kept answers stayed good. The replay,
run without sending, showed what had to be sent: every system of the ten scans read with a
draft, and the drafts of two PDFs whose piano chords are now tied note by note (Irish
Blessing, Somethin' Stupid). `eval/replay.py --send` sent those only: 70 requests, $5.63
(estimate $5.50).

Against the outputs before, every change listed:

| Song | Changed |
|---|---|
| האדון הרופא | hairpins in bars 11 (bass) and 34–35, as printed; bar 28 E for E flat (also in the pages 1-3 run of the old request); a slur on the bass's tie in bars 1–4, now dropped; "sha ru" without its hyphen |
| Siyahamba | bars 5–6 the bass's G tied and the tenor's B not, as printed; bar 2 the bass's A for C |
| Somethin' Stupid | both voices in octave treble, an octave lower, as printed; still named Mezzo-soprano and Soprano |
| אתה הצבת | "Kanon" read; "re-" with a hyphen the page does not print |
| Ave verum corpus | "ra-tum", "for-" hyphenated (bar 17) |
| All My Loving | bar 10, the second tenor's A for A sharp, and "Close" without a hyphen, as printed |
| Imagine | bar 4, the tenor's B for C four times (the draft has B too); the disputes mended the same in another bar |
| Poor Wayfaring Stranger | bars 2 and 4 nearer the page (a unison D, the alto's D), bar 3's words a note early |
| Agni Parthene | the same notes; the syllables of the verses, Claude's guess, on other notes |
| All Star, נערה במשקפים, Irish Blessing | readings of other notes, not compared note by note (All Star and the handwriting are known to vary; Irish Blessing bar 4: the words on the other voice) |

The rest of the 22 did not change. Claude gave no "neither" with notes in these songs. The
four new mistakes in songs read right before are of the kind open-issues.md lists: notes both
readers have wrong, or only Claude has. 8 unit tests more (200).

## Step 23: notes matched in order where the rhythms part (2026-12-02)

The wrong notes that no check had looked at, after step 19, were of four kinds: the draft has
the note but its rhythm parted from Claude's, so no place was made (Imagine bar 4, All My
Loving page 3 bar 8); the draft has no note there (Siyahamba bar 2, All My Loving page 3 bar
2); a place asked and judged wrong (האדון הרופא bar 28, a natural placed on the wrong of two
heads); both readers wrong alike (none seen). The first is the cheapest: on each staff of a
measure, each of Claude's voices is now matched in order with the draft's voice that pairs
most of its notes, a pair being as many notes each at most two staff steps from the other,
and a pair of other pitches is a place like the others.

A prototype over the kept readings of the 22 samples, sending nothing, counted 51 places
more, in 6 songs. `replay.py --send` asked those songs again: $0.59 (estimate $1.30), 8
notes changed:

| Song | Changed | Checked |
|---|---|---|
| Imagine | bar 4, the tenor's C for B three times | right, as bar 2 and the draft; the fourth B had nothing to pair with |
| Poor Wayfaring Stranger | bar 2, the bass's F for G; bar 7, the alto's D for E | right (a third, two lines apart; a step above the C sharp after it) |
| All Star | four places where neither reading was right, Claude's own seen notes taken: bar 0 the lead's A, bar 5 E+G, bar 12 B flat and G sharp | bar 0 and 5 likely right (the D chord; the chord at the top of the staff), bar 12 the flat seen, the G sharp not checkable at 6 pixels |

None made a right note wrong; where Claude's own reading was right it kept it (Imagine bar 3).
The other 19 samples did not change. 2 unit tests more (201); one test changed, as the rule
does: where the draft's rhythm leaves Claude's, its notes in order now say something.

## Step 24: the site as a newcomer meets it (2026-12-02)

The owner turned from the recognition to the app. The upload page, the job page in each
state, and the editor were looked at as a newcomer would, in headless Edge at 1280 and 390
pixels wide, on a local server holding three finished samples (All My Loving, האדון הרופא,
נועדת לי) and stand-in jobs for the other states: free, nothing converted. Clicking a
note, editing a lyric, the menu and the three panels worked; eleven things did not, or
were not said. The five sure and small ones were fixed:

| What a newcomer met | Fixed |
|---|---|
| After an edit, MusicXML and PDF downloaded the last saved file, without a word | a download with changes not yet saved (an open box's included) saves them first, then downloads |
| On a phone the three panels ran 18 pixels off the left edge: their width left out their padding | `box-sizing: border-box` |
| The clef of each part ran together in one paragraph in "Clef, key and time" | one row each |
| Every download was `score.pdf` or `score.musicxml` | named after the title as last saved, `score` without one; Hebrew titles too |
| The upload page said "Lyrics in English for now" | "Lyrics in English or Hebrew" (design.md, Scope) |

Checked in the browser: an edit followed by PDF, by MusicXML with the box still open, and
on a phone through the menu each downloaded the edit, named "All My Loving"; נועדת לי's
PDF is named in Hebrew; the panels and the clef rows looked at again at both widths. One
unit test more (202). The pipeline did not change, so the samples were not replayed. The
other six are in open-issues.md, the phone's score first.

## Step 25: the score laid out for a phone (2026-12-02)

On a phone the editor drew the PDF's page shrunk to the screen: 12% of Verovio's size,
lyrics 6 pixels high, a notehead about 3, under a header and help that took the first
270 pixels. The choice that the editor shows the PDF's lines was questioned first.
Pinch-zoom (free) and the page at a readable size scrolled sideways both make the reader
pan along every line and back. So below about 850 pixels the editor now gets a page as
wide as the screen, at 28%, and Verovio breaks its lines. The PDF, the downloads and wider
screens keep the PDF's lines.

The size was chosen by eye on two songs at 24, 28 and 32%. At 32 a line held one measure,
at 24 the lyrics were small for a finger. Verovio fills each line where the PDF's are 60%
full, so the tenors' "doon doon" ran together. More room between words (3 against 2)
mended it at one measure fewer a line; wider spacing overall also stretched lines without
lyrics. On the narrow page the centred title and the credits at the sides shared a line
and ran into each other; they are centred there, one under another.

Found on the way, and fixed: on a phone, the edit box of a note in the right third of the
screen ran past its edge (the page grew to 509 pixels), so the browser zoomed out, and the
resize that followed redrew the score and closed the box. The box is kept inside the
screen, and only a change of width redraws. The status went to a short line of its own
under the buttons, and the help leaves out the keys a touchscreen lacks: the music now
starts at about 176 pixels.

Checked in headless Edge, on a local server holding every sample's output (23):
- At 390 pixels, every one loads. No text runs past the page and no credits overlap; a
  line holds 1 to 8 measures, and the page never scrolls sideways.
- A tap opened the note tapped: on a syllable, on a notehead, at the right edge.
- On a phone, an edit was drawn and saved. A change of height left the box open. Turned
  sideways (844 pixels), the phone shows 5 to 6 measures a line.
- At 1280 pixels the lines are the PDF's ([3, 3, 3, 4, 4] in All My Loving), before and
  after the window was made 600 wide and back.

Tests: 202 pass; none were added, since the change is in the browser's script. The
pipeline did not change, so the samples were not replayed. Not checked: a real phone, a
real finger, iOS Safari's own resizes.

## The plan for accounts, kept songs and parts (2026-12-03)

After trying the site, the owner asked for three things:
- everything uploaded, converted and corrected is kept, to learn where the conversion
  misses;
- users sign in with a verified Google account and reach everything they converted;
- each conversion has a title, under which a song is uploaded in parts.

They were gone through item by item. The decisions, and the steps that build them, are in
design.md, "Planned: accounts, kept songs and parts". What informed them:

- **Parts.** Round 17's twelve page 3s, read alone, had no time signature and bars from 1
  on all twelve, wrong part names on six, no beams on seven, and five of ten notation-program
  PDFs taken for scans. About $1.45 of the $2.46 asked again what page 1 had told. With
  pages 1-2's facts (`eval/later.py`, step 22) all of these came right. Carrying facts needs
  care: page 1's clefs carried to a page 3 with other staves put Michtav le-achi's solo an
  octave high. The owner chose to carry the facts and join the parts into one song, and to
  show only the whole song. That replaced the rule of 2026-12-02, that the app takes each
  upload as a song of its own, which held while the app could not know which uploads belong
  together.
- **Accounts.** Sign-in is required, so that every song has an owner and the code has one
  path. Any verified account may convert. The owner chose to let Claude read for every
  account for now, at about 20 cents a page on the samples, and set a limit of 10 pages a
  day for each user; paying for more, to cover costs, comes later.
- **Storage.** A sample's run takes 1 to 5 MB for one or two pages, about 2 MB of it the
  page images the run makes, which can be made again from the upload; without them, about
  1 MB a page. Railway volumes cost $0.15 a GB a month, with 5 GB at most on Hobby;
  Cloudflare R2 is free up to 10 GB. The volume holds the data, and R2 holds a nightly copy.
- **What the site says.** Uploads and corrections are kept and used to improve the
  conversion, said plainly, with no opting out. Deleting an account removes the person and
  keeps the songs, linked to no one: privacy law protects the name and the email, and the
  music says nothing about who uploaded it. The contact is the owner's address.

## Step 26: everything kept, on a volume (2026-12-03)

The first step of the plan. A finished job had kept only its result, every job was deleted
after 24 hours, and each redeploy wiped them all, running jobs included. Now nothing is
deleted:
- a job keeps its upload, its run (logs, Audiveris's reading, Claude's answers), the
  conversion's own result (`converted.musicxml`, never changed), and every score saved,
  numbered with its time (`versions/`);
- it does not keep the page images the run makes. They are made again from the upload for
  free, and in the 25 sample runs they were 29 of the 43 MB.

On Railway the data goes on a volume at `/data`.

A job that a restart or redeploy stops is queued again when the site starts, in the order
the jobs came. It is given the answers Claude already gave it for the very same requests,
so a restart pays for nothing twice. The pipeline takes this as `reuse`, which only the
site's restart sets; the test tools' paid runs still ask afresh.

Found on the way: a job page open during a redeploy took the host's 503 for the end of the
job ("This conversion is gone") and stopped asking. Now it says the site is restarting,
and waits.

With less than 500 MB free, uploads are turned away. The upload page says what is kept and
why. A first privacy page (`/privacy`) says only what is true now: what is kept and why;
who sees it; that Claude's reading sends page images to Anthropic's API; where the data
is; the right to copy; and the owner's address.

Checked:
- **Unit tests:** 6 more (208). A finished job keeps its upload and run without the page
  images; each save is a numbered version while the conversion's result stays as it was;
  stopped jobs restart in order, the one read anyway unchecked, and finished, poor and
  failed jobs are left alone; with no room in the queue, a restart asks to try again;
  uploads are turned away when storage is nearly full; a restarted run is given its kept
  answers and asks only for the others.
- **Locally, free:** a real conversion (Mamma Mia, pages 1-2, without Claude) was stopped
  while Audiveris read it, by killing the server and its processes as a redeploy would.
  Started again, the server queued it again ("queued again after a restart"), and it
  finished in 74 s. The folder held the upload, the logs, Audiveris's reading,
  `converted.musicxml` equal to the score, and no `.tif`. A save made `versions/001 ...`
  with the edit, and `converted.musicxml` was unchanged.
- **In the browser:** the upload and privacy pages at desktop and phone widths. A job page
  given two 503s and a dropped connection said "The site is restarting", then opened the
  score.

The pipeline's steps did not change, but for the reuse that only a restart sets, so the
samples were not replayed. Not checked: the volume on Railway itself, which waits for the
owner to add it (deployment.md, "Setting it up", 6).

## Step 27: accounts, My songs, 10 pages a day (2026-12-03)

First, step 26 on Railway: after the owner added the volume and step 26 was pushed, a job
converted before the push still opened, so the volume outlived the redeploy; a new
conversion of one page finished in 20 s and both files downloaded. A job running during a
restart was seen to start again on this computer only.

Proposed in detail and approved; the owner asked to have two ways of signing in explained.
Chosen: Google's own page, through Authlib, over Google's sign-in button, which runs
Google's script on the site's pages, so that Google would see every visit, and depends on
browser features that keep changing. It costs a client secret on Railway and a click more.

Built:
- **Sign-in** with a Google account whose email Google has verified; a signed cookie, kept
  for 30 days after the last visit, whose key is made on the first start and kept on the
  volume. Authlib checks Google's answer. The access code is gone: Claude reads for every
  account, and each has a mark that turns it off.
- **`accounts.db`**, SQLite on the volume (`accounts.py`): the accounts and the jobs each
  started.
- **10 pages a day** for each account, from midnight to midnight in Israel. An upload that
  would pass it is refused, saying how many pages are left. A failure gives the pages
  back, unless the pages hold no music (the errors shown as they are). Trying again counts
  them again only where they were given back. Reading a poor page anyway does not count
  it twice. A restart with no room gives them back.
- **A job opens only for its account,** checked in `job_dir`, which every route calls;
  others hear there is no such job. Jobs from before accounts open by their address, as
  they did. A signed-out visitor is sent to sign in and back.
- **My songs** (`/songs`): the account's conversions, newest first, by the title last saved
  or the file uploaded. The job page's menu links to it.
- **`readablemusic-accounts`**, the owner's command: list; Claude on or off; pages a day;
  delete, which removes the person and keeps the songs, linked to no one.
- **The pages' words:** the upload page signed in and out, and the privacy page rewritten
  for accounts (what is kept, Google's part, the one cookie, deleting an account).
- `scripts/signin_cookie.py` signs in to a local server without Google, for
  `try_server.sh` and `measure_docker.sh`.

Found on the way:
- The proposal said that a used-up Claude key would fail every conversion. Every step that
  asks Claude catches its errors, and the conversion goes on without it; the proposal
  had not read where the errors are caught.
- open-issues.md still said that a redeploy loses every job, which step 26 fixed.

Checked:
- **Unit tests:** 11 more (219), with a stand-in for Google. They cover:
  - signing in and coming back to the page asked for, and never to another site;
  - uploading needs an account, and an unverified email cannot sign in;
  - a job opens for its account only, and a job from before accounts by its address;
  - My songs, newest first, by title;
  - the day's count, with Israel's midnight at 22:00 UTC in December;
  - pages given back after a crash but not when the pages hold no music, and counted
    again when tried again;
  - trying again refused when its pages are no longer left;
  - reading anyway without a second count, and a restart with no room giving pages back;
  - Claude's mark;
  - the command, whose delete voids the cookie, keeps the song, and lets the same person
    sign in again as a new account without the old songs.
- **Replay, free:** 22 samples, no differences from step 26.
- **Locally, free:** a real conversion of one page, signed in with a local cookie, in 27 s.
  It counted 1 page, was listed in My songs, and a request without the cookie was turned
  away (401).
- **In a browser, at 1280 and 390 pixels:**
  - the upload page signed out (only the sign-in) and signed in (the form, the pages left);
  - a job page opened signed out went to the sign-in;
  - My songs, and the job page's menu link to it;
  - signing out;
  - nothing scrolled sideways.

Not checked: signing in with Google itself, which needs the owner's Google client
(deployment.md, "Setting it up", 7) and is tried on the site after the push; the accounts
command on Railway, which needs the Railway CLI; a real page refused for the day's count
in a browser (the tests cover it).
