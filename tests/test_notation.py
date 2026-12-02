import xml.etree.ElementTree as ET

from readablemusic.notation import (
    add_endings,
    add_repeats,
    direction,
    draft,
    metronomes,
    open_endings,
    parse_event,
    parse_voice,
    replace,
    ties_out,
    voices_of,
)


def note(pitch, kind, duration, voice="1", chord=False, lyric=None, tie=None, extra=""):
    step, octave = pitch[0], pitch[-1]
    alter = {"#": "<alter>1</alter>", "b": "<alter>-1</alter>"}.get(pitch[1:-1], "")
    return (f"<note>{'<chord/>' if chord else ''}<pitch><step>{step}</step>{alter}<octave>{octave}</octave></pitch>"
            f"<duration>{duration}</duration>{f'<tie type={chr(34)}{tie}{chr(34)}/>' if tie else ''}"
            f"<voice>{voice}</voice><type>{kind}</type>{extra}"
            f"{f'<lyric><text>{lyric}</text></lyric>' if lyric else ''}</note>")


# Siyahamba's second measure as Audiveris read it: the tie missed, the second chord a lone A.
MEASURE = ("<measure number='1'><attributes><divisions>24</divisions><key><fifths>1</fifths></key></attributes>"
           + note("G4", "half", 48, lyric="hamb'") + note("B4", "half", 48, chord=True)
           + note("A4", "eighth", 12, lyric="e")
           + "<direction><direction-type><words>p</words></direction-type></direction>"
           + note("A4", "eighth", 12, lyric="ku") + note("C5", "eighth", 12, chord=True)
           + note("F#4", "eighth", 12, lyric="kha") + note("A4", "eighth", 12, chord=True)
           + note("F#4", "eighth", 12) + note("A4", "eighth", 12, chord=True)
           + "<barline location='right'><bar-style>light-heavy</bar-style></barline></measure>")


def test_the_draft_has_one_line_per_voice():
    part = ET.fromstring(f"<part id='P1'>{MEASURE}</part>")
    assert voices_of(part[0], 24) == {"1": ["G4+B4 2", "A4 8", "A4+C5 8", "F#4+A4 8", "F#4+A4 8"]}
    assert draft([part], [0]) == ("Measure 1:\n  staff 1 voice 1: "
                                  "G4+B4 2 [hamb'], A4 8 [e], A4+C5 8 [ku], F#4+A4 8 [kha], F#4+A4 8")


def test_a_percussion_staff_is_drafted_at_the_places_of_its_notes():
    def hit(step, octave, kind, chord=False):
        return (f"<note>{'<chord/>' if chord else ''}<unpitched><display-step>{step}</display-step>"
                f"<display-octave>{octave}</display-octave></unpitched><duration>{24 if kind == 'quarter' else 12}"
                f"</duration><voice>1</voice><type>{kind}</type></note>")
    m = ET.fromstring("<measure number='1'>" + hit("F", 4, "quarter") + hit("C", 5, "eighth") + hit("F", 4, "eighth", True)
                      + note("C5", "eighth", 12) + "</measure>")
    assert voices_of(m, 24) == {"1": ["F4 4", "C5+F4 8", "C5 8"]}


def test_events_are_parsed():
    ev = parse_event("D4+G4 4t~", 24)
    assert (ev["pitches"], ev["duration"], ev["triplet"], ev["tie"]) == (["D4", "G4"], 16, True, True)
    assert parse_event("s 8.", 24)["hidden"] and parse_event("s 8.", 24)["duration"] == 18
    # A comma in a syllable does not end the event.
    voice = parse_voice("D4 4t [khos',|God,], E4 8 [|kha-], r 8", 24)
    assert [ev["lyrics"] for ev in voice] == [{1: "khos',", 2: "God,"}, {2: "kha-"}, {}]


