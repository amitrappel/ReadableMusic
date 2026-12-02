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
  Claude on scans. Words printed above the systems as lines of verse, one line for each
  verse, as some hymn sheets print them, go under the melody's notes as verses 1, 2, ...
  (2026-11-16); Claude places the syllables, which may need correcting.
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
   About 5 cents.
8. **The check before paying more** (web app; `--check` on the command line). A scan or
   photo stops, with the reasons and the cost of going on, where its staff lines are under
   7 pixels apart (without Claude only, which reads pages of 4.4), where Audiveris's reading
   is too poor to correct, or where Claude finds
   the page poor. The user uploads a better image or reads it anyway.
9. **Claude reads the systems of a scan** (with a key). Each system, cut from the page and
   turned level, goes to Claude with Audiveris's reading as text, one line per voice
   (`reader.py`, about 7 cents a system); where that reading is too poor to be a draft,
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
    these breaks, so the editor, the PDF and the download agree.
12. **PDF** (`engrave.py`). Verovio lays out A4 pages with 5 mm staves; svglib and
    reportlab write a vector PDF with the David Libre font (Latin and Hebrew), Hebrew put
    in display order with python-bidi, footnotes and page numbers drawn in a bottom margin.
    The note of a tempo mark ("♩ = 100"), in Verovio's music font, which reportlab lacks,
    is drawn from Verovio's outline of it.

## Claude's reading

Claude (`claude-opus-5-5`, through `claude.py`) runs only with `ANTHROPIC_API_KEY`, and on
the server only for jobs with the access code. Every step that asks it can fail without
harm: the score then stays as Audiveris read it.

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
  readings it shows, A or B, not knowing which is its own (`disputes.py`). The same is asked
  where a note with an accidental the key lacks ends a measure and the next begins on its
  line or space without one: a tie may be missed. A note tied to one before it keeps that
  note's alteration, and is never asked about, as its accidental is not printed.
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
  tests of their own.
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
- **Both readers, not Claude alone** (measured 2026-12-01 on האדון הרופא, a clean printed
  scan; see history.md): Claude without Audiveris's draft got 86% of the notes right system
  by system and 91% page by page, with the draft 98%, Audiveris alone 83%. They are good at
  different things: Claude's rhythms and words were nearly all right without the draft, its
  pitches a step off over whole staves; Audiveris measures pitches and misses rhythms, ties
  and words. So on scans with a key, work on Audiveris's rhythms and words is wasted, and
  its pitches are worth weighing better against Claude's.
