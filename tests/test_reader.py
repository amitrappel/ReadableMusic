import xml.etree.ElementTree as ET

import music21 as m21
from PIL import Image, ImageDraw

from test_notation import note

from readablemusic.chords import Chord, add_chords, chord_symbol
from readablemusic.notation import parse_event, parse_voice, shared, voices_of
from readablemusic.reader import (
    apply,
    doubts,
    keep_syllables,
    level,
    measured,
    octaves,
    off_key,
    unsure,
    whole_voices,
)


def test_a_lone_note_on_a_staff_of_two_parts_is_sung_by_both():
    # Siyahamba's third measure: a chord on one stem, then notes with a stem up and a stem down.
    voices = shared(parse_voice("D4+G4 4t, E4 4t [kwen-], D4 4t~, D4 8, G4+C5 4, G4+B4 8", 24))
    assert [[(ev["pitches"], ev["tie"], ev["hidden"]) for ev in v] for v in voices] == [
        [(["D4", "G4"], False, False), (["E4"], False, False), (["D4"], True, False), (["D4"], False, False),
         (["G4", "C5"], False, False), (["G4", "B4"], False, False)],
        [([], False, True), (["E4"], False, False), (["D4"], True, False), (["D4"], False, False),
         ([], False, True), ([], False, True)]]
    assert not voices[1][1]["lyrics"]
    # Only where the staff's notes are mostly chords: a melody keeps one voice.
    parts = [ET.fromstring("<part id='P1'><measure number='0'><attributes><divisions>24</divisions></attributes>"
                           f"{note('G4', 'whole', 96)}</measure></part>") for _ in range(2)]
    answer = {"measures": [{"number": "0", "staves": [{"staff": 1, "voices": ["G4+B4 2, A4 2"]},
                                                      {"staff": 2, "voices": ["G4 2, A4 2"]}]}],
              "chords": [], "texts": [], "endings": [], "repeats": []}
    apply(parts, [[0]], [answer], log=lambda m: None)
    assert [sorted(set(n.findtext("voice") for n in part.iter("note"))) for part in parts] == [["1", "2"], ["1"]]


def test_words_seen_by_two_systems_are_printed_once():
    parts = [ET.fromstring("<part id='P1'>" + "".join(
        f"<measure number='{k}'><attributes><divisions>24</divisions></attributes>{note('G4', 'whole', 96)}</measure>"
        for k in range(2)) + "</part>")]
    voice = {"staff": 1, "voices": ["G4 1"]}
    answers = [{"measures": [{"number": "0", "staves": [voice]}], "chords": [], "endings": [],
                "texts": [{"measure": "0", "quarters": 0, "staff": 1, "above": False, "text": "Last time, end"}]},
               {"measures": [{"number": "1", "staves": [voice]}], "chords": [], "endings": [],
                "texts": [{"measure": "1", "quarters": 0, "staff": 1, "above": True, "text": "Last time, end"}]}]
    rewritten, _ = apply(parts, [[0], [1]], answers, log=lambda m: None)
    assert rewritten == {(0, 0), (0, 1)}
    assert [len(m.findall("direction")) for m in parts[0].findall("measure")] == [0, 1]


def test_words_between_systems_that_hide_a_staff_are_printed_once():
    # האדון הרופא, pages 1-3: the staves of page 3's solo are hidden in the systems before, so
    # the "A" over the second system is above its staff 2, not 1, and below the first's staff 3.
    hidden = "<staff-details print-object='no'/>"
    parts = [ET.fromstring(f"<part id='P{p}'>" + "".join(
        f"<measure number='{k}'><attributes><divisions>24</divisions>{hidden if p == 1 else ''}</attributes>"
        f"{note('G4', 'whole', 96)}</measure>" for k in range(2)) + "</part>") for p in (1, 2, 3)]
    staves = [{"staff": s, "voices": ["G4 1"]} for s in (1, 2, 3)]
    answers = [{"measures": [{"number": "0", "staves": staves}], "chords": [], "endings": [],
                "texts": [{"measure": "0", "quarters": 0, "staff": 3, "above": False, "text": "A"}]},
               {"measures": [{"number": "1", "staves": staves}], "chords": [], "endings": [],
                "texts": [{"measure": "1", "quarters": 0, "staff": 2, "above": True, "text": "A"}]}]
    apply(parts, [[0], [1]], answers, log=lambda m: None)
    assert [[len(m.findall("direction")) for m in part.findall("measure")] for part in parts] == [[0, 0], [0, 1], [0, 0]]


def test_chord_symbols_keep_their_printed_spelling():
    symbol = chord_symbol("B♭m7/A♭")
    assert (symbol.root().name, symbol.bass().name, symbol.chordKindStr) == ("B-", "A-", "m7")
    assert chord_symbol("Gm7b5").chordKindStr == "m7b5" and chord_symbol("hamba") is None
    part = m21.stream.Part([m21.stream.Measure([m21.note.Note("G4", quarterLength=4)])])
    score = m21.stream.Score([part])
    assert add_chords(score, [Chord(0, 2.5, "D7"), Chord(0, 0, "G"), Chord(5, 0, "C")]) == 2
    assert [(h.offset, h.figure) for h in part.recurse().getElementsByClass(m21.harmony.ChordSymbol)] == \
        [(0.0, "G"), (2.5, "D7")]


def test_chord_names_are_told_from_words():
    from readablemusic.chords import CHORD_NAME
    assert all(CHORD_NAME.fullmatch(name) for name in ["G", "D7", "B♭m7/A♭", "Gm7♭5", "F+7", "Esus4", "Fmaj7"])
    assert not any(CHORD_NAME.fullmatch(word) for word in ["Am-", "Be", "Ba", "hamba", "Tune:"])


