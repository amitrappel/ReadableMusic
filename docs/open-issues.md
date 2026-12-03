# Open issues

What is known to be wrong or missing. Where an item names a sample, it was seen there.
Rechecked on 2026-12-02 (round 17): the items of rounds 13 to 17 against the current
outputs; older ones carry the round they were last seen in, and are rechecked when their
song is next in hand. Fixed items are removed; [history.md](history.md) keeps their story.

## After step 19 (2026-12-02)

Step 19 asked Claude for hairpins and for ties note by note on scans, had it write what it
sees where neither reading is right, and reads the clefs of staves the first system hides.
Left over:

- **Somethin' Stupid's voices** are in octave treble now, but named Mezzo-soprano and
  Soprano: on a notation program's PDF the first page's clefs are applied after the parts
  are named from their range.
- **"Neither" with what Claude sees** was first given on All Star (step 23: four places, two
  of them checked right, two not checkable at 6 pixels a staff space).
- **Falls** (האדון הרופא, bar 17) are not asked for.
- **New readings, new mistakes:** the ten scans read again have mistakes the readings before
  did not, where both readers agree or only Claude has the note: האדון הרופא bar 28 (E for
  E flat, also in the pages 1-3 run), Siyahamba bar 2 (the bass's A for C), Imagine bar 4
  (the tenor's B for C, four times), Poor Wayfaring Stranger bar 3 (the words a note early,
  an alto note); hyphens: האדון הרופא bar 11 "sha ru", אתה הצבת bar 24 "re-". They mended
  as many (All My Loving bar 10's A sharp and bar 1's "Close-", Ave verum corpus bar 17's
  "ra-tum", אתה הצבת's "Kanon", Poor Wayfaring Stranger bars 2 and 4).

## Recognition (Audiveris)

- **Claude counts a staff too many** in systems of nine (Michtav le-achi page 2, נועדת לי
  page 1: 10), and a bar too few on האדון הרופא page 2 (system 3 has 4). There Audiveris
  was right, but for a staff it missed in one system of Michtav's. It costs a second
  reading, a minute a page, which is kept only where it agrees better; Michtav's second
  reading fails in Audiveris (`purgeVoices`, a null measure), and the first is kept.
- **A staff that ends before the others of its system** makes Audiveris fail with that same
  error (a test page whose bass was a bar short, 2026-12-01); the site then says that
  Audiveris could not read the pages.
- **Barlines missed** shift every later measure. Where Claude reads the system, a measure
  that adds up to two bars is split again (on a notation program's PDF as far as the cap
  allows); without Claude nothing mends it (BWV 10.7 degraded scan: 21 measures for 22).
  There Audiveris found the barline but missed the time signature and put the barline
  inside a merged measure; reading the page again would not help (round 10).
- **Barlines drawn between the staves only** (Renaissance style): without a key, Audiveris
  finds 14 of the 43 measures of Fair Phyllis; with one, all 43 (round 10).
- **A second reading** reads the whole book again, about a minute a page, where only the
  pages changed need it; and it knows two changes only (firmer staff lines, barlines drawn
  through the staves). Staff lines on grey paper are not firmed (round 10).
- **Pages Audiveris finds no staves on** (Eternal Hope, about 3 pixels between lines; Secure,
  about 4, whose spacing is misjudged as 8) fail, though Claude might read them whole
  (round 15).
- **A bass clef with an 8 above** is not read (Lida Rose, page 3: the women's lower part an
  octave low; round 17).
- **Two-note chords on one staff** sometimes lose a note (phase 0; not measured since).
- **Without Claude's reading** (no key): in pictures of about 100 DPI dotted halves lose
  their dot (Agni Parthene: 14), and words printed between the systems are dropped, their
  letters and accents read as staccato dots, a mordent, *p* and *pp* (round 9). OCR reads
  only the text above the first staff and below the last.

## A notation program's PDF

- **A measure that adds up is never looked at** (round 17): VCT Radioactive, bar 9, the
  second alto's last note is D, not C sharp, and its tie is lost; read as a scan, with
  Claude on every system, it was right. **Measures Audiveris left out of a part** are
  written as rests, which add up, so they stay empty; the log names them.
- **The cap of 20 cents** leaves measures as Audiveris read them: Fair Phyllis (about two of
  its five systems: its bars of three quarters, 33–34 and 36–41, read under 2/2, and
  misread rhythms in bars 9, 12–14, 23–24, 30–31; round 11), ניגע אל החלום (bar 46's 2/4,
  round 17), Michtav le-achi (page 3, bar 7).
- **Music fonts not read:** MuseScore 2 (`MScore-20`, Somethin' Stupid) and LilyPond
  (`Emmentaler`, Fair Phyllis) use codes of their own for accidentals, and Ave verum
  corpus draws every symbol as a path. Their ties are read.
- **Slurs:** a slur half at a system break is not added from the drawing, and a slur to a
  note Audiveris did not read is lost with it. A page that does not draw its slurs as flat
  filled curves (Irish Blessing) keeps Audiveris's slurs unchecked. On scans Audiveris's
  slurs are dropped, unless Claude reads every system.
- **Irish Blessing, bar 20 (printed):** the tenor's whole note F over the lead's eighths is
  missing (the measure adds up), and the long slur from the first eighth to bar 21 is read
  only at its end. The words printed above that staff for its upper voice ("Hold you in
  the palm of His hand.") are read as a direction and dropped as longer than four words.
- **A pickup printed as bar 1** (Irish Blessing) is numbered 0 like any pickup, so every
  bar number is one less than printed.
- **Lyrics:**
  - letters a PDF's font maps to control characters are lost: ניגע אל החלום stores a final
    nun (ן) as `0x11` and a hyphen as `0x12`, so "זמן" comes out "זמ" (round 17: final mem
    too, "רום" as "רו");
  - ניגע אל החלום has lyric lines numbered up to 7 in a song of one verse, Audiveris's lines
    at other heights (round 17);
  - the PDF's words can come out garbled (Fair Phyllis's bass, bar 13: "teraf" for
    "af-ter"; round 11);
  - a word the PDF prints in syllables without a hyphen stays two words ("oth er", Fly Me to
    the Moon), and words printed without spaces stay one ("Welcometothenew"; round 12);
  - syllables Audiveris did not detect at all are added from the PDF (`pdf._add_lyrics`),
    but only under a staff and on a chord within an interline across; on scans they stay
    missing where Claude does not read the system;
  - Hebrew lyrics are read with the English OCR model, which splits them wrongly; the text
    layer mends the letters but not the split;
  - lyric coverage was below 75% of the letters on Michtav le-achi, ניגע אל החלום and
    Hurricane in round 5 and has not been measured since.
- **Credits:** a Hebrew credit repaired by OCR can come out garbled: the arranger of ניגע
  אל החלום, pages 1-2, is "שר צבי :" for "צבי שרף" (rechecked round 17). Claude's reading
  of the first page has the credits, but on these PDFs they are not used.
- **Chord symbols with a flat** are printed again as words, the flat as a box (נועדת לי,
  page 3: Gm7♭5, G♭maj7; round 17).

## Scans, photos and handwriting (Claude)

- **Notes both readers have wrong, or only Claude has,** are not looked at again: where the
  draft has no note to set against Claude's (Siyahamba, bar 2: the bass's A for C; All My
  Loving, page 3, bar 2; Imagine, bar 4: the tenor's last B), or has the same wrong one.
  Where the rhythms part, the notes are matched in order since step 23. Ties over a system
  break are not looked at either.
- **A disputed place judged wrong** (האדון הרופא, bar 28): of two heads a second apart, side
  by side, with one natural printed for the upper (F, after an F flat), Claude placed the
  natural at the lower and chose E natural; the first wrong judgment in 46 such places.
- **A measure Claude writes that the draft lacks** goes after the measure before it
  (`reader.join_extra`), but is still left out, with a line in the log, where it or the
  measure before is not whole bars or a measure of the draft is not in the answer. In such
  a system Audiveris's pitches are not weighed against Claude's.
- **Audiveris's pitches by order:** on a staff of one voice `reader.measured` pairs Claude's
  notes with the draft's by order where both sing as many, also where their rhythms differ
  (right in אתה הצבת, bar 9, but a risk elsewhere).
- **The second look at measures that do not add up** still pads other short measures that
  may be meant.
- **A key Claude misjudges** on a note or two is looked at only where the draft has that
  note; over a whole system it gets a second look (All My Loving, every A as A♯, put
  right).
- **Claude reads differently each run.** Thinking, or two readings compared, may steady
  it, at two to three times the cost; higher effort read handwriting worse (round 8).
- **Handwriting:** on נערה במשקפים, five readings of systems 2 and 3 got 24 to 34 of 40
  notes right, mostly a step or a third off, in other places each time; the composer's
  name, in small cursive, is missed or misread.
- **Marks between two systems** can go to the system above: אתה הצבת's bar 8 has the
  fermata of the "(Finis 𝄐)" printed under it, which belongs to bar 12 (Audiveris does
  the same, so comparing the two does not find it); a slur that goes on over a system break
  ends at it (round 16).
- **Verses printed above the systems** (round 9): Claude reads one system at a time, so a
  line that starts on a pickup at the end of the system above starts a note late; the
  syllables are its guess, and the same tune in two systems can have them on other notes
  (Agni Parthene, systems 1 and 2); in some systems it leaves out the lines' commas and
  full stops (round 16). Only `reader.py` reads verses, not `fresh.py`.
- **Part names on scans** are those Claude reads beside the first system; a staff without
  a label there, such as a solo that enters later, is named from its clef and range
  (Imagine: the solo is "Mezzo-soprano").
- **All Star** (6 pixels, 16 colors): all bars, rhythms and nearly all words, but wrong
  pitches in many bars, not counted (round 15).
- **Hairpins are placed below the staff** (האדון הרופא), Audiveris's and Claude's alike
  (rechecked after step 19).
- **Refusals:** a refused request leaves that step's reading to Audiveris. The API offers
  server-side fallbacks to another model, which are not turned on. Claude Opus 5.5's effort
  defaults to `medium`, which the code leaves as it is.

## A page uploaded alone from the middle of a song (round 17)

An upload is a song of its own (the owner's choice, 2026-12-02), so a lone page from the
middle has none of what page 1 gives. `eval/later.py` tests later pages as the first pages
left the song, where none of these happens.

- **Taken for a scan:** a notation program's PDF counts as one only where its text holds a
  credit, so a page without a title is read as a scan (five of ten): Claude reads every
  system, and Audiveris's beams and slurs are dropped.
- **No meter:** a page that prints none gets none, and music21 beams nothing without one
  (seven of twelve without a single beam).
- **Bars from 1,** not as printed (37 on ניגע אל החלום).
- **Names:** Claude's labels are used on scans only (Mamma Mia: "S" named Mezzo-soprano 1);
  four staves without labels are SATB even where three are octave treble (All My Loving, a
  men's choir); two voices on an octave treble staff are "Soprano, Alto" (Lida Rose);
  "M.S.", "F.S." are named from their range (You Will Be Found).
- **A section in other clefs** at the end of the upload is short, so the clef rule takes it
  for a misreading (Lida Rose: the women's five bars an octave low); "Verse 1" in a box is
  taken for a credit (נועדת לי).

## The site as a newcomer meets it (step 24, 2026-12-02)

Seen in a browser at desktop and phone widths, on finished samples; step 24 fixed the
downloads without the edits, the panels cut off on a phone, the clef rows run together,
every file named `score` and the upload page's "Lyrics in English for now"; step 25 laid
the score out for a phone.

- **A note without a lyric is tapped on its notehead,** about 6 pixels wide on a phone;
  syllables are wider. Taps were tried in an emulated phone, not with a finger.
- **The dashed upload box takes no dropped file** (from the code, not tried by hand): only
  the small "Choose Files" button does; a PDF dropped elsewhere in it is opened by the
  browser, away from the site.
- **A song of more than 10 pages** is converted over days, in pieces that stay apart until
  songs in parts are built (steps 30 and 31); the owner can give an account more pages.
- **Google's sign-in page shows the site's address,** not its name, until Google reviews
  the app's branding (deployment.md).
- **Nothing says that notes are not corrected here,** nor where (MuseScore opens the
  MusicXML).
- **The original is not shown** while the page asks to check the lyrics, though since step
  26 the uploaded pages are kept beside the result.
- **No undo,** but reloading the page before saving.

## The editor

- The line editor cannot add syllables that recognition missed (the count of syllables
  typed must match); add those by clicking the note.
- The edit box covers the staff below the clicked note (seen 2026-12-02).

## The server and the command line

- **Memory:** the second reading loads the pages again for its crops, which with a key
  briefly doubles the pages held on the server; memory on Railway has not been checked
  against the sizing table.
- **No CAPTCHA,** and a volume but no copy of it yet (step 28). See
  [deployment.md](deployment.md).
- **Signing out** clears the cookie in that browser only: a copy of it signs in for 30 days
  after it was last set, or until the account is deleted.
- **The accounts command** needs the Railway CLI and an SSH key, not set up yet; the first
  request to delete an account will need them.
- **The command line's redirected output**, UTF-8 since 2026-12-01, was not tried in
  PowerShell.

## The code

Seen in the tidy-up and left as they are:

- **Two patterns for chord names**, `chords.CHORD_NAME` (a PDF's chord symbols) and
  `pagetext.CHORD_SYMBOL` (the words on a page), take different names; joining them would
  change results.
- **`clefs.py` and `reread.py`** both read notes again under another clef: one undoes
  Audiveris's misread clefs, the other follows the clef the user or Claude gave.
- **`structure.py`** sets a variable it does not use (`new`; ruff F841).