- **Claude and Audiveris in turn** (round 10, the owner's idea of a ping-pong between them):
  Claude counts what Audiveris should find, and a page Audiveris read short is changed and
  read again. A bounded loop, not open recursion: Audiveris reads the same image the same
  way every time, so each turn needs a change to the page that is known to help, and
  Claude counts differently from run to run, so the loop stops after one second reading.
- **Dropped:** evening out the light of a photo (it made Audiveris fail and changed no
  notes); Audiveris's own chord symbols (few and often wrong); a stop based on pixel counts
  alone (a sharp photo of handwriting reads worse than a blurred print scan); higher
  effort for Claude on handwriting.
- **Hosting:** Railway Hobby, billed by use, with a $10 hard limit; see
  [deployment.md](deployment.md).

Lessons from the rounds (newest last):

- **A mistake that can be seen should be caught by the app** (round 9). Read by eye, every
  wrong note of Agni Parthene was known, but listed instead of asking why Claude's reading
  had not caught them: it had not run (a part on two staves). Made to run, it got all 67
  measures right. Correcting the output by hand fixes nothing for the next upload.
- **Read the log of a run** (round 9): the reason Claude's reading did not run was in the
  log, which `eval/samples.py` threw away; it now writes `log.txt` beside the PDF.
- **Structure from Audiveris, details from Claude** (round 9). Claude can only correct the
  systems Audiveris finds, so a lost system or barline must be mended in Audiveris's
  reading; dots, accidentals and stray marks are better left to Claude. Audiveris's
  reading flips with small changes to the image, so tuning the image against one page's
  notes chases noise: seven tries of line firming won and lost different notes each time.
- **Check the measure count first** (round 9): the output of 7 Nov had lost 11 of 67 bars
  and nobody noticed; notes compared bar by bar are worth little while bars are missing.
- **Write the original down before tuning** (round 9): with the original's notes as text,
  each try was scored in a minute, where reading the PDF by eye took many.
- **A second reading needs a known cause** (round 10). Claude's count says where Audiveris
  read short, not why. The chorale's missing barline was found by Audiveris and put inside
  a measure, so drawing it again would have changed nothing; the project file (`.omr`)
  showed that before any run was spent.
- **Test a safety net by taking away the fix it backs up** (round 10): with line firming
  switched off, Agni Parthene lost its system again, and the count had to bring it back,
  which it did. A known answer showed the loop working on a real case at the cost of one
  run.
- **A guard against noise drops real things too; list what it drops on every sample**
  (round 10). Since round 6, endings were kept only where every part had them, against
  Audiveris's stray brackets; that also dropped the real endings of four songs, printed
  over the top staff only. The saved readings of all samples showed both kinds in a minute.
- **Pick the test page by where the step will act** (round 11). Page 1 of Lida Rose had
  no measure that did not add up, so the run spent 11 cents and tested nothing; the saved
  reading would have shown that for free. All My Loving, asked for next, is a scan, where
  the step never runs. Before a run, check on the saved readings that the change touches
  the song and the page.
- **Under a cap, read every case once before reading any twice** (round 11). Claude's
  second look at Fair Phyllis's bars 12–14 used the money that bar 9, the bar the owner had
  reported, needed.
- **Judge a disputed note at full zoom** (round 11). At page size the soprano's "but" in
  Fair Phyllis bar 12 looked level with the alto's, and Claude's reading looked a beat
  late; at ten times, the soprano's rest was a whole rest and Claude was right.
- **A gap seen in one song is worth looking for in all** (round 12). The owner reported the
  missing words of one system of Irish Blessing; the replay of the saved readings found
  the same gap on 9 of 16 samples, 1,538 syllables, whole lines of some. A fix for the
  reported case is checked on every sample before any paid run.
- **A large count is not a sign of noise: draw it on the page** (round 12). 689 syllables
  added to Michtav le-achi and items like "k", "li" and "pr" in Hurricane looked like
  garbage; drawn as boxes on the pages they were the vocal percussion and the PDF's own
  syllables, all printed and all missing from the output.
- **What was dropped because unchecked is worth checking** (round 12). Audiveris's slurs on
  notation PDFs had been dropped since phase 1, not because they were wrong but because
  nobody had compared them with the originals; compared with the PDFs' curves, most were
  right, and the curves told which were not.
- **A check must say what it skipped** (tidy-up, 2026-11-29). For three rounds the replay
  passed over three samples without a word, and "all samples identical" meant 16 of 19.
  Count the results against the inputs.
- **Only a real run finds some bugs** (tidy-up). The replay starts from readings that once
  worked. Two pages of every sample run with Claude showed three bugs; one of them had kept
  Claude from every notation PDF with a percussion staff since round 11.
- **One failure should cost one piece** (tidy-up). Where a step makes many paid requests, a
  failed one loses its own system, not the systems already paid for.
- **Keep paid answers, named by their request** (tidy-up). They make every later check of
  the steps after Claude free, and show at once when a change alters what is asked.
- **Stop before paying** (tidy-up). A check that can end a run comes before the first
  request that costs money; the count of systems used to start before anything had looked
  for staff lines.
- **Before moving code the replay does not run, write its test, and run it on the old code
  too** (tidy-up). Splitting the pipeline moved the stop for poor images and Audiveris's
  second attempt, which no replay reaches. The second was noticed only after the split.
- **A run that ends well is not a right score: look at a page** (tidy-up). Eight songs ran
  without an error and replayed the same, bar counts right, and the first page opened
  beside its original had 23 wrong A♯s. A kept answer replays its mistakes faithfully.
- **Compare Claude's answer with what is already agreed** (tidy-up). The key was settled
  three times over, and nothing held the answer's accidentals against it. A short script
  over the kept answers of all songs showed in seconds that it happened in this song only;
  in the next run, with the check in, it happened in two other systems of it.
- **Never drop part of an answer without a word** (tidy-up). A bar was lost because its
  number was not in the draft, and neither the log nor any check said so; only the count of
  the bars (16 for 17) did.
- **Measure a doubt about the whole approach, with the rule set beforehand** (2026-12-01).
  Whether Claude needs Audiveris at all had been argued from impressions; $1.73 and a song
  already read bar by bar settled it, and the limits that decide were written down before
  the run. Where other readings agree against the answer key, look at the page again: they
  were wrong all three times, but it was the key that had to be proved.
- **Score each step, not only the result** (round 13). With the notes of one song checked,
  Claude's answer had 13 wrong and the output 22: nine were added by the steps after it,
  which nobody had suspected. A song read whole gives an answer key that scores every step
  for nothing.
- **Try a fix on every sample, however narrow it looks** (round 13). Counting tied notes once
  put one song's bar right and two right bars of another wrong; the replay of all samples
  showed it in two minutes.
- **Two readers that differ are worth more than either: ask about the difference** (round
  13). Rules for which of them to believe (a step apart, fewer clashes, one voice) were
  right and wrong by turns for seven rounds. Shown the place enlarged, with both readings
  and no word on whose they are, Claude judged all 45 right, in print and by hand.
- **Look at what a paid request will show before sending it** (round 13). The list of places
  held two chords tied in from the bar before, whose flat is not printed in their own: the
  cut-out would have led Claude to a wrong "correction".
- **Run a rule on every song before proposing it** (round 14). A count over the 19 outputs
  showed in a minute which rule changed what, and one wrong change among thirty; the rule
  that made it was replaced before any code was written.
- **Say what a sample is before drawing on it** (round 14). Ave verum corpus was taken for a
  scan because the app treats it as one; its clean reading proves nothing of scans.
- **Add up the figures of a report** (tidy-up). "12 songs whole, 8 to run again" was
  reported for 19 songs, one counted on both sides, until the write-up recounted them from
  the logs.

- **New files teach more than known ones** (round 15). Five pages never seen before showed
  seven faults in an hour for $1.50: a tempo mark as a box, a staff without its clef, names
  that Claude had read and nobody used. Add an unseen page to every round.
- **A threshold belongs to the reader it was measured with** (round 15). 7 pixels between
  staff lines is what Audiveris needs; it also stopped two pages of 4.4 that Claude read with
  0 and 4 notes wrong of 180 and 150, and let pass one of 6 that it read worse. When a step
  gets a new reader, measure its limits again.
- **A check must know the good reasons for what it finds** (round 15). Siyahamba's bar 5 is
  cut in two by a system break; the check that every bar adds up had Claude pad both halves,
  where its first answer was right. Before asking for a correction, ask what else would
  explain the find.
- **Use what is already known before asking for more** (round 15). The part names were in an
  answer paid for since round 7.
- **One step's sign is another's signal** (round 15). Giving a hidden voice its clef early
  told a later step that the first system shows it, and the solo of another song moved an
  octave. Changes that only tidy the output belong at the very end.
- **Look at the print, not only at the file** (rounds 14 and 15). The tempo marks were right
  in the MusicXML and black boxes on the page.
- **Read a song's open issues against its output before reporting them** (round 16). Two
  lines had been put right by later runs and were still listed: אתה הצבת's E flats, right
  since 2026-11-29, and Siyahamba's comparison, made in round 15.
- **Prove a saving before paying on it** (round 17). Pages 1-3 were run to reuse the kept
  answers of pages 1-2; none was reused, as a third page changed every request, and the
  first song cost $1.47 for an expected $0.50. A run with the API cut off shows for free
  which requests would be reused.
- **Each step may lean on page 1 without saying so** (round 17). A page from the middle has
  no title, no full part names, no meter and does not start at bar 1. Without a title a
  notation program's PDF was taken for a scan; without a meter no note was beamed; without
  names men's staves were called Soprano and Alto. Try a page from the middle when a step
  takes something from the first page.
- **Carry a fact only to what it describes** (round 17). Page 1's clefs are those of its first
  system's staves; given to page 3's, where a solo staff comes first (Michtav le-achi), they
  put the solo an octave high and the alto an octave low.
- **Keep what was paid for** (round 17). A test tool that emptied its folder before each run
  deleted, on a run that sent nothing, the answers paid for on five pages ($0.56). A folder
  is cleared only of what can be made again for free.

## A checklist, from the lessons

Read at the start of each round; the lessons above say why.

Before choosing what to fix:
- Is it one song's fault or a kind? Count it over all outputs; a rule that would change
  anything wrongly is replaced before it is written.
- Trace it to the step that made it, and score that step: Audiveris, Claude's answer, or ours
  after it.
- Is the answer already known (a kept answer, the first page, the other reader)?
- What else would explain it? Is a check asking for a wrong correction?
- Say what the sample is (scan, drawn PDF, text PDF, photo, preview) before drawing on it.

Before paying:
- Everything that can be learned from kept answers and replays comes first.
- A saving counted on, such as answers used again, is shown first by a run that sends
  nothing (`--dry`). It counts the first requests, not those their answers lead to (a
  second look, a comparison).
- Nothing paid for is deleted: a run clears its folder of what it makes again for free, and
  keeps Claude's answers.
- Look at what the request will show, and at what would be lost if it fails.
- Set beforehand the result that decides, and the one that rejects.

Before committing:
- Every sample replayed, every change listed and each explained; what was skipped counted.
- The printed page looked at, beside the original, for each kind of change.
- A failure in the new step leaves everything else as it was; nothing is dropped in silence.

After a round:
- Figures added up; what was not checked said; the lesson written here as a rule for next
  time, not as a story; an unseen page tried.
- The open issues of each song compared read against its output, and the stale ones taken
  out.
- A page from the middle of a song tried as well as its first.

## How work is done

- The user reviews a converted song bar by bar against the original and reports each
  mistake. Each is traced to Audiveris's raw reading (the `.mxl` and `.omr` in
  `work/samples/<song>/work/`) or to a later step, and fixed where it arises; only that
  sample is run and regenerated, and each automatic correction is checked against the
  original around it.
- Files for the user go in `work/samples/<song>/`; scratch work stays elsewhere.
- Each run's files are named for what they hold (`<song> - page 1`, `<song> - 2 חמשות`), and
  code and people pick a file by its name, matching the input it came from, never by which
  comes first: the replay skipped three samples that way until 2026-11-29.
- Each round is written up as a new section at the end of [history.md](history.md), and
  this file and [open-issues.md](open-issues.md) are brought up to date with it; what the
  round taught goes into the lessons above, always.
- After a run, its `log.txt` shows which steps ran, and why others did not.
- A push to `master` redeploys the site and loses running jobs, so pushes wait until
  nobody is converting.
