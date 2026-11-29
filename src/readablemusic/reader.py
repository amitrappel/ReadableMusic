"""Let Claude read each system of a scan again, with Audiveris's reading as a draft.

On a poor scan Audiveris puts notes a step off and misses ties, dots, flags and triplets,
and its OCR misreads lyrics and takes marks and footnotes for them (Siyahamba, a 118 DPI
scan). Claude gets each system cut from the page and Audiveris's reading of it as text, one
line per voice, with the syllables sung on each event:

    G4+B4 2~ [hamb'|march-], G4+B4 8, F#4+A4 8. [e-|ing], r 4t, s 4

(sounding pitches joined by +, r a rest, s an invisible space; duration 1 2 4 8 16 32, a
dot each, t in a triplet, ~ tied to the next; a slot for each line of words under the
staff), and writes the system out again in the same form. It also lists the chord symbols,
the other words printed in the music, the first and second endings and the repeat signs.
A measure whose voices all add up replaces Audiveris's, lyrics and words included. On a
staff that two parts share, a lone note among chords is one both sing, and gets the second
voice's stem down as on the page (Claude cannot see on a poor scan which notes have it). Measured on two chorales
with known answers: 98.3% of notes right -> 100% at 118 DPI, 61% -> 64% on a degraded scan,
where a barline Audiveris missed shifts every later measure (the measures are Audiveris's).

Each system is turned level first. Claude also marks fermatas and slurs. Its reading is
then checked against Audiveris's:
- a measure that adds up to two bars is split (a barline missed);
- a voice that does not add up to the time signature is shown to Claude for a second look;
- a note or chord a step from Audiveris's on the staff takes Audiveris's pitches, which
  measure heads against the lines that Claude judges by eye (אתה הצבת), unless they clash
  more with the other voices (האדון הרופא).

On a notation program's PDF Audiveris reads most notes right, and the PDF's text gives the
words. There Claude reads only the systems where a measure's notes on some staff do not add
up to the time signature (Fair Phyllis, bar 9: the alto's C missed), those with the most
such measures first, for at most CAP dollars a song; only those measures take its notes, in
Audiveris's octaves, and keep their words, the PDF's syllables, endings and repeat signs.

About 7 cents a system; runs only with ANTHROPIC_API_KEY. Any failure keeps Audiveris's reading.
"""

import json
import math
import os
import re
import xml.etree.ElementTree as ET
from fractions import Fraction
from math import lcm
from pathlib import Path
from typing import Callable

import music21 as m21
from PIL import Image

from . import claude
from .audiveris import INTERLINE, PICTURE, read_mxl, sheets, write_mxl
from .chords import Chord
from .musicxml import (
    SEMITONES,
    bottom_line,
    key_alters,
    onsets,
    parse,
    running,
    one_staff_parts,
    systems_of,
    unparse,
)
from .progress import Step

SYSTEM_COST = 0.08  # dollars, about, for Claude's reading of a system
CAP = 0.20  # dollars a song for reading again the systems of a notation program's PDF
MAX_ZOOM = 2.0  # a small system is enlarged at most this much
MIN_TURN = 0.05  # degrees of slope below which a system is not turned level
ABOVE, BELOW, LEFT, RIGHT = 7, 6, 4, 2  # interlines of page kept around a system's staves
UNDER_PREVIOUS = 4  # interlines below the system above, past its stems, from which verses above a system start
DIVISIONS = 24  # per quarter at least, so that triplets of 32nds fit
TYPES = {1: "whole", 2: "half", 4: "quarter", 8: "eighth", 16: "16th", 32: "32nd"}
DENOMINATOR = {name: den for den, name in TYPES.items()}
PITCH = r"[A-G](?:##|#|bb|b)?\d"
EVENT = re.compile(rf"(r|s|{PITCH}(?:\+{PITCH})*) (16|32|1|2|4|8)([.t~^()]*)(?: ?\[([^\]]*)\])?")
SEPARATOR = re.compile(r"\s*(?:,\s*|$)")
ALTER = {"": 0, "#": 1, "##": 2, "b": -1, "bb": -2}
ACCIDENTAL = {0: "natural", 1: "sharp", 2: "double-sharp", -1: "flat", -2: "flat-flat"}
MOVABLE = ("direction", "harmony", "sound")  # placed by their onset among the notes
DUET_CHORDS = 0.3  # share of a staff's notes on one stem in chords from which two parts share it
TEXT = ("words", "dynamics", "rehearsal", "segno", "coda")  # the directions that Claude's reading replaces
UNMARKED = {"fermata": False, "slurs": (0, 0)}  # the marks of an event that another voice prints
UNITS = {1: "wholes", 2: "halves", 4: "quarters", 8: "eighths", 16: "sixteenths", 32: "32nds"}
DYNAMICS = re.compile(r"p{1,4}|f{1,4}|mp|mf|sf|sfz|sfp|fp|fz|rfz")
REHEARSAL = re.compile(r"[A-Z]\d?")  # a boxed letter; Claude lists chord symbols apart
SIGNS = {"𝄋": "segno", "𝄌": "coda"}  # which the text font lacks
BEATS = {"𝅗𝅥": "half", "♩": "quarter", "𝅘𝅥": "quarter", "♪": "eighth", "𝅘𝅥𝅮": "eighth"}  # and these notes
METRONOME = re.compile(rf"({'|'.join(BEATS)})(\.?) ?= ?(\d{{2,3}})")  # "♩ = 100"

FORMAT = """Format, one string per voice: events separated by ", ". An event is pitches, a duration and
the syllables sung on it:
- pitches: sounding pitches with the key signature and accidentals applied, e.g. "F#4",
  "Bb3" (an accidental holds for later notes on its line or space to the end of the
  measure); notes sharing one stem are joined by "+" ("G4+B4"); "r" is a rest; "s" is an
  invisible space where a voice prints nothing. A note with a short line of its own through
  it is on that ledger line (C4 is the first below a treble staff), even where the hand
  drew it close to the staff.
- duration: 1 whole, 2 half, 4 quarter, 8 eighth, 16 sixteenth, 32; then "." for each dot,
  "t" if the note is in a triplet (three in the time of two), "~" if it is tied to the next
  note of the same voice (also across the barline, and at the end of the system), "^" if
  it has a fermata, ")" if a slur ends on it and "(" if one starts on it. A slur is a curve
  over or under notes of other pitches; one that runs off the end of the system starts
  with "(" there, and ends with ")" where the short curve at the start of the next ends.
- syllables: in brackets, one slot for each line of words printed under the staff, top
  line first, separated by "|": "D4 8 [Si-|We]", or "E4 4 [|kha-]" for a syllable on the
  second line only. Copy each syllable letter by letter, accents included ("híz", "jéw").
  End a syllable with "-" when its word goes on to the next syllable; leave out verse
  numbers. Leave out the brackets where no syllable starts.
Example: "G4+B4 2~( [hamb'|march-], G4+B4 8), F#4+A4 8.^ [e-|ing], r 4t, D4 4t, D4 4t~"
"""

STEMS = """Look at every stem. A staff has one voice, or two where its parts are drawn apart: then
voice 1 has the stems up and voice 2 the stems down, with "s" where a voice prints nothing.
Every voice of a measure must add up to the same length (the time signature; the first
measure may be a shorter pickup)."""

SYLLABLES = f"""Put each syllable on the voice whose notes it is printed under, on voice 1 when both
voices sing it. Copy a syllable in Hebrew letters as written, without adding vowel points,
its letters in the order they are read; it ends with "-" when its word goes on, whichever
side of it the hyphen is drawn. {claude.CURSIVE}"""

