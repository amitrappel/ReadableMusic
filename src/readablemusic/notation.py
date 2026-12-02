"""The text notation in which Claude reads and writes a system, and its way to and from
MusicXML.

Audiveris's reading of a system is written for Claude as a draft (draft, voices_of), one
line per voice, with the syllables sung on each event:

    G4+B4 2~ [hamb'|march-], G4+B4 8, F#4+A4 8. [e-|ing], r 4t, s 4

(sounding pitches joined by +, r a rest, s an invisible space; duration 1 2 4 8 16 32, a
dot each, t in a triplet, ~ tied to the next, ^ a fermata, ( and ) a slur starting and
ending; a slot for each line of words under the staff). Claude writes the system out again
in the same form (reader.py, fresh.py), and its events are written back into the MusicXML
here (parse_voice, replace): notes with their ties, triplets, slurs and fermatas and the
accidentals notation's rules ask for, syllables, and words and marks at their onsets; then
endings, repeat signs and beams. On a staff that two parts share, a lone note among chords
is one both sing, and gets the second voice's stem down as on the page (shared).
"""

import re
import xml.etree.ElementTree as ET
from fractions import Fraction
from math import lcm
from pathlib import Path

import music21 as m21

from .musicxml import ACCIDENTAL_OF, key_alters, onsets, running

DIVISIONS = 24  # per quarter at least, so that triplets of 32nds fit
TYPES = {1: "whole", 2: "half", 4: "quarter", 8: "eighth", 16: "16th", 32: "32nd"}
DENOMINATOR = {name: den for den, name in TYPES.items()}
PITCH = r"[A-G](?:##|#|bb|b)?\d"
EVENT = re.compile(rf"(r|s|{PITCH}~?(?:\+{PITCH}~?)*) (16|32|1|2|4|8)([.t~^()]*)(?: ?\[([^\]]*)\])?")
SEPARATOR = re.compile(r"\s*(?:,\s*|$)")
SPELLED = re.compile(r"([A-G])(##|#|bb|b)?(\d)")  # a pitch as the draft writes it: step, sign, octave
ALTER = {"": 0, "#": 1, "##": 2, "b": -1, "bb": -2}
SIGN = {alter: sign for sign, alter in ALTER.items()}
MOVABLE = ("direction", "harmony", "sound")  # placed by their onset among the notes
TEXT = ("words", "dynamics", "rehearsal", "segno", "coda")  # the directions that Claude's reading replaces
UNMARKED = {"fermata": False, "slurs": (0, 0)}  # the marks of an event that another voice prints
DYNAMICS = re.compile(r"p{1,4}|f{1,4}|mp|mf|sf|sfz|sfp|fp|fz|rfz")
REHEARSAL = re.compile(r"[A-Z]\d?")  # a boxed letter; Claude lists chord symbols apart
SIGNS = {"𝄋": "segno", "𝄌": "coda"}  # which the text font lacks
BEATS = {"𝅗𝅥": "half", "♩": "quarter", "𝅘𝅥": "quarter", "♪": "eighth", "𝅘𝅥𝅮": "eighth"}  # and these notes
TEMPO = re.compile(rf"(?:(.*[^\s,(])[\s,]+)?\(?({'|'.join(BEATS)})(\.?) ?= ?((?:ca?\. ?)?\d{{2,3}}(?: ?[-–] ?\d{{2,3}})?)\)?")
METRONOME = re.compile(rf"(?:(.*[^\s,(])[\s,]+)?\(?({'|'.join(BEATS)})(\.?) ?= ?(\d{{2,3}})\)?")  # "Slowly, ♩ = 100"


# Audiveris's reading as text

def _pitch(note: ET.Element) -> str:
    """'F#4'; a note without a pitch, on a percussion staff, which merge_parts drops, at its
    place on the staff (Michtav le-achi: the draft failed on it)."""
    if (p := note.find("pitch")) is None:
        place = note.find("unpitched")
        return "B4" if place is None else (place.findtext("display-step") or "B") + (place.findtext("display-octave") or "4")
    alter = int(float(p.findtext("alter") or 0))
    return p.findtext("step") + SIGN.get(alter, "") + p.findtext("octave")


