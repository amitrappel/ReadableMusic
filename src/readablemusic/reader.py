"""Let Claude read each system of a scan again, with Audiveris's reading as a draft.

On a poor scan Audiveris puts notes a step off and misses ties, dots, flags and triplets,
and its OCR misreads lyrics and takes marks and footnotes for them (Siyahamba, a 118 DPI
scan). Claude gets each system cut from the page and Audiveris's reading of it as a draft
in the text notation of notation.py, one line per voice with the syllables sung on each
event, and writes the system out again in the same form. It also lists the chord symbols,
the other words printed in the music, the first and second endings and the repeat signs.
A measure whose voices all add up replaces Audiveris's, lyrics and words included; on a
staff that two parts share, a lone note among chords is one both sing (Claude cannot see on
a poor scan which notes have a second stem). Measured on two chorales with known answers:
98.3% of notes right -> 100% at 118 DPI, 61% -> 64% on a degraded scan, where a barline
Audiveris missed shifts every later measure (the measures are Audiveris's).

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
import re
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict
from fractions import Fraction
from pathlib import Path
from typing import Callable

from PIL import Image

from . import claude, disputes
from .audiveris import INTERLINE, PICTURE, read_mxl, sheet_systems, sheets, write_mxl
from .chords import Chord
from .musicxml import (
    SEMITONES,
    bottom_line,
    key_alters,
    one_staff_parts,
    onsets,
    parse,
    running,
    shown,
    systems_of,
    unparse,
)
from .notation import (
    DIVISIONS,
    SIGN,
    add_endings,
    add_repeats,
    close_ties,
    direction,
    draft,
    number_slurs,
    parse_voice,
    replace,
    rescale,
    shared,
    spaces,
    spelled,
    staff_step,
    sung,
    ties_out,
    timed,
    voices_of,
    wedge,
)
from .progress import Step

SYSTEM_COST = 0.08  # dollars, about, for Claude's reading of a system
CAP = 0.20  # dollars a song for reading again the systems of a notation program's PDF
MAX_ZOOM = 2.0  # a small system is enlarged at most this much
MIN_TURN = 0.05  # degrees of slope below which a system is not turned level
ABOVE, BELOW, LEFT, RIGHT = 7, 6, 4, 2  # interlines of page kept around a system's staves
UNDER_PREVIOUS = 4  # interlines below the system above, past its stems, from which verses above a system start
KEY_NOTES, KEY_SHARE = 3, 0.8  # notes of a letter in a system, and the share of them, that tell a key misread
DUET_CHORDS = 0.3  # share of a staff's notes on one stem in chords from which two parts share it
UNITS = {1: "wholes", 2: "halves", 4: "quarters", 8: "eighths", 16: "sixteenths", 32: "32nds"}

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

# On a scan, where Claude's reading replaces Audiveris's, it also gives the hairpins and the
# ties of single notes of a chord (step 19, 2026-12-02); a notation program's PDF has both
# from its drawing, and keeps the request its kept answers were given for.
TIES = """- where only some notes of a chord are tied on, "~" goes after each of their pitches
  instead of after the duration: "G4+B4~ 2" ties the B on, not the G.