ALSO = """Also list:
- every chord symbol printed above the staves ("G", "D7", "Bbm7/Ab"), as printed;
- every other word or mark printed in the music, as printed: dynamics ("p", "mf"), tempo
  and expression ("Slowly", "rit."), instructions ("Last time, end"), with the staff it
  belongs to and whether it is above or below that staff, and circled numbers as "①",
  letters in a box as the letter ("A"), the segno sign as "𝄋", the coda sign as "𝄌".
  A fermata printed among words, as in "(Finis 𝄐)", stands over a note of the staff below
  the words: put "^" on that note, and write the words without it ("(Finis)"). Leave out titles, credits, part
  names, page and measure numbers, footnotes, and text of the systems above and below,
  which the edges of the image may show;
- the first and second endings, brackets over measures with a number ("1.", "2."): the
  number as printed, the first and last measure under the bracket in this system, and
  whether the bracket ends with a hook down;
- the repeat signs, barlines with two dots: the measure, and whether it starts a repeated
  passage (dots after the barline) or ends one (dots before it).
Give each position as the measure and the quarter notes from its start (0 at the start,
1.5 halfway through the second quarter)."""

PROMPT = f"""The image shows one system of an a cappella choir score. Below is an optical
music recognition draft of it, which has mistakes: notes a step off, missed ties, dots,
flags, triplets, notes missed or invented, and lyrics misread, missed or made up from
other text. Read the image carefully and write out the whole system again, correcting the
draft.

{FORMAT}
{STEMS} Keep the draft's measures and staves; where a measure of the draft holds two on
the page (it missed a barline), write both into it. {SYLLABLES}

{ALSO}

Draft:
"""

VERSES = """The words of this system are not printed under its notes but above it, as lines of
verse: the lines above its top staff, one line for each verse. Sing them to the melody, the
top voice of staff 1, and to no other voice: give each of its notes its syllable from each
line, line 1 in the first slot, line 2 in the second and so on, as if the lines were printed
under the staff. Split the words into syllables; where a line has fewer syllables than the
melody has notes, hold a syllable over two notes or more, as the words and the tune ask,
and leave the brackets out on the notes it is held over. Where the tune leaves a choice,
put the stressed syllables of the words on strong beats."""

VERSE_PROMPT = PROMPT.replace("\nDraft:\n", f"\n{VERSES}\n\nDraft:\n")

LOOK = """In measure(s) {} the draft's notes do not add up to the time signature on some staff:
a note is likely missed or misread there. Look closely at those measures."""

AGAIN = """Look again at these measures, at the flags, beams, dots and rests of their notes,
and write out the whole system again:
"""

SCHEMA = {
    "type": "object",
    "properties": {
        "measures": {"type": "array", "items": {
            "type": "object",
            "properties": {
                "number": {"type": "string"},
                "staves": {"type": "array", "items": {
                    "type": "object",
                    "properties": {"staff": {"type": "integer"},
                                   "voices": {"type": "array", "items": {"type": "string"}}},
                    "required": ["staff", "voices"], "additionalProperties": False}},
            },
            "required": ["number", "staves"], "additionalProperties": False}},
        "chords": {"type": "array", "items": {
            "type": "object",
            "properties": {"measure": {"type": "string"}, "quarters": {"type": "number"},
                           "symbol": {"type": "string"}},
            "required": ["measure", "quarters", "symbol"], "additionalProperties": False}},
        "texts": {"type": "array", "items": {
            "type": "object",
            "properties": {"measure": {"type": "string"}, "quarters": {"type": "number"},
                           "staff": {"type": "integer"}, "above": {"type": "boolean"}, "text": {"type": "string"}},
            "required": ["measure", "quarters", "staff", "above", "text"], "additionalProperties": False}},
        "endings": {"type": "array", "items": {
            "type": "object",
            "properties": {"number": {"type": "string"}, "first": {"type": "string"}, "last": {"type": "string"},
                           "hook": {"type": "boolean"}},
            "required": ["number", "first", "last", "hook"], "additionalProperties": False}},
        "repeats": {"type": "array", "items": {
            "type": "object",
            "properties": {"measure": {"type": "string"}, "starts": {"type": "boolean"}},
            "required": ["measure", "starts"], "additionalProperties": False}},
    },
    "required": ["measures", "chords", "texts", "endings", "repeats"], "additionalProperties": False,
}


# Audiveris's reading as text

def _pitch(note: ET.Element) -> str:
    """'F#4'; a note without a pitch, on a percussion staff, which merge_parts drops, at its
    place on the staff (Michtav le-achi: the draft failed on it)."""
    if (p := note.find("pitch")) is None:
        place = note.find("unpitched")
        return "B4" if place is None else (place.findtext("display-step") or "B") + (place.findtext("display-octave") or "4")
    alter = int(float(p.findtext("alter") or 0))
    return p.findtext("step") + {0: "", 1: "#", 2: "##", -1: "b", -2: "bb"}.get(alter, "") + p.findtext("octave")


def _length(note: ET.Element, divisions: int) -> str:
    if (kind := note.findtext("type")) in DENOMINATOR:
        den = DENOMINATOR[kind]
    else:
        q = Fraction(int(note.findtext("duration") or 0), divisions)
        den = next((d for d in TYPES if q >= Fraction(4, d)), 32)
    text = str(den) + "." * len(note.findall("dot"))
    modification = note.find("time-modification")
    if modification is not None and (modification.findtext("actual-notes"), modification.findtext("normal-notes")) == ("3", "2"):
        text += "t"
    return text + ("~" if any(t.get("type") == "start" for t in note.findall("tie")) else "")


def spaces(duration: int, divisions: int) -> list[str]:
    out, left = [], Fraction(duration, divisions)
    for den in TYPES:
        while left >= Fraction(4, den):
            out.append(f"s {den}")
            left -= Fraction(4, den)
    return out


def _syllables(note: ET.Element) -> str:
    """' [Si-|We]' for a note with lyrics on lines 1 and 2, '' for one without."""
    lines = {}
    for lyric in note.findall("lyric"):
        text = "".join(t.text or "" for t in lyric.findall("text")).strip()
        if text and (lyric.get("number") or "1").isdigit():
            lines[int(lyric.get("number") or 1)] = text + ("-" if lyric.findtext("syllabic") in ("begin", "middle") else "")
    return f" [{'|'.join(lines.get(n, '') for n in range(1, max(lines) + 1))}]" if lines else ""


def voices_of(measure: ET.Element, divisions: int, syllables: bool = False) -> dict[str, list[str]]:
    """Voice -> events of a one-staff measure; a forward belongs to the voice after it."""
    voices: dict[str, list[str]] = {}
    pending = 0
    for el in measure:
        if el.tag == "forward":
            pending += int(el.findtext("duration") or 0)
        if el.tag != "note" or el.find("grace") is not None:
            continue
        v = el.findtext("voice") or "1"
        if el.find("chord") is not None and voices.get(v) and el.find("rest") is None:
            voices[v][-1] = voices[v][-1].replace(" ", f"+{_pitch(el)} ", 1)
            continue
        if pending:
            voices.setdefault(v, []).extend(spaces(pending, divisions))
            pending = 0
        what = ("s" if el.get("print-object") == "no" else "r") if el.find("rest") is not None else _pitch(el)
        voices.setdefault(v, []).append(f"{what} {_length(el, divisions)}" + (_syllables(el) if syllables else ""))
    return voices


def draft(parts: list[ET.Element], measures: list[int]) -> str:
    lines = []
    for k in measures:
        lines.append(f"Measure {parts[0].findall('measure')[k].get('number')}:")
        for s, part in enumerate(parts, 1):
            voices = voices_of(part.findall("measure")[k], running(part, "divisions", 1)[k], syllables=True)
            lines += [f"  staff {s} voice {v}: {', '.join(events)}" for v, events in voices.items()]
            if not voices:
                lines.append(f"  staff {s}: (empty)")
    return "\n".join(lines)


# The systems on the page

