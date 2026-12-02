# Open issues

What is known to be wrong or missing, gathered from every round's "Still open" list in
[history.md](history.md) and checked against the code and the later rounds, up to round 12
(2026-11-29), with what the tidy-up after it left open (2026-12-01).
Where an item names a sample, it was seen there.

## Recognition (Audiveris)

- **Claude counts a staff too many** in systems of nine (Michtav le-achi page 2, נועדת לי
  page 1: 10), and a bar too few on האדון הרופא page 2 (system 3 has 4). There Audiveris
  was right, but for a staff it missed in one system of Michtav's. It costs a second reading, a minute a page, which
  is kept only where it agrees better; Michtav's second reading fails in Audiveris
  (`purgeVoices`, a null measure), and the first is kept.
- **A staff that ends before the others of its system** makes Audiveris fail with that same
  error, before the tidy-up too (a test page whose bass was a bar short, 2026-12-01); the
  site then says that Audiveris could not read the pages.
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
- **Syllables Audiveris did not detect** at all are added from a notation program's PDF
  since 2026-11-29 (`pdf._add_lyrics`), but only under a staff and on a chord within an
  interline across; on scans they stay missing.
- **Augmentation dots in pictures of about 100 DPI:** without Claude's reading, 14 of the
  bass's dotted halves in Agni Parthene lose their dot.
- **Words printed between the systems** (Agni Parthene: four lines of verses above each
  system): without Claude's reading, Audiveris drops them, and reads their letters, commas
  and accents just above the staff as staccato dots, a mordent, *p* and *pp*. OCR reads
  only the text above the first staff and below the last.

## A notation program's PDF

- **A Hebrew credit repaired by OCR can come out garbled**: the arranger of ניגע אל החלום,
  pages 1-2, is "שר צבי :" for "צבי שרף", which page 1 alone and the whole song give right
  (the pages are rendered a little smaller). Claude's reading of the first page has the
  credits, but on these PDFs they are not used.
- **Measures Audiveris left out of a part** are written as rests (since 2026-11-29). A whole
  rest adds up, so on these PDFs Claude does not read such a measure again for its own sake
  and it stays empty; on scans Claude reads every system. The log names the measures.
