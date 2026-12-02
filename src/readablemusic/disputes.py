"""Have Claude look again, enlarged, at the notes where its reading of a system and Audiveris's
draft differ, and at ties over a barline that both may have missed.

Claude reads rhythms and words nearly without mistakes and judges pitches by eye; Audiveris
measures heads against the staff lines. Of the 13 notes that Claude's reading of האדון הרופא
had wrong, the draft had 7 right, and in 6 a tie over a repeat barline was missed, and with it
the flat of the note after. But the draft is wrong as often (a head with a tie under it, a
voice moved by a rest it missed), so neither is taken for right: each such place is cut from
the page, one staff of one measure, and Claude is asked which of two readings it shows, not
knowing which of them is its own. All the places of a song go in one request, about 15 cents.
"""

import re
import xml.etree.ElementTree as ET
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

from PIL import Image

from . import claude
from .audiveris import INTERLINE, PICTURE, Staff, sheet_systems, sheets
from .musicxml import key_alters, shown
from .notation import DENOMINATOR, PITCH, spelled, staff_step, sung, tied_pitches, timed

ZOOM = 3.0  # the cut-outs are enlarged at most this much
NEAR = 2  # staff steps between two readings of one head; farther, they are not the same note
BESIDE, ABOVE = 2, 5  # interlines of page kept at the sides of a measure, and above and below its staff
AT_ONCE = 12  # cut-outs in a request

PROMPT = """Each image shows one staff of a choir score, enlarged: a measure, or two with the barline
between them. Parts of the staves above and below may show at its edges; the staff meant is the
one in the middle. Two people have read it, and at the places numbered below they read it
differently. Say for each place which of them is right, A or B, or "neither".

Look at the page only, not at which is likelier in the music. For a note, find the line or
space its head is on: the names of the staff's lines are given, bottom to top, and a note with
a short line of its own through it or beside it is on or next to a ledger line. Then apply the
key signature, and an accidental printed before the note or earlier in its measure on the same
line or space; an accidental belongs to the head at its own height. For a tie, look for a curve
from the head before the barline to the head after it, also where a thick repeat barline hides
its middle; a tied note sounds as the note before it, its accidental included. Give in "seen"
what you see there, in a few words (the line or space of each head, accidentals, a curve).
Where neither is right, give in "pitches" the notes you see at that place, in the form the
readings are written in ("F4+A4"); otherwise give ""."""

SCHEMA = {"type": "object", "properties": {"places": {"type": "array", "items": {
    "type": "object",
    "properties": {"place": {"type": "integer"}, "seen": {"type": "string"},
                   "right": {"type": "string", "enum": ["A", "B", "neither"]}, "pitches": {"type": "string"}},
    "required": ["place", "seen", "right", "pitches"], "additionalProperties": False}}},
    "required": ["places"], "additionalProperties": False}
NOTES = re.compile(rf"{PITCH}(?:\+{PITCH})*")  # what Claude sees where neither reading is right


@dataclass
class Place:
    """Notes of Claude's reading that may be others: events of a staff of a measure, with the
    pitches they have together and those they would have."""
    measure: int
    staff: int
    events: list[dict]
    ours: list[str]
    theirs: list[str]
    before: dict | None = None  # the last event of the measure before, which would be tied to them


def _ordered(pitches) -> list[str]:
    return sorted(pitches, key=staff_step)


def _positions(ev: dict) -> list[int]:
    return sorted(map(staff_step, ev["pitches"]))


def carry(read: dict, ends: set[int]) -> int:
    """Give a note tied to the one before it, on the same line or space, its alteration: a tie
    joins notes of one pitch (read: measure -> (Claude's voices as written, parsed), ends: the
    last measures of the systems). Return the notes changed."""
    changed = 0

    def follow(a: dict, b: dict) -> int:
        if not (a["pitches"] and a["tie"] and b["pitches"] and _positions(a) == _positions(b)):
            return 0
        pitches = _ordered(a["pitches"])
        n = sum(p != q for p, q in zip(pitches, _ordered(b["pitches"])))
        if n:
            b["pitches"] = pitches
        return n
    for k in sorted(read):
        for s, voices in read[k][1].items():
            if k - 1 in read and k - 1 not in ends:
                for a in (v[-1] for v in read[k - 1][1].get(s, []) if v):
                    changed += sum(follow(a, v[0]) for v in voices if v)
            for v in voices:
                changed += sum(follow(a, b) for a, b in zip(v, v[1:]))
    return changed


