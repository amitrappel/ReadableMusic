"""Helpers for MusicXML read with ElementTree, which several steps edit directly: the
order MusicXML wants inside <attributes> and <note>, clefs, keys, and when each element
of a measure sounds."""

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
ATTRIBUTE_ORDER = ["footnote", "level", "divisions", "key", "time", "staves", "part-symbol", "instruments",
                   "clef", "staff-details", "transpose", "for-part", "directive", "measure-style"]
NOTE_ORDER = ["grace", "cue", "chord", "pitch", "unpitched", "rest", "duration", "tie", "instrument", "footnote",
              "level", "voice", "type", "dot", "accidental", "time-modification", "stem", "notehead",
              "notehead-text", "staff", "beam", "notations", "lyric", "play", "listen"]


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