"""
SCAN_FORMAT = FORMAT.replace("\nExample:", "\n" + TIES + "Example:")
HAIRPINS = """And every hairpin, a wedge that opens (crescendo) or closes (diminuendo): the staff it
belongs to, the measure and quarters where it starts, and those where it ends."""
SCAN_PROMPT = PROMPT.replace(FORMAT, SCAN_FORMAT).replace(ALSO, ALSO + "\n" + HAIRPINS)
SCAN_VERSE_PROMPT = SCAN_PROMPT.replace("\nDraft:\n", f"\n{VERSES}\n\nDraft:\n")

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
WEDGES = {"type": "array", "items": {
    "type": "object",
    "properties": {"kind": {"type": "string", "enum": ["crescendo", "diminuendo"]}, "staff": {"type": "integer"},
                   "measure": {"type": "string"}, "quarters": {"type": "number"},
                   "last": {"type": "string"}, "end": {"type": "number"}},
    "required": ["kind", "staff", "measure", "quarters", "last", "end"], "additionalProperties": False}}
SCAN_SCHEMA = {**SCHEMA, "properties": {**SCHEMA["properties"], "wedges": WEDGES},
               "required": [*SCHEMA["required"], "wedges"]}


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
        for system in sheet_systems(xml):
            lines = [line for staff in system.staves for line in staff.lines]
            ys = [y for staff in system.staves for y in staff.ys]
            slopes = [(y2 - y1) / (x2 - x1) if x2 > x1 else 0.0 for (x1, y1), *_, (x2, y2) in lines]
            top = max(0, int(min(ys) - ABOVE * d))
            if verses:
                top, above = min(top, above), int(max(ys) + UNDER_PREVIOUS * d)
            out.append((n, width, (max(0, min(s.left for s in system.staves) - LEFT * d), top,
                                   min(width, max(s.right for s in system.staves) + RIGHT * d),
                                   min(height, int(max(ys) + BELOW * d))),
                        sum(slopes) / len(slopes) if slopes else 0.0))
    return out


def level(img: Image.Image, slope: float) -> Image.Image:
    """The system turned so that its staff lines are level. Claude places notes against
    level lines: on a page turned by one degree it read the notes at the right end of a
    system a step too high (אתה הצבת)."""
    angle = math.degrees(math.atan(slope))
    return img.rotate(angle, Image.BICUBIC, fillcolor="white") if abs(angle) > MIN_TURN else img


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
    return {"cost": cost, **whole_voices(got)}


def whole_voices(answer: dict) -> dict:
    """Claude's answer with each staff once in a measure, and a voice cut into its notes, each
    given as a voice, joined again where together they last as long as the measure's other
    voices: the soprano of האדון הרופא, bar 1, was five voices, on a staff listed twice."""
    for got in answer["measures"]:
        staves: dict[int, list[str]] = {}
        for s in got["staves"]:
            staves.setdefault(s["staff"], []).extend(s["voices"])
        try:
            lengths = {v: _quarters(v, DIVISIONS) for vs in staves.values() for v in vs}
        except ValueError:
            lengths = {}
        bar = max(lengths.values(), default=Fraction(0))
        got["staves"] = [{"staff": s, "voices": _joined(vs, lengths, bar)} for s, vs in staves.items()]
    return answer


def _joined(voices: list[str], lengths: dict[str, Fraction], bar: Fraction) -> list[str]:
    out: list[str] = []
    cut: list[str] = []  # the notes of a voice so far
    for v in voices:
        if len(lengths) and 0 < lengths[v] < bar and len(parse_voice(v, DIVISIONS)) == 1:
            cut.append(v)
            if len(cut) > 2 and sum(lengths[c] for c in cut) == bar:
                out.append(", ".join(cut))
                cut = []
        else:
            out += cut + [v]
            cut = []
    return out + cut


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


def _class(pitch: str) -> int:
    step, alter, _ = spelled(pitch)
    return (SEMITONES[step] + alter) % 12


def _clashes(pitches: list[str], others: list[str]) -> int:
    """Pairs a semitone apart, or a seventh or ninth that is one."""
    return sum(min(d := (_class(a) - _class(b)) % 12, 12 - d) == 1 for a in pitches for b in others)


def _pairs(ours: list[list[dict]], theirs: list[list[dict]]) -> list[tuple[dict, list[str]]]:
    """Claude's events on a staff with the draft's pitches for each: in order, where the staff
    has one voice in both that sings as many notes, notes tied together being one (All My
    Loving, bar 9: a tie the draft missed put every later note beside the one before it); else
    the draft's one event at the same time with as many notes, in a voice that has kept to
    Claude's rhythm until then (האדון הרופא, bar 2: a triplet read for three eighths moved
    the rest of the voice)."""
    if len(ours) == len(theirs) == 1:
        a, b = sung(ours[0]), sung(theirs[0])
        return [(ev, d[0]["pitches"]) for group, d in zip(a, b) for ev in group] if len(a) == len(b) else []
    out = []
    for voice in ours:
        starts = {t for t, _, _ in timed([voice])}
        for t, _, ev in timed([voice]):
            found = [d["pitches"] for other in map(lambda v: timed([v]), theirs) for u, _, d in other
                     if u == t and len(d["pitches"]) == len(ev["pitches"]) and {w for w, _, _ in other if w <= t} <= starts]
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
    a lone note on a staff of one voice takes the draft's pitch. A note tied to another keeps
    its own: Audiveris reads a head with a tie under it a step low (All My Loving, bars 4 and
    6). Return the notes changed."""
    sounding = [(t, end, ev) for vs in read.values() for t, end, ev in timed(vs)]
    tied = {id(ev) for vs in read.values() for v in vs for group in sung(v) for ev in group if len(group) > 1 or ev["tie"]}
    changed = 0
    for s, vs in read.items():
        lone, bottom = len(vs) == len(drafted.get(s, [])) == 1, bottoms[s]
        for ev, theirs in _pairs(vs, drafted.get(s, [])):
            ours, theirs = sorted(ev["pitches"], key=staff_step), sorted(theirs, key=staff_step)
            if id(ev) in tied or len(ours) != len(theirs) or {staff_step(b) - staff_step(a) for a, b in zip(ours, theirs)} not in ({1}, {-1}) \
                    or not all(bottom <= staff_step(x) <= bottom + 8 or bottom <= staff_step(y) <= bottom + 8
                               for x, y in zip(ours, theirs)):
                continue
            t = next(t for t, _, e in sounding if e is ev)
            others = [p for u, end, e in sounding if e is not ev and u <= t < end for p in e["pitches"]]
            mine, draft = _clashes(ours, others), _clashes(theirs, others)
            if draft < mine or (draft == mine and lone and len(ours) == 1):
                ev["pitches"] = theirs
                changed += len(ours)
    return changed