- **Music fonts not read:** MuseScore 2 (`MScore-20`, Somethin' Stupid) and LilyPond
  (`Emmentaler`, Fair Phyllis) use codes of their own for accidentals, and Ave verum
  corpus draws every symbol as a path. Their ties are read.
- **Slurs** (since 2026-11-29 kept on these PDFs, with hairpins): a slur half at a system
  break is not added from the drawing, and a slur to a note Audiveris did not read is lost
  with it. A page that does not draw its slurs as flat filled curves (Irish Blessing) keeps
  Audiveris's slurs unchecked. On scans Audiveris's slurs are still dropped, unless Claude
  reads every system.
- **Fair Phyllis** (round 10, read by the user up to bar 9): its bars of three quarters (33–34 and 36–41,
  marked by a lone "3") are read under 2/2, Audiveris not reading the "3"; Audiveris
  misreads the rhythms of bars 9, 12–14, 23–24 and 30–31. Since round 11 Claude rereads
  those systems, but the cap of 20 cents covers about two of its five (page 1: bars 12–14
  right, bar 9 left at the cap before the spending order was changed).
- **Irish Blessing, bar 20 (printed):** the tenor's whole note F over the lead's eighths
  is missing (the measure still adds up, so Claude does not read it), and the long slur
  from the first eighth to bar 21 is read only at its end, from the last eighth; this PDF
  draws no curves to correct it from.
- **Words printed above a staff for its upper voice** (Irish Blessing, bar 20: "Hold you
  in the palm of His hand.", the tenor's words for its eighths) are read by Audiveris as a
  direction, which `tidy.py` drops as longer than four words. The words under that staff,
  which Audiveris missed, are added from the PDF since 2026-11-29.
- **A pickup printed as bar 1** (Irish Blessing) is numbered 0 like any pickup, so every
  bar number is one less than printed.
- **Letters a PDF's font maps to control characters are lost:** ניגע אל החלום stores a
  final nun (ן) as `0x11` and a hyphen as `0x12`, so "זמן" comes out "זמ" and "בין" "בי",
  both in the words Audiveris read and in those added from the PDF.
- **The PDF's words can come out garbled:** Fair Phyllis's bass, bar 13, sang "teraf" for
  "af-ter" after the PDF's text replaced Audiveris's syllables (round 11; Claude's reading
  mended it there only).
- **Words split as the PDF prints them** (round 12): a word the PDF prints in syllables
  without a hyphen stays two words ("oth er", Fly Me to the Moon), and words it prints
  without spaces stay one ("Welcometothenew").
- **Lyric coverage** was below 75% of the letters on Michtav le-achi, ניגע אל החלום and
  Hurricane in round 5 and has not been measured since round 6 took whole words from the
  text layer.

## Scans, photos and handwriting (Claude)

- **A measure Claude writes that the draft lacks** goes after the measure before it since
  2026-12-01 (`reader.join_extra`), but is still left out, with a line in the log, where it or
  the measure before is not whole bars or a measure of the draft is not in the answer. In
  such a system Audiveris's pitches are no longer weighed against Claude's.
- **Hairpins are not asked for with a draft** (step 19, put off 2026-12-01): a change to the
  request for a system makes the kept answers of every scan useless for the replay, and
  running the six scans read with a draft again costs about $4 (pages 1-2). To be done
  together with whatever else the next readings show missing from that request.
- **האדון הרופא (round 13):** hairpins (bars 11 and 34) and falls (bar 17) are missing.
- **A hyphen missed in a word** that the song has too seldom stays missed (Ave verum corpus,
  bar 17: "ra tum").
- **Notes both readers have wrong, or only Claude has,** are not looked at again: where the
  draft has no note to set against Claude's (All My Loving, bar 10: the second tenor's A
  sharp), or its rhythm has left Claude's. Ties over a system break are not looked at either.
- **Audiveris's pitches by order:** on a staff of one voice `reader.measured` pairs Claude's
  notes with the draft's by order where both sing as many, also where their rhythms differ
  (right in אתה הצבת, bar 9).
- **A key Claude misjudges** (All My Loving: every A as A♯, in two systems of each run, under
  four sharps) gets a second look since 2026-12-01, which put both right. One given to a
  note or two is looked at only where the draft has that note.
- **All My Loving, pages 1-2**, besides: a hyphen after "Close" in bar 1. The first bar of B2,
  a third low in one run, was right in the next.
- **Claude reads differently each run.** Thinking, or two readings compared, may steady
  it, at two to three times the cost; higher effort read handwriting worse (round 8).
- **Handwriting:** on נערה במשקפים, five readings of systems 2 and 3 got 24 to 34 of 40
  notes right, mostly a step or a third off, in other places each time; the composer's
  name, in small cursive, is missed or misread.
- **`01 - אתה הצבת`** (every note and syllable right, round 16): bar 8's fermata belongs to
  the "(Finis 𝄐)" under it but goes to the system above, in Audiveris's reading too, so
  comparing the two does not find it; "Kanon" above the first staff is missing; a slur
  that goes on over a system break ends at it.
- **Verses above the systems** (round 9): Claude reads one system at a time, so a line
  that starts on a pickup at the end of the system above starts a note late; the
  syllables are its guess, and the same tune in two systems can have them on other notes
  (Agni Parthene, systems 1 and 2). In some systems Claude leaves out the lines' commas
  and full stops (two of six, round 16). Only `reader.py` reads verses, not `fresh.py`.
- **Part names on scans** are those Claude reads beside the first system (since 2026-12-01);
  a staff without a label there, such as a solo that enters later, is still named from its
  clef and range (Imagine: the solo is "Mezzo-soprano").
- **Pages Audiveris finds no staves on** (Eternal Hope, about 3 pixels between lines; Secure,
  about 4, whose spacing is misjudged as 8) fail, though Claude might read them whole.
- **All Star** (6 pixels, 16 colors): all bars, rhythms and nearly all words, but wrong pitches
  in many bars, not counted.
- **Ties of some notes of a chord** (Siyahamba, bars 5–6: the tenor's B): the notation ties an
  event as a whole; only a note with a syllable of its own is known not to be tied.
- **Where both readings of a place are wrong** Claude says "neither" and has nowhere to write
  what it sees (All Star, bar 4). Both of these wait for the next change to the requests.
- **The second look at measures that do not add up** still pads other short measures that may
  be meant.
- **Diminuendo under the bass staff** in האדון הרופא, not above it: music21 reads
  Audiveris's `placement="above"` on a wedge as below.
- **Refusals:** a refused request leaves that step's reading to Audiveris. The API offers
  server-side fallbacks to another model, which are not turned on. Claude Opus 5.5's effort
  defaults to `medium`, which the code leaves as it is.

## A page from the middle of a song (round 17)

Page 3 of twelve songs, run alone. An upload is a song of its own (the owner's choice,
2026-12-02), so a lone page from the middle keeps these faults; to test later pages,
`eval/later.py` runs them as the first pages left the song, which takes all but the last
two items away.

- **Taken for a scan:** a notation program's PDF counts as one only where its text holds a
  credit, so a page without a title is read as a scan (five of ten: Hurricane, Michtav
  le-achi, Somethin' Stupid, VCT Radioactive, You Will Be Found): Claude reads every system,
  and Audiveris's beams and slurs are dropped.
- **No meter:** a page that prints none gets none, and music21 beams nothing without one;
  seven of the twelve came out without a single beam.
- **Bars from 1:** the first bar is numbered 1, not as printed (37 on ניגע אל החלום).
- **Names:** Claude's labels are used on scans only (Mamma Mia: "S" named Mezzo-soprano 1;
  נועדת לי: "S", "M" as "Soprano, Alto" 1 and 2); four staves without labels are SATB even
  where three are octave treble (All My Loving, a men's choir); two voices on an octave
  treble staff are "Soprano, Alto" (Lida Rose); "M.S.", "F.S." (male and female solo) are
  named from their range (You Will Be Found).
- **A section in other clefs** at the end of the upload is short, so the clef rule takes it
  for a misreading (Lida Rose: the women's five bars an octave low); Audiveris does not read
  a bass clef with an 8 above.
- **Chord symbols with a flat** printed again as words, the flat as a box (נועדת לי: Gm7♭5,
  G♭maj7); "Verse 1" in a box taken for a credit.
- **Words between two systems** where a system hides a staff: the rule that gives them to
  the lower system compares staff 1, not the highest shown (האדון הרופא pages 1-3: "A" and
  the segno on bar 2's bass).

Not of the middle page:

- **On a notation program's PDF a measure that adds up is never looked at:** VCT
  Radioactive, bar 9, the second alto's last note is D, not C sharp, and its tie is lost;
  read as a scan, with Claude on every system, it was right.

- **Somethin' Stupid's voices are an octave high**, pages 1-2 included: Audiveris reads their
  octave treble clefs as treble, and the first system, which Claude checks, shows only the
  piano.
- **ניגע אל החלום** has lyric lines numbered up to 7 in a song of one verse (Audiveris's
  lines at other heights), and the cap left bar 46 without its 2/4.

## The editor

- The line editor cannot add syllables that recognition missed (the count of syllables
  typed must match); add those by clicking the note.
- The edit box can cover the staff below the clicked note (phase 2; not checked since).

## The server and the command line

- **Memory:** the second reading loads the pages again for its crops, which with a key
  briefly doubles the pages held on the server; memory on Railway has not been checked
  against the sizing table.
- **No CAPTCHA and no volume:** a restart or redeploy loses jobs and results. See
  [deployment.md](deployment.md).
- **The command line's redirected output**, UTF-8 since 2026-12-01, was not tried in PowerShell.

## The code

Seen in the tidy-up and left as they are:

- **Two patterns for chord names**, `chords.CHORD_NAME` (a PDF's chord symbols) and
  `pagetext.CHORD_SYMBOL` (the words on a page), take different names; joining them would
  change results.
- **`clefs.py` and `reread.py`** both read notes again under another clef: one undoes
  Audiveris's misread clefs, the other follows the clef the user or Claude gave.
- **`structure.py`** sets a variable it does not use (`new`; ruff F841).
