import music21 as m21

from readablemusic.parts import (
    Sound,
    Voice,
    align,
    merge_parts,
    name_key,
    number_pickup,
    standardize_names,
    voice_type,
)


def voices(*names):
    out = []
    for n in names:
        v = Voice()
        v.names[n] += 1
        out.append(v)
    return out


def test_name_key_handles_ocr_and_styles():
    assert name_key("B l") == name_key("Bl") == name_key("B1") == "b1"
    assert name_key("T1 1") == name_key("Tenorl") == "t1"
    assert name_key("Soprano") == name_key("S") == "s"
    assert name_key("Voice") == ""


def test_align_skips_hidden_staves():
    vs = voices("Solo", "S", "A", "T", "B")
    assert align(["S", "T", "B"], vs) == [1, 3, 4]


def test_align_matches_full_names_to_abbreviations():
    vs = voices("S", "M", "A", "T1", "T2", "B1", "B2")
    staves = ["Soprano", "Mezzo", "Alto", "Tenorl", "Tenor2", "Baritone", "Bass"]
    assert align(staves, vs) == [0, 1, 2, 3, 4, 5, 6]


def test_align_unnamed_staves_follow_order():
    vs = voices("S", "A", "T", "B")
    assert align(["Voice", "Voice", "T", "B"], vs) == [0, 1, 2, 3]


def test_align_uses_every_name_of_a_voice():
    # Singers' names on the first system, voice names after it.
    vs = voices("Shani", "Yael", "Salit", "Guy", "Doron")
    for v, short in zip(vs, ["S", "Mezzo", "A", "T", "B"]):
        v.names[short] += 3
    assert align(["Mezzo", "T"], vs) == [1, 3]


def test_voice_name_prefers_first_system_and_keeps_abbreviation():
    v = Voice(first="Shani")
    v.names.update({"Shani": 1, "S": 5})
    assert (v.name, v.abbreviation) == ("Shani", "S")
    v = Voice(first="13")  # OCR noise on the first system
    v.names.update({"13": 1, "Tenor": 4})
    assert (v.name, v.abbreviation) == ("Tenor", None)


def _part(voice, *pitches, clef=None):
    part = m21.stream.Part()
    part.source_voice, part.partName = voice, voice.name
    m = m21.stream.Measure()
    if clef:
        m.append(clef)
    for p in pitches:
        m.append(m21.note.Note(p))
    part.append(m)
    return part


def _voice(first, **names):
    v = Voice(first=first)
    v.names.update({first: 1, **names})
    return v


def test_voice_type_reads_styles_and_ocr():
    assert voice_type("Soprano") == voice_type("S.") == ("Soprano", "S", "")
    assert voice_type("T1 1") == voice_type("Tenorl") == ("Tenor", "T", "1")
    assert voice_type("Mezzo") == ("Mezzo-soprano", "Mz", "")
    assert voice_type("Shani") is None


def test_standard_names_move_singers_to_a_footnote():
    score = m21.stream.Score([
        _part(_voice("Shani", S=3), "A4"),
        _part(_voice("Yael", Mezzo=3), "F4"),
        _part(_voice("Lead"), "C4"),
        _part(_voice("Guy"), "C4", clef=m21.clef.Treble8vbClef()),  # singers only: from the clef
    ])
    footnotes = standardize_names(score)
    assert [(p.partName, p.partAbbreviation) for p in score.parts][:2] == [("Soprano", "S"), ("Mezzo-soprano", "Mz")]
    assert score.parts[2].partName == "Lead"
    assert footnotes == ["Original part names: Soprano – Shani, Mezzo-soprano – Yael, Tenor – Guy"]


def test_parts_of_one_voice_type_are_numbered():
    score = m21.stream.Score([_part(_voice("Tenor"), "C4"), _part(_voice("Tenor"), "C4")])
    assert standardize_names(score) == []
    assert [p.partName for p in score.parts] == ["Tenor 1", "Tenor 2"]


def test_voice_type_rejects_ocr_junk_and_reads_a_misread_b():
    assert voice_type("TI]") is None
    assert voice_type("82") == ("Bass", "B", "2")
    assert voice_type("מצו-סופרן") == ("Mezzo-soprano", "Mz", "")


def test_first_system_name_beats_later_abbreviations():
    score = m21.stream.Score([_part(_voice("Baritone", B1=9), "C3")])
    standardize_names(score)
    assert score.parts[0].partName == "Baritone"


def test_two_line_names_name_a_shared_staff():
    score = m21.stream.Score([_part(_voice("Lead"), "C4"), _part(_voice("Bass"), "C3")])
    assert standardize_names(score, {"Lead": "Tenor", "Bass": "Bari"}) == []
    assert [(p.partName, p.partAbbreviation) for p in score.parts] == [("Tenor, Lead", "T L"), ("Baritone, Bass", "Bar B")]