def page_systems(omr: Path, verses: bool = False) -> list[tuple[int, int, tuple[int, int, int, int], float]]:
    """(sheet, picture width, box around the staves, slope of the staff lines) of every
    system, in order. With verses, the box reaches up to the system above, or to the top
    of the page, for the lines of verse printed above the staves."""
    out = []
    for n, xml in enumerate(sheets(omr)):
        width, height = map(int, PICTURE.search(xml).groups())
        d = int(INTERLINE.search(xml).group(1))
        above = 0  # where the room above the next system starts
        for system in re.findall(r"<system .*?</system>", xml, re.S):
            lines = "".join(re.findall(r"<lines>.*?</lines>", system, re.S))
            ys = [float(y) for y in re.findall(r'y="(\d+(?:\.\d+)?)"', lines)]
            ends = [(int(a), int(b)) for a, b in re.findall(r'<staff id="\d+" left="(\d+)" right="(\d+)"', system)]
            slopes = []
            for line in re.findall(r"<line\b.*?</line>", lines, re.S):
                (x1, y1), *_, (x2, y2) = [tuple(map(float, p)) for p in
                                          re.findall(r'<point x="([\d.]+)" y="([\d.]+)"', line)]
                slopes.append((y2 - y1) / (x2 - x1) if x2 > x1 else 0.0)
            top = max(0, int(min(ys) - ABOVE * d))
            if verses:
                top, above = min(top, above), int(max(ys) + UNDER_PREVIOUS * d)
            out.append((n, width, (max(0, min(a for a, _ in ends) - LEFT * d), top,
                                   min(width, max(b for _, b in ends) + RIGHT * d),
                                   min(height, int(max(ys) + BELOW * d))),
                        sum(slopes) / len(slopes) if slopes else 0.0))
    return out


def level(img: Image.Image, slope: float) -> Image.Image:
    """The system turned so that its staff lines are level. Claude places notes against
    level lines: on a page turned by one degree it read the notes at the right end of a
    system a step too high (אתה הצבת)."""
    angle = math.degrees(math.atan(slope))
    return img.rotate(angle, Image.BICUBIC, fillcolor="white") if abs(angle) > MIN_TURN else img


# Claude's reading written back

def parse_event(text: str, divisions: int) -> dict:
    m = EVENT.fullmatch(text.strip())
    if not m:
        raise ValueError(f"not an event: {text!r}")
    what, den, marks, words = m.groups()
    dots, triplet = marks.count("."), "t" in marks
    if dots > 2:
        raise ValueError(f"{text!r} has {dots} dots")
    nominal = Fraction(4, int(den)) * (2 - Fraction(1, 2 ** dots))
    duration = nominal * (Fraction(2, 3) if triplet else 1) * divisions
    if duration.denominator != 1:
        raise ValueError(f"{text!r} does not fit {divisions} divisions")
    rest = what in ("r", "s")
    return {"rest": rest, "hidden": what == "s", "pitches": [] if rest else what.split("+"),
            "type": TYPES[int(den)], "dots": dots, "triplet": triplet, "tie": "~" in marks,
            "fermata": "^" in marks, "slurs": (marks.count("("), marks.count(")")),
            "duration": int(duration), "nominal": nominal,
            "lyrics": {} if rest else {n: s.strip() for n, s in enumerate((words or "").split("|"), 1) if s.strip()}}


def shared(events: list[dict]) -> list[list[dict]]:
    """The two voices of a measure that two parts sing on one staff, written as one voice.
    A lone note is sung by both and drawn with a stem up and a stem down, so the second
    voice has it too, and an invisible space where the first has a chord or a rest."""
    if not any(len(ev["pitches"]) == 1 for ev in events):
        return [events]
    second = []
    for k, ev in enumerate(events):
        if len(ev["pitches"]) == 1:
            after = events[k + 1]["pitches"] if k + 1 < len(events) else []
            second.append({**ev, "tie": ev["tie"] and after == ev["pitches"], "lyrics": {}, **UNMARKED})
        else:
            second.append({**ev, "rest": True, "hidden": True, "pitches": [], "tie": False, "lyrics": {}, **UNMARKED})
    return [events, second]


def parse_voice(text: str, divisions: int) -> list[dict]:
    """The events of a voice; a comma between the brackets of syllables parts nothing."""
    events, at = [], len(text) - len(text.lstrip())
    while at < len(text):
        m = EVENT.match(text, at)
        after = SEPARATOR.match(text, m.end()) if m else None
        if not after:
            raise ValueError(f"not an event: {text[at:at + 40]!r}")
        events.append(parse_event(m.group(0), divisions))
        at = after.end()
    return events


def _note(ev: dict, voice: int, pitch: str | None, chord: bool, tie_stop: bool, tie_start: bool,
          accidental: int | None) -> ET.Element:
    """A note of an event; the first of its notes carries the event's fermata and slurs,
    which apply() numbers."""
    n = ET.Element("note", {"print-object": "no"} if ev["hidden"] else {})
    if chord:
        ET.SubElement(n, "chord")
    if pitch:
        step, alter, octave = re.fullmatch(r"([A-G])(##|#|bb|b)?(\d)", pitch).groups()
        p = ET.SubElement(n, "pitch")
        ET.SubElement(p, "step").text = step
        if ALTER[alter or ""]:
            ET.SubElement(p, "alter").text = str(ALTER[alter or ""])
        ET.SubElement(p, "octave").text = octave
    else:
        ET.SubElement(n, "rest")
    ET.SubElement(n, "duration").text = str(ev["duration"])
    ties = (["stop"] if tie_stop else []) + (["start"] if tie_start else [])
    for kind in ties:
        ET.SubElement(n, "tie", type=kind)
    ET.SubElement(n, "voice").text = str(voice)
    ET.SubElement(n, "type").text = ev["type"]
    for _ in range(ev["dots"]):
        ET.SubElement(n, "dot")
    if accidental is not None:
        ET.SubElement(n, "accidental").text = ACCIDENTAL[accidental]
    if ev["triplet"]:
        modification = ET.SubElement(n, "time-modification")
        ET.SubElement(modification, "actual-notes").text = "3"
        ET.SubElement(modification, "normal-notes").text = "2"
    starts, stops = (0, 0) if chord else ev.get("slurs", (0, 0))
    fermata = ev.get("fermata") and not chord
    if ties or starts or stops or fermata:
        notations = ET.SubElement(n, "notations")
        for kind in ties:
            ET.SubElement(notations, "tied", type=kind)
        for kind in ["stop"] * stops + ["start"] * starts:
            ET.SubElement(notations, "slur", type=kind)
        if fermata:
            ET.SubElement(notations, "fermata", type="upright")
    return n


def _printed(voices: list[list[dict]], tied_in: dict[int, set], fifths: int) -> set[tuple[int, int, str]]:
    """(voice, event, pitch) of the notes that need a printed accidental: the key and the
    notes before them in the measure do not give their alteration. A note tied over the
    barline keeps its alteration without one, for itself only."""
    key = key_alters(fifths)
    notes = []  # (onset, voice, event, pitch, tied from the note before)
    for v, events in enumerate(voices, 1):
        t, tied = 0, tied_in.get(v, set())
        for k, ev in enumerate(events):
            notes += [(t, v, k, p, p in tied) for p in ev["pitches"]]
            tied = set(ev["pitches"]) if ev["tie"] else set()
            t += ev["duration"]
    state, out = {}, set()
    for t, v, k, pitch, tied in sorted(notes):
        step, alter, octave = re.fullmatch(r"([A-G])(##|#|bb|b)?(\d)", pitch).groups()
        place, alter = (step, octave), ALTER[alter or ""]
        if tied:
            continue
        if alter != state.get(place, key.get(step, 0)):
            out.add((v, k, pitch))
        state[place] = alter
    return out


