"""Read a score's notes again under the clef, key and time signature the user chose.

Recognition can misread a part's clef (a handwritten treble clef as bass) or miss the key
and time signatures, and each such mistake spoils every note. The notes keep their place
on the staff: under another clef they take the pitch of that place, and under another key
their alterations are worked out again, as a musician reads them, from the printed
accidental, an accidental earlier in the measure, a tie from the note before, or the key.
"""

import xml.etree.ElementTree as ET

from .musicxml import (
    ALTER_OF,
    CLEF_PITCH,
    CLEFS,
    STEPS,
    TIME,
    attributes,
    bottom_line,
    clef_element,
    element,
    key_alters,
    parse,
    place,
    several_staves,
    unparse,
)


def _set_alter(pitch: ET.Element, alter: int) -> None:
    el = pitch.find("alter")
    if alter == 0:
        if el is not None:
            pitch.remove(el)
        return
    if el is None:
        el = ET.Element("alter")
        pitch.insert(1, el)  # right after <step>
    el.text = str(alter)


def _move(holder: ET.Element, step_tag: str, octave_tag: str, shift: int) -> tuple[str, int] | None:
    """Move a pitch, or a rest's display position, by shift staff places."""
    step, octave = holder.find(step_tag), holder.find(octave_tag)
    if step is None or octave is None or step.text not in STEPS:
        return None
    d = int(octave.text) * 7 + STEPS.index(step.text) + shift
    step.text, octave.text = STEPS[d % 7], str(d // 7)
    return step.text, d // 7


def reread(text: str, clefs: dict[str, str], fifths: int | None, time: str | None) -> str:
    """Return the MusicXML text with the parts in clefs (part id -> a name in CLEFS) read in
    that clef throughout, and with the key (fifths) and time signature, where given, for
    the whole score. Parts with several staves keep their clefs."""
    head, root = parse(text)
    if "<!ENTITY" in head:
        raise ValueError("Not a partwise MusicXML score")
    beats = TIME.fullmatch(time) if time else None
    if time and not beats:
        raise ValueError(f"Not a time signature: {time}")
    if fifths is not None and not -7 <= fifths <= 7:
        raise ValueError(f"Not a key signature: {fifths}")
    for part in root.iter("part"):
        measures = part.findall("measure")
        new_clef = CLEFS[clefs[part.get("id")]] if part.get("id") in clefs and not several_staves(part) else None
        if measures:
            _reread_part(measures, new_clef, fifths, beats)
    return unparse(head, root)


def _reread_part(measures: list[ET.Element], new_clef: tuple | None, fifths: int | None, beats) -> None:
    clef_now: dict[str, tuple] = {}  # staff number -> clef as read
    key_now = 0
    last_alter: dict[tuple, int] = {}  # (staff, step, octave) -> alteration of the last note there
    repitch = new_clef is not None or fifths is not None
    for m in measures:
        carry: dict[tuple, int] = {}  # accidentals earlier in the measure
        for el in list(m):
            if el.tag == "attributes":
                for c in el.findall("clef"):
                    if c.findtext("sign") in CLEF_PITCH:
                        clef_now[c.get("number", "1")] = (c.findtext("sign"), int(c.findtext("line") or 2),
                                                          int(c.findtext("clef-octave-change") or 0))
                    if new_clef:
                        el.remove(c)
                for k in el.findall("key"):
                    if k.findtext("fifths") is not None:
                        key_now = int(k.findtext("fifths"))
                    if fifths is not None:
                        el.remove(k)
                if beats:
                    for t in el.findall("time"):
                        el.remove(t)
                if not len(el):
                    m.remove(el)
            elif el.tag == "note" and repitch:
                staff = el.findtext("staff") or "1"
                old_clef = clef_now.get(staff, CLEFS["treble"])  # what renderers assume without a clef
                shift = bottom_line(new_clef) - bottom_line(old_clef) if new_clef else 0
                if (rest := el.find("rest")) is not None:
                    _move(rest, "display-step", "display-octave", shift)
                    continue
                pitch = el.find("pitch")
                if pitch is None or not (spot := _move(pitch, "step", "octave", shift)):
                    continue
                where = (staff, *spot)
                printed = ALTER_OF.get(el.findtext("accidental"))
                if printed is not None:
                    alter = carry[where] = printed
                elif where in carry:
                    alter = carry[where]
                elif any(t.get("type") == "stop" for t in el.findall("tie")) and where in last_alter:
                    alter = last_alter[where]
                else:
                    alter = key_alters(fifths if fifths is not None else key_now).get(spot[0], 0)
                _set_alter(pitch, alter)
                last_alter[where] = alter
    first = attributes(measures[0])
    if fifths is not None:
        place(first, element("key", ("fifths", str(fifths))))
    if beats:
        place(first, element("time", ("beats", beats.group(1)), ("beat-type", beats.group(2))))
    if new_clef:
        place(first, clef_element(*new_clef))
