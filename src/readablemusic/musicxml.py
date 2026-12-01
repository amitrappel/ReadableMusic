"""Helpers for MusicXML read with ElementTree, which several steps edit directly: the
order MusicXML wants inside <attributes> and <note>, clefs, keys, and when each element
of a measure sounds."""

import copy
import re
import xml.etree.ElementTree as ET

STEPS = "CDEFGAB"
SEMITONES = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}
CLEFS = {  # name -> (sign, line, octave change)
    "treble": ("G", 2, 0),
    "treble-8": ("G", 2, -1),  # tenor parts
    "bass": ("F", 4, 0),
    "alto": ("C", 3, 0),
}
CLEF_PITCH = {"G": ("G", 4), "F": ("F", 3), "C": ("C", 4)}  # the pitch on the clef's line
ALTER_OF = {"sharp": 1, "flat": -1, "natural": 0, "double-sharp": 2, "sharp-sharp": 2,
            "flat-flat": -2, "double-flat": -2}  # a printed accidental's alteration
ACCIDENTAL_OF = {-2: "flat-flat", -1: "flat", 0: "natural", 1: "sharp", 2: "double-sharp"}  # and back
SHARPS = "FCGDAEB"  # the order in which key signatures add sharps; flats go the other way
TIME = re.compile(r"(\d{1,2})/(1|2|4|8|16|32)")
ON_A_STAFF = ("note", "direction", "harmony", "figured-bass")  # what a part on several staves puts on one
ATTRIBUTE_ORDER = ["footnote", "level", "divisions", "key", "time", "staves", "part-symbol", "instruments",
                   "clef", "staff-details", "transpose", "for-part", "directive", "measure-style"]
NOTE_ORDER = ["grace", "cue", "chord", "pitch", "unpitched", "rest", "duration", "tie", "instrument", "footnote",
              "level", "voice", "type", "dot", "accidental", "time-modification", "stem", "notehead",
              "notehead-text", "staff", "beam", "notations", "lyric", "play", "listen"]
LONGEST_OFFSET = 32767  # Verovio reads a longer one as a negative number


def parse(text: str) -> tuple[str, ET.Element]:
    """The text before a partwise score's root element (declaration, doctype), and the root."""
    start = text.find("<score-partwise")
    if start < 0:
        raise ValueError("Not a partwise MusicXML score")
    return text[:start], ET.fromstring(text[start:])


def unparse(head: str, root: ET.Element) -> str:
    return head + ET.tostring(root, encoding="unicode")


def several_staves(root: ET.Element) -> bool:
    """Whether a part (or any part of a score) is written on more than one staff."""
    return any(int(s.text or 1) > 1 for s in root.iter("staves"))


def key_alters(fifths: int) -> dict[str, int]:
    return {s: 1 for s in SHARPS[:fifths]} if fifths >= 0 else {s: -1 for s in SHARPS[::-1][:-fifths]}


def bottom_line(clef: tuple[str, int, int]) -> int:
    """The diatonic number (octave * 7 + step, C4 = 28) of a clef's bottom staff line."""
    sign, line, octave_change = clef
    step, octave = CLEF_PITCH[sign]
    return octave * 7 + STEPS.index(step) - 2 * (line - 1) + 7 * octave_change


def element(tag: str, *children: tuple[str, str]) -> ET.Element:
    el = ET.Element(tag)
    for name, text in children:
        ET.SubElement(el, name).text = text
    return el


def clef_element(sign: str, line, octave_change=0) -> ET.Element:
    el = element("clef", ("sign", sign), ("line", str(line)))
    if int(octave_change):
        ET.SubElement(el, "clef-octave-change").text = str(octave_change)
    return el


def place(attributes: ET.Element, el: ET.Element) -> None:
    """Insert el into <attributes> where MusicXML wants it."""
    rank = ATTRIBUTE_ORDER.index(el.tag)
    k = next((k for k, c in enumerate(attributes) if c.tag in ATTRIBUTE_ORDER and ATTRIBUTE_ORDER.index(c.tag) > rank),
             len(attributes))
    attributes.insert(k, el)


def insert(note: ET.Element, el: ET.Element) -> None:
    """Put el into a note where MusicXML wants it."""
    rank = NOTE_ORDER.index(el.tag)
    k = next((k for k, c in enumerate(note) if c.tag in NOTE_ORDER and NOTE_ORDER.index(c.tag) > rank), len(note))
    note.insert(k, el)


def attributes(measure: ET.Element) -> ET.Element:
    """The measure's first <attributes>, made after its <print> if it has none."""
    found = measure.find("attributes")
    if found is None:
        found = ET.Element("attributes")
        measure.insert(next((k for k, c in enumerate(measure) if c.tag != "print"), len(measure)), found)
    return found


def onsets(measure: ET.Element) -> list[tuple[int, ET.Element]]:
    """(onset, element) of the measure's contents; chord notes share their first note's onset."""
    out, t, last = [], 0, 0
    for el in measure:
        if el.tag == "backup":
            t -= int(el.findtext("duration"))
        elif el.tag == "forward":
            t += int(el.findtext("duration"))
        elif el.tag == "note" and el.find("grace") is None:
            if el.find("chord") is not None:
                out.append((last, el))
                continue
            last = t
            out.append((t, el))
            t += int(el.findtext("duration") or 0)
        else:
            out.append((t, el))
    return out