def curves(read: dict, ends: set[int]) -> int:
    """Make ties of the slurs drawn from a note to the next one of the same pitch, where that
    has no syllable of its own: Claude cannot tell them apart where the curve runs off the end
    of a system (Ave verum corpus, bar 12). Return how many."""
    made = 0

    def join(a: dict, b: dict, closed: bool) -> int:
        if not (a["pitches"] and a["slurs"][0] and not a["tie"] and set(a["pitches"]) == set(b["pitches"])
                and not b["lyrics"] and closed):
            return 0
        a["tie"], a["slurs"] = True, (a["slurs"][0] - 1, a["slurs"][1])
        b["slurs"] = (b["slurs"][0], max(b["slurs"][1] - 1, 0))
        return 1
    for k in sorted(read):
        for s, voices in read[k][1].items():
            for v in voices:
                made += sum(join(a, b, b["slurs"][1] > 0) for a, b in zip(v, v[1:]))
            for a in (v[-1] for v in voices if v):
                for w in (w for w in read.get(k + 1, (None, {}))[1].get(s, []) if w):
                    # Over a system break the end of the curve may have been missed, and nothing ends it.
                    if (made_here := join(a, w[0], w[0]["slurs"][1] > 0 or (k in ends and not any(ev["slurs"][1] for ev in w)))):
                        made += made_here
                        break
    return made


def find(read: dict, drafted: dict, fifths: list[list[int]], ends: set[int]) -> list[Place]:
    """The places to look at again: where Claude's reading (read) and the draft (drafted: measure
    -> staff -> voices) have as many notes at the same time, or in the same order on a staff
    of one voice, of other pitches; where their rhythms part, the notes of each of Claude's
    voices matched in order with the draft's, a step or two apart (step 23: Imagine, bar 4,
    the draft's C in triplets beside Claude's B in eighths); and where a note that the key
    signature does not have ends a measure, untied, and the next begins on its line or space
    without its accidental. A note tied to one before goes with it, and is not looked at
    itself: its accidental is not printed. fifths: each part's key signature in each measure."""
    out, tied = [], _tied(read, ends)
    held = {id(b) for b in tied.values()}
    for k in sorted(read):
        for s, voices in sorted(read[k][1].items()):
            here = _pitches(k, s, voices, drafted.get(k, {}).get(s, []), tied)
            asked = {id(ev) for place in here for ev in place.events}
            out += here + _by_order(k, s, voices, drafted.get(k, {}).get(s, []), asked | held, tied)
            if k + 1 in read and k not in ends:
                out += _ties(k, s, voices, read[k + 1][1].get(s, []), key_alters(fifths[s - 1][k]))
    return out


def _tied(read: dict, ends: set[int]) -> dict[int, dict]:
    """The event that each event (by its id) is tied to."""
    out = {}
    for k in read:
        for s, voices in read[k][1].items():
            after = [v[0] for v in read[k + 1][1].get(s, []) if v] if k + 1 in read and k not in ends else []
            for v in voices:
                for a, others in [(a, [b]) for a, b in zip(v, v[1:])] + [(a, after) for a in v[-1:]]:
                    b = next((b for b in others if a["tie"] and a["pitches"] and set(a["pitches"]) == set(b["pitches"])), None)
                    if b is not None:
                        out[id(a)] = b
    return out


def _with_ties(events: list[dict], tied: dict[int, dict]) -> list[dict]:
    out = list(events)
    for ev in out:
        if (b := tied.get(id(ev))) is not None and all(b is not x for x in out):
            out.append(b)
    return out