def test_chord_symbols_are_flattened_for_the_pdf():
    from readablemusic.engrave import _for_reportlab
    svg = ('<g id="h" class="harm"><text x="5" y="8" font-size="0px"><tspan class="text">'
           '<tspan font-size="405px">B</tspan><tspan font-family="Leipzig" font-size="720px"></tspan>'
           '<tspan font-size="405px">m7/A</tspan><tspan font-family="Leipzig" font-size="720px"></tspan>'
           '</tspan></text></g>')
    assert '<text x="5" y="8" font-size="405px">Bbm7/Ab</text>' in _for_reportlab(svg)
    assert not chord_symbol("Gm7b5").chordStepModifications


def eighths(count, notes):
    """A part of 3/8 measures, the first with its attributes, each holding notes."""
    head = "<attributes><divisions>24</divisions><time><beats>3</beats><beat-type>8</beat-type></time></attributes>"
    return ET.fromstring("<part id='P1'>" + "".join(
        f"<measure number='{k + 1}'>{head if k == 0 else ''}{notes[k]}</measure>" for k in range(count)) + "</part>")


def answer_of(*measures, texts=()):
    return {"measures": [{"number": str(k), "staves": [{"staff": 1, "voices": [v]}]} for k, v in measures],
            "chords": [], "texts": list(texts), "endings": [], "repeats": []}


def test_fermatas_and_slurs_are_written_and_slurs_numbered_across_measures():
    ev = parse_event("G4 8.^)( [rez]", 24)
    assert (ev["dots"], ev["fermata"], ev["slurs"], ev["lyrics"]) == (1, True, (1, 1), {1: "rez"})
    part = eighths(3, [note("C6", "quarter", 24) + note("C6", "eighth", 12)] * 3)
    # An end with no start is dropped, a slur goes on over the barline, one that never ends is dropped.
    apply([part], [[0, 1, 2]], [answer_of((1, "G4 4)(, A4 8)("), (2, "B4 4), C5 8^("), (3, "D5 4, E5 8"))],
          log=lambda m: None)
    slurs = [(n.findtext("pitch/step"), [(x.get("type"), x.get("number")) for x in n.iter("slur")])
             for n in part.iter("note")]
    assert slurs == [("G", [("start", "1")]), ("A", [("stop", "1"), ("start", "1")]), ("B", [("stop", "1")]),
                     ("C", []), ("D", []), ("E", [])]
    assert [n.findtext("pitch/step") for n in part.iter("note") if n.find("notations/fermata") is not None] == ["C"]


def test_a_measure_holding_two_where_audiveris_missed_a_barline_is_split():
    # אתה הצבת, bar 21: two bars of 3/8 read as one.
    end = "<barline location='right'><bar-style>light-heavy</bar-style></barline>"
    part = eighths(2, [note("C4", "quarter", 24) + note("D4", "eighth", 12), note("C4", "half", 72) + end])
    text = {"measure": "2", "quarters": 2.0, "staff": 1, "above": True, "text": "rit."}
    rewritten, _ = apply([part], [[0, 1]], [answer_of((1, "C4 4, D4 8"), (2, "C4 8 [me-], C4 4^ [cha], F4 8 [al], "
                                                                          "G4 8 [ti-], F4 8 [ten]"), texts=[text])],
                         log=lambda m: None)
    measures = part.findall("measure")
    assert [m.get("number") for m in measures] == ["1", "2", "3"] and rewritten == {(0, 0), (0, 1), (0, 2)}
    assert [voices_of(m, 24)["1"] for m in measures[1:]] == [["C4 8", "C4 4"], ["F4 8", "G4 8", "F4 8"]]
    assert measures[1].find("barline") is None and measures[2].findtext("barline/bar-style") == "light-heavy"
    assert measures[2].findtext("direction/direction-type/words") == "rit."
    assert measures[2].find("note/lyric/text").text == "al"


def test_audiveris_pitch_is_kept_a_step_from_claudes_on_the_staff():
    # אתה הצבת, bar 22: Claude read E flat on the bottom line as D, and the C on its ledger line rightly.
    events = parse_voice("C4 8 [le-], F4 8, D4 8 [ját]", 24)
    assert measured({1: [events]}, {1: [parse_voice("D4 4., F4 4, Eb4 4", 24)]}, {1: 30}) == 1
    assert [ev["pitches"] for ev in events] == [["C4"], ["F4"], ["Eb4"]]
    # Only where the notes pair off, and a chord only where it then clashes less.
    assert measured({1: [parse_voice("C5 4, D5 16, C5 16", 24)]}, {1: [parse_voice("D5 4, C5 4", 24)]}, {1: 30}) == 0
    assert measured({1: [parse_voice("G4+B4 4, C5 8", 24)]}, {1: [parse_voice("A4+C5 4, C5 8", 24)]}, {1: 30}) == 0


def test_the_reading_that_clashes_less_with_the_other_voices_wins():
    # האדון הרופא, bar 4: Claude read the alto's Eb4+G4 as D4+F4, under the sopranos' Eb5,
    # on a staff Audiveris read in three voices.
    alto = parse_voice("Gb4+Bb4 4, D4+F4 4", 24)
    read = {1: [parse_voice("Eb5 4, Eb5 4", 24), alto], 2: [parse_voice("Bb3 2", 24)]}
    drafted = {1: [parse_voice("Eb5 4, s 4", 24), parse_voice("G4+Bb4 4, Eb4+G4 4", 24), parse_voice("s 4, Eb5 4", 24)]}
    assert measured(read, drafted, {1: 30, 2: 18}) == 2
    assert [ev["pitches"] for ev in alto] == [["Gb4", "Bb4"], ["Eb4", "G4"]]
    # Bar 8: Audiveris read the tenor's last Eb a step low, which clashes with the altos' C.
    tenor = parse_voice("Db3 8, Eb3 8", 24)
    read = {1: [parse_voice("Bb3+Ab4 8, C4+Ab4 8", 24)], 2: [tenor]}
    assert measured(read, {2: [parse_voice("Db3 8, Db3 8", 24)]}, {1: 30, 2: 23}) == 0
    assert tenor[1]["pitches"] == ["Eb3"]