def spelled(pitch: str) -> tuple[str, int, str]:
    """('F', 1, '4') for 'F#4': step, alteration and octave."""
    step, sign, octave = SPELLED.fullmatch(pitch).groups()
    return step, ALTER[sign or ""], octave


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
    return text + ("~" if _tied(note) else "")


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
    chords: dict[str, list[list[tuple[str, bool]]]] = {}  # each event's notes and their ties
    pending = 0
    for el in measure:
        if el.tag == "forward":
            pending += int(el.findtext("duration") or 0)
        if el.tag != "note" or el.find("grace") is not None:
            continue
        v = el.findtext("voice") or "1"
        if el.find("chord") is not None and voices.get(v) and el.find("rest") is None:
            chords[v][-1].append((_pitch(el), _tied(el)))
            continue
        if pending:
            voices.setdefault(v, []).extend(spaces(pending, divisions))
            chords.setdefault(v, []).extend([[]] * len(spaces(pending, divisions)))
            pending = 0
        what = ("s" if el.get("print-object") == "no" else "r") if el.find("rest") is not None else _pitch(el)
        voices.setdefault(v, []).append(f"{what} {_length(el, divisions)}" + (_syllables(el) if syllables else ""))
        chords.setdefault(v, []).append([] if el.find("rest") is not None else [(what, _tied(el))])
    for v, events in voices.items():
        for k, notes in enumerate(chords[v]):
            if len(notes) > 1:
                events[k] = _chord(events[k], notes)
    return voices


def _tied(note: ET.Element) -> bool:
    return any(t.get("type") == "start" for t in note.findall("tie"))


def _chord(event: str, notes: list[tuple[str, bool]]) -> str:
    """An event of the draft with all the notes of its chord: tied as a whole where all its
    notes are tied, or note by note ("G4~+B4 2") where only some are."""
    what, rest = event.split(" ", 1)
    length, words = (rest.split(" ", 1) + [""])[:2] if " " in rest else (rest, "")
    length = length.replace("~", "")
    every = all(t for _, t in notes)
    pitches = "+".join(p + ("~" if t and not every else "") for p, t in notes)
    return f"{pitches} {length}{'~' if every else ''}" + (f" {words}" if words else "")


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
    notes = [] if rest else what.split("+")
    pitches = [n.rstrip("~") for n in notes]
    some = {n.rstrip("~") for n in notes if n.endswith("~")}  # a tie of one note of a chord
    return {"rest": rest, "hidden": what == "s", "pitches": pitches,
            "type": TYPES[int(den)], "dots": dots, "triplet": triplet, "tie": "~" in marks or bool(some),
            "tied": None if "~" in marks or not some else some,
            "fermata": "^" in marks, "slurs": (marks.count("("), marks.count(")")),
            "duration": int(duration), "nominal": nominal,
            "lyrics": {} if rest else {n: s.strip() for n, s in enumerate((words or "").split("|"), 1) if s.strip()}}


def tied_pitches(ev: dict) -> set[str]:
    """The pitches of an event that are tied to the next: all of them where the event is
    tied as a whole, or those tied note by note."""
    if not ev["tie"]:
        return set()
    some = ev.get("tied")
    return set(ev["pitches"]) if some is None else set(some) & set(ev["pitches"])


def staff_step(pitch: str) -> int:
    """The diatonic step of a pitch (C4 = 28), which is its line or space on the staff."""
    return "CDEFGAB".index(pitch[0]) + 7 * int(pitch[-1])


def timed(voices: list[list[dict]]) -> list[tuple[int, int, dict]]:
    """(onset, end, event) of the voices' events with notes."""
    out = []
    for events in voices:
        t = 0
        for ev in events:
            if ev["pitches"]:
                out.append((t, t + ev["duration"], ev))
            t += ev["duration"]
    return out