def test_a_measure_is_rewritten_with_claudes_lyrics_and_words():
    m = ET.fromstring(MEASURE)
    events = "G4+B4 2~ [hamb'|march-], G4+B4 8, G4+B4 8 [e-|ing], F4+A4 8 [ku-|in], G4+B4 8 [kha-|the]"
    open_words = {}
    assert replace(m, [parse_voice(events, 24)], {}, 1, [(60, direction("p", False))], open_words) == 8
    assert voices_of(m, 24) == {"1": ["G4+B4 2~", "G4+B4 8", "G4+B4 8", "F4+A4 8", "G4+B4 8"]}
    notes = [n for n in m.iter("note") if n.find("chord") is None]
    # Audiveris's syllables give way to Claude's; the tie ends on both notes of the next chord.
    assert [n.findtext("lyric[@number='1']/text") for n in notes] == ["hamb'", None, "e", "ku", "kha"]
    assert [n.findtext("lyric[@number='1']/syllabic") for n in notes] == ["single", None, "begin", "middle", "middle"]
    assert [n.findtext("lyric[@number='2']/syllabic") for n in notes] == ["begin", None, "end", "single", "single"]
    assert open_words == {1: True, 2: False}
    assert [t.get("type") for t in m.findall("note[2]/tie")] == ["start"]
    assert len([n for n in m.iter("note") if n.find("tie[@type='stop']") is not None]) == 2
    # F natural in G major needs its sign; the words give way to Claude's, at their onset.
    assert [n.findtext("accidental") for n in notes] == [None, None, None, "natural", None]
    tags = [c.tag for c in m]
    assert tags.count("direction") == 1 and tags.index("direction") == 5 and tags[-1] == "barline"
    assert m.find("direction").get("placement") == "below" and m.find("direction//dynamics/p") is not None


def test_a_note_both_parts_sing_is_in_both_voices():
    m = ET.fromstring("<measure number='2'><attributes><divisions>24</divisions></attributes>"
                      + note("D4", "half", 48) + note("D4", "half", 48) + "</measure>")
    voices = [parse_voice("D4+G4 4t [nyen'], E4 4t [kwen-], D4 4t~ [khos',], D4 8, G4+C5 4 [si-], G4+B4 8 [ya-]", 24),
              parse_voice("s 4t, E4 4t, D4 4t~, D4 8, s 4, s 8", 24)]
    replace(m, voices, {}, 1)
    starts = [t for t in m.iter("tuplet") if t.get("type") == "start"]
    # One bracket over the triplet both voices sing; the second voice's is not printed.
    assert [(t.get("bracket"), t.get("show-number")) for t in starts] == [(None, None), ("no", "none")]
    assert [n.findtext("pitch/step") for n in m.iter("note") if n.findtext("voice") == "2" and n.find("rest") is None]         == ["E", "D", "D"]
    assert all(n.find("lyric") is None for n in m.iter("note") if n.findtext("voice") == "2")


def test_repeat_signs_missed_by_audiveris_are_added():
    part = ET.fromstring("<part id='P1'>" + "".join(
        f"<measure number='{k}'>{note('G4', 'whole', 96)}</measure>" for k in range(2)) + "</part>")
    assert add_repeats([part], [(1, False), (1, False), (0, True)]) == 2
    assert add_repeats([part], [(1, False)]) == 0
    first, second = part.findall("measure")
    assert [c.tag for c in first][0] == "barline" and first.find("barline/repeat").get("direction") == "forward"
    assert (second.findtext("barline/bar-style"), second.find("barline/repeat").get("direction")) ==         ("light-heavy", "backward")


def test_endings_are_joined_across_a_system_break():
    # Audiveris's own bracket, over the second measure only, gives way to Claude's.
    part = ET.fromstring("<part id='P1'>" + "".join(
        f"<measure number='{k}'>{note('G4', 'whole', 96)}"
        + ("<barline location='right'><bar-style>light-heavy</bar-style><repeat direction='backward'/></barline>"
           if k == 2 else "")
        + ("<barline location='right'><ending number='1' type='stop'/></barline>" if k == 1 else "")
        + "</measure>" for k in range(5)) + "</part>")
    assert add_endings([part], [("1", 1, 1, False), ("1", 2, 2, True), ("2", 3, 4, False)], set(range(5))) == 2
    measures = part.findall("measure")
    assert [e.get("type") for e in measures[1].iter("ending")] == ["start"]
    right = measures[2].find("barline[@location='right']")
    assert [c.tag for c in right] == ["bar-style", "ending", "repeat"] and right.find("ending").get("type") == "stop"
    assert measures[3].find("barline").get("location") == "left"
    assert measures[4].find("barline/ending").get("type") == "discontinue"


def test_triplets_ties_and_a_second_voice():
    m = ET.fromstring("<measure number='2'><attributes><divisions>24</divisions></attributes>"
                      + note("D4", "quarter", 24) + note("E4", "quarter", 24) + note("D4", "half", 48) + "</measure>")
    voices = [[parse_event(e, 24) for e in "D4+G4 4t, E4 4t, D4 4t~, D4 8, G4+C5 4, G4+B4 8".split(", ")],
              [parse_event(e, 24) for e in "s 4, E4 4, D4 2".split(", ")]]
    replace(m, voices, {}, 1)
    assert [t.get("type") for t in m.iter("tuplet")] == ["start", "stop"]
    assert m.find("backup/duration").text == "96"
    assert ties_out(m) == {1: set(), 2: set()}
    assert voices_of(m, 24)["2"] == ["s 4", "E4 4", "D4 2"]


