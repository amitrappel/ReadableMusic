import xml.etree.ElementTree as ET

from PIL import Image

from readablemusic import claude, disputes
from readablemusic.disputes import carry, curves, find, settle
from readablemusic.notation import parse_voice


def reading(**staves):
    """measure -> (None, staff -> parsed voices), of m1s1=["C4 1", ...]"""
    out = {}
    for name, voices in staves.items():
        k, s = map(int, name[1:].split("s"))
        out.setdefault(k, (None, {}))[1][s] = [parse_voice(v, 24) for v in voices]
    return out


def draft(**staves):
    return {k: voices for k, (_, voices) in reading(**staves).items()}


FLATS = [[-4] * 9] * 5


def test_other_pitches_at_the_same_time_or_in_the_same_order_are_found():
    # האדון הרופא, bar 35: one chord over two voices in Claude's reading; bar 9: the draft's rhythm is another.
    read = reading(m1s1=["Eb4 8, r 8, r 2, C5+Eb5 4", "s 2., Ab4 4"], m2s1=["Ab2 8, Ab3 8, Ab3 2, r 4"])
    drafted = draft(m1s1=["Eb4 8, r 8, r 2, G4+C5+Eb5 4"], m2s1=["Ab2 16, C4 16, C4 2"])
    places = find(read, drafted, FLATS, {1, 2})
    assert [(p.measure, p.staff, p.ours, p.theirs) for p in places] == [
        (1, 1, ["Ab4", "C5", "Eb5"], ["G4", "C5", "Eb5"]), (2, 1, ["Ab3"], ["C4"]), (2, 1, ["Ab3"], ["C4"])]
    # Where the draft has left Claude's rhythm, its notes in order still say something of the
    # pitch (step 23); a chord of other notes than Claude's says nothing.
    read = reading(m1s1=["C4 8, D4 8, E4 4, F4 2"], m2s1=["C4+E4 1"])
    places = find(read, draft(m1s1=["C4 16, D4 16, E4 4, G4 4, A4 4"], m2s1=["C4 1"]), FLATS, {1, 2})
    assert [(p.measure, p.ours, p.theirs) for p in places] == [(1, ["F4"], ["G4"])]


def test_where_the_rhythms_part_the_notes_are_matched_in_order():
    # Imagine, bar 4: the draft's C in triplets beside Claude's B in eighths, the G both read.
    read = reading(m1s1=["B3 8, G3 8, B3 8, G3 8, B3 2"])
    places = find(read, draft(m1s1=["C4 8t, G3 8t, C4 8t, G3 4, C4 2"]), FLATS, {1})
    assert [(p.ours, p.theirs) for p in places] == [(["B3"], ["C4"])] * 3
    # Not a note read an octave or a fifth away: that is another note, not the same misread.
    assert find(reading(m1s1=["G3 8, B3 8, B3 2."]), draft(m1s1=["G3 8t, B4 8t, E4 8t, F4 2."]), FLATS, {1}) == []


def test_a_flat_before_the_barline_and_none_after_it_may_be_a_tie():
    # האדון הרופא, bars 1-2: the bass's C flat tied over a repeat barline, the C after it without its flat.
    read = reading(m1s1=["C4 2., Cb4 4"], m2s1=["C4 8, Cb4 8, Cb4 2."])
    (place,) = find(read, {}, FLATS, {2})
    assert (place.measure, place.ours, place.theirs, place.before["pitches"]) == (2, ["C4"], ["Cb4"], ["Cb4"])
    assert settle([place], ["ours"]) == [] and not place.before["tie"]
    assert settle([place], ["theirs"]) == [place]
    assert read[1][1][1][0][1]["tie"] and read[2][1][1][0][0]["pitches"] == ["Cb4"]
    # Not over a system break, where the two are not in one image, nor for a note the key signature has.
    assert find(reading(m1s1=["Cb4 1"], m2s1=["C4 1"]), {}, FLATS, {1, 2}) == []
    assert find(reading(m1s1=["Ab4 1"], m2s1=["A4 1"]), {}, FLATS, {2}) == []