def _pitches(k: int, s: int, ours: list[list[dict]], theirs: list[list[dict]], tied: dict[int, dict]) -> list[Place]:
    held = {id(b) for b in tied.values()}
    at, draft = defaultdict(list), defaultdict(set)
    for v in ours:
        for t, _, ev in timed([v]):
            at[t].append(ev)
    for v in theirs:
        for t, _, ev in timed([v]):
            draft[t].update(ev["pitches"])
    out, seen = [], set()
    for t in sorted(at):
        mine = {p for ev in at[t] for p in ev["pitches"]}
        if t in draft and len(mine) == len(draft[t]) and mine != draft[t] and {u for u in draft if u <= t} <= at.keys():
            seen.update(id(ev) for ev in at[t])
            if not all(id(ev) in held for ev in at[t] if set(ev["pitches"]) - draft[t]):
                out.append(Place(k, s, _with_ties(at[t], tied), _ordered(mine), _ordered(draft[t])))
    if len(ours) == len(theirs) == 1 and len(a := sung(ours[0])) == len(b := sung(theirs[0])):
        for group, (d, *_) in zip(a, b):
            mine, other = group[0]["pitches"], d["pitches"]
            if not seen & {id(ev) for ev in group} and id(group[0]) not in held and len(mine) == len(other)                     and set(mine) != set(other):
                out.append(Place(k, s, _with_ties(group, tied), _ordered(mine), _ordered(other)))
    return out


def _near(a: list[str], b: list[str]) -> int | None:
    """How many staff steps two chords of as many notes are apart, note by note from the
    lowest; None where they are not as many, or a note is farther than NEAR."""
    if len(a) != len(b):
        return None
    steps = [abs(staff_step(x) - staff_step(y)) for x, y in zip(_ordered(a), _ordered(b))]
    return None if max(steps) > NEAR else sum(steps)


def _matched(ours: list[dict], theirs: list[dict]) -> list[tuple[dict, dict]]:
    """Events of two voices paired in order, with the fewest left out and the nearest pitches:
    a pair costs half its steps, an event left out one."""
    n, m = len(ours), len(theirs)
    best = [[0.0] * (m + 1) for _ in range(n + 1)]
    for i in range(n + 1):
        for j in range(m + 1):
            if i or j:
                near = _near(ours[i - 1]["pitches"], theirs[j - 1]["pitches"]) if i and j else None
                options = ([best[i - 1][j] + 1] if i else []) + ([best[i][j - 1] + 1] if j else [])
                best[i][j] = min(options + ([best[i - 1][j - 1] + near / 2] if near is not None else []))
    pairs, i, j = [], n, m
    while i and j:
        near = _near(ours[i - 1]["pitches"], theirs[j - 1]["pitches"])
        if near is not None and best[i][j] == best[i - 1][j - 1] + near / 2:
            pairs.append((ours[i - 1], theirs[j - 1]))
            i, j = i - 1, j - 1
        elif best[i][j] == best[i - 1][j] + 1:
            i -= 1
        else:
            j -= 1
    return pairs[::-1]


def _by_order(k: int, s: int, ours: list[list[dict]], theirs: list[list[dict]], skip: set[int],
              tied: dict[int, dict]) -> list[Place]:
    """Places where each of Claude's voices, matched in order with the draft's voice that pairs
    most of its notes, has other pitches; events in skip are left (asked already, or tied in)."""
    drafts = [[ev for ev in v if ev["pitches"]] for v in theirs]
    out = []
    for v in ours:
        mine = [ev for ev in v if ev["pitches"]]
        if not mine or not any(drafts):
            continue
        for a, b in max((_matched(mine, d) for d in drafts if d), key=len):
            if id(a) not in skip and set(a["pitches"]) != set(b["pitches"]):
                out.append(Place(k, s, _with_ties([a], tied), _ordered(a["pitches"]), _ordered(b["pitches"])))
                skip.add(id(a))
    return out


def _ties(k: int, s: int, here: list[list[dict]], there: list[list[dict]], alters: dict[str, int]) -> list[Place]:
    out = []
    for a in (v[-1] for v in here if v and v[-1]["pitches"] and not v[-1]["tie"]):
        if all(spelled(p)[1] == alters.get(p[0], 0) for p in a["pitches"]):
            continue
        for b in (v[0] for v in there if v and v[0]["pitches"]):
            if _positions(a) == _positions(b) and set(a["pitches"]) != set(b["pitches"]):
                out.append(Place(k + 1, s, [b], _ordered(b["pitches"]), _ordered(a["pitches"]), a))
    return out