def doubts(answer: dict, parts: list[ET.Element], numbers: dict[str, int]) -> list[str]:
    """What to have Claude look at again in its reading of a system: measures that are not
    in the format, voices that do not add up to the time signature, and a measure whose
    voices do not last equally long. The first and last measures may be short, and a measure
    may hold two where Audiveris missed a barline."""
    divisions = [running(part, "divisions", 1) for part in parts]
    bars, last = [_bars(part) for part in parts], len(parts[0].findall("measure")) - 1
    out = []
    for got in answer.get("measures", []):
        if (k := numbers.get(got["number"])) is None:
            continue
        before, lengths = len(out), set()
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
                lengths.add(total)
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
        if len(lengths) > 1 and len(out) == before:
            out.append(f"- measure {got['number']}: its voices do not all last as long")
    return out


def off_key(answer: dict, parts: list[ET.Element], numbers: dict[str, int]) -> list[str]:
    """What to have Claude look at again where it seems to have misread the key signature: a
    letter it gives, nearly all over the system, an accidental that the key lacks and that
    the draft has nowhere (All My Loving: every A sharp, under four sharps). It may be right,
    where Audiveris missed a new key, so it looks again and is not overruled."""
    divisions, fifths = [running(p, "divisions", 1) for p in parts], [running(p, "key/fifths", 0) for p in parts]
    ours, drafted = defaultdict(Counter), defaultdict(Counter)  # letter -> (its alteration, the key's, fifths) -> notes
    for got in answer.get("measures", []):
        if (k := numbers.get(got["number"])) is None:
            continue
        for staff in got["staves"]:
            if not 1 <= (s := staff["staff"]) <= len(parts):
                continue
            key = key_alters(fifths[s - 1][k])
            for pitch in parts[s - 1].findall("measure")[k].iter("pitch"):
                step = pitch.findtext("step", "")
                drafted[step][int(pitch.findtext("alter") or 0) == key.get(step, 0)] += 1
            for text in staff["voices"]:
                try:
                    events = parse_voice(text, divisions[s - 1][k])
                except ValueError:
                    continue
                for step, alter, _ in (spelled(p) for ev in events for p in ev["pitches"]):
                    ours[step][alter, key.get(step, 0), fifths[s - 1][k]] += 1
    out = []
    for step, notes in ours.items():
        ((alter, due, sharps), n), total, draft_ = notes.most_common(1)[0], notes.total(), drafted[step]
        if alter != due and total >= KEY_NOTES and n >= KEY_SHARE * total \
                and draft_.total() >= KEY_NOTES and draft_[True] >= KEY_SHARE * draft_.total():
            key = f"{abs(sharps)} {'sharp' if sharps > 0 else 'flat'}{'s' if abs(sharps) > 1 else ''}" if sharps else "no sharps or flats"
            out.append(f"- all measures, the accidentals: {n} of {total} notes on {step} are written "
                       f"{step}{SIGN[alter] or ' natural'}, but the key signature was read as {key}, with "
                       f"{step}{SIGN[due] or ' natural'}, and the draft has no accidental on them. Count the signs of "
                       f"the key signature at the start of each staff again; where it has {key}, write "
                       f"{step}{SIGN[due]}, unless an accidental is printed before the note or earlier in its measure")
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
    def syllables_of(voices: list[list[dict]]) -> dict[int, list[tuple[int, int, dict]]]:
        out: dict[int, list] = {}
        for v, events in enumerate(voices):
            t = 0
            for ev in events:
                for line, text in ev["lyrics"].items():
                    if text.strip("-‐– "):
                        out.setdefault(line, []).append((t, v, ev))
                t += ev["duration"]
        return {line: sorted(xs, key=lambda x: x[:2]) for line, xs in out.items()}
    mine, draft_ = syllables_of(ours), syllables_of(theirs)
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
                apart.setdefault(s, []).append(min(map(staff_step, theirs)) - min(map(staff_step, ev["pitches"])))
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


