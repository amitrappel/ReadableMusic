# Open issues

What is known to be wrong or missing, gathered from every round's "Still open" list in
[history.md](history.md) and checked against the code and the later rounds (2026-11-15).
Where an item names a sample, it was seen there.

## Recognition (Audiveris)

- **Barlines missed** shift every later measure. Where Claude reads the system, a measure
  that adds up to two bars is split again (on a notation program's PDF since round 11, as
  far as the cap allows); without Claude nothing mends it (BWV 10.7 degraded scan: 21
  measures for 22, 64% of notes right). There
  Audiveris did find the barline, but missed the time signature and put the barline inside
  a merged measure, dropping its notes; Claude's count shows it in the log (round 10), and
  reading the page again would not help.
- **Barlines drawn between the staves only** (Renaissance style): without a key, Audiveris
  finds 14 of the 43 measures of Fair Phyllis; with one, Claude's count has them drawn
  through the staves and all 43 are found (round 10).
- **A second reading** (round 10) reads the whole book again, about a minute a page, where
  only the pages changed need it; and it knows two changes only (firmer staff lines,
  barlines drawn through the staves). Staff lines on grey paper are not firmed.
- **Two-note chords on one staff** sometimes lose a note (phase 0; not measured since).
- **Hebrew lyrics** are read with the English OCR model, which splits them wrongly; on a
  notation program's PDF the text layer mends the letters but not the split.
- **Syllables Audiveris did not detect** at all stay missing, though the PDF's text has
  them (Fly Me to the Moon, alto bar 15: `me`).
- **Augmentation dots in pictures of about 100 DPI:** without Claude's reading, 14 of the
  bass's dotted halves in Agni Parthene lose their dot.
- **Words printed between the systems** (Agni Parthene: four lines of verses above each
  system): without Claude's reading, Audiveris drops them, and reads their letters, commas
  and accents just above the staff as staccato dots, a mordent, *p* and *pp*. OCR reads
  only the text above the first staff and below the last.

## A notation program's PDF

- **Music fonts not read:** MuseScore 2 (`MScore-20`, Somethin' Stupid) and LilyPond
  (`Emmentaler`, Fair Phyllis) use codes of their own for accidentals, and Ave verum
  corpus draws every symbol as a path. Their ties are read.
- **Slurs** are not added from the drawing, only ties, and `merge_parts` drops
  Audiveris's own slurs and hairpins on these PDFs (never checked against the originals).
- **Fair Phyllis** (round 10, read by the user up to bar 9): its bars of three quarters (33–34 and 36–41,
  marked by a lone "3") are read under 2/2, Audiveris not reading the "3"; Audiveris
  misreads the rhythms of bars 9, 12–14, 23–24 and 30–31. Since round 11 Claude rereads
  those systems, but the cap of 20 cents covers about two of its five (page 1: bars 12–14
  right, bar 9 left at the cap before the spending order was changed).
- **Irish Blessing's last system has no words under the tenor and lead staff** ("hand. May
  God hold you in the palm of His hand.", printed bars 17–20), before round 11 too; the
  bass's words there are kept. Seen in round 11, not yet looked into.
- **A pickup printed as bar 1** (Irish Blessing) is numbered 0 like any pickup, so every
  bar number is one less than printed.
- **The PDF's words can come out garbled:** Fair Phyllis's bass, bar 13, sang "teraf" for
  "af-ter" after the PDF's text replaced Audiveris's syllables (round 11; Claude's reading
  mended it there only).
- **Lyric coverage** was below 75% of the letters on Michtav le-achi, ניגע אל החלום and
  Hurricane in round 5 and has not been measured since round 6 took whole words from the
  text layer.

## Scans, photos and handwriting (Claude)

- **Claude reads differently each run.** Thinking, or two readings compared, may steady
  it, at two to three times the cost; higher effort read handwriting worse (round 8).
- **Handwriting:** on נערה במשקפים, five readings of systems 2 and 3 got 24 to 34 of 40
  notes right, mostly a step or a third off, in other places each time; the composer's
  name, in small cursive, is missed or misread.
- **`01 - אתה הצבת`:** bars 10 and 12 have E flat for the first D of their sixteenths;
  bar 9's fermata belongs to the "(Finis 𝄐)" under it but goes to the system above;
  "Kanon" above the first staff is missing.
- **Verses above the systems** (round 9): Claude reads one system at a time, so a line
  that starts on a pickup at the end of the system above starts a note late; the
  syllables are its guess. Only `reader.py` reads verses, not `fresh.py`.
- **Lines firmed in enlarged pictures** (round 9) change Siyahamba's input too (118 DPI,
  enlarged 3 times); it has not been run since.
- **Part names on scans read through a draft** (`reader.py`): the first-page check asks
  Claude for each staff's label but does not use it, so unnamed parts are named from their
  clef and range.
- **Diminuendo under the bass staff** in האדון הרופא, not above it: music21 reads
  Audiveris's `placement="above"` on a wedge as below.
- **Refusals:** a refused request leaves that step's reading to Audiveris. The API offers
  server-side fallbacks to another model, which are not turned on. Claude Opus 5.5's effort
  defaults to `medium`, which the code leaves as it is.

## The editor

- The line editor cannot add syllables that recognition missed (the count of syllables
  typed must match); add those by clicking the note.
- The edit box can cover the staff below the clicked note (phase 2; not checked since).

## The server and the command line

- **A blank page** fails with the generic "Recognition failed": `pages._otsu` raises
  "All-NaN slice" on an image with a single gray level. Real scans do not hit this.
- **Hebrew credits on Windows:** `uv run readablemusic` crashes after recognition when its
  output is redirected, printing the credits in the console's cp1252; nothing is written.
  Set `PYTHONUTF8=1` until fixed.
- **Memory:** the second reading loads the pages again for its crops, which with a key
  briefly doubles the pages held on the server; memory on Railway has not been checked
  against the sizing table.
- **No CAPTCHA and no volume:** a restart or redeploy loses jobs and results. See
  [deployment.md](deployment.md).
- **The `hosting` branch** is still on GitHub, merged into `master` and unused; deleting it
  was left to the owner.