def settle(places: list[Place], right: list) -> list[Place]:
    """Give the places the other reading where that is the right one ("theirs"), or the notes
    Claude saw where neither is (a list of pitches); return those."""
    changed = []
    for place, r in zip(places, right):
        if isinstance(r, list):  # neither reading: what Claude saw, note for note
            place.theirs = r
        elif r != "theirs":
            continue
        changed.append(place)
    for place in changed:
        if place.before is not None:
            place.before["tie"] = True
            # A curve over the barline is a tie or a slur, not both (האדון הרופא, bars 1-2, the bass).
            first = place.events[0]
            if place.before["slurs"][0] and first["slurs"][1]:
                place.before["slurs"] = (place.before["slurs"][0] - 1, place.before["slurs"][1])
                first["slurs"] = (first["slurs"][0], first["slurs"][1] - 1)
        into = dict(zip(_ordered(set(place.ours) - set(place.theirs)), _ordered(set(place.theirs) - set(place.ours))))
        for ev in place.events:
            ev["pitches"] = [into.get(p, p) for p in ev["pitches"]]
    return changed


def _y(line: list[tuple[float, float]], x: float) -> float:
    """The height of a staff line at x."""
    (x1, y1), (x2, y2) = line[0], line[-1]
    return y1 + (y2 - y1) * (x - x1) / (x2 - x1) if x2 > x1 else y1


def _cut(page: Image.Image, width: int, d: int, staff: Staff, left: int, right: int) -> Image.Image:
    """A staff between left and right, out of a page Audiveris saw as width pixels wide."""
    x, k = (left + right) / 2, page.width / width
    box = (left - BESIDE * d, _y(staff.lines[0], x) - ABOVE * d, right + BESIDE * d, _y(staff.lines[-1], x) + ABOVE * d)
    return page.crop((max(0, round(box[0] * k)), max(0, round(box[1] * k)),
                      min(page.width, round(box[2] * k)), min(page.height, round(box[3] * k))))


def _written(voices: list[list[dict]], numbers: dict[int, int]) -> str:
    """The voices in the notation of notation.py, with a place's number for its notes."""
    def event(ev: dict) -> str:
        tied = tied_pitches(ev)
        every = bool(tied) and tied == set(ev["pitches"])
        notes = "+".join(p + ("~" if p in tied and not every else "") for p in ev["pitches"])
        what = f"(place {numbers[id(ev)]})" if id(ev) in numbers else notes or ("s" if ev["hidden"] else "r")
        return f"{what} {DENOMINATOR[ev['type']]}{'.' * ev['dots']}{'t' * ev['triplet']}{'~' * every}"
    return "; ".join((f"voice {n}: " if len(voices) > 1 else "") + ", ".join(map(event, v)) for n, v in enumerate(voices, 1))


def ask(client, pages: list[Image.Image], omr: Path, parts: list[ET.Element], systems: list[list[int]], places: list[Place],
        read: dict, bottoms: list[list[int]], fifths: list[list[int]], log=print) -> list[str | None]:
    """Which reading each place shows, "ours" or "theirs" (None where neither, or not seen).
    pages are the sheets of omr; bottoms: the step of each part's bottom line in each measure."""
    right: list[str | None] = [None] * len(places)
    try:
        images = _images(pages, omr, parts, systems, places)
        _judge(client, images, places, read, bottoms, fifths, right, log)
    except Exception as e:  # these places keep Claude's reading
        log(f"Claude did not look at the disputed notes: {e}")
    return right