def _is_number(text: dict) -> bool:
    """Whether a text is the number of its measure, or of one beside it after a pickup, printed
    in a box for rehearsal (Imagine): every line has its number anyway. Not "①", a digit too."""
    words, measure = text["text"].strip(), text["measure"]
    return all(re.fullmatch(r"[0-9]+", x) for x in (words, measure)) and abs(int(words) - int(measure)) <= 1


def _quarters(voice: str, divisions: int) -> Fraction:
    return Fraction(sum(ev["duration"] for ev in parse_voice(voice, divisions)), divisions)


def join_extra(answer: dict, parts: list[ET.Element], numbers: dict[str, int], log=print,
               only: set[int] | None = None) -> tuple[dict, bool]:
    """Claude's answer with the measures it wrote beyond the draft's (numbers) put into the
    measure before, as it is asked to where Audiveris missed a barline, for split to part them
    (All My Loving, bar 10, was lost), and whether there were any. A measure goes there if it
    and the one before are whole bars on every staff, and every measure of the draft is in the
    answer (else Claude may have numbered them another way); if not, it is left out. The marks
    in the bars joined keep their places: "from", "to" and "at" are quarters in the measure."""
    divisions, bars = [running(p, "divisions", 1) for p in parts], [_bars(p) for p in parts]
    missing = numbers.keys() - {got["number"] for got in answer["measures"]}

    def whole(got: dict, k: int) -> dict[int, list[str]] | None:
        """The voices of each staff, where all are the same number of whole bars of measure k's time."""
        staves = {s["staff"]: [v for v in s["voices"] if v.strip()] for s in got["staves"]}
        if sorted(staves) != list(range(1, len(parts) + 1)) or not all(staves.values()):
            return None
        try:
            lengths = {_quarters(v, divisions[s - 1][k]) for s, vs in staves.items() for v in vs}
        except ValueError:
            return None
        bar = bars[0][k]
        return staves if len(lengths) == 1 and bar and (n := lengths.pop() / bar).denominator == 1 and n >= 1 else None

    measures, spans = [], {}  # number of Claude's -> (the draft's measure it is in, quarters from, to)
    for got in answer["measures"]:
        if got["number"] in numbers:
            measures.append(got)
            continue
        k = numbers[measures[-1]["number"]] if measures else None
        if missing or k is None or (only is not None and k not in only) \
                or not (before := whole(measures[-1], k)) or not (here := whole(got, k)):
            log(f"Measure {got['number']} of Claude's left out: Audiveris has none of that number in the system")
            continue
        last, bar = measures.pop(), bars[0][k]
        start, more = (_quarters(voices[1][0], divisions[0][k]) for voices in (before, here))

        def voice(voices: list[str], v: int, quarters: Fraction, s: int) -> str:
            d = divisions[s - 1][k]
            return voices[v] if v < len(voices) else ", ".join(spaces(int(bar * d), d) * int(quarters / bar))

        spans.setdefault(last["number"], (last["number"], Fraction(0), start))
        spans[got["number"]] = (last["number"], start, start + more)
        measures.append({"number": last["number"], "staves": [
            {"staff": s, "voices": [f"{voice(before[s], v, start, s)}, {voice(here[s], v, more, s)}"
                                    for v in range(max(len(before[s]), len(here[s])))]} for s in before]})
        log(f"Measure {got['number']} of Claude's, which Audiveris does not have, goes after measure {last['number']}")

    def within(mark: dict, key: str, **at) -> dict:
        if (span := spans.get(mark[key])) is None:
            return mark
        base, start, end = span
        return {**mark, key: base, **{name: float(f(mark, start, end)) for name, f in at.items()}}

    of = {n: bars[0][k] for n, k in numbers.items()}  # quarters in a bar of each measure
    first = {"quarters": lambda mark, start, end: start + Fraction(mark["quarters"])}
    ending = {"to": lambda mark, start, end: end - of[spans[mark["last"]][0]]}
    sign = {"at": lambda mark, start, end: start if mark["starts"] else end - of[spans[mark["measure"]][0]]}
    return {**answer, "measures": measures,
            "chords": [within(c, "measure", **first) for c in answer["chords"]],
            "texts": [within(t, "measure", **first) for t in answer["texts"]],
            "endings": [within(within(e, "last", **ending), "first", **{"from": lambda mark, start, end: start})
                        for e in answer["endings"]],
            "repeats": [within(r, "measure", **sign) for r in answer.get("repeats", [])]}, bool(spans)