def test_a_tied_note_has_the_accidental_of_the_note_before_it():
    read = reading(m1s1=["Bb4+Gb4 1~"], m2s1=["G4+Bb4 2~, G4+Bb4 4, G4 4"])
    assert carry(read, {2}) == 2
    assert [ev["pitches"] for ev in read[2][1][1][0]] == [["Gb4", "Bb4"], ["Gb4", "Bb4"], ["G4"]]
    assert carry(reading(m1s1=["Gb4 1~"], m2s1=["G4 1"]), {1, 2}) == 0  # another staff may be meant after a system break
    assert carry(reading(m1s1=["Gb4 1~"], m2s1=["A4 1"]), {2}) == 0


def test_a_note_tied_to_one_before_goes_with_it():
    # האדון הרופא, bar 37: the alto's G flat, tied over the barline, without a flat of its own; bars 39-40: E flat.
    read = reading(m1s1=["Gb4 1~"], m2s1=["Gb4 2, E4 2~"], m3s1=["E4 1"])
    places = find(read, draft(m1s1=["Gb4 1"], m2s1=["G4 2, Eb4 2"], m3s1=["Eb4 1"]), FLATS, {3})
    assert [(p.measure, p.ours, p.theirs) for p in places] == [(2, ["E4"], ["Eb4"])]
    settle(places, ["theirs"])
    assert read[3][1][1][0][0]["pitches"] == ["Eb4"] and read[2][1][1][0][0]["pitches"] == ["Gb4"]


def test_a_slur_between_two_notes_of_one_pitch_is_a_tie():
    # Ave verum corpus, bar 12: the curve off the end of the system, and nothing that ends it on the next.
    read = reading(m1s1=["r 4, C4 4 [in], Eb4 2( [cru-]"], m2s1=["Eb4 4, D4 2 [ce], C4 4 [pro]"])
    assert curves(read, {1}) == 1
    a, b = read[1][1][1][0][-1], read[2][1][1][0][0]
    assert (a["tie"], a["slurs"], b["slurs"]) == (True, (0, 0), (0, 0))
    assert curves(reading(m1s1=["Eb4 2( [a], Eb4 2)"]), {1}) == 1
    # Not where the second note has a syllable (אתה הצבת, bar 5), another pitch, or the slur goes on.
    for voice in ("G4 4( [a-], G4 8) [rez]", "G4 4( [a], A4 8)", "G4 4( [a], G4 4, A4 4)"):
        assert curves(reading(m1s1=[voice]), {1}) == 0
    assert curves(reading(m1s1=["Eb4 1( [a]"], m2s1=["Eb4 2, D4 2)"]), {1}) == 0
    assert curves(reading(m1s1=["Eb4 1( [a]"], m2s1=["Eb4 2, D4 2"]), {2}) == 0  # within a system its end would be seen


def test_the_other_reading_takes_only_the_notes_that_differ():
    read = reading(m1s1=["C5+Eb5 1", "Ab4 1"])
    (place,) = find(read, draft(m1s1=["G4+C5+Eb5 1"]), FLATS, {1})
    settle([place], ["theirs"])
    assert [v[0]["pitches"] for v in read[1][1][1]] == [["C5", "Eb5"], ["G4"]]


def test_a_curve_found_to_be_a_tie_is_no_slur_too():
    # האדון הרופא, bars 1-2: Claude read a slur from C to C flat, and the flat's tie was missed.
    read = reading(m1s1=["C4 2, Cb4 2("], m2s1=["C4 2), C4 2"])
    (tie,) = find(read, {}, FLATS, {2})
    settle([tie], ["theirs"])
    before, after = read[1][1][1][0][-1], read[2][1][1][0][0]
    assert before["tie"] and before["slurs"] == (0, 0) and after["slurs"] == (0, 0)