def test_the_last_ending_is_left_open(tmp_path):
    xml = tmp_path / "s.musicxml"
    xml.write_text('<barline location="right"><ending number="1" type="stop" /><repeat direction="backward" />'
                   '</barline><barline location="left"><ending number="2" type="start" /></barline>'
                   '<barline location="right"><ending number="2" type="stop" /></barline>', encoding="utf-8")
    open_endings(xml)
    assert [m for m in __import__("re").findall(r'number="(\d)" type="(\w+)"', xml.read_text(encoding="utf-8"))] == \
        [("1", "stop"), ("2", "start"), ("2", "discontinue")]


def test_circled_numbers_are_numbers_in_a_circle():
    words = direction("②", True).find("direction-type/words")
    assert (words.text, words.get("enclosure")) == ("2", "circle")


def test_boxed_letters_and_the_segno_are_marks_of_their_own():
    assert direction("A", True).find("direction-type/rehearsal").get("enclosure") == "square"
    assert direction("𝄋", True).find("direction-type/segno") is not None
    assert direction("A tempo", True).findtext("direction-type/words") == "A tempo"


def test_a_metronome_mark_is_written_as_one():
    # Agni Parthene: "♩ = 100" printed as words showed a box for the note, which the font lacks.
    mark = direction("♩ = 100", above=True).find("direction-type/metronome")
    assert (mark.findtext("beat-unit"), mark.findtext("per-minute")) == ("quarter", "100")
    assert direction("♩. = 60", above=True).find(".//beat-unit-dot") is not None
    assert direction("Slowly", above=True).findtext(".//words") == "Slowly"


def test_a_tempo_with_a_range_or_about_is_a_metronome_mark(tmp_path):
    # Poor Wayfaring Stranger and Imagine, whose note came out as a box.
    xml = tmp_path / "s.musicxml"

    def kinds(text):
        xml.write_text("<?xml version='1.0'?><score-partwise><part id='P1'><measure number='1'><direction><direction-type>"
                       f"<words>{text}</words></direction-type><sound/></direction></measure></part></score-partwise>", encoding="utf-8")
        metronomes(xml)
        root = ET.fromstring(xml.read_text(encoding="utf-8"))
        return [(k.findtext("words"), k.findtext("metronome/per-minute")) for k in root.iter("direction-type")]
    assert kinds("Rubato (♩ = 56-60)") == [("Rubato", None), (None, "56-60")]
    assert kinds("Moderately slow (♩= ca. 72)") == [("Moderately slow", None), (None, "ca. 72")]
    assert kinds("♩. = 60") == [(None, "60")]
    assert kinds("Slowly") == [("Slowly", None)]


def test_the_words_before_a_metronome_mark_are_words():
    # All My Loving: "Fast four, ♩ = 180", in the text font, would show a box for the note.
    assert direction("rit. ♩ = 60", above=True).findtext(".//words") == "rit."
    for text in ("Fast four, ♩ = 180", "Fast four (♩ = 180)"):
        kinds = direction(text, above=True).findall("direction-type")
        assert [[c.tag for c in kind] for kind in kinds] == [["words"], ["metronome"]]
        assert (kinds[0].findtext("words"), kinds[1].findtext("metronome/per-minute")) == ("Fast four", "180")


def test_a_chord_ties_note_by_note():
    # Siyahamba, bars 5-6: of a chord, only the tenor's B is tied on.
    from readablemusic.notation import replace, tied_pitches
    event = parse_voice("G4+B4~ 2, G4+B4 2", 24)[0]
    assert event["pitches"] == ["G4", "B4"] and tied_pitches(event) == {"B4"}
    assert tied_pitches(parse_voice("G4+B4 2~", 24)[0]) == {"G4", "B4"}
    measure = ET.fromstring("<measure number='1'><attributes><divisions>24</divisions></attributes></measure>")
    replace(measure, [parse_voice("G4+B4~ 2, G4+B4 2", 24)], {}, 0)
    assert [(n.findtext("pitch/step"), [t.get("type") for t in n.findall("tie")]) for n in measure.iter("note")] == [
        ("G", []), ("B", ["start"]), ("G", []), ("B", ["stop"])]
    # The draft writes it back the same way; a chord tied as a whole keeps one mark.
    assert voices_of(measure, 24) == {"1": ["G4+B4~ 2", "G4+B4 2"]}
    measure = ET.fromstring("<measure number='1'><attributes><divisions>24</divisions></attributes></measure>")
    replace(measure, [parse_voice("G4+B4 2~, G4+B4 2", 24)], {}, 0)
    assert voices_of(measure, 24) == {"1": ["G4+B4 2~", "G4+B4 2"]}