def _voice(events: list[dict], voice: int, tied_in: set, printed: set) -> tuple[list, list, list]:
    """One voice's (onset, note)s with its triplets bracketed and its ties; the (onset,
    event, first note) of its sounding events; and its triplets as (onset, end, the tuplet
    element that starts the bracket, whether every event in it is an invisible space)."""
    out, firsts, triplets, t, group = [], [], [], 0, []
    for k, ev in enumerate(events):
        # A tie goes on to the same pitch in the voice's next note, or over the barline.
        tied = {p for p in ev["pitches"] if ev["tie"] and (k + 1 == len(events) or p in events[k + 1]["pitches"])}
        notes = [_note(ev, voice, p, j > 0, p in tied_in, p in tied,
                       ALTER[re.fullmatch(r"[A-G](##|#|bb|b)?\d", p).group(1) or ""] if (voice, k, p) in printed else None)
                 for j, p in enumerate(ev["pitches"] or [None])]
        tied_in = tied
        if ev["pitches"]:
            firsts.append((t, ev, notes[0]))
        if ev["triplet"]:
            group.append((ev["nominal"], notes[0], t, ev["hidden"]))
            if sum(g[0] for g in group) == 3 * min(g[0] for g in group):
                brackets = []
                for (_, first, _, _), kind in ((group[0], "start"), (group[-1], "stop")):
                    notations = first.find("notations")
                    if notations is None:
                        notations = ET.SubElement(first, "notations")
                    brackets.append(ET.SubElement(notations, "tuplet", type=kind))
                triplets.append((group[0][2], t + ev["duration"], brackets[0], all(g[3] for g in group)))
                group = []
        out += [(t, n) for n in notes]
        t += ev["duration"]
    return out, firsts, triplets


def ties_out(measure: ET.Element) -> dict[int, set]:
    """Pitches that the last event of each voice (by order of appearance) ties on."""
    last: dict[str, list] = {}
    for el in measure:
        if el.tag == "note" and el.find("grace") is None:
            v = el.findtext("voice") or "1"
            if el.find("chord") is None:
                last[v] = []
            last.setdefault(v, []).append(el)
    return {k: {_pitch(n) for n in notes if n.find("pitch") is not None
                and any(t.get("type") == "start" for t in n.findall("tie"))}
            for k, notes in enumerate(last.values(), 1)}


def _is_text(el: ET.Element) -> bool:
    return el.tag == "direction" and all(c.tag in TEXT for kind in el.findall("direction-type") for c in kind)


def direction(text: str, above: bool) -> ET.Element:
    """A direction printing text, as dynamics where it is one ('mf'); a circled number ('①',
    which the text font lacks) as the number in a circle, a letter as a rehearsal mark in a
    box ('A', which tidy.py would drop as a chord), a segno or coda sign as itself, and a
    metronome mark ('♩ = 100', whose note the text font lacks too) as one."""
    d = ET.Element("direction", placement="above" if above else "below")
    kind = ET.SubElement(d, "direction-type")
    if DYNAMICS.fullmatch(text):
        ET.SubElement(ET.SubElement(kind, "dynamics"), text)
    elif len(text) == 1 and "①" <= text <= "⑳":
        ET.SubElement(kind, "words", enclosure="circle").text = str(ord(text) - ord("①") + 1)
    elif REHEARSAL.fullmatch(text):
        ET.SubElement(kind, "rehearsal", enclosure="square").text = text
    elif text in SIGNS:
        ET.SubElement(kind, SIGNS[text])
    elif m := METRONOME.fullmatch(text):
        metronome = ET.SubElement(kind, "metronome")
        ET.SubElement(metronome, "beat-unit").text = BEATS[m.group(1)]
        if m.group(2):
            ET.SubElement(metronome, "beat-unit-dot")
        ET.SubElement(metronome, "per-minute").text = m.group(3)
    else:
        ET.SubElement(kind, "words").text = text
    return d


def wedge(kind: str) -> ET.Element:
    """A direction starting a hairpin ("crescendo", "diminuendo") or ending one ("stop")."""
    d = ET.Element("direction", placement="below")
    ET.SubElement(ET.SubElement(d, "direction-type"), "wedge", type=kind, number="1")
    return d


def _sing(built: list[tuple[list, list, list]], open_words: dict[int, bool]) -> int:
    """Give the notes their syllables, line by line in time; open_words says which lines
    end on an unfinished word, and is kept up. Return how many."""
    sung = sorted(((line, t, v, text, note) for v, (_, firsts, _) in enumerate(built, 1)
                   for t, ev, note in firsts for line, text in ev["lyrics"].items()), key=lambda x: x[:3])
    count = 0
    for line, _, _, text, note in sung:
        if not (word := text.strip("-‐– ")):
            continue
        before, after = open_words.get(line, False), text.rstrip().endswith("-")
        lyric = ET.SubElement(note, "lyric", number=str(line))
        ET.SubElement(lyric, "syllabic").text = ("middle" if before else "begin") if after else ("end" if before else "single")
        ET.SubElement(lyric, "text").text = word
        open_words[line] = after
        count += 1
    return count


def _close_ties(measure: ET.Element, following: ET.Element | None) -> None:
    """Drop the ties that the measure's last notes start where no note at the start of the
    following measure ends them, which the engraver would draw on to a later note."""
    ended = set() if following is None else         {_pitch(n) for t, n in onsets(following) if t == 0 and n.tag == "note" and n.find("pitch") is not None
         and n.find("tie[@type='stop']") is not None}
    last: dict[str, list] = {}
    for el in measure:
        if el.tag == "note" and el.find("grace") is None:
            if el.find("chord") is None:
                last[el.findtext("voice") or "1"] = []
            last.setdefault(el.findtext("voice") or "1", []).append(el)
    for n in (n for notes in last.values() for n in notes if n.find("pitch") is not None):
        if _pitch(n) not in ended:
            for tie in n.findall("tie[@type='start']"):
                n.remove(tie)
            for notations in n.findall("notations"):
                for tied in notations.findall("tied[@type='start']"):
                    notations.remove(tied)


def replace(measure: ET.Element, voices: list[list[dict]], tied_in: dict[int, set], fifths: int,
            texts: list[tuple[int, ET.Element]] = (), open_words: dict[int, bool] | None = None,
            keep_words: bool = False) -> int:
    """Put the voices in place of the measure's notes, with their syllables, and texts
    ((onset, direction)) in place of its words, or with keep_words beside them; other
    directions stay at their onsets. Return the number of syllables."""
    old = onsets(measure)
    for el in [c for c in measure if _is_text(c) and not keep_words]:
        measure.remove(el)
    children = list(measure)
    music = [k for k, c in enumerate(children) if c.tag in ("note", "backup", "forward")]
    first, last = (music[0], music[-1]) if music else (len(children), len(children))
    movable = sorted([(t, el) for t, el in old if el.tag in MOVABLE and (keep_words or not _is_text(el))
                      and first < children.index(el) <= last] + list(texts), key=lambda x: x[0])
    for el in [children[k] for k in music] + [el for _, el in movable if el in children]:
        measure.remove(el)
    printed = _printed(voices, tied_in, fifths)
    built = [_voice(events, v, tied_in.get(v, set()), printed) for v, events in enumerate(voices, 1)]
    # A bracket of spaces, or the second voice's over the same notes as the first's, is not printed.
    spans = {(a, b) for a, b, _, _ in built[0][2]}
    for v, (_, _, triplets) in enumerate(built, 1):
        for a, b, bracket, hidden in triplets:
            if hidden or (v > 1 and (a, b) in spans):
                bracket.set("bracket", "no")
                bracket.set("show-number", "none")
    sung = _sing(built, {} if open_words is None else open_words)
    out = []
    for v, (notes, _, _) in enumerate(built, 1):
        if v > 1:
            backup = ET.Element("backup")
            ET.SubElement(backup, "duration").text = str(sum(int(n.findtext("duration")) for _, n in built[v - 2][0]
                                                             if n.find("chord") is None))
            out.append(backup)
        for t, n in notes:
            if v == 1 and n.find("chord") is None:
                while movable and movable[0][0] <= t:
                    out.append(movable.pop(0)[1])
            out.append(n)
        if v == 1:
            out += [el for _, el in movable]
    for k, el in enumerate(out):
        measure.insert(first + k, el)
    return sung


def _barline(measure: ET.Element, location: str) -> ET.Element:
    """The measure's barline at location, made if it has none: a left one before the
    measure's notes, a right one at its end."""
    found = next((b for b in measure.findall("barline") if b.get("location", "right") == location), None)
    if found is None:
        found = ET.Element("barline", location=location)
        if location == "left":
            measure.insert(next((k for k, c in enumerate(measure) if c.tag not in ("print", "attributes")),
                                len(measure)), found)
        else:
            measure.append(found)
    return found