def begin_parts(text: str) -> str:
    """Begin a part that the first system does not show with its clef, key and time, which
    stand where it first appears (Imagine: the solo, whose staff began without a clef). The
    last step: those before it tell by the missing clef that the first system does not show it
    (vision.corrections)."""
    head, root = parse(text)
    changed, time = False, root.find("part/measure/attributes/time")
    for part in root.findall("part"):
        first, *later = part.findall("measure")
        attributes = first.find("attributes")
        if attributes is None or attributes.find("clef") is not None:
            continue
        found = next((a for m in later for a in m.findall("attributes") if a.find("clef") is not None), None)
        if found is None:
            continue
        for tag in ("key", "clef"):
            if (el := found.find(tag)) is not None and attributes.find(tag) is None:
                found.remove(el)
                attributes.append(el)
        if attributes.find("time") is None and time is not None:
            attributes.append(copy.deepcopy(time))
        attributes[:] = sorted(attributes, key=lambda el: ATTRIBUTE_ORDER.index(el.tag) if el.tag in ATTRIBUTE_ORDER else 0)
        changed = True
    return unparse(head, root) if changed else text


def inline_offsets(text: str) -> str:
    """Put directions and chord symbols whose offset is longer than Verovio reads, as music21
    writes them where a measure has several voices, before the note they are at (האדון הרופא,
    bar 34: the mf over the last eighth came out three beats before the bar)."""
    head, root = parse(text)
    moved = False
    for measure in root.iter("measure"):
        for at, el in onsets(measure):
            offset = el.find("offset") if el.tag in ("direction", "harmony") else None
            if offset is None or int(offset.text) <= LONGEST_OFFSET:
                continue
            due = at + int(offset.text)
            notes = [(t, n) for t, n in onsets(measure) if n.tag == "note" and n.find("chord") is None and t <= due]
            if not notes:
                continue
            t, note = max(notes, key=lambda x: x[0])
            measure.remove(el)
            measure.insert(list(measure).index(note), el)
            if due > t:
                offset.text = str(due - t)
            else:
                el.remove(offset)
            moved = True
    return unparse(head, root) if moved else text


def running(part: ET.Element, tag: str, default: int) -> list[int]:
    """The value of an attribute (divisions, key fifths) in force in each measure."""
    out, value = [], default
    for m in part.findall("measure"):
        if (text := m.findtext(f"attributes/{tag}")) is not None:
            value = int(text)
        out.append(value)
    return out


def systems_of(root: ET.Element) -> list[list[int]]:
    """Measure indices of each system, from Audiveris's new-system and new-page marks."""
    systems: list[list[int]] = []
    for k, m in enumerate(root.find("part").findall("measure")):
        mark = m.find("print")
        if not systems or (mark is not None and "yes" in (mark.get("new-system"), mark.get("new-page"))):
            systems.append([])
        systems[-1].append(k)
    return systems


def shown(part: ET.Element) -> list[bool]:
    """Whether the part's staff is printed in each measure: Audiveris hides it in the systems
    where another of its parts is that staff."""
    out, printed = [], True
    for m in part.findall("measure"):
        for details in m.findall("attributes/staff-details"):
            if details.get("print-object"):
                printed = details.get("print-object") != "no"
        out.append(printed)
    return out


def one_staff_parts(root: ET.Element) -> bool:
    """Write each part that is on several staves (a melody over chords, braced, as Audiveris
    reads Agni Parthene) as one part a staff, its notes, directions, clef and key, which
    the steps that read a part as one staff need. Return whether any was."""
    part_list = root.find("part-list")
    changed = False
    for part in list(root.findall("part")):
        count = max((int(s.text or 1) for s in part.iter("staves")), default=1)
        if count < 2:
            continue
        pid = part.get("id")
        listed = part_list.find(f"score-part[@id='{pid}']")
        at, at_list = list(root).index(part), list(part_list).index(listed)
        root.remove(part)
        part_list.remove(listed)
        for k in range(count, 0, -1):
            entry = copy.deepcopy(listed)
            entry.set("id", f"{pid}s{k}")
            part_list.insert(at_list, entry)
            new = ET.Element("part", id=f"{pid}s{k}")
            new.extend(_staff_measure(m, str(k)) for m in part.findall("measure"))
            root.insert(at, new)
        changed = True
    return changed


def _staff_measure(measure: ET.Element, staff: str) -> ET.Element:
    """The measure's contents on that staff, and what all its staves share (barlines, prints)."""
    out = ET.Element("measure", measure.attrib)
    t = 0
    for onset, el in onsets(measure):
        if el.tag in ("backup", "forward") or (el.tag in ON_A_STAFF and (el.findtext("staff") or "1") != staff):
            continue
        el = copy.deepcopy(el)
        for child in el.findall("staff"):
            el.remove(child)
        if el.tag in ("attributes", "print"):
            _own_staff(el, staff)
        if el.tag == "note" and el.find("chord") is not None:  # sounds with the note before it
            out.append(el)
            continue
        if onset != t:
            move = element("forward" if onset > t else "backup", ("duration", str(abs(onset - t))))
            out.append(move)
            t = onset
        out.append(el)
        if el.tag == "note" and el.find("grace") is None:
            t += int(el.findtext("duration") or 0)
    return out


def _own_staff(el: ET.Element, staff: str) -> None:
    """Keep in <attributes> or <print> only what is for that staff, as for a part of one."""
    for child in list(el):
        number = child.get("number")
        if child.tag in ("staves", "part-symbol") or (child.tag in ("clef", "key", "time", "staff-details",
                                                                       "staff-layout") and number not in (None, staff)):
            el.remove(child)
        elif number is not None and child.tag in ("clef", "key", "time", "staff-details", "staff-layout"):
            del child.attrib["number"]