def test_where_neither_reading_is_right_claude_writes_what_it_sees():
    # All Star, bar 4: both readings of a note wrong.
    read = reading(m1s1=["C5 2, Eb5 2"])
    places = find(read, draft(m1s1=["D5 2, F5 2"]), FLATS, {1})
    first = places[0]
    assert (first.ours, first.theirs) == (["C5"], ["D5"])
    assert disputes._seen("Bb4", first) == ["Bb4"]
    # Not one reading over again, nor another number of notes, nor what is no pitch.
    assert [disputes._seen(text, first) for text in ("C5", "D5", "Bb4+D5", "H5", "")] == [None] * 5
    assert settle(places, [["Bb4"], None]) == [first] and first.theirs == ["Bb4"]
    assert [ev["pitches"] for ev in read[1][1][1][0]] == [["Bb4"], ["Eb5"]]


def test_claude_is_asked_about_cut_outs_without_knowing_its_own_reading(tmp_path, monkeypatch):
    lines = "".join(f'<line><point x="100" y="{y}"/><point x="900" y="{y}"/></line>' for y in (200, 220, 240, 260, 280))
    staff = f'<staff id="1" left="100" right="900"><lines>{lines}</lines></staff>'
    xml = (f'<picture width="1000" height="600"/><interline main="20"/><system id="1"><stack id="1" left="100" right="500"/>'
           f'<stack id="2" left="500" right="900"/><part id="1">{staff}</part></system>')
    monkeypatch.setattr(disputes, "sheets", lambda omr: [xml])
    systems = disputes.sheet_systems(xml)
    assert len(systems) == 1 and len(systems[0].staves) == 1 and systems[0].stacks == [(100, 500), (500, 900)]
    read = reading(m0s1=["C5 2, Eb5 2"], m1s1=["Cb5 1"])
    places = find(read, draft(m0s1=["D5 2, F5 2"], m1s1=["C5 1"]), FLATS, {1})
    assert len(places) == 3
    asked = []

    def answer(client, messages, schema, max_tokens, what="answer"):
        asked.append(messages[0]["content"])
        return {"places": [{"place": n, "seen": "", "right": r} for n, r in ((1, "B"), (2, "B"), (3, "neither"), (9, "A"))]}, 0.1, "end_turn"
    monkeypatch.setattr(claude, "answer", answer)
    sizes = []
    monkeypatch.setattr(claude, "image_block", lambda image, zoom: sizes.append(image.size) or {"type": "image"})
    part = ET.fromstring("<part id='P1'><measure number='1'/><measure number='2'/></part>")
    page, logged = Image.new("L", (2000, 1200), 255), []
    right = disputes.ask(None, [page], tmp_path / "a.omr", [part], [[0, 1]], places, read, [[30, 30]], FLATS, logged.append)
    # A is Claude's reading at odd places and the draft's at even ones.
    assert right == ["theirs", "ours", None]
    texts = [b["text"] for b in asked[0] if b["type"] == "text"]
    assert "Its lines: E4 G4 B4 D5 F5. Key signature: 4 flats. (place 1) 2, (place 2) 2" in texts[1]
    assert "Place 1: A reads C5; B reads D5." in texts[1] and "Place 2: A reads F5; B reads Eb5." in texts[1]
    # A staff of a measure, with the page's own pixels: twice those Audiveris saw.
    assert sizes == [(2 * (400 + 4 * 20), 2 * (80 + 10 * 20))] * 2
    assert logged == ["Claude looked enlarged at 3 of 3 place(s) where two readings differ ($0.10): 1 changed"]

    def fails(*args, **kwargs):
        raise ConnectionError("no network")
    monkeypatch.setattr(claude, "answer", fails)
    assert disputes.ask(None, [page], tmp_path / "a.omr", [part], [[0, 1]], places, read, [[30, 30]], FLATS, logged.append) == [None] * 3