def add_endings(parts: list[ET.Element], endings: list[tuple[str, int, int, bool]], read: set[int]) -> int:
    """Bracket the first and second endings, (number, first and last measure index, hook
    down at the end), in every part, in place of Audiveris's in the measures read; one cut
    by a system break is joined again. Return how many."""
    for part in parts:
        for k, m in enumerate(part.findall("measure")):
            for barline in m.findall("barline") if k in read else []:
                for ending in barline.findall("ending"):
                    barline.remove(ending)
                if not len(barline):
                    m.remove(barline)
    joined: list[list] = []
    for number, a, b, hook in sorted(endings, key=lambda e: e[1]):
        if joined and joined[-1][0] == number and joined[-1][2] + 1 >= a:
            joined[-1][2:] = [max(b, joined[-1][2]), hook]
        elif not joined or a > joined[-1][2]:
            joined.append([number, a, b, hook])
    for part in parts:
        measures = part.findall("measure")
        for number, a, b, hook in joined:
            for k, location, kind in ((a, "left", "start"), (b, "right", "stop" if hook else "discontinue")):
                barline = _barline(measures[k], location)
                repeat = barline.find("repeat")
                ending = ET.Element("ending", number=number, type=kind)
                barline.insert(list(barline).index(repeat) if repeat is not None else len(barline), ending)
    return len(joined)


def add_repeats(parts: list[ET.Element], repeats: list[tuple[int, bool]]) -> int:
    """Print the repeat signs, (measure index, whether it starts the repeated passage),
    where Audiveris saw none. Return how many were added."""
    added = 0
    for k, starts in sorted(set(repeats)):
        location, way, style = ("left", "forward", "heavy-light") if starts else ("right", "backward", "light-heavy")
        if any(b.get("location", "right") == location and b.find(f"repeat[@direction='{way}']") is not None
               for b in parts[0].findall("measure")[k].findall("barline")):
            continue
        for part in parts:
            barline = _barline(part.findall("measure")[k], location)
            if (bar_style := barline.find("bar-style")) is None:
                bar_style = ET.Element("bar-style")
                barline.insert(0, bar_style)
            bar_style.text = style
            ET.SubElement(barline, "repeat", direction=way)
        added += 1
    return added


