"""Ask Claude what the first page of a score shows: each staff's clef on the first system,
the key and time signatures, the credits and the footnotes, and how well it can be read.

Recognition can misread a handwritten clef, miss a key or time signature, or drop the small
8 under a tenor's treble clef, and each such mistake spoils every note of a part. Claude
sees the page and, enlarged, the start of the first system; where it disagrees with the
recognised score, the score is read again under what it saw (reread.py). On 18 samples it
found 3 such mistakes and made none of its own; on the whole page alone it miscounted a key.
On a scan its clefs go to every system (system_clefs).

Runs only when ANTHROPIC_API_KEY is set (`uv run --env-file .env ...`), at about 5 cents a
score. Any failure leaves the recognised score as it is.
"""

import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path

from PIL import Image

from . import claude
from .audiveris import INTERLINE, PICTURE, read_mxl, sheet, sheet_systems, write_mxl
from .musicxml import CLEFS, TIME, parse, several_staves, shown, systems_of
from .pagetext import Item
from .progress import Step
from .reread import reread

HEADER_ROOM = 14  # interlines after the staff start that hold a clef, 7 accidentals and a time
MARGIN = 5  # interlines above and below the first system's staves
HEADER_MIN = 0.03  # share of the page above the first system that is enlarged for the credits
EDITOR = re.compile(r"\W*(edited|edition|editor|ed\.)", re.I)
CREDIT_KINDS = ("title", "subtitle", "composer", "lyricist", "arranger")
LEGIBILITY = ("clear", "partly", "poor")

PROMPT = f"""This is the first page of an a cappella choir score.
Look at the first system of music on the page (the first group of staves sung together).
The second image enlarges the start of that system; read the clefs, key and time there.
Two more images, where there are, enlarge the left and the right of the top of the page.
Report what is printed there, not what convention would suggest:
- For each staff of that system, top to bottom: the part label printed at its left ("" if none),
  and its clef. "treble-8" is a treble clef with a small 8 below it; a treble clef without
  the 8 is "treble", even for a tenor part. Use "other" for any other clef or none.
- The key signature at the start: positive for sharps, negative for flats, 0 for none.
- The time signature at the start as "beats/beat-type" (common time C is "4/4", cut time is
  "2/2"), or "" if none is printed.
- The credits printed on the page: title, subtitle, composer (music), lyricist (words),
  arranger, as written on the page and without their labels ("" if absent). {claude.CURSIVE}
- Any other text printed on the page outside the music, such as footnotes, sources and
  copyright lines, each paragraph as written. Leave out page numbers, part names and the
  text within the music (lyrics, chord symbols, tempo and other directions).
- Whether the words to be sung are printed above the systems as lines of verse, one line
  for each verse, as some hymn sheets print them, instead of syllable by syllable under the
  notes: true or false.
- How well the notes, rests and lyrics of the whole page can be read in this image:
  "clear" if all of them for sure, "partly" if some not for sure, "poor" if many not. And
  what in the image itself makes it hard, if anything, a few words each: blur, too few
  pixels, part of the page cut off (such as the part names at the left), shadow or uneven
  light, a steep angle, a fold or curl. Leave out what a better image would not change,
  such as handwriting."""

# A staff the first system hides (a solo that enters later, voices over a piano's opening) has
# its clef read where it first shows on the page, in a request of its own (step 19): the
# first page's request, and its kept answers, stay as they are.
STAVES_PROMPT = """The image shows, enlarged, the start of one system of an a cappella choir score: the
labels and clefs of its staves. For each staff, top to bottom: the part label printed at its
left ("" if none), and its clef. "treble-8" is a treble clef with a small 8 below it; a treble
clef without the 8 is "treble", even for a tenor part. Use "other" for any other clef or
none."""