def test_claude_looks_again_at_measures_that_do_not_add_up():
    part = eighths(4, [note("G4", "eighth", 12)] * 4)
    answer = answer_of((1, "C4 8"), (2, "Eb5 4, Eb5 4"), (3, "C4 8, C4 4, F4 8, G4 8, F4 8"), (4, "D4 4, D4 8, r 8"))
    # The first measure may be a pickup, and the third holds two.
    assert doubts(answer, [part], {"1": 0, "2": 1, "3": 2, "4": 3}) == [
        "- measure 2, staff 1, voice 1: its notes add up to 4 eighths, but a measure of 3/8 has 3",
        "- measure 4, staff 1, voice 1: its notes add up to 4 eighths, but a measure of 3/8 has 3"]
    assert doubts(answer_of((2, "Eb5 4 x")), [part], {"2": 1})[0].startswith("- measure 2, staff 1, voice 1: not an event")


def test_a_voice_cut_into_its_notes_is_whole_again():
    # האדון הרופא, bar 1: staff 3 listed twice, its soprano as five voices of one note.
    def voices(*staves):
        answer = whole_voices({"measures": [{"number": "1", "staves": [{"staff": s, "voices": list(v)} for s, v in staves]}]})
        return [(s["staff"], s["voices"]) for s in answer["measures"][0]["staves"]]
    notes = ["Eb5 4 [pa]", "Eb5 4 [pa]", "Eb5 4 [pa]", "Eb5 8 [pa]", "Eb5 8~ [ra]"]
    alto, bass = "Ab4+Bb4 4, G4+Bb4 2.", "C4 1"
    assert voices((3, notes), (3, [alto]), (5, [bass])) == [(3, [", ".join(notes), alto]), (5, [bass])]
    # Not two short voices, which may sound together, nor notes that do not fill the measure.
    assert voices((1, ["E5 2", "C5 2"]), (2, [bass])) == [(1, ["E5 2", "C5 2"]), (2, [bass])]
    assert voices((1, notes[:4]), (2, [bass])) == [(1, notes[:4]), (2, [bass])]
    assert voices((1, ["E5 2, D5 4", "x", "r 4"]), (2, [bass])) == [(1, ["E5 2, D5 4", "x", "r 4"]), (2, [bass])]
    # What is left so is looked at again, also in the first measure, which may be short.
    part = fours([note("G4", "whole", 96)] * 2)
    answer = {"measures": [{"number": "0", "staves": [{"staff": 1, "voices": ["E5 2", "C5 1"]}]}]}
    assert doubts(answer, [part], {"0": 0}) == ["- measure 0: its voices do not all last as long"]


def test_the_drafts_pitches_are_weighed_for_the_same_notes_only():
    # All My Loving, bar 9: the draft missed a tie, so as many events are not the same notes.
    tenor = parse_voice("F#3 4, r 8, A3 8~, A3 4, G#3 8, F#3 8~", 24)
    draft = parse_voice("F#3 4, A3 8, G#3 8, F#3 8~, F#3 2", 24)
    assert measured({1: [tenor]}, {1: [draft]}, {1: 23}) == 0
    # Its bars 4 and 6: the draft read the heads of tied notes, the tie under them, a step low.
    for ours, theirs in (("G#4 4., G#4 8~, G#4 8, F#4 4, E4 8~", "G#4 4., G#4 4, F#4 4, D#4 8"),
                         ("E4 4., E4 8~, E4 4, D#4 4", "E4 4., D#4 2, D#4 4")):
        assert measured({1: [parse_voice(ours, 24)]}, {1: [parse_voice(theirs, 24)]}, {1: 30}) == 0
    # אתה הצבת, bar 9: one voice of two notes in both, whatever their rhythm.
    tune = parse_voice("C5 4, Eb5 8", 24)
    assert measured({1: [tune]}, {1: [parse_voice("r 4, D5 4, G4+Eb5 4", 24)]}, {1: 30}) == 1
    assert tune[0]["pitches"] == ["D5"]
    # האדון הרופא, bar 2: a triplet in the draft's alto moved its later notes an eighth.
    soprano = parse_voice("Eb5 8, Eb5 8, Eb5 8, Eb5 8~, Eb5 8, Eb5 8, Eb5 8, Eb5 8", 24)
    alto = parse_voice("G4+Bb4 8, Gb4+Bb4 8, Gb4+Bb4 8, F4+Ab4 8~, F4+Ab4 8, Gb4+Bb4 8, F4+Ab4 8, Ab4+Bb4 8", 24)
    drafted = parse_voice("G4 8t, Gb4+Bb4 8t, Gb4+Bb4 8t, F4+Ab4 8~, F4+Ab4 8, Gb4+Bb4 8, F4+Ab4 8, Ab4+Bb4 8", 24)
    assert measured({1: [soprano, alto]}, {1: [soprano, drafted]}, {1: 30}) == 0