def _lasts(got: dict, k: int, parts: list[ET.Element], divisions: list[list[int]]) -> Fraction | None:
    """The quarters that every voice of a measure of Claude's lasts; None where they differ."""
    try:
        lengths = {_quarters(v, divisions[s["staff"] - 1][k]) for s in got["staves"] if 1 <= s["staff"] <= len(parts)
                   for v in s["voices"] if v.strip()}
    except ValueError:
        return None
    return lengths.pop() if len(lengths) == 1 else None


def broken(parts: list[ET.Element], systems: list[list[int]], answers: list[dict | None]) -> dict[int, Fraction]:
    """The measures that a system break cuts in two, as hymnals print them (Siyahamba, bar 5):
    the last of a system and the first of the next, short on every staff, which together last
    a bar; and the quarters that the first part lasts. The staves shown are the same."""
    divisions, bars = [running(p, "divisions", 1) for p in parts], [_bars(p) for p in parts]
    visible, count = [shown(p) for p in parts], len(parts[0].findall("measure"))
    first_part, out = parts[0].findall("measure"), {}
    for s, (here, there) in enumerate(zip(systems, systems[1:])):
        a, b = here[-1], there[0]
        if not answers[s] or not answers[s + 1] or b != a + 1 or a == 0 or b == count - 1 \
                or any(v[a] != v[b] for v in visible) or len({bars[p][a] for p in range(len(parts))} | {bars[0][b]}) != 1:
            continue
        one, two = (next((m for m in answers[x]["measures"] if m["number"] == first_part[k].get("number")), None)
                    for x, k in ((s, a), (s + 1, b)))
        if one and two and (t := _lasts(one, a, parts, divisions)) and (u := _lasts(two, b, parts, divisions)) \
                and t < bars[0][a] and u < bars[0][a] and t + u == bars[0][a]:
            out[a] = t
    return out


def mend(parts: list[ET.Element], read: dict, cut: dict[int, Fraction], divisions: list[list[int]]) -> dict[int, Fraction]:
    """Write the second part of each measure that a system break cuts into the first, where
    Claude's reading of both is taken; return those, with the quarters the first part lasts."""
    done = {}
    for k, t in cut.items():
        if k not in read or k + 1 not in read:
            continue
        (written, voices), (after, more) = read[k], read[k + 1]
        for s in voices:
            d = divisions[s - 1][k]
            n = max(len(voices[s]), len(more[s]))
            bar = sum(ev["duration"] for ev in more[s][0])
            pad = [parse_voice(", ".join(spaces(x, d)), d) for x in (int(t * d), bar)]
            for v in range(n):
                head = voices[s][v] if v < len(voices[s]) else pad[0]
                tail = more[s][v] if v < len(more[s]) else pad[1]
                if v < len(voices[s]):
                    voices[s][v] = head + tail
                else:
                    voices[s].append(head + tail)
            written[s] = [", ".join(x) for x in zip(written[s], after[s])] if len(written[s]) == len(after[s]) else [""] * n
        del read[k + 1]
        done[k] = t
    return done