def _images(pages: list[Image.Image], omr: Path, parts: list[ET.Element], systems: list[list[int]],
            places: list[Place]) -> list[tuple]:
    """(first and last measure, staff, its places' indices, image) of each staff cut out."""
    visible = [shown(p) for p in parts]
    found, where = [], {}  # every system of the pages; measure -> (system, its place there)
    for n, xml in enumerate(sheets(omr)):
        width, d = int(PICTURE.search(xml).group(1)), int(INTERLINE.search(xml).group(1))
        found += [(n, width, d, system) for system in sheet_systems(xml)]
    if len(found) != len(systems):
        return []
    for s, measures in enumerate(systems):
        if len(found[s][3].stacks) == len(measures):
            where.update({k: (s, j) for j, k in enumerate(measures)})
    cuts: dict[tuple, list[int]] = defaultdict(list)  # (first, last measure, staff) -> the places there
    for n, place in enumerate(places):
        cuts[place.measure - (place.before is not None), place.measure, place.staff].append(n)
    images = []
    for (first, last, staff), numbers in cuts.items():
        staves = [p for p in range(len(parts)) if visible[p][last]]
        if first not in where or last not in where or where[first][0] != where[last][0] or staff - 1 not in staves:
            continue
        s, j = where[last]
        n, width, d, system = found[s]
        if len(staves) != len(system.staves) or len((lines := system.staves[staves.index(staff - 1)]).lines) < 2:
            continue
        images.append((first, last, staff, numbers,
                       _cut(pages[n], width, d, lines, system.stacks[where[first][1]][0], system.stacks[j][1])))
    return images


def _judge(client, images: list[tuple], places: list[Place], read: dict, bottoms: list[list[int]], fifths: list[list[int]],
           right: list[str | None], log) -> None:
    """Ask Claude about the images and put its answers in right."""
    cost, looked = 0.0, 0
    for at in range(0, len(images), AT_ONCE):
        content: list[dict] = [{"type": "text", "text": PROMPT}]
        for first, last, staff, numbers, image in images[at:at + AT_ONCE]:
            bottom, key = bottoms[staff - 1][last], fifths[staff - 1][last]
            names = " ".join(f"{'CDEFGAB'[(bottom + 2 * i) % 7]}{(bottom + 2 * i) // 7}" for i in range(5))
            signs = f"{abs(key)} {'sharp' if key > 0 else 'flat'}{'s' if abs(key) > 1 else ''}" if key else "none"
            marked = {id(ev): n + 1 for n in numbers for ev in places[n].events}
            measures = [_written(read[k][1][staff], marked) for k in range(first, last + 1)]
            text = f"Its lines: {names}. Key signature: {signs}. " + " | ".join(measures)
            for n in numbers:
                place = places[n]
                a, b = ("+".join(p) for p in (place.ours, place.theirs))
                if place.before is not None:
                    a, b = f"{a}, not tied to the note before the barline", f"{b}, tied to the note before the barline"
                a, b = (b, a) if n % 2 else (a, b)  # so that neither letter is always Claude's
                text += f"\nPlace {n + 1}: A reads {a}; B reads {b}."
            content += [claude.image_block(image, ZOOM), {"type": "text", "text": text}]
        got, spent, stop = claude.answer(client, [{"role": "user", "content": content}], SCHEMA, 16000, what="disputes")
        cost += spent
        if got is None:
            log(f"Claude did not look at the disputed notes ({stop}, ${spent:.3f})")
            break
        asked = {n for *_, numbers, _ in images[at:at + AT_ONCE] for n in numbers}
        looked += len(asked)
        for answer in got["places"]:
            n = answer["place"] - 1
            if n in asked and answer["right"] in ("A", "B"):
                right[n] = "theirs" if (answer["right"] == "A") == bool(n % 2) else "ours"
            elif n in asked and (seen := _seen(answer.get("pitches", ""), places[n])):
                right[n] = seen
    if looked:
        log(f"Claude looked enlarged at {looked} of {len(places)} place(s) where two readings differ "
            f"(${cost:.2f}): {sum(r == 'theirs' or isinstance(r, list) for r in right)} changed"
            + (f", {sum(isinstance(r, list) for r in right)} of them to what it saw where neither was right"
               if any(isinstance(r, list) for r in right) else ""))


def _seen(text: str, place: Place) -> list[str] | None:
    """The notes Claude saw where neither reading is right, where they can take the place of
    its own: as many notes, at a place of pitches (not a tie), and other than both."""
    text = text.replace(" ", "")
    if place.before is not None or not NOTES.fullmatch(text):
        return None
    seen = text.split("+")
    if len(set(seen)) != len(seen) or len(seen) != len(place.ours) or set(seen) in (set(place.ours), set(place.theirs)):
        return None
    return seen