def test_a_tie_goes_on_in_another_of_audiveriss_parts():
    # האדון הרופא, bars 26-27: the top staff is Audiveris's first part in one system, its third in the next.
    hide = "<attributes><staff-details print-object='{}'/></attributes>"
    def part(name, *printed):
        head = "<attributes><divisions>24</divisions><time><beats>4</beats><beat-type>4</beat-type></time></attributes>"
        return ET.fromstring(f"<part id='{name}'>" + "".join(
            f"<measure number='{k}'>{head if k == 1 else ''}{hide.format(p)}{note('C5', 'whole', 96)}</measure>"
            for k, p in enumerate(printed, 1)) + "</part>")
    parts = [part("P1", "yes", "no"), part("P2", "no", "yes"), part("P3", "yes", "yes")]

    def answer(number, *voices):
        return {"measures": [{"number": number, "staves": [{"staff": s, "voices": [v]} for s, v in enumerate(voices, 1)]}],
                "chords": [], "texts": [], "endings": [], "repeats": []}
    apply(parts, [[0], [1]], [answer("1", "C5 1~", "r 1", "A3 1~"), answer("2", "r 1", "C5 1", "A3 1")], log=lambda m: None)
    ties = [[[t.get("type") for t in m.iter("tie")] for m in p.findall("measure")] for p in parts]
    assert ties == [[["start"], []], [[], ["stop"]], [["start"], ["stop"]]]


def test_words_within_the_last_note_are_printed_with_it():
    # האדון הרופא, bar 23: "D.S.", over the last rest's second half, was put after the barline.
    part = fours([note("G4", "whole", 96)] * 2)
    answer = answer_of((1, "G4 2., r 4"), texts=[{"measure": "1", "quarters": 3.5, "staff": 1, "above": False, "text": "D.S."}])
    apply([part], [[0, 1]], [answer], log=lambda m: None)
    second = part.findall("measure")[1]
    assert [c.tag for c in second] == ["note", "direction", "note"] and second.findtext(".//words") == "D.S."


def test_a_measure_cut_in_two_by_a_system_break_is_one(tmp_path, monkeypatch):
    # Siyahamba, bar 5: half of it ends a system, and half begins the next, without a barline between.
    from readablemusic import reader
    from readablemusic.audiveris import write_mxl
    from readablemusic.musicxml import parse

    whole, half = note("G4", "whole", 96), note("G4", "half", 48)
    part = fours([whole, half, "|" + half, whole, whole], first=1)
    part.findall("measure")[2].append(ET.fromstring("<barline location='right'><bar-style>light-light</bar-style></barline>"))
    mxl = tmp_path / "book.mxl"
    write_mxl(mxl, "book.xml", "<?xml version='1.0' encoding='UTF-8'?><score-partwise><part-list><score-part id='P1'>"
              f"<part-name>S</part-name></score-part></part-list>{ET.tostring(part, encoding='unicode')}</score-partwise>")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test")
    monkeypatch.setattr(reader, "page_systems", lambda omr, verses=False: [(0, 100, (0, 0, 100, 100), 0.0)] * 2)
    words = [{"measure": "3", "quarters": 1, "staff": 1, "above": True, "text": "rit."}]
    asked = []

    def ask(client, image, text, log, before=None, wrong=(), prompt=reader.PROMPT, schema=None):
        asked.append(bool(before))
        return {**(answer_of((1, "G4 1"), (2, "A4 4 [a], B4 4~ [b]")) if text.startswith("Measure 1:") else
                   answer_of((3, "B4 4, C5 4 [c]"), (4, "D5 1"), (5, "E5 1"), texts=words)), "cost": 0.05}
    monkeypatch.setattr(reader, "ask", ask)
    logged = []
    reader.read_again(mxl, tmp_path / "book.omr", lambda: [Image.new("L", (100, 100), 255)], log=lambda m: logged.append(str(m)))
    assert asked == [False, False]  # neither half is taken for a mistake
    assert "Joined 1 measure(s) that a system break cuts in two" in logged
    measures = list(parse(reader.read_mxl(mxl)[1])[1].iter("measure"))
    assert [(m.get("number"), voices_of(m, 24)["1"]) for m in measures] == [
        ("1", ["G4 1"]), ("2", ["A4 4", "B4 4~", "B4 4", "C5 4"]), ("3", ["D5 1"]), ("4", ["E5 1"])]
    two = measures[1]
    assert two.findtext("barline/bar-style") == "light-light" and measures[2].find("print") is not None
    assert [c.tag for c in two][:5] == ["note", "note", "note", "direction", "note"]  # "rit." is on the fourth quarter
    # Not two short measures that are no bar together, nor where one staff is whole.
    part = fours([whole, half, "|" + whole, whole], first=1)
    assert reader.broken([part], [[0, 1], [2, 3]], [answer_of((1, "G4 1"), (2, "A4 2")), answer_of((3, "B4 1"), (4, "C5 1"))]) == {}


def test_the_number_of_a_measure_in_a_box_is_not_printed_again():
    # Imagine, bar 5.
    part = fours([note("G4", "whole", 96)] * 2, first=5)
    texts = [{"measure": "5", "quarters": 0, "staff": 1, "above": True, "text": t} for t in ("5", "Solo 1", "72", "①")]
    apply([part], [[0, 1]], [answer_of((5, "G4 1"), texts=texts)], log=lambda m: None)
    assert [w.text for w in part.iter("words")] == ["Solo 1", "72", "1"]  # the last in a circle, a canon's entry


def test_a_note_with_a_syllable_of_its_own_is_not_tied_to_the_one_before():
    # Siyahamba, bars 6-7: the soprano's G is tied on, and the alto's D sings the next syllable.
    part = fours([note("G4", "whole", 96)] * 3)
    answer = {**answer_of((1, "D4+G4 1~ [khos']")), "measures": [
        {"number": "1", "staves": [{"staff": 1, "voices": ["D4+G4 1~ [khos']"]}]},
        {"number": "2", "staves": [{"staff": 1, "voices": ["G4 1", "D4 2 [nyen'], E4 2"]}]}]}
    apply([part], [[0, 1, 2]], [answer], log=lambda m: None)
    one, two = part.findall("measure")[1:3]
    assert [(n.findtext("pitch/step"), [t.get("type") for t in n.iter("tie")]) for m in (one, two) for n in m.iter("note")] == [
        ("D", []), ("G", ["start"]), ("G", ["stop"]), ("D", []), ("E", [])]