def drop_second_parts(parts: list[ET.Element], read: dict, moved: dict, mended: dict[int, Fraction]) -> tuple[dict, dict]:
    """Take out the measures whose notes mend() put into the one before, after split() has
    numbered the measures anew; read and moved for what is left."""
    for k in sorted(mended, reverse=True):
        at = moved[k][0] + moved[k][2] - 1
        for part in parts:
            measures = part.findall("measure")
            first, second = measures[at], measures[at + 1]
            for barline in first.findall("barline"):
                if barline.get("location", "right") == "right":
                    first.remove(barline)
            for el in second.findall("barline"):
                if el.get("location", "right") == "right":
                    first.append(el)
            if at + 2 < len(measures):  # the break goes after the measure, with what the second part says of the staves
                third = measures[at + 2]
                for tag in ("print", "attributes"):
                    el = second.find(tag)
                    if el is not None and third.find(tag) is None:
                        third.insert(0 if tag == "print" or third.find("print") is None else 1, el)
            part.remove(second)
            for m in measures[at + 2:]:
                if m.get("number", "").isdigit():
                    m.set("number", str(int(m.get("number")) - 1))
        read = {i - (i > at): v for i, v in read.items()}
        moved = {i: ((a - (a > at), bar, n) if i != k + 1 else (at, bar, n)) for i, (a, bar, n) in moved.items()}
    return read, moved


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