def test_four_unnamed_staves_are_satb():
    score = m21.stream.Score([_part(_voice("Voice"), "A4"), _part(_voice("Voice"), "F4"),
                              _part(_voice("Voice"), "A4"), _part(_voice("Voice"), "D3")])
    assert standardize_names(score) == []
    assert [p.partName for p in score.parts] == ["Soprano", "Alto", "Tenor", "Bass"]


def test_a_stray_second_voice_does_not_make_a_shared_staff():
    part = _part(_voice("Voice"), "A4")
    for _ in range(9):
        m = m21.stream.Measure()
        m.append(m21.note.Note("A4"))
        part.append(m)
    part.getElementsByClass(m21.stream.Measure)[0].append(m21.chord.Chord(["A4", "F4"]))
    standardize_names(m21.stream.Score([part, _part(_voice("Voice"), "C3", clef=m21.clef.BassClef())]))
    assert part.partName == "Soprano"


def test_piano_is_kept_only_if_it_plays_like_one():
    piano = _part(_voice("Piano"), "C4")
    piano.getElementsByClass(m21.stream.Measure)[0].append(m21.chord.Chord(["C4", "E4", "G4"]))
    voice = _part(_voice("Piano"), "A4", "A4")
    assert standardize_names(m21.stream.Score([piano, voice])) == []
    assert [p.partName for p in (piano, voice)] == ["Piano", "Soprano"]


def test_a_lone_unnamed_staff_gets_no_voice_type():
    part = _part(_voice("Voice"), "C3", clef=m21.clef.BassClef())
    assert standardize_names(m21.stream.Score([part])) == []
    assert (part.partName, part.partAbbreviation) == ("Voice", None)


def test_a_role_is_capitalized():
    part = _part(_voice("solo"), "C4")
    standardize_names(m21.stream.Score([part]))
    assert part.partName == "Solo"


def test_clef_and_pitch_align_unnamed_staves_under_an_extra_solo():
    sounds = {"solo": Sound(("G", 0), 72), "s": Sound(("G", 0), 67), "a": Sound(("G", 0), 62),
              "t": Sound(("G", -1), 57), "b": Sound(("F", 0), 48)}
    voices = []
    for sound in sounds.values():
        v = Voice()
        v.names["Voice"] += 1
        v.add_sound(sound)
        voices.append(v)
    staves = [sounds[k] for k in ("s", "a", "t", "b")]
    assert align(["Voice"] * 4, voices, staves) == [1, 2, 3, 4]


def test_four_unnamed_staves_under_a_solo_are_satb():
    score = m21.stream.Score([_part(_voice("solo"), "A4"), _part(_voice("Voice"), "A4"), _part(_voice("Voice"), "F4"),
                              _part(_voice("Voice"), "A4"), _part(_voice("Voice"), "D3")])
    standardize_names(score)
    assert [p.partName for p in score.parts] == ["Solo", "Soprano", "Alto", "Tenor", "Bass"]


def test_a_voice_without_a_clef_does_not_take_a_staff_from_one_that_matches():
    bass, drums = Voice(), Voice()
    bass.names["Bass"] += 1
    bass.add_sound(Sound(("F", 0), 45))
    drums.names["Drumset"] += 1
    assert align(["Voice"], [bass, drums], [Sound(("F", 0), 41)]) == [0]



def test_an_unnamed_lowest_voice_is_the_bass_however_high_it_sings():
    score = m21.stream.Score([_part(_voice("Voice"), "A4", clef=m21.clef.TrebleClef()),
                              _part(_voice("Voice"), "E3", "C4", clef=m21.clef.BassClef())])
    standardize_names(score)
    assert score.parts[1].partName == "Bass"


def test_hairpins_are_kept_with_the_slurs():
    # האדון הרופא, bar 11: Audiveris read the bass's diminuendo, which merging lost.
    def score():
        notes = [m21.note.Note("C3", quarterLength=2) for _ in range(2)]
        part = m21.stream.Part([m21.stream.Measure(notes)])
        part.partName = "B."
        part.insert(0, m21.dynamics.Diminuendo(notes))
        return m21.stream.Score([part])
    def wedges(merged):
        return [len(w.getSpannedElements()) for w in merged.recurse().getElementsByClass(m21.dynamics.Diminuendo)]
    assert wedges(merge_parts(score(), slurs=True)) == [2]
    assert wedges(merge_parts(score())) == []