def test_claude_looks_again_where_it_read_another_key():
    # All My Loving: four sharps, every A of the first two systems read as A sharp.
    def part(*pitches):
        return ET.fromstring("<part id='P1'><measure number='1'><attributes><divisions>24</divisions><key><fifths>4</fifths>"
                             f"</key></attributes>{''.join(note(p, 'quarter', 24) for p in pitches)}</measure></part>")
    draft, numbers = part("A3", "G#3", "A3", "A3"), {"1": 0}
    (line,) = off_key(answer_of((1, "A#3 4, G#3 4, A#3 4, A#3 4")), [draft], numbers)
    assert line.startswith("- all measures, the accidentals: 3 of 3 notes on A are written A#, but the key signature "
                           "was read as 4 sharps, with A natural, and the draft has no accidental on them.")
    # A key read short: under four sharps, D is sharp.
    (line,) = off_key(answer_of((1, "D4 4, D4 4, D4 4, E4 4")), [part("D#4", "D#4", "D#4", "E4")], numbers)
    assert "3 of 3 notes on D are written D natural" in line and "with D#," in line
    # Not where the draft has the accidental too, where few notes tell, or where some are as the key has them.
    assert off_key(answer_of((1, "A#3 4, A#3 4, A#3 4, A#3 4")), [part("A#3", "A#3", "A3", "A#3")], numbers) == []
    assert off_key(answer_of((1, "A#3 4, G#3 4, A#3 4, B3 4")), [part("A3", "G#3", "A3", "B3")], numbers) == []
    assert off_key(answer_of((1, "A#3 4, A3 4, A#3 4, A#3 4")), [part("A3", "A3", "A3", "A3")], numbers) == []
    # Nor without a draft, as where Claude reads the systems itself.
    assert off_key(answer_of((1, "A#3 4, A#3 4, A#3 4, A#3 4")), [part()], numbers) == []


def test_a_system_is_turned_level():
    img = Image.new("L", (400, 100), 255)
    ImageDraw.Draw(img).line([(0, 60), (400, 40)], fill=0, width=3)

    def row(image, x):
        column = [image.getpixel((x, y)) for y in range(100)]
        return column.index(min(column))
    turned = level(img, -20 / 400)
    assert abs(row(turned, 50) - row(turned, 350)) <= 1
    assert level(img, 0.0001) is img


def test_a_part_on_two_staves_is_read_as_two_parts():
    # Agni Parthene: Audiveris reads a melody over chords, braced, as one part on two staves.
    from readablemusic.musicxml import one_staff_parts, onsets
    root = ET.fromstring("""<score-partwise><part-list><score-part id="P1"><part-name>Piano</part-name></score-part>
      </part-list><part id="P1"><measure number="1">
        <print new-system="yes"/>
        <attributes><divisions>1</divisions><key><fifths>-1</fifths></key><staves>2</staves>
          <clef number="1"><sign>G</sign><line>2</line></clef><clef number="2"><sign>F</sign><line>4</line></clef></attributes>
        <note><pitch><step>D</step><octave>4</octave></pitch><duration>2</duration><voice>1</voice><staff>1</staff></note>
        <note><pitch><step>E</step><octave>4</octave></pitch><duration>1</duration><voice>1</voice><staff>1</staff></note>
        <backup><duration>3</duration></backup>
        <direction><direction-type><words>p</words></direction-type><staff>2</staff></direction>
        <note><pitch><step>D</step><octave>3</octave></pitch><duration>3</duration><voice>5</voice><staff>2</staff></note>
        <note><chord/><pitch><step>A</step><octave>3</octave></pitch><duration>3</duration><voice>5</voice><staff>2</staff></note>
        <barline location="right"><bar-style>light-heavy</bar-style></barline>
      </measure></part></score-partwise>""")
    assert one_staff_parts(root)
    top, bottom = root.findall("part")
    assert [p.get("id") for p in root.find("part-list")] == ["P1s1", "P1s2"]
    for part, clef in ((top, "G"), (bottom, "F")):
        m = part.find("measure")
        assert m.find("print") is not None and m.find("barline") is not None
        assert [c.findtext("sign") for c in m.iter("clef")] == [clef] and m.find(".//staves") is None
        assert m.find(".//staff") is None
    assert [(t, n.findtext("pitch/step")) for t, n in onsets(top.find("measure")) if n.tag == "note"] == [(0, "D"), (2, "E")]
    assert [(t, n.findtext("pitch/step")) for t, n in onsets(bottom.find("measure")) if n.tag == "note"] == [(0, "D"), (0, "A")]
    assert bottom.find("measure/direction") is not None and top.find("measure/direction") is None


def test_with_verses_a_system_is_seen_up_to_the_one_above(tmp_path):
    import zipfile
    from readablemusic.reader import page_systems

    def system(n, top):
        lines = "".join(f'<line><point x="10" y="{top + 20 * k}"/><point x="990" y="{top + 20 * k}"/></line>'
                        for k in range(5))
        return f'<system id="{n}"><part id="1"><staff id="{n}" left="10" right="990"><lines>{lines}</lines></staff></part></system>'
    sheet = f'<sheet><picture width="1000" height="2000"/><scale><interline min="20" main="20" max="20"/></scale>' \
            f'{system(1, 400)}{system(2, 1200)}</sheet>'
    omr = tmp_path / "book.omr"
    with zipfile.ZipFile(omr, "w") as z:
        z.writestr("sheet#1/sheet#1.xml", sheet)
    assert [box[1] for _, _, box, _ in page_systems(omr)] == [400 - 140, 1200 - 140]
    # From the page's top, and from below the stems of the system above (its last line at 480).
    assert [box[1] for _, _, box, _ in page_systems(omr, verses=True)] == [0, 480 + 80]