def sung(voice: list[dict]) -> list[list[dict]]:
    """The notes of a voice, each the events tied together into it."""
    out: list[list[dict]] = []
    before = None
    for ev in voice:
        if ev["pitches"]:
            if before and before["tie"] and before["pitches"] == ev["pitches"]:
                out[-1].append(ev)
            else:
                out.append([ev])
        before = ev if ev["pitches"] else None
    return out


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
        step, alter, octave = spelled(pitch)
        p = ET.SubElement(n, "pitch")
        ET.SubElement(p, "step").text = step
        if alter:
            ET.SubElement(p, "alter").text = str(alter)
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
        ET.SubElement(n, "accidental").text = ACCIDENTAL_OF[accidental]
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
            tied = tied_pitches(ev)
            t += ev["duration"]
    state, out = {}, set()
    for t, v, k, pitch, tied in sorted(notes):
        step, alter, octave = spelled(pitch)
        place = (step, octave)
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
        tied = {p for p in tied_pitches(ev) if k + 1 == len(events) or p in events[k + 1]["pitches"]}
        notes = [_note(ev, voice, p, j > 0, p in tied_in, p in tied,
                       spelled(p)[1] if (voice, k, p) in printed else None)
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


def _is_wedge(el: ET.Element) -> bool:
    return el.tag == "direction" and el.find("direction-type/wedge") is not None


def _is_text(el: ET.Element) -> bool:
    return el.tag == "direction" and all(c.tag in TEXT for kind in el.findall("direction-type") for c in kind)


def direction(text: str, above: bool) -> ET.Element:
    """A direction printing text, as dynamics where it is one ('mf'); a circled number ('①',
    which the text font lacks) as the number in a circle, a letter as a rehearsal mark in a
    box ('A', which tidy.py would drop as a chord), a segno or coda sign as itself, and a
    metronome mark ('♩ = 100', whose note the text font lacks too) as one, after the words
    before it ('Fast four, ♩ = 180')."""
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
        words, beat, dot, minute = m.groups()
        if words:
            ET.SubElement(kind, "words").text = words
            kind = ET.SubElement(d, "direction-type")
        metronome = ET.SubElement(kind, "metronome")
        ET.SubElement(metronome, "beat-unit").text = BEATS[beat]
        if dot:
            ET.SubElement(metronome, "beat-unit-dot")
        ET.SubElement(metronome, "per-minute").text = minute
    else:
        ET.SubElement(kind, "words").text = text
    return d


def metronomes(xml: Path) -> None:
    """Write as metronome marks the tempos that music21 has no number for, a range or "ca."
    ("Rubato (♩ = 56-60)"), which are words until here: the text font lacks the note."""
    text = xml.read_text(encoding="utf-8")
    start = text.find("<score-partwise")
    if start < 0 or not any(beat in text for beat in BEATS):
        return
    root, changed = ET.fromstring(text[start:]), False
    for d in root.iter("direction"):
        kinds = d.findall("direction-type")
        words = kinds[0].find("words") if len(kinds) == 1 and len(kinds[0]) == 1 else None
        if words is None or not (m := TEMPO.fullmatch((words.text or "").strip())):
            continue
        before, beat, dot, minute = m.groups()
        kind = kinds[0]
        kind.remove(words)
        if before:
            words.text = before
            kind.append(words)
            kind = ET.Element("direction-type")
            d.insert(list(d).index(kinds[0]) + 1, kind)
        metronome = ET.SubElement(kind, "metronome")
        ET.SubElement(metronome, "beat-unit").text = BEATS[beat]
        if dot:
            ET.SubElement(metronome, "beat-unit-dot")
        ET.SubElement(metronome, "per-minute").text = minute
        changed = True
    if changed:
        xml.write_text(text[:start] + ET.tostring(root, encoding="unicode"), encoding="utf-8")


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


def close_ties(measure: ET.Element, following: ET.Element | None) -> None:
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
            keep_words: bool = False, own_wedges: bool = False) -> int:
    """Put the voices in place of the measure's notes, with their syllables, and texts
    ((onset, direction)) in place of its words, or with keep_words beside them; with
    own_wedges, the hairpins among texts in place of the measure's. Other directions stay at
    their onsets. Return the number of syllables."""
    old = onsets(measure)
    for el in [c for c in measure if (_is_text(c) and not keep_words) or (own_wedges and _is_wedge(c))]:
        measure.remove(el)
    children = list(measure)
    music = [k for k, c in enumerate(children) if c.tag in ("note", "backup", "forward")]
    first, last = (music[0], music[-1]) if music else (len(children), len(children))
    movable = sorted([(t, el) for t, el in old if el.tag in MOVABLE and el in children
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


def rescale(root: ET.Element) -> None:
    """Give every part at least DIVISIONS divisions per quarter."""
    for part in root.findall("part"):
        for m, d in zip(part.findall("measure"), running(part, "divisions", 1)):
            if (k := lcm(d, DIVISIONS) // d) > 1:
                for el in m.iter():
                    if el.tag in ("duration", "divisions"):
                        el.text = str(int(el.text) * k)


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