def test_a_slur_keeps_its_side_of_the_notes():
    # Irish Blessing, bar 8: the slur over the top voice came out under the lower one.
    notes = [m21.chord.Chord(["G3", "F4"], quarterLength=4), m21.note.Note("E4", quarterLength=4)]
    part = m21.stream.Part([m21.stream.Measure([notes[0]]), m21.stream.Measure([notes[1]])])
    part.partName = "T."
    slur = m21.spanner.Slur(notes)
    slur.placement = "above"
    part.insert(0, slur)
    merged = merge_parts(m21.stream.Score([part]), slurs=True)
    assert [s.placement for s in merged.recurse().getElementsByClass(m21.spanner.Slur)] == ["above"]


def test_endings_over_the_top_staff_only_are_kept_where_they_pair_with_a_repeat():
    # Fair Phyllis, bars 7 and 8: the endings are printed, and read, over the soprano only.
    def part(name, brackets=()):
        measures = [m21.stream.Measure([m21.note.Note("C4", quarterLength=4)], number=n) for n in range(1, 6)]
        measures[1].rightBarline = m21.bar.Repeat(direction="end")
        p = m21.stream.Part(measures)
        p.partName = name
        for number, spanned in brackets:
            p.insert(0, m21.spanner.RepeatBracket([measures[k] for k in spanned], number=number))
        return p

    def endings(*brackets):
        merged = merge_parts(m21.stream.Score([part("S", brackets), part("A")]))
        return sorted((str(b.number), tuple(m.number for m in b.getSpannedElements()))
                      for b in merged.parts[1].recurse().getElementsByClass(m21.spanner.RepeatBracket))

    assert endings(("1", [1]), ("2", [2])) == [("1", (2,)), ("2", (3,))]
    assert endings(("1", [1])) == []  # no second ending
    assert endings(("1", [0]), ("2", [1])) == []  # no repeat sign at the end of the first
    assert endings(("1", [3, 1]), ("2", [2])) == []  # measures far apart, as Audiveris's own


def test_a_pickup_is_numbered_0():
    def part(*lengths):
        return m21.stream.Part([m21.stream.Measure([m21.note.Note("D4", quarterLength=q)], number=n)
                                for n, q in enumerate(lengths, 1)])
    score = m21.stream.Score([part(1, 3, 3), part(1, 3, 3)])
    score.parts[0].getElementsByClass(m21.stream.Measure).first().insert(0, m21.meter.TimeSignature("3/4"))
    assert number_pickup(score)
    assert [m.number for m in score.parts[1].getElementsByClass(m21.stream.Measure)] == [0, 1, 2]
    xml = m21.musicxml.m21ToXml.GeneralObjectExporter(score).parse().decode()
    assert '<measure implicit="yes" number="0">' in xml
    full = m21.stream.Score([part(3, 3)])
    full.parts[0].getElementsByClass(m21.stream.Measure).first().insert(0, m21.meter.TimeSignature("3/4"))
    assert not number_pickup(full)

def test_the_staves_have_the_names_claude_read_beside_them():
    from readablemusic.parts import name_staves

    def part(name):
        p = m21.stream.Part([m21.stream.Measure([m21.note.Note("C4", quarterLength=4)])])
        p.partName = name
        return p

    def names(labels, *before):
        score = m21.stream.Score([part(n) for n in before])
        stacked = name_staves(score, labels)
        return [p.partName for p in score.parts], stacked
    assert names(("Tenor Lead", "Bari Bass"), "Lend", "Voice") == (["Lead", "Bass"], {"Lead": "Tenor", "Bass": "Bari"})
    assert names(("S. A.", "T.", "B."), "VJ", "Voice", "Voice") == (["A.", "T.", "B."], {"A.": "S."})
    assert names(("Mezzo soprano", "T1"), "x", "y") == (["Mezzo soprano", "T1"], {})
    assert names(("", "Guy"), "x", "y") == (["x", "y"], {}) and names(("Alto",), "x", "y") == (["x", "y"], {})


def test_a_staff_the_first_system_hides_is_named_from_a_fuller_one():
    # Imagine: the solo enters on the second system, labelled there.
    from readablemusic.parts import name_staves

    def part(name, hidden=False):
        measure = m21.stream.Measure([m21.note.Note("C4", quarterLength=4)])
        if hidden:
            measure.insert(0, m21.layout.StaffLayout(hidden=True))
        p = m21.stream.Part([measure])
        p.partName = name
        return p
    score = m21.stream.Score([part("Voice", hidden=True), part("Voice"), part("Voice")])
    name_staves(score, ("Soprano", "Bass"))  # the first system's labels, for the staves it shows
    assert [p.partName for p in score.parts] == ["Voice", "Soprano", "Bass"]
    name_staves(score, ("Solo", "S", "B"), hidden=True)
    assert [p.partName for p in score.parts] == ["Solo", "Soprano", "Bass"]  # the shown staves keep theirs