def fours(notes, first=0):
    """A part of 4/4 measures numbered from first, each holding notes; a new system before
    each measure that starts with "|"."""
    head = "<attributes><divisions>24</divisions><time><beats>4</beats><beat-type>4</beat-type></time></attributes>"
    return ET.fromstring("<part id='P1'>" + "".join(
        f"<measure number='{first + k}'>{'<print new-system=\"yes\"/>' if n.startswith('|') else ''}"
        f"{head if k == 0 else ''}{n.lstrip('|')}</measure>" for k, n in enumerate(notes)) + "</part>")


def test_a_measure_claude_writes_beyond_the_drafts_is_kept():
    # All My Loving, bar 10: Audiveris missed the barline before it, and Claude wrote it as a measure of its own.
    def run(answer, only=None):
        part, logged = fours([note("G4", "whole", 96)] * 3, first=7), []
        _, chords = apply([part], [[0, 1], [2]], [answer, None], log=logged.append, only=only)
        return part, [(m.get("number"), voices_of(m, 24)["1"]) for m in part.findall("measure")], chords, logged
    answer = answer_of((7, "A3 1"), (8, "A3 2, B3 2"), (9, "A3 2, C#4 2"),
                       texts=[{"measure": "9", "quarters": 2, "staff": 1, "above": True, "text": "rit."}])
    answer["chords"] = [{"measure": m, "quarters": 0, "symbol": s} for m, s in (("8", "E"), ("9", "B7"))]
    answer["endings"] = [{"number": "1.", "first": "8", "last": "8", "hook": True},
                         {"number": "2.", "first": "9", "last": "9", "hook": True}]
    answer["repeats"] = [{"measure": "9", "starts": True}, {"measure": "8", "starts": False}]
    part, measures, chords, logged = run(answer)
    assert measures == [("7", ["A3 1"]), ("8", ["A3 2", "B3 2"]), ("9", ["A3 2", "C#4 2"]), ("10", ["G4 1"])]
    assert "Measure 9 of Claude's, which Audiveris does not have, goes after measure 8" in logged
    assert "Added 1 barline(s) that Audiveris missed" in logged
    # The marks of each bar stay with it.
    _, eight, nine, _ = part.findall("measure")
    assert chords == [Chord(1, 0.0, "E"), Chord(2, 0.0, "B7")]
    assert eight.find(".//words") is None and nine.findtext(".//words") == "rit."
    assert [[e.get("number") for e in m.iter("ending") if e.get("type") == "start"] for m in (eight, nine)] == [["1"], ["2"]]
    assert [[r.get("direction") for r in m.iter("repeat")] for m in (eight, nine)] == [["backward"], ["forward"]]
    # Left out, with a word, where it is not a whole bar, where a measure of the draft is not in the
    # answer, and on a notation program's PDF where the measure before it is not one to change.
    for answer, only in [(answer_of((7, "A3 1"), (8, "B3 1"), (9, "A3 2")), None), (answer_of((8, "B3 1"), (9, "A3 1")), None),
                         (answer_of((6, "A3 1"), (7, "A3 1"), (8, "B3 1")), None),
                         (answer_of((7, "A3 1"), (8, "B3 1"), (9, "A3 1")), {0})]:
        _, measures, _, logged = run(answer, only)
        assert len(measures) == 3 and sum("left out: Audiveris has none" in line for line in logged) == 1


def test_a_measure_joined_has_as_many_voices_as_either():
    parts = [fours([note(p, "whole", 96)]) for p in ("G4", "G3")]
    answer = {**answer_of(), "measures": [
        {"number": "0", "staves": [{"staff": 1, "voices": ["G4 1"]}, {"staff": 2, "voices": ["G3 1", "E3 1"]}]},
        {"number": "1", "staves": [{"staff": 1, "voices": ["A4 1", "F4 2, E4 2"]}, {"staff": 2, "voices": ["A3 1"]}]}]}
    apply(parts, [[0]], [answer], log=lambda m: None)
    assert [[voices_of(m, 24) for m in part.findall("measure")] for part in parts] == [
        [{"1": ["G4 1"], "2": ["s 1"]}, {"1": ["A4 1"], "2": ["F4 2", "E4 2"]}],
        [{"1": ["G3 1"], "2": ["E3 1"]}, {"1": ["A3 1"], "2": ["s 1"]}]]


def test_measures_that_do_not_add_up_are_found_in_audiverises_reading():
    # A short first and last measure is a pickup and its rest; a measure short or long on any staff is not.
    top = fours([note("G4", "quarter", 24), note("G4", "whole", 96), note("G4", "half", 48) + note("A4", "quarter", 24),
                 note("G4", "whole", 96) + note("A4", "quarter", 24), note("G4", "half.", 72)])
    bottom = fours([note("G3", "quarter", 24), note("G3", "half", 48)] + [note("G3", "whole", 96)] * 2
                   + [note("G3", "half.", 72)])
    assert unsure([top, bottom]) == {1, 2, 3}
    # Two voices on a staff: the measure lasts as long as the longer.
    two = fours([note("G4", "whole", 96) + "<backup><duration>96</duration></backup>" + note("D4", "half", 48, voice="2")])
    assert unsure([two]) == set()


def test_the_draft_keeps_its_syllables_where_claude_sings_as_many():
    # Fair Phyllis, bar 9: Claude adds the alto's missed C, and spells a syllable its own way.
    ours = [parse_voice("D4 2 [Fare|all-], C4 4, E4 4 [Phil|a-]", 24)]
    keep_syllables(ours, [parse_voice("D4 2 [fair|al-], E4 4 [phyl-]", 24)])
    assert [ev["lyrics"] for ev in ours[0]] == [{1: "fair", 2: "all-"}, {}, {1: "phyl-", 2: "a-"}]