def apply(parts: list[ET.Element], systems: list[list[int]], answers: list[dict | None], log=print,
          only: set[int] | None = None, look: Callable | None = None) -> tuple[set, list[Chord]]:
    """Write Claude's answers, one per system (None where there is none), into the parts.
    With only, on a notation program's PDF, only those measures take Claude's notes, in
    Audiveris's octaves, and keep their words; Claude's syllables give way to the draft's
    where it sings as many, and its endings, repeat signs and chord symbols are not taken.
    look (disputes.ask, its places and what surrounds them given) says which reading is right
    where Claude's and the draft's differ. Return the (part, measure) indices rewritten and
    the chord symbols by measure index."""
    divisions = [running(p, "divisions", 1) for p in parts]
    first_part = parts[0].findall("measure")
    numbered = [{first_part[k].get("number"): k for k in measures} for measures in systems]
    joined = [join_extra(answer, parts, numbers, log, only) if answer else (None, False)
              for numbers, answer in zip(numbered, answers)]
    answers = [answer for answer, _ in joined]
    apart = {k for numbers, (_, some) in zip(numbered, joined) if some for k in numbers.values()}  # not the draft's bars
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
        if k not in apart:
            taken += measured(voices, drafted[k], {s: bottoms[s - 1][k] for s in voices})
    if taken:
        log(f"Kept {taken} pitch(es) of Audiveris's a step from Claude's")
    fifths, ends = [running(p, "key/fifths", 0) for p in parts], {measures[-1] for measures in systems}
    if (joined_up := disputes.curves(read, ends)):
        log(f"Took {joined_up} slur(s) between two notes of one pitch for ties")
    if (carried := disputes.carry(read, ends)):
        log(f"Gave {carried} note(s) the accidental of the note tied to them")
    if look and (places := disputes.find(read, drafted, fifths, ends)):
        for place in disputes.settle(places, look(places, read, bottoms, fifths)):
            log(f"Measure {first_part[place.measure].get('number')}, staff {place.staff}: {'+'.join(place.theirs)}"
                f"{' tied over the barline' if place.before else ''}, not {'+'.join(place.ours)}")
        disputes.carry(read, ends)
    mended = mend(parts, read, broken(parts, systems, answers) if only is None else {}, divisions)
    read, moved = split(parts, read, divisions)
    if (cut := sum(n - 1 for _, _, n in moved.values())):
        log(f"Added {cut} barline(s) that Audiveris missed")
    if mended:
        log(f"Joined {len(mended)} measure(s) that a system break cuts in two")
        read, moved = drop_second_parts(parts, read, moved, mended)

    def place(k: int, q: float = math.inf) -> tuple[int, float]:
        """Where a position in measure k of Audiveris's reading is now; by default its last bar."""
        at, bar, bars = moved[k]
        if k - 1 in mended:
            return at, (0.0 if q == math.inf else q + float(mended[k - 1]))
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
        endings += [(", ".join(re.findall(r"\d+", e["number"])), place(numbers[e["first"]], e.get("from", 0))[0],
                     place(numbers[e["last"]], e.get("to", math.inf))[0], e["hook"])
                    for e in answer["endings"] if e["first"] in numbers and e["last"] in numbers
                    and re.search(r"\d", e["number"]) and numbers[e["first"]] <= numbers[e["last"]]]
        repeats += [(place(numbers[r["measure"]], r.get("at", 0 if r["starts"] else math.inf))[0], r["starts"])
                    for r in answer.get("repeats", []) if r["measure"] in numbers]
        found += [(s, *place(numbers[t["measure"]], t["quarters"]), t["staff"], t["above"], t["text"].strip())
                  for t in answer["texts"] if t["measure"] in numbers and 1 <= t["staff"] <= len(parts) and t["text"].strip()
                  and not _is_number(t)]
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
    visible, follows = [shown(p) for p in parts], {}  # (part, last measure of a system) -> the part that goes on

    def staves_shown(k: int) -> list[int]:
        return [p + 1 for p, v in enumerate(visible) if k < len(v) and v[k]] or list(range(1, len(parts) + 1))
    for s, k, q, staff, above, text in found:
        # Words between two systems, which both images show, are the lower system's: below the
        # lowest staff the upper system shows, above the highest the lower one shows (a system
        # may hide staves: האדון הרופא's "A" and segno, pages 1-3).
        if not above and staff == staves_shown(k)[-1] and any(
                s2 == s + 1 and a2 and st2 == staves_shown(k2)[0] and t2.casefold() == text.casefold()
                for s2, k2, _, st2, a2, t2 in found):
            continue
        texts.setdefault((staff - 1, k), []).append((q, direction(text, above)))
    # Audiveris can have a staff in another of its parts from one system to the next.
    for a in systems[:-1]:
        at, _, bars = moved[a[-1]]
        k = at + bars - 1
        here, there = ([p for p, v in enumerate(visible) if v[j]] for j in (k, k + 1))
        if here != there and len(here) == len(there):
            follows.update({(p, k): q for p, q in zip(here, there)})
    precedes = {(q, k + 1): p for (p, k), q in follows.items()}
    # A staff that two parts share holds chords on one stem; Claude cannot tell from a poor
    # scan which notes have a second stem, but there a lone note is one both parts sing.
    duets = []
    for s in range(1, len(parts) + 1):
        notes = [ev for staves, voices in read.values() for ev in voices[s][0] if ev["pitches"]]
        duets.append(bool(notes) and sum(len(ev["pitches"]) > 1 for ev in notes) >= DUET_CHORDS * len(notes))
    rewritten, changed, syllables, words = set(), 0, 0, 0
    # Where Claude gave the hairpins, its own take the place of Audiveris's.
    hairpins = {moved[k][0] + j for numbers, answer in zip(numbered, marked) if answer and "wedges" in answer
                for k in numbers.values() for j in range(moved[k][2])}
    open_words: list[dict[int, bool]] = [{} for _ in parts]  # per part, the lines that end in a word cut short
    for k in sorted(read):
        staves, voices = read[k]
        for p, part in enumerate(parts):
            m = part.findall("measure")[k]
            changed += list(voices_of(m, divisions[p][k]).values()) != [_bare(v).split(", ") for v in staves[p + 1]]
            ours = shared(voices[p + 1][0]) if duets[p] and len(voices[p + 1]) == 1 else voices[p + 1]
            length = sum(ev["duration"] for ev in ours[0])
            last = length - ours[0][-1]["duration"] if ours[0] else 0  # words within the last note go with it
            here = [(min(max(round(q * divisions[p][k]), 0), length if el.find("direction-type/wedge") is not None else last), el)
                    for q, el in texts.get((p, k), [])]
            words += sum(el.find("direction-type/wedge") is None for _, el in here)
            if only is not None:
                try:
                    keep_syllables(ours, [parse_voice(", ".join(v), divisions[p][k])
                                          for v in voices_of(m, divisions[p][k], syllables=True).values()])
                except ValueError:
                    pass
            # A tie over the barline ends on its pitch, in whichever voice Claude put it.
            held = set().union(*ties_out(parts[precedes.get((p, k), p)].findall("measure")[k - 1]).values()) if k else set()
            # A note that sings a syllable of its own is not tied to the one before (Siyahamba, bar 7: the alto's D).
            tied_in = {v: set() if voice and voice[0]["lyrics"] else held for v, voice in enumerate(ours, 1)}
            syllables += replace(m, ours, tied_in, fifths[p][k], here, open_words[p],
                            keep_words=only is not None, own_wedges=k in hairpins)
            rewritten.add((p, k))
    for p, part in enumerate(parts):
        measures = part.findall("measure")
        for k, m in enumerate(measures):
            q = follows.get((p, k), p)
            if (p, k) in rewritten or (q, k + 1) in rewritten:
                close_ties(m, parts[q].findall("measure")[k + 1] if k + 1 < len(measures) else None)
    number_slurs(parts)
    added = add_endings(parts, endings, {moved[k][0] + j for numbers, answer in zip(numbered, marked) if answer
                                         for k in numbers.values() for j in range(moved[k][2])}), add_repeats(parts, repeats)
    log(f"Claude's reading: {changed} staff measure(s) with other notes, {syllables} syllable(s), {words} word(s), "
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
    if not claude.available():
        return set(), []
    try:
        name, text = read_mxl(mxl)
        head, root = parse(text)
        one_staff_parts(root)
        parts = root.findall("part")
        systems, places = systems_of(root), page_systems(omr, verses)
        if len(systems) != len(places):
            log(f"Not read again by Claude: {len(places)} systems on the pages, {len(systems)} in the score")
            return set(), []
        rescale(root)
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
        client = claude.client(600.0)
        prompt = (VERSE_PROMPT if verses else PROMPT) if printed else (SCAN_VERSE_PROMPT if verses else SCAN_PROMPT)
        schema = SCHEMA if printed else SCAN_SCHEMA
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
            answer = ask(client, image, written, log, prompt=prompt, schema=schema)
            if answer:
                spent, guess = spent + answer["cost"], max(guess, answer["cost"])
                if (key := off_key(answer, parts, asked)):
                    log(f"System {s + 1}: Claude's accidentals do not fit the key signature")
                if (wrong := doubts(answer, parts, asked) + key):
                    doubted.append((s, image, written, wrong))
            answers[s] = answer
        # A measure that a system break cuts in two is short in both systems, and right so.
        cut = broken(parts, systems, answers) if not printed else {}
        pieces = {first_part[j].get("number") for k in cut for j in (k, k + 1)}
        doubted = [(s, image, written, kept) for s, image, written, wrong in doubted
                   if (kept := [line for line in wrong if not any(re.match(rf"- measure {n}[,:]", line) for n in pieces)])]
        # A second look where Claude's voices do not add up or its key is another, once every system has
        # had its first (Fair Phyllis: the second look at bars 12-14 left none for bar 9 under the cap).
        for s, image, written, wrong in doubted:
            if not affordable():
                break
            log(Step(f"Claude is checking system {s + 1} again", "Some of its measures do not add up to the time "
                     "signature, or its accidentals do not fit the key, so Claude reads it once more."))
            second = ask(client, image, written, log, answers[s], wrong, prompt, schema)
            again += 1
            if second:
                spent += second["cost"]
                answers[s] = {**second, "cost": answers[s]["cost"] + second["cost"]}
                if off_key(second, parts, {n: m for n, m in numbers[s].items() if m in doubtful}):
                    log(f"System {s + 1}: Claude keeps accidentals that do not fit the key signature")
        log(f"Claude read {len(order) - len(left)} system(s) again, {again} of them twice (${spent:.2f})")
        if left:
            log(f"Left as Audiveris read them, at the cap of ${CAP:.2f} a song: measure(s) "
                + ", ".join(n for s in sorted(left) for n, m in numbers[s].items() if m in doubtful))
        def look(places: list, read: dict, bottoms: list[list[int]], fifths: list[list[int]]) -> list[str | None]:
            if not affordable():
                return [None] * len(places)
            log(Step("Claude is comparing two readings", "Where its reading and recognition's have other notes, Claude "
                     "looks at them enlarged."))
            return disputes.ask(client, pages, omr, parts, systems, places, read, bottoms, fifths, log)
        rewritten, chords = apply(parts, systems, answers, log, only=doubtful if printed else None, look=look)
        if rewritten:  # with its parts on one staff each, as they were read
            write_mxl(mxl, name, unparse(head, root))
        return rewritten, chords
    except Exception as e:  # the score is complete without this step
        log(f"Could not have Claude read the systems again: {e}")
        return set(), []