def _rescale(root: ET.Element) -> None:
    """Give every part at least DIVISIONS divisions per quarter."""
    for part in root.findall("part"):
        for m, d in zip(part.findall("measure"), running(part, "divisions", 1)):
            if (k := lcm(d, DIVISIONS) // d) > 1:
                for el in m.iter():
                    if el.tag in ("duration", "divisions"):
                        el.text = str(int(el.text) * k)


def ask(client, image: Image.Image, text: str, log, before: dict | None = None, wrong: list[str] = (),
        prompt: str = PROMPT, schema: dict = SCHEMA) -> dict | None:
    """Claude's reading of a system, with its cost; with its reading before and what is
    wrong in it, its second look."""
    messages = [{"role": "user", "content": [claude.image_block(image, MAX_ZOOM), {"type": "text", "text": prompt + text}]}]
    if before:
        messages += [{"role": "assistant", "content": json.dumps({k: v for k, v in before.items() if k != "cost"},
                                                                 ensure_ascii=False)},
                     {"role": "user", "content": AGAIN + "\n".join(wrong)}]
    try:
        got, cost, stop = claude.answer(client, messages, schema, 32000, what="system again" if before else "system")
    except Exception as e:  # no credit, no network: this system stays as Audiveris read it, the others not
        log(f"Claude did not read the system: {e}")
        return None
    if got is None:
        log(f"Claude did not read a system ({stop}, ${cost:.3f})")
        return None
    return {"cost": cost, **got}


def _bare(voice: str) -> str:
    """A voice's events without their syllables, as voices_of writes them."""
    return ", ".join(e for e in re.split(r"\s*,\s*", re.sub(r"\s*\[[^\]]*\]", "", voice)) if e.strip())


def _bottoms(part: ET.Element) -> list[int]:
    """The diatonic step (C4 = 28) of the bottom line under the clef in force in each measure."""
    out, value = [], 30
    for m in part.findall("measure"):
        if (clef := m.find("attributes/clef")) is not None and clef.findtext("line", "").isdigit() \
                and clef.findtext("sign") in ("G", "F", "C"):
            value = bottom_line((clef.findtext("sign"), int(clef.findtext("line")),
                                 int(clef.findtext("clef-octave-change") or 0)))
        out.append(value)
    return out


def _step(pitch: str) -> int:
    return "CDEFGAB".index(pitch[0]) + 7 * int(pitch[-1])


def _class(pitch: str) -> int:
    step, alter, _ = re.fullmatch(r"([A-G])(##|#|bb|b)?(\d)", pitch).groups()
    return (SEMITONES[step] + ALTER[alter or ""]) % 12


def _clashes(pitches: list[str], others: list[str]) -> int:
    """Pairs a semitone apart, or a seventh or ninth that is one."""
    return sum(min(d := (_class(a) - _class(b)) % 12, 12 - d) == 1 for a in pitches for b in others)


def _timed(voices: list[list[dict]]) -> list[tuple[int, int, dict]]:
    """(onset, end, event) of the voices' events with notes."""
    out = []
    for events in voices:
        t = 0
        for ev in events:
            if ev["pitches"]:
                out.append((t, t + ev["duration"], ev))
            t += ev["duration"]
    return out


def _pairs(ours: list[list[dict]], theirs: list[list[dict]]) -> list[tuple[dict, list[str]]]:
    """Claude's events on a staff with the draft's pitches for each: in order, where the staff
    has one voice in both with as many events; else the draft's one event at the same time
    with as many notes."""
    if len(ours) == len(theirs) == 1:
        a, b = [ev for ev in ours[0] if ev["pitches"]], [ev["pitches"] for ev in theirs[0] if ev["pitches"]]
        return list(zip(a, b)) if len(a) == len(b) else []
    drafted = _timed(theirs)
    out = []
    for t, _, ev in _timed(ours):
        found = [d["pitches"] for u, _, d in drafted if u == t and len(d["pitches"]) == len(ev["pitches"])]
        if len(found) == 1:
            out.append((ev, found[0]))
    return out


def measured(read: dict[int, list[list[dict]]], drafted: dict[int, list[list[dict]]], bottoms: dict[int, int]) -> int:
    """Take the draft's pitches for an event of Claude's (staff -> voices) whose notes are
    each one step from the draft's, all one way, on the staff: Audiveris measures heads
    against the staff lines, which Claude judges by eye, and in אתה הצבת it was right in all
    11 lone notes. Not on ledger lines, where Audiveris read a C drawn close to the staff as
    D. The reading wins that clashes less with the other notes sounding then (a semitone, or
    a seventh or ninth that is one): Claude read an alto's chord a step low (האדון הרופא,
    bar 4), Audiveris a tenor's head with a tie under it (bar 8). Where they clash as much,
    a lone note on a staff of one voice takes the draft's pitch. Return the notes changed."""
    timed = [(t, end, ev) for vs in read.values() for t, end, ev in _timed(vs)]
    changed = 0
    for s, vs in read.items():
        lone, bottom = len(vs) == len(drafted.get(s, [])) == 1, bottoms[s]
        for ev, theirs in _pairs(vs, drafted.get(s, [])):
            ours, theirs = sorted(ev["pitches"], key=_step), sorted(theirs, key=_step)
            if len(ours) != len(theirs) or {_step(b) - _step(a) for a, b in zip(ours, theirs)} not in ({1}, {-1}) \
                    or not all(bottom <= _step(x) <= bottom + 8 or bottom <= _step(y) <= bottom + 8
                               for x, y in zip(ours, theirs)):
                continue
            t = next(t for t, _, e in timed if e is ev)
            others = [p for u, end, e in timed if e is not ev and u <= t < end for p in e["pitches"]]
            mine, draft = _clashes(ours, others), _clashes(theirs, others)
            if draft < mine or (draft == mine and lone and len(ours) == 1):
                ev["pitches"] = theirs
                changed += len(ours)
    return changed


def doubts(answer: dict, parts: list[ET.Element], numbers: dict[str, int]) -> list[str]:
    """What to have Claude look at again in its reading of a system: measures that are not
    in the format, and voices that do not add up to the time signature. The first and last
    measures may be short, and a measure may hold two where Audiveris missed a barline."""
    divisions = [running(part, "divisions", 1) for part in parts]
    bars, last = [_bars(part) for part in parts], len(parts[0].findall("measure")) - 1
    out = []
    for got in answer.get("measures", []):
        if (k := numbers.get(got["number"])) is None:
            continue
        for staff in got["staves"]:
            s = staff["staff"]
            if not 1 <= s <= len(parts):
                continue
            for v, text in enumerate(staff["voices"], 1):
                where = f"measure {got['number']}, staff {s}, voice {v}"
                try:
                    events = parse_voice(text, divisions[s - 1][k])
                except ValueError as e:
                    out.append(f"- {where}: {e}")
                    continue
                total, bar = sum(Fraction(ev["duration"], divisions[s - 1][k]) for ev in events), bars[s - 1][k]
                ends = {sum(Fraction(ev["duration"], divisions[s - 1][k]) for ev in events[:j + 1]) for j in range(len(events))}
                n = total / bar if bar else Fraction(1)
                if n == 1 or (n < 1 and k in (0, last)) or (n.denominator == 1 and all(j * bar in ends for j in range(1, int(n)))):
                    continue
                time = parts[s - 1].findall("measure")
                beats = next((m.findtext("attributes/time/beats") for m in reversed(time[:k + 1])
                              if m.find("attributes/time") is not None), None)
                kind = next((m.findtext("attributes/time/beat-type") for m in reversed(time[:k + 1])
                             if m.find("attributes/time") is not None), None)
                unit = Fraction(4, int(kind)) if kind and kind.isdigit() else Fraction(1)
                name = UNITS.get(int(kind) if kind and kind.isdigit() else 4, "quarters")
                out.append(f"- {where}: its notes add up to {total / unit} {name}, but a measure of "
                           f"{beats}/{kind} has {bar / unit}")
    return out


def _bars(part: ET.Element) -> list[Fraction]:
    """Quarters in a whole measure of the time signature in force in each measure (0 without one)."""
    out, value = [], Fraction(0)
    for m in part.findall("measure"):
        beats, kind = m.findtext("attributes/time/beats"), m.findtext("attributes/time/beat-type")
        if beats and kind and beats.isdigit() and kind.isdigit():
            value = Fraction(4 * int(beats), int(kind))
        out.append(value)
    return out


def unsure(parts: list[ET.Element]) -> set[int]:
    """The measures whose notes on some staff, as Audiveris read them, end before or after
    the time signature's measure: a note missed or misread (Fair Phyllis, bar 9: the alto's
    C). The first and last measures may be short."""
    last, out = len(parts[0].findall("measure")) - 1, set()
    for part in parts:
        for k, (m, bar, d) in enumerate(zip(part.findall("measure"), _bars(part), running(part, "divisions", 1))):
            ends = [t + int(n.findtext("duration") or 0) for t, n in onsets(m) if n.tag == "note"]
            if ends and bar and (length := Fraction(max(ends), d)) != bar and not (length < bar and k in (0, last)):
                out.add(k)
    return out


def keep_syllables(ours: list[list[dict]], theirs: list[list[dict]]) -> None:
    """Give Claude's events the draft's syllables, in time order, on each line of words where
    Claude sings as many: on a notation program's PDF they are the PDF's own."""
    def sung(voices: list[list[dict]]) -> dict[int, list[tuple[int, int, dict]]]:
        out: dict[int, list] = {}
        for v, events in enumerate(voices):
            t = 0
            for ev in events:
                for line, text in ev["lyrics"].items():
                    if text.strip("-‐– "):
                        out.setdefault(line, []).append((t, v, ev))
                t += ev["duration"]
        return {line: sorted(xs, key=lambda x: x[:2]) for line, xs in out.items()}
    mine, draft_ = sung(ours), sung(theirs)
    for line in mine.keys() & draft_.keys():
        if len(mine[line]) == len(draft_[line]):
            for (_, _, ev), (_, _, d) in zip(mine[line], draft_[line]):
                ev["lyrics"][line] = d["lyrics"][line]


def octaves(read: dict, drafted: dict) -> dict[int, int]:
    """Octaves to add to Claude's pitches on each staff to have them as Audiveris read them,
    where most of the notes that pair off are an octave apart: Audiveris can miss the 8 under
    a tenor's treble clef, which vision.correct puts right later in the whole part (Fair
    Phyllis). read: measure -> (staves, staff -> voices); drafted: measure -> staff -> voices."""
    apart: dict[int, list[int]] = {}
    for k, (_, voices) in read.items():
        for s, vs in voices.items():
            for ev, theirs in _pairs(vs, drafted.get(k, {}).get(s, [])):
                apart.setdefault(s, []).append(min(map(_step, theirs)) - min(map(_step, ev["pitches"])))
    out = {}
    for s, steps in apart.items():
        n = max((7, -7), key=steps.count)
        if steps.count(n) > max(steps.count(0), len(steps) // 2):
            out[s] = n // 7
    return out


def _shift(events: list[dict], n: int) -> None:
    for ev in events:
        ev["pitches"] = [p[:-1] + str(int(p[-1]) + n) for p in ev["pitches"]]


def _slice(events: list[dict], start: Fraction, end: Fraction, divisions: int) -> list[dict]:
    out, t = [], Fraction(0)
    for ev in events:
        if start <= t < end:
            out.append(ev)
        t += Fraction(ev["duration"], divisions)
    return out


def split(parts: list[ET.Element], read: dict, divisions: list[list[int]]) -> tuple[dict, dict]:
    """Put back the barlines Audiveris missed (אתה הצבת, bar 21): a measure whose every voice,
    as Claude read it, adds up to two or more measures of the time signature, with an event
    ending at each barline, becomes that many measures. Return read by the new measure
    indices, and where each measure went: index -> (new index, quarters a bar, bars)."""
    bars = [_bars(part) for part in parts]
    cuts = {}
    for k, (_, voices) in read.items():
        counts = set()
        for s, vs in voices.items():
            bar = bars[s - 1][k]
            for v in vs:
                ends, t = set(), Fraction(0)
                for ev in v:
                    t += Fraction(ev["duration"], divisions[s - 1][k])
                    ends.add(t)
                n = t / bar if bar else Fraction(0)
                counts.add(int(n) if n.denominator == 1 and n >= 2 and all(j * bar in ends for j in range(1, int(n)))
                           else None)
        if len(counts) == 1 and (n := counts.pop()):
            cuts[k] = n
    moved, shift = {}, 0
    for k in range(len(parts[0].findall("measure"))):
        moved[k] = (k + shift, bars[0][k], cuts.get(k, 1))
        shift += cuts.get(k, 1) - 1
    if not cuts:
        return read, moved
    added = set()
    for k in sorted(cuts, reverse=True):
        for part in parts:
            m = part.findall("measure")[k]
            new = [ET.Element("measure", number="") for _ in range(cuts[k] - 1)]
            at = list(part).index(m)
            for j, el in enumerate(new, 1):
                part.insert(at + j, el)
                added.add(id(el))
            for barline in m.findall("barline"):
                if barline.get("location", "right") == "right":
                    m.remove(barline)
                    new[-1].append(barline)
    for part in parts:
        offset, last = 0, None
        for m in part.findall("measure"):
            if id(m) in added:
                offset += 1
                m.set("number", str(last + 1) if last is not None else "")
            elif (number := m.get("number", "")).isdigit():
                m.set("number", str(int(number) + offset))
            last = int(m.get("number")) if m.get("number", "").isdigit() else last
    out = {}
    for k, (staves, voices) in read.items():
        at, bar, n = moved[k]
        if n == 1:
            out[at] = staves, voices
            continue
        for j in range(n):
            out[at + j] = ({s: [""] * len(vs) for s, vs in staves.items()},
                           {s: [_slice(v, j * bar, (j + 1) * bar, divisions[s - 1][k]) for v in vs]
                            for s, vs in voices.items()})
    return out, moved


def number_slurs(parts: list[ET.Element]) -> None:
    """Number the slurs of Claude's reading, which may end in a later measure or system, by
    how many are open in their voice; drop those that never start or never end."""
    for part in parts:
        open_: dict[str, list[tuple[ET.Element, ET.Element]]] = {}
        for m in part.findall("measure"):
            for n in m.findall("note"):
                if (notations := n.find("notations")) is None:
                    continue
                stack = open_.setdefault(n.findtext("voice") or "1", [])
                for slur in [x for x in notations.findall("slur") if x.get("number") is None]:
                    if slur.get("type") == "stop":
                        if stack:
                            slur.set("number", stack.pop()[1].get("number"))
                        else:
                            notations.remove(slur)
                    else:
                        slur.set("number", str(len(stack) + 1))
                        stack.append((notations, slur))
        for notations, slur in (x for stack in open_.values() for x in stack):
            notations.remove(slur)


def apply(parts: list[ET.Element], systems: list[list[int]], answers: list[dict | None], log=print,
          only: set[int] | None = None) -> tuple[set, list[Chord]]:
    """Write Claude's answers, one per system (None where there is none), into the parts.
    With only, on a notation program's PDF, only those measures take Claude's notes, in
    Audiveris's octaves, and keep their words; Claude's syllables give way to the draft's
    where it sings as many, and its endings, repeat signs and chord symbols are not taken.
    Return the (part, measure) indices rewritten and the chord symbols by measure index."""
    divisions = [running(p, "divisions", 1) for p in parts]
    first_part = parts[0].findall("measure")
    numbered = [{first_part[k].get("number"): k for k in measures} for measures in systems]
    read = {}  # measure -> (Claude's voices as written, parsed) per staff
    for numbers, answer in zip(numbered, answers):
        for got in (answer or {}).get("measures", []):
            k = numbers.get(got["number"])
            staves = {s["staff"]: [v for v in s["voices"] if v.strip()] for s in got["staves"]}
            if k is None or sorted(staves) != list(range(1, len(parts) + 1)):
                continue
            try:
                voices = {s: [parse_voice(v, divisions[s - 1][k]) for v in vs] for s, vs in staves.items()}
            except ValueError as e:
                log(f"Measure {got['number']} kept as recognised: {e}")
                continue
            if len({Fraction(sum(ev["duration"] for ev in v), divisions[s - 1][k])
                    for s, vs in voices.items() for v in vs}) != 1:
                log(f"Measure {got['number']} kept as recognised: its voices do not add up")
                continue
            read[k] = staves, voices
    drafted = {}  # measure -> staff -> Audiveris's voices
    for k, (_, voices) in read.items():
        drafted[k] = {}
        for s in voices:
            d = divisions[s - 1][k]
            try:
                drafted[k][s] = [parse_voice(", ".join(v), d) for v in voices_of(parts[s - 1].findall("measure")[k], d).values()]
            except ValueError:
                drafted[k][s] = []
    if only is not None:
        for s, n in octaves(read, drafted).items():
            log(f"Claude's notes on staff {s} taken an octave {'higher' if n > 0 else 'lower'}, as Audiveris read them")
            for _, voices in read.values():
                for v in voices[s]:
                    _shift(v, n)
        read = {k: v for k, v in read.items() if k in only}
    taken, bottoms = 0, [_bottoms(p) for p in parts]
    for k, (staves, voices) in read.items():
        taken += measured(voices, drafted[k], {s: bottoms[s - 1][k] for s in voices})
    if taken:
        log(f"Kept {taken} pitch(es) of Audiveris's a step from Claude's")
    read, moved = split(parts, read, divisions)
    if (cut := sum(n - 1 for _, _, n in moved.values())):
        log(f"Added {cut} barline(s) that Audiveris missed")

    def place(k: int, q: float = math.inf) -> tuple[int, float]:
        """Where a position in measure k of Audiveris's reading is now; by default its last bar."""
        at, bar, bars = moved[k]
        j = (bars - 1 if q == math.inf else min(int(Fraction(q) // bar), bars - 1)) if bars > 1 else 0
        return at + j, (0.0 if q == math.inf else q - float(j * bar))

    divisions = [running(p, "divisions", 1) for p in parts]
    fifths = [running(p, "key/fifths", 0) for p in parts]
    chords, endings, repeats, found = [], [], [], []  # found: (system, measure, quarters, staff, above, text)
    marked = answers if only is None else [None] * len(answers)  # where Claude's marks are taken
    for s, (numbers, answer) in enumerate(zip(numbered, marked)):
        if not answer:
            continue
        chords += [Chord(*place(numbers[c["measure"]], c["quarters"]), c["symbol"]) for c in answer["chords"]
                   if c["measure"] in numbers]
        endings += [(", ".join(re.findall(r"\d+", e["number"])), place(numbers[e["first"]], 0)[0],
                     place(numbers[e["last"]])[0], e["hook"])
                    for e in answer["endings"] if e["first"] in numbers and e["last"] in numbers
                    and re.search(r"\d", e["number"]) and numbers[e["first"]] <= numbers[e["last"]]]
        repeats += [(place(numbers[r["measure"]], 0 if r["starts"] else math.inf)[0], r["starts"])
                    for r in answer.get("repeats", []) if r["measure"] in numbers]
        found += [(s, *place(numbers[t["measure"]], t["quarters"]), t["staff"], t["above"], t["text"].strip())
                  for t in answer["texts"] if t["measure"] in numbers and 1 <= t["staff"] <= len(parts) and t["text"].strip()]
    texts: dict[tuple[int, int], list] = {}  # (part, measure) -> (quarters, direction)

    def onset(k: int, q: float, staff: int, last: tuple[int, float]) -> tuple[int, float, float]:
        """(measure, onset, end) of the note of voice 1 that a hairpin from q to last goes on:
        the one sounding at q, or the next measure's first where that is the measure's last
        note and the hairpin reaches the barline. music21 hangs a hairpin's start on the note
        after it and its stop on the note before."""
        d, t, notes = divisions[staff - 1][k], 0, []
        for ev in read[k][1][staff][0]:
            notes.append((k, t / d, (t + ev["duration"]) / d))
            t += ev["duration"]
        now = max((n for n in notes if n[1] <= q), key=lambda n: n[1], default=notes[0])
        if now is notes[-1] and last >= (k, t / d) and k + 1 in read and (first := read[k + 1][1][staff][0]):
            return k + 1, 0.0, first[0]["duration"] / divisions[staff - 1][k + 1]
        return now

    for numbers, answer in zip(numbered, marked):
        for w in (answer or {}).get("wedges", []):  # asked for where Claude reads a system itself
            if w["measure"] in numbers and w["last"] in numbers and 1 <= w["staff"] <= len(parts):
                (k, q), (end, stop) = place(numbers[w["measure"]], w["quarters"]), place(numbers[w["last"]], w["end"])
                if k in read:
                    k, q, after = onset(k, q, w["staff"], (end, stop))
                    end, stop = max((end, stop), (k, after))
                if (end, stop) > (k, q):
                    texts.setdefault((w["staff"] - 1, k), []).append((q, wedge(w["kind"])))
                    texts.setdefault((w["staff"] - 1, end), []).append((stop, wedge("stop")))
    for s, k, q, staff, above, text in found:
        # Words between two systems, which both images show, are the lower system's.
        if not above and staff == len(parts) and any(s2 == s + 1 and a2 and st2 == 1 and t2.casefold() == text.casefold()
                                                     for s2, _, _, st2, a2, t2 in found):
            continue
        texts.setdefault((staff - 1, k), []).append((q, direction(text, above)))
    # A staff that two parts share holds chords on one stem; Claude cannot tell from a poor
    # scan which notes have a second stem, but there a lone note is one both parts sing.
    duets = []
    for s in range(1, len(parts) + 1):
        notes = [ev for staves, voices in read.values() for ev in voices[s][0] if ev["pitches"]]
        duets.append(bool(notes) and sum(len(ev["pitches"]) > 1 for ev in notes) >= DUET_CHORDS * len(notes))
    rewritten, changed, sung, words = set(), 0, 0, 0
    open_words: list[dict[int, bool]] = [{} for _ in parts]  # per part, the lines that end in a word cut short
    for k in sorted(read):
        staves, voices = read[k]
        for p, part in enumerate(parts):
            m = part.findall("measure")[k]
            changed += list(voices_of(m, divisions[p][k]).values()) != [_bare(v).split(", ") for v in staves[p + 1]]
            ours = shared(voices[p + 1][0]) if duets[p] and len(voices[p + 1]) == 1 else voices[p + 1]
            length = sum(ev["duration"] for ev in ours[0])
            here = [(min(max(round(q * divisions[p][k]), 0), length), el) for q, el in texts.get((p, k), [])]
            words += sum(el.find("direction-type/wedge") is None for _, el in here)
            if only is not None:
                try:
                    keep_syllables(ours, [parse_voice(", ".join(v), divisions[p][k])
                                          for v in voices_of(m, divisions[p][k], syllables=True).values()])
                except ValueError:
                    pass
            # A tie over the barline ends on its pitch, in whichever voice Claude put it.
            held = set().union(*ties_out(part.findall("measure")[k - 1]).values()) if k else set()
            sung += replace(m, ours, {v: held for v in range(1, len(ours) + 1)}, fifths[p][k], here, open_words[p],
                            keep_words=only is not None)
            rewritten.add((p, k))
    for p, part in enumerate(parts):
        measures = part.findall("measure")
        for k, m in enumerate(measures):
            if (p, k) in rewritten or (p, k + 1) in rewritten:
                _close_ties(m, measures[k + 1] if k + 1 < len(measures) else None)
    number_slurs(parts)
    added = add_endings(parts, endings, {moved[k][0] + j for numbers, answer in zip(numbered, marked) if answer
                                         for k in numbers.values() for j in range(moved[k][2])}), add_repeats(parts, repeats)
    log(f"Claude's reading: {changed} staff measure(s) with other notes, {sung} syllable(s), {words} word(s), "
        f"{added[0]} ending(s), {added[1]} repeat sign(s) added")
    return rewritten, chords


def read_again(mxl: Path, omr: Path, load_sheets: Callable[[], list[Image.Image]], log=print,
               verses: bool = False, printed: bool = False) -> tuple[set, list[Chord]]:
    """Correct Audiveris's MusicXML file in place, system by system; load_sheets gives the
    pages Audiveris read, as it read them. With verses, the words are printed above the
    systems as lines of verse, which go under the melody. With printed, a notation
    program's PDF, only the systems with measures that do not add up are read, those with
    the most first, for at most CAP dollars, and only those measures change (see apply).
    A part on several staves is written as one part a staff. Return the (part, measure)
    indices rewritten, for beaming, and the chord symbols by measure index."""
    if not os.environ.get("ANTHROPIC_API_KEY"):
        return set(), []
    try:
        import anthropic

        name, text = read_mxl(mxl)
        head, root = parse(text)
        one_staff_parts(root)
        parts = root.findall("part")
        systems, places = systems_of(root), page_systems(omr, verses)
        if len(systems) != len(places):
            log(f"Not read again by Claude: {len(places)} systems on the pages, {len(systems)} in the score")
            return set(), []
        _rescale(root)
        first_part = parts[0].findall("measure")
        numbers = [{first_part[m].get("number"): m for m in measures} for measures in systems]
        doubtful = unsure(parts) if printed else set(range(len(first_part)))
        order = sorted((s for s, measures in enumerate(systems) if doubtful & set(measures)),
                       key=lambda s: -len(doubtful & set(systems[s])) if printed else s)
        if printed:
            if not order:
                log("Every measure adds up: Claude reads no system again")
                return set(), []
            log(f"Measures whose notes do not add up: {', '.join(n for ns in numbers for n, m in ns.items() if m in doubtful)}")
        pages = load_sheets()
        client = anthropic.Anthropic(timeout=600.0)
        answers, again, spent, guess, left, doubted = [None] * len(systems), 0, 0.0, SYSTEM_COST, [], []

        def affordable() -> bool:
            return not printed or spent + guess <= CAP
        for s in order:
            (sheet, width, box, slope), asked = places[s], {n: m for n, m in numbers[s].items() if m in doubtful}
            if not affordable():
                left.append(s)
                continue
            log(Step(f"Claude is checking system {s + 1} of {len(systems)}",
                     "Some of its measures do not add up to the time signature, so Claude reads them off the page."
                     if printed else "Claude compares recognition's reading with the image, to correct the notes, "
                     "lyrics and chord symbols it misread."))
            page = pages[sheet]
            image, written = level(page.crop(tuple(round(v * page.width / width) for v in box)), slope), draft(parts, systems[s])
            if printed:
                written += "\n\n" + LOOK.format(", ".join(asked))
            prompt = VERSE_PROMPT if verses else PROMPT
            answer = ask(client, image, written, log, prompt=prompt)
            if answer:
                spent, guess = spent + answer["cost"], max(guess, answer["cost"])
                if (wrong := doubts(answer, parts, asked)):
                    doubted.append((s, image, written, wrong))
            answers[s] = answer
        # A second look where Claude's voices do not add up, once every system has had its first
        # (Fair Phyllis: the second look at bars 12-14 left none for bar 9 under the cap).
        for s, image, written, wrong in doubted:
            if not affordable():
                break
            log(Step(f"Claude is checking system {s + 1} again", "Some of its measures do not add up to the time "
                     "signature, so Claude reads it once more."))
            second = ask(client, image, written, log, answers[s], wrong, VERSE_PROMPT if verses else PROMPT)
            again += 1
            if second:
                spent += second["cost"]
                answers[s] = {**second, "cost": answers[s]["cost"] + second["cost"]}
        log(f"Claude read {len(order) - len(left)} system(s) again, {again} of them twice (${spent:.2f})")
        if left:
            log(f"Left as Audiveris read them, at the cap of ${CAP:.2f} a song: measure(s) "
                + ", ".join(n for s in sorted(left) for n, m in numbers[s].items() if m in doubtful))
        rewritten, chords = apply(parts, systems, answers, log, only=doubtful if printed else None)
        if rewritten:  # with its parts on one staff each, as they were read
            write_mxl(mxl, name, unparse(head, root))
        return rewritten, chords
    except Exception as e:  # the score is complete without this step
        log(f"Could not have Claude read the systems again: {e}")
        return set(), []


def open_endings(musicxml: Path) -> None:
    """Leave open the end of an ending that no repeat sign closes, as the last ending is
    printed; music21 writes the end of every ending as closed."""
    def open_(barline: re.Match) -> str:
        return barline.group(0) if 'direction="backward"' in barline.group(0) else \
            barline.group(0).replace('type="stop"', 'type="discontinue"')
    text = musicxml.read_text(encoding="utf-8")
    musicxml.write_text(re.sub(r"<barline\b(?:(?!</barline>).)*<ending\b[^>]*type=\"stop\"(?:(?!</barline>).)*</barline>",
                               open_, text, flags=re.S), encoding="utf-8")


def beam(score: m21.stream.Score, rewritten: set) -> None:
    """Beam the rewritten measures, which Claude's reading leaves without beams. The stems
    are left to the engraver, which turns them up in the first voice and down in the second."""
    parts = list(score.parts)
    for p, k in rewritten:
        measures = parts[p].getElementsByClass(m21.stream.Measure) if p < len(parts) else []
        if k < len(measures):
            try:
                measures[k].makeBeams(inPlace=True, setStemDirections=False)
            except Exception:  # an overfull or odd measure keeps its flags
                pass