def test_claudes_notes_are_taken_in_audiverises_octaves():
    read = {k: ({}, {1: [parse_voice(v, 24)], 2: [parse_voice("C3 1", 24)]})
            for k, v in enumerate(["G3 1", "A3 2, B3 2", "C4 1"])}
    drafted = {k: {1: [parse_voice(v, 24)], 2: [parse_voice("C3 1", 24)]}
               for k, v in enumerate(["G4 1", "A4 2, B4 2", "D5 1"])}
    assert octaves(read, drafted) == {1: 1}
    drafted[1][1] = [parse_voice("A3 2, B3 2", 24)]
    assert octaves(read, drafted) == {}  # as many notes at the octave as not


def test_on_a_notation_pdf_only_the_measures_that_do_not_add_up_take_claudes_notes():
    p = "<direction><direction-type><dynamics><p/></dynamics></direction-type></direction>"
    part = fours(["|" + note("G4", "whole", 96), note("D4", "half", 48, lyric="fair") + p + note("E4", "quarter", 24, lyric="phyl"),
                  note("A4", "whole", 96)], first=1)
    answer = answer_of((1, "G3 1"), (2, "D3 2 [Fare], C3 4, E3 4 [Phil]"), (3, "A3 1"))
    answer["endings"] = [{"number": "1.", "first": "3", "last": "3", "hook": True}]
    logged = []
    rewritten, _ = apply([part], [[0, 1, 2]], [answer], log=logged.append, only={1})
    assert rewritten == {(0, 1)} and any("an octave higher" in line for line in logged)
    assert [voices_of(m, 24)["1"] for m in part.findall("measure")] == [["G4 1"], ["D4 2", "C4 4", "E4 4"], ["A4 1"]]
    second = part.findall("measure")[1]
    assert [n.findtext("lyric/text") for n in second.iter("note")] == ["fair", None, "phyl"]
    assert second.find("direction/direction-type/dynamics/p") is not None and part.find(".//ending") is None


def test_on_a_notation_pdf_claude_reads_the_worst_systems_first_up_to_the_cap(tmp_path, monkeypatch):
    from readablemusic import reader
    from readablemusic.audiveris import write_mxl
    from readablemusic.musicxml import parse

    def run(cost, first_answer):
        whole, half = note("G4", "whole", 96), note("G4", "half", 48)
        part = fours(["|" + whole, "|" + half, "|" + half, half, whole], first=1)
        mxl = tmp_path / "book.mxl"
        write_mxl(mxl, "book.xml", "<?xml version='1.0' encoding='UTF-8'?><score-partwise><part-list><score-part id='P1'>"
                  f"<part-name>S</part-name></score-part></part-list>{ET.tostring(part, encoding='unicode')}</score-partwise>")
        monkeypatch.setenv("ANTHROPIC_API_KEY", "test")
        monkeypatch.setattr(reader, "page_systems", lambda omr, verses=False: [(0, 100, (0, 0, 100, 100), 0.0)] * 3)
        asked, logged = [], []

        def ask(client, image, text, log, before=None, wrong=(), prompt=reader.PROMPT, schema=None):
            asked.append(text.split(":")[0] + (" again" if before else ""))
            if text.startswith("Measure 2:"):
                return {**answer_of((2, "D5 1")), "cost": cost}
            return {**(answer_of((3, "C5 1"), (4, "D5 1"), (5, "E5 1")) if before else first_answer), "cost": cost}
        monkeypatch.setattr(reader, "ask", ask)
        rewritten, _ = reader.read_again(mxl, tmp_path / "book.omr", lambda: [Image.new("L", (100, 100), 255)],
                                         log=lambda m: logged.append(str(m)), printed=True)
        _, root = parse(reader.read_mxl(mxl)[1])
        return asked, logged, rewritten, [voices_of(m, 24)["1"] for m in root.iter("measure")]

    # System 3 has two such measures, system 2 one; after 12 cents, another system would pass 20.
    asked, logged, rewritten, measures = run(0.12, answer_of((3, "C5 1"), (4, "D5 1"), (5, "E5 1")))
    assert asked == ["Measure 3"] and "Left as Audiveris read them, at the cap of $0.20 a song: measure(s) 2" in logged
    assert rewritten == {(0, 2), (0, 3)}
    assert measures == [["G4 1"], ["G4 2"], ["C5 1"], ["D5 1"], ["G4 1"]]
    # A second look waits until every system has had its first.
    asked, logged, rewritten, measures = run(0.05, answer_of((3, "C5 2"), (4, "D5 1"), (5, "E5 1")))
    assert asked == ["Measure 3", "Measure 2", "Measure 3 again"]
    assert measures == [["G4 1"], ["D5 1"], ["C5 1"], ["D5 1"], ["G4 1"]]