SCHEMA = {
    "type": "object",
    "properties": {
        "staves": {"type": "array", "items": {
            "type": "object",
            "properties": {"label": {"type": "string"},
                           "clef": {"type": "string", "enum": [*CLEFS, "other"]}},
            "required": ["label", "clef"], "additionalProperties": False}},
        "fifths": {"type": "integer"},
        "time": {"type": "string"},
        **{kind: {"type": "string"} for kind in CREDIT_KINDS},
        "notes": {"type": "array", "items": {"type": "string"}},
        "verses": {"type": "boolean"},
        "legibility": {"type": "string", "enum": list(LEGIBILITY)},
        "problems": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["staves", "fifths", "time", *CREDIT_KINDS, "notes", "verses", "legibility", "problems"],
    "additionalProperties": False,
}
STAVES_SCHEMA = {"type": "object", "properties": {"staves": SCHEMA["properties"]["staves"]},
                 "required": ["staves"], "additionalProperties": False}


@dataclass
class Reading:
    clefs: list[str]  # of the first system's staves, top to bottom
    fifths: int
    time: str  # "3/8", or "" if none is printed
    credits: dict[str, str]  # kind -> text, for the kinds printed
    notes: tuple[str, ...] = ()  # footnotes, sources, copyright
    legibility: str = "clear"  # of the whole page, one of LEGIBILITY
    problems: tuple[str, ...] = ()  # what in the image makes it hard to read
    verses: bool = False  # the words are printed above the systems as lines of verse
    labels: tuple[str, ...] = ()  # printed beside the first system's staves, top to bottom ("" if none)
    later: tuple[str, ...] = ()  # the clefs of the page's first system with more staves, where there is one
    later_labels: tuple[str, ...] = ()  # and its labels

    def items(self, page: int) -> list[Item]:
        # An editor is no arranger, and what the page says of them is printed as it is.
        credits = {"creator" if kind == "arranger" and EDITOR.match(text) else kind: text for kind, text in self.credits.items()}
        return [Item(kind, text, page, (0, 0, 0, 0), 0) for kind, text in credits.items()] + \
            [Item("note", text, page, (0, 0, 0, 0), 0) for text in self.notes]


def fuller(xml: str) -> int | None:
    """The first system of an Audiveris sheet with more staves than its first, if any."""
    counts = [len(system.staves) for system in sheet_systems(xml)]
    return next((n for n, count in enumerate(counts) if counts and count > counts[0]), None)


def system_start(xml: str, index: int = 0) -> tuple[int, tuple[int, int, int, int]] | None:
    """(picture width, box from the page's left edge to just after the clefs, keys and times
    of a system, the first by default) in the pixels of an Audiveris sheet, or None without
    one."""
    picture, interline, systems = PICTURE.search(xml), INTERLINE.search(xml), sheet_systems(xml)
    if not picture or not interline or len(systems) <= index:
        return None
    width, height, d = int(picture.group(1)), int(picture.group(2)), int(interline.group(1))
    staves = systems[index].staves
    ys = [y for staff in staves for y in staff.ys]
    lefts = [staff.left for staff in staves]
    if not ys or not lefts:
        return None
    # Where recognition missed the key or time, its header ends too soon.
    stops = [staff.header[1] for staff in staves if staff.header]
    right = max(stops + [min(lefts) + HEADER_ROOM * d]) + 2 * d
    return width, (0, max(0, int(min(ys) - MARGIN * d)), min(width, right), min(height, int(max(ys) + MARGIN * d)))


def ask(page: Image.Image, omr: Path, log=print) -> Reading | None:
    """Claude's reading of page, which Audiveris recognised as the first sheet of omr."""
    if not claude.available():
        return None
    log(Step("Claude is checking the first page", "Recognition often misreads the clefs, key and time signature, "
             "and the title and credits, which the first page shows."))
    try:
        start = system_start(sheet(omr, 1))
        if not start:
            return None
        width, box = start
        page = page.convert("L")
        k = page.width / width
        crop = page.crop(tuple(round(v * k) for v in box))
        images = [claude.image_block(page), claude.image_block(crop)]
        if (top := round(box[1] * k)) > HEADER_MIN * page.height:  # titles and credits, often small
            images += [claude.image_block(page.crop((round(a * page.width), 0, round(b * page.width), top)))
                       for a, b in ((0, 0.6), (0.4, 1))]
        got, cost, stop = claude.answer(claude.client(180.0),
                                        [{"role": "user", "content": [*images, {"type": "text", "text": PROMPT}]}],
                                        SCHEMA, 16000, what="first page")
        if got is None:
            log(f"Claude did not read the page ({stop})")
            return None
        log(f"Claude read the first page (${cost:.3f})")
        later, later_labels = _later_staves(page, omr, log)
        return Reading([s["clef"] for s in got["staves"]], got["fifths"], got["time"],
                       {kind: got[kind].strip() for kind in CREDIT_KINDS if got[kind].strip()},
                       tuple(" ".join(n.split()) for n in got["notes"] if n.strip()),
                       got["legibility"], tuple(p.strip() for p in got["problems"] if p.strip()), got["verses"],
                       tuple(s["label"].strip() for s in got["staves"]), later, later_labels)
    except Exception as e:  # the score is complete without this step
        log(f"Could not ask Claude about the first page: {e}")
        return None


def _later_staves(page: Image.Image, omr: Path, log) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """The clefs and labels of the first page's first system with more staves than its first
    (Somethin' Stupid: two voices under a piano's opening); none where there is none."""
    try:
        xml = sheet(omr, 1)
        if (index := fuller(xml)) is None or not (start := system_start(xml, index)):
            return (), ()
        width, box = start
        crop = page.crop(tuple(round(v * page.width / width) for v in box))
        got, cost, stop = claude.answer(claude.client(180.0), [{"role": "user", "content": [
            claude.image_block(crop), {"type": "text", "text": STAVES_PROMPT}]}], STAVES_SCHEMA, 4000, what="later staves")
        if got is None:
            return (), ()
        log(f"Claude read the clefs of system {index + 1}, which shows staves the first hides (${cost:.3f})")
        return tuple(s["clef"] for s in got["staves"]), tuple(s["label"].strip() for s in got["staves"])
    except Exception as e:  # the first system's clefs still stand
        log(f"Could not ask Claude about the staves of a later system: {e}")
        return (), ()


def _clef_name(clef: ET.Element) -> str:
    sign = (clef.findtext("sign"), int(clef.findtext("line") or 0), int(clef.findtext("clef-octave-change") or 0))
    return next((name for name, c in CLEFS.items() if c == sign), "other")


def system_clefs(root: ET.Element, *seen: list[str]) -> dict[str, str]:
    """For a scan, whose staves keep their clefs: part id -> the clef seen on a system's staff
    that the part is, by its place among the staves shown, in every system that shows as many
    staves; for the parts read in any other clef. seen: the clefs of the first system, and of
    the first with more staves, where Claude read one. Audiveris misreads the 8 under a
    tenor's clef differently from system to system (האדון הרופא: two C clefs, an 8 above), and
    starts a part of its own where it misreads a staff's name."""
    parts = root.findall("part")
    if several_staves(root):
        return {}
    printed = [shown(p) for p in parts]
    found: dict[str, set[str]] = {}
    for measures in systems_of(root):
        here = [p for p, s in zip(parts, printed) if s[measures[0]]]
        if (clefs := next((c for c in seen if len(c) == len(here)), None)) is not None:
            for part, clef in zip(here, clefs):
                found.setdefault(part.get("id"), set()).add(clef)
    out = {}
    for part in parts:
        clefs = found.get(part.get("id"), set())
        if len(clefs) == 1 and (clef := clefs.pop()) in CLEFS and {_clef_name(c) for c in part.iter("clef")} != {clef}:
            out[part.get("id")] = clef
    return out


def corrections(xml: str, reading: Reading, scan: bool = False) -> tuple[dict[str, str], int | None, str | None]:
    """(part id -> clef, fifths, time) where the reading differs from the score: the clefs
    when the staves of the score's first measure match the first system's one for one (on a
    scan, system_clefs), the key and time only when the score does not change them later.
    On a scan the key also where parts change it apart from each other, which is a misreading
    (האדון הרופא: the tenor's flats missed on one system, the bass's on two)."""
    _, root = parse(xml)
    staves = []  # (part id, or None for a part on several staves; its clef)
    for part in root.iter("part"):
        first = part.find("measure")
        found = first.findall("attributes/clef") if first is not None else []
        staves += [(None if several_staves(part) else part.get("id"), _clef_name(c)) for c in found] \
            or [(part.get("id"), "treble")]
    # The first system's clefs, or the first with more staves where the first hides some.
    seen = next((s for clefs in (reading.clefs, reading.later)
                 for s in (list(clefs), [c for c in clefs if c != "other"])  # percussion staves are dropped
                 if len(s) == len(staves)), [])
    clefs = {part: clef for (part, ours), clef in zip(staves, seen) if part and clef in CLEFS and clef != ours}
    if scan:
        later = [list(reading.later)] if reading.later else []
        clefs = system_clefs(root, list(reading.clefs), *later) or \
            system_clefs(root, *([c for c in s if c != "other"] for s in [reading.clefs, *later]))
    keys = [int(k.findtext("fifths")) for k in root.iter("key") if k.findtext("fifths")]
    times = [f"{t.findtext('beats')}/{t.findtext('beat-type')}" for t in root.iter("time")]
    fifths = reading.fifths if (reading.fifths != (keys[0] if keys else 0) and len(set(keys)) <= 1
                                and -7 <= reading.fifths <= 7) else None
    changes = [_key_changes(part) for part in root.findall("part")]
    if scan and changes and -7 <= reading.fifths <= 7 and set(keys) - {reading.fifths} and not set.intersection(*changes):
        fifths = reading.fifths
    time = reading.time if (TIME.fullmatch(reading.time) and reading.time != (times[0] if times else "")
                            and len(set(times)) <= 1) else None
    return clefs, fifths, time


def _key_changes(part: ET.Element) -> set[tuple[int, str]]:
    """(measure index, fifths) of each key that differs from the one in force before it in
    the part: Audiveris writes the key again at the start of some systems, which changes
    nothing (All My Loving: four sharps again in every part at measure 7)."""
    out, now = set(), None
    for k, m in enumerate(part.findall("measure")):
        if (fifths := m.findtext("attributes/key/fifths")) is not None:
            if k and fifths != now:
                out.add((k, fifths))
            now = fifths
    return out


def correct(musicxml: Path, reading: Reading, scan: bool = False) -> str:
    """Read the score (MusicXML, or Audiveris's compressed .mxl) again where Claude saw other
    clefs, key or time; say what changed."""
    name = None
    if musicxml.suffix == ".mxl":
        name, xml = read_mxl(musicxml)
    else:
        xml = musicxml.read_text(encoding="utf-8")
    clefs, fifths, time = corrections(xml, reading, scan)
    if not (clefs or fifths is not None or time):
        return ""
    if name:
        write_mxl(musicxml, name, reread(xml, clefs, fifths, time))
    else:
        musicxml.write_text(reread(xml, clefs, fifths, time), encoding="utf-8")
    done = [f"part {part} in {clef}" for part, clef in clefs.items()]
    done += [f"key {fifths:+d}"] if fifths is not None else []
    done += [f"time {time}"] if time else []
    return ", ".join(done)