def test_the_second_look_is_at_the_key_too(tmp_path, monkeypatch):
    from readablemusic import reader
    from readablemusic.audiveris import write_mxl

    part = fours(["|" + note("A4", "quarter", 24) * 4], first=1)
    mxl = tmp_path / "book.mxl"
    write_mxl(mxl, "book.xml", "<?xml version='1.0' encoding='UTF-8'?><score-partwise><part-list><score-part id='P1'>"
              f"<part-name>S</part-name></score-part></part-list>{ET.tostring(part, encoding='unicode')}</score-partwise>")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test")
    monkeypatch.setattr(reader, "page_systems", lambda omr, verses=False: [(0, 100, (0, 0, 100, 100), 0.0)])

    def run(second):
        looks, logged = [], []

        def ask(client, image, text, log, before=None, wrong=(), prompt=reader.PROMPT, schema=None):
            looks.append(list(wrong))
            return {**answer_of((1, second if before else "A#4 4, A#4 4, A#4 4, A#4 4")), "cost": 0.05}
        monkeypatch.setattr(reader, "ask", ask)
        reader.read_again(mxl, tmp_path / "book.omr", lambda: [Image.new("L", (100, 100), 255)],
                          log=lambda m: logged.append(str(m)))
        return looks, [line for line in logged if line.startswith("System 1:")]

    looks, logged = run("A#4 4, A#4 4, A#4 4, A#4 4")  # Claude may be right, and is then not overruled
    assert len(looks) == 2 and "written A#" in looks[1][0]
    assert logged == ["System 1: Claude's accidentals do not fit the key signature",
                      "System 1: Claude keeps accidentals that do not fit the key signature"]
    write_mxl(mxl, "book.xml", "<?xml version='1.0' encoding='UTF-8'?><score-partwise><part-list><score-part id='P1'>"
              f"<part-name>S</part-name></score-part></part-list>{ET.tostring(part, encoding='unicode')}</score-partwise>")
    assert run("A4 4, A4 4, A4 4, A4 4")[1] == ["System 1: Claude's accidentals do not fit the key signature"]


def test_the_other_reading_is_taken_where_claude_sees_it_enlarged():
    part = fours([note("G4", "quarter", 24) * 4] * 2)
    answer = answer_of((0, "G4 4, G4 4, Bb4 4, G4 4"), (1, "G4 1"))
    looked, logged = [], []

    def look(places, read, bottoms, fifths):
        looked.append([(p.measure, p.ours, p.theirs) for p in places])
        return ["theirs"]
    apply([part], [[0, 1]], [answer], log=logged.append, look=look)
    assert looked == [[(0, ["Bb4"], ["G4"])]]
    assert voices_of(part.find("measure"), 24)["1"] == ["G4 4"] * 4
    assert "Measure 0, staff 1: G4, not Bb4" in logged


def test_a_request_that_fails_loses_its_own_system_only(tmp_path, monkeypatch):
    from readablemusic import claude, reader
    from readablemusic.audiveris import write_mxl
    from readablemusic.musicxml import parse

    whole, half = note("G4", "whole", 96), note("G4", "half", 48)
    part = fours(["|" + whole, "|" + half, "|" + half, half, whole], first=1)
    mxl = tmp_path / "book.mxl"
    write_mxl(mxl, "book.xml", "<?xml version='1.0' encoding='UTF-8'?><score-partwise><part-list><score-part id='P1'>"
              f"<part-name>S</part-name></score-part></part-list>{ET.tostring(part, encoding='unicode')}</score-partwise>")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test")
    monkeypatch.setattr(reader, "page_systems", lambda omr, verses=False: [(0, 100, (0, 0, 100, 100), 0.0)] * 3)

    def answer(client, messages, schema, max_tokens, what="answer"):  # system 3, asked first, fails
        if "Draft:\nMeasure 3:" in messages[0]["content"][1]["text"]:
            raise ConnectionError("Connection error.")
        return answer_of((2, "D5 1")), 0.05, "end_turn"

    monkeypatch.setattr(claude, "answer", answer)
    logged = []
    rewritten, _ = reader.read_again(mxl, tmp_path / "book.omr", lambda: [Image.new("L", (100, 100), 255)],
                                     log=lambda m: logged.append(str(m)), printed=True)
    _, root = parse(reader.read_mxl(mxl)[1])
    assert "Claude did not read the system: Connection error." in logged
    assert rewritten == {(0, 1)}
    assert [voices_of(m, 24)["1"] for m in root.iter("measure")] == [["G4 1"], ["D5 1"], ["G4 2"], ["G4 2"], ["G4 1"]]


def test_on_a_scan_claudes_hairpins_take_the_place_of_audiveriss():
    # האדון הרופא, bars 11 and 34: asked of a scan since step 19.
    wedge = "<direction><direction-type><wedge type='crescendo' number='1'/></direction-type></direction>"

    def parts():
        return [ET.fromstring("<part id='P1'>" + "".join(
            f"<measure number='{k}'><attributes><divisions>24</divisions></attributes>{wedge if k == 0 else ''}"
            f"{note('G4', 'whole', 96)}</measure>" for k in range(2)) + "</part>")]

    def kinds(part):
        return [[w.get("type") for w in m.iter("wedge")] for m in part.findall("measure")]
    voice = [{"staff": 1, "voices": ["G4 2, A4 2"]}]
    answer = {"measures": [{"number": "0", "staves": voice}, {"number": "1", "staves": voice}],
              "chords": [], "texts": [], "endings": [], "repeats": []}
    hairpin = {"kind": "diminuendo", "staff": 1, "measure": "1", "quarters": 0, "last": "1", "end": 2}
    scan = parts()
    apply(scan, [[0, 1]], [{**answer, "wedges": [hairpin]}], log=lambda m: None)
    assert kinds(scan[0]) == [[], ["diminuendo", "stop"]]
    # An answer that was not asked for hairpins leaves Audiveris's.
    kept = parts()
    apply(kept, [[0, 1]], [answer], log=lambda m: None)
    assert kinds(kept[0]) == [["crescendo"], []]


def test_a_scan_is_asked_for_hairpins_and_ties_note_by_note_and_a_notation_pdf_as_before():
    from readablemusic import reader
    assert reader.HAIRPINS in reader.SCAN_PROMPT and reader.TIES in reader.SCAN_PROMPT
    assert reader.HAIRPINS not in reader.PROMPT and reader.TIES not in reader.PROMPT
    assert "wedges" in reader.SCAN_SCHEMA["required"] and "wedges" not in reader.SCHEMA["properties"]
    assert reader.VERSES in reader.SCAN_VERSE_PROMPT and reader.HAIRPINS in reader.SCAN_VERSE_PROMPT
