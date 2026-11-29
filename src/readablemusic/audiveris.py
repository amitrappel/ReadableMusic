"""Run Audiveris in batch mode, and read and write the files it makes: its project (.omr, a zip
of XML with a sheet for each page) and the compressed MusicXML (.mxl) it exports."""

import copy
import os
import re
import shutil
import subprocess
import tempfile
import xml.etree.ElementTree as ET
import zipfile
from fractions import Fraction
from pathlib import Path
from typing import NamedTuple

from PIL import Image

from .musicxml import TIME, attributes, clef_element, onsets, parse, place, running, several_staves, unparse

REPO_TOOLS = Path(__file__).resolve().parents[2] / "tools"
SECONDS_PER_PAGE = 180  # normally 25-50 s; Audiveris can hang on odd pages
# Left unset, Tesseract misses whole lines of lyrics: 24 syllables of 62 on Irish Blessing.
OCR_RESOLUTION = "org.audiveris.omr.text.tesseract.TesseractOrder.typicalImageResolution=300"
# A short last system, centred under the others (the one measure of אתה הצבת), is dropped
# as too short for a staff, and once kept, its indent starts a score of its own.
SHORT_STAVES = ("org.audiveris.omr.sheet.grid.LinesRetriever.minStaffLength=10",
                "org.audiveris.omr.sheet.ProcessingSwitches.indentations=false")
SHEET = re.compile(r"sheet#(\d+)/sheet#\1\.xml")  # a sheet's XML in the project
PICTURE = re.compile(r'<picture width="(\d+)" height="(\d+)"')  # in a sheet: the page's size in pixels
INTERLINE = re.compile(r'<interline [^>]*?main="(\d+)"')  # and its staff spacing
CONTAINER = ('<?xml version="1.0" encoding="UTF-8"?><container>'
             '<rootfiles><rootfile full-path="{}"/></rootfiles></container>')
SHAPE_OCTAVES = {"8VA": 1, "8VB": -1, "15MA": 2, "15MB": -2}
# The systems of a sheet, their measures and staves, and each staff's lines, header and part:
SYSTEM = re.compile(r"<system .*?</system>", re.S)
STACK = re.compile(r'<stack id="\d+" left="(\d+)" right="(\d+)"')
STAFF = re.compile(r'<staff id="(\d+)" left="(\d+)" right="(\d+)"')
LINES = re.compile(r"<lines>(.*?)</lines>", re.S)
LINE = re.compile(r"<line\b.*?</line>", re.S)
POINT = re.compile(r'<point x="(-?[\d.]+)" y="(-?[\d.]+)"')
HEADER = re.compile(r'<header start="(\d+)" stop="(\d+)"')
PART = re.compile(r'<part id="(\d+)"')


class AudiverisError(RuntimeError):
    pass


class Staff(NamedTuple):
    """A staff of a system of a sheet, in the sheet's pixels."""
    id: str
    part: str  # the id of the part of its system that it is in ("0" in none)
    left: int
    right: int
    lines: list[list[tuple[float, float]]]  # the points of each of its lines, top to bottom
    header: tuple[int, int] | None  # (start, stop) of its clef, key and time
    xml: str  # from the staff to the next staff of its system, or to the end of the system

    @property
    def ys(self) -> list[float]:
        return [y for line in self.lines for _, y in line]


class System(NamedTuple):
    """A system of a sheet: its XML, its staves top to bottom, and (left, right) of its measures."""
    xml: str
    staves: list[Staff]
    stacks: list[tuple[int, int]]


def sheet_systems(xml: str) -> list[System]:
    """The systems of a sheet of a project, in order: where Audiveris found the music on the page."""
    out = []
    for system in SYSTEM.findall(xml):
        parts = [(m.start(), m.group(1)) for m in PART.finditer(system)]
        starts = [m.start() for m in STAFF.finditer(system)]
        staves = []
        for at, end in zip(starts, starts[1:] + [len(system)]):
            chunk = system[at:end]
            staff_id, left, right = STAFF.match(chunk).groups()
            block, header = LINES.search(chunk), HEADER.search(chunk)
            lines = [[(float(x), float(y)) for x, y in POINT.findall(line)] for line in LINE.findall(block.group(1))] \
                if block else []
            staves.append(Staff(staff_id, max((p for p in parts if p[0] < at), default=(0, "0"))[1], int(left),
                                int(right), lines, (int(header[1]), int(header[2])) if header else None, chunk))
        out.append(System(system, staves, [(int(a), int(b)) for a, b in STACK.findall(system)]))
    return out


def find_executable() -> Path:
    if env := os.environ.get("READABLEMUSIC_AUDIVERIS"):
        return Path(env)
    local = REPO_TOOLS / "audiveris" / "Audiveris" / "Audiveris.exe"
    if local.exists():
        return local
    for name in ("audiveris", "Audiveris"):
        if found := shutil.which(name):
            return Path(found)
    linux = Path("/opt/audiveris/bin/Audiveris")
    if linux.exists():
        return linux
    raise AudiverisError("Audiveris not found; run scripts/fetch_tools.py or set READABLEMUSIC_AUDIVERIS")


def transcribe(image: Path, out_dir: Path) -> list[Path]:
    """Transcribe an image file (possibly multi-page) and return the exported .mxl files.

    The Audiveris project is kept next to them as <stem>.omr, for export().
    """
    with Image.open(image) as img:
        timeout = 60 + SECONDS_PER_PAGE * getattr(img, "n_frames", 1)
    options = [arg for option in (OCR_RESOLUTION, *SHORT_STAVES) for arg in ("-option", option)]
    return _run(["-transcribe", "-export", *options], image, out_dir, timeout, "audiveris.log")


def export(omr: Path, out_dir: Path) -> list[Path]:
    """Export the .mxl files again from a (possibly edited) Audiveris project."""
    return _run(["-export"], omr, out_dir, 120, "audiveris-export.log")


def _run(steps: list[str], source: Path, out_dir: Path, timeout: int, log_name: str) -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ)
    if "TESSDATA_PREFIX" not in env and (REPO_TOOLS / "tessdata").exists():
        env["TESSDATA_PREFIX"] = str(REPO_TOOLS / "tessdata")
    log = out_dir / log_name
    # The Windows launcher garbles non-ASCII arguments, so Audiveris works in a temporary
    # folder on an ASCII-named copy, and the results are moved back afterwards.
    with tempfile.TemporaryDirectory(prefix="audiveris-") as tmp:
        book = Path(tmp) / f"book{source.suffix}"
        shutil.copy(source, book)
        cmd = [str(find_executable()), "-batch", *steps, "-output", tmp, "--", str(book)]
        with log.open("w", encoding="utf-8") as f:
            try:
                result = subprocess.run(cmd, stdout=f, stderr=subprocess.STDOUT, env=env, timeout=timeout)
            except subprocess.TimeoutExpired:
                raise AudiverisError(f"Audiveris took longer than {timeout} s, see {log}")
        if source.suffix != ".omr" and (Path(tmp) / "book.omr").exists():
            shutil.move(Path(tmp) / "book.omr", out_dir / f"{source.stem}.omr")
        # A book with several movements is exported as book.mvt1.mxl, book.mvt2.mxl, ...
        exported = []
        for mxl in sorted(Path(tmp).glob("book*.mxl")):
            dest = out_dir / (source.stem + mxl.name[len("book"):])
            shutil.move(mxl, dest)
            exported.append(dest)
    if result.returncode != 0 or not exported:
        raise AudiverisError(f"Audiveris failed (exit {result.returncode}), see {log}")
    omr = source if source.suffix == ".omr" else out_dir / f"{source.stem}.omr"
    if len(exported) == 1 and omr.exists():
        header_clefs(exported[0], omr)
    return exported


def read_mxl(mxl: Path) -> tuple[str, str]:
    """The name and the text of the score in a compressed MusicXML file."""
    with zipfile.ZipFile(mxl) as z:
        name = next(n for n in z.namelist() if n.endswith(".xml") and not n.startswith("META-INF"))
        return name, z.read(name).decode("utf-8")


def write_mxl(mxl: Path, name: str, text: str) -> None:
    with zipfile.ZipFile(mxl, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr(name, text)
        z.writestr("META-INF/container.xml", CONTAINER.format(name))


def sheet_number(name: str) -> int | None:
    """The number of the sheet whose XML a project entry holds; None for other entries."""
    return int(m.group(1)) if (m := SHEET.fullmatch(name)) else None


def sheets(omr: Path) -> list[str]:
    """The XML of each sheet of a project, in order."""
    with zipfile.ZipFile(omr) as z:
        names = sorted((n for n in z.namelist() if sheet_number(n) is not None), key=sheet_number)
        return [z.read(n).decode("utf-8") for n in names]


def sheet(omr: Path, n: int) -> str:
    with zipfile.ZipFile(omr) as z:
        return z.read(f"sheet#{n}/sheet#{n}.xml").decode("utf-8")


def read_project(omr: Path) -> list[tuple[zipfile.ZipInfo, bytes]]:
    """Every entry of a project, to be changed and written back with write_project."""
    with zipfile.ZipFile(omr) as z:
        return [(info, z.read(info)) for info in z.infolist()]


def write_project(omr: Path, entries: list[tuple[zipfile.ZipInfo, bytes]]) -> None:
    tmp = omr.with_suffix(".tmp")
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
        for info, data in entries:
            z.writestr(info, data)
    shutil.move(tmp, omr)


def _system_clefs(omr: Path) -> list[list[tuple[str, int, int] | None]]:
    """For each system of the project, in order, the clef in each staff's header as (sign,
    line, octave change): treble where Audiveris found none, None for other clefs."""
    out = []
    for xml in sheets(omr):
        inters = {m.group(2): m.group(1) for m in re.finditer(r'<clef ([^>]*)id="(\d+)"', xml)}
        for system in sheet_systems(xml):
            clefs = []
            for staff in system.staves:
                found = re.search(r"<header[^>/]*>\s*<clef>(\d+)</clef>", staff.xml)
                if not found:
                    clefs.append(("G", 2, 0))  # how Audiveris reads a staff without a clef
                    continue
                attrs = inters.get(found.group(1), "")
                shape, pitch = re.search(r'shape="([A-Z_0-9]+)"', attrs), re.search(r'pitch="(-?\d+)"', attrs)
                sign = shape.group(1)[0] if shape else ""
                if sign not in "GFC" or not pitch or not shape.group(1).startswith(("G_CLEF", "F_CLEF", "C_CLEF")):
                    clefs.append(None)
                    continue
                octave = SHAPE_OCTAVES.get(shape.group(1).rsplit("_", 1)[-1], 0)
                clefs.append((sign, 3 - int(pitch.group(1)) // 2, octave))
            out.append(clefs)
    return out


def header_clefs(mxl: Path, omr: Path) -> int:
    """Write the clef at the start of each system as Audiveris read its notes. On a staff
    where it finds no clef it reads the notes as treble but writes no clef, so the clef
    before seems to go on (אתה הצבת, staff 4: E♭5 as G3 under the bass clef of staff 3).
    Only for parts of one staff each, one per staff of every system. Return the clefs written."""
    name, text = read_mxl(mxl)
    head, root = parse(text)
    parts = root.findall("part")
    systems = _system_clefs(omr)
    if several_staves(root) or any(len(clefs) != len(parts) for clefs in systems):
        return 0
    written = 0
    for j, part in enumerate(parts):
        s, now = -1, None
        for m in part.findall("measure"):
            mark = m.find("print")
            if s < 0 or (mark is not None and "yes" in (mark.get("new-system"), mark.get("new-page"))):
                s += 1
                if s < len(systems) and m.find("attributes/clef") is None and (read := systems[s][j]) \
                        and read != now and now is not None:
                    place(attributes(m), clef_element(*read))
                    written += 1
            for c in m.findall("attributes/clef"):
                now = (c.findtext("sign"), int(c.findtext("line") or 2), int(c.findtext("clef-octave-change") or 0))
    if written:
        write_mxl(mxl, name, unparse(head, root))
    return written


def complete_parts(mxl: Path) -> dict[str, list[str]]:
    """Write a whole rest in place of each measure Audiveris left out of a part, as every
    later step takes a measure by its place in the part: exporting a part's measure can fail
    on its own (All My Loving: "Error visiting Measure{#5P2}", 13 measures for 15). It takes
    the number, length, system and page breaks, key and time of the measure in the part with
    the most. A part whose numbers are not in that order, or that lacks its first measure,
    is left as it is. Return part id -> the measure numbers written."""
    name, text = read_mxl(mxl)
    head, root = parse(text)
    parts = root.findall("part")
    if not parts:
        return {}
    full = max(parts, key=lambda p: len(p.findall("measure")))
    reference = full.findall("measure")
    numbers = [m.get("number") for m in reference]
    if len(set(numbers)) != len(numbers):
        return {}
    lengths = [_length(m, d) or _bar(reference[:k + 1]) for k, (m, d) in
               enumerate(zip(reference, running(full, "divisions", 1)))]
    out = {}
    for part in parts:
        measures = part.findall("measure")
        have = [m.get("number") for m in measures]
        later = iter(numbers)  # each number of the part found after the one before it
        if len(measures) == len(reference) or not have or have[0] != numbers[0] or not all(n in later for n in have):
            continue
        divisions = dict(zip(have, running(part, "divisions", 1)))
        now, written = divisions[have[0]], []
        for k, number in enumerate(numbers):
            if number in divisions:
                now = divisions[number]
                continue
            at = next((list(part).index(m) for m in measures if numbers.index(m.get("number")) > k), len(part))
            part.insert(at, _rest_measure(reference[k], lengths[k], now))
            written.append(number)
        out[part.get("id")] = written
    if out:
        write_mxl(mxl, name, unparse(head, root))
    return out


def _length(measure: ET.Element, divisions: int) -> Fraction:
    """Quarters from the start of the measure to the end of its last note."""
    return Fraction(max((t + int(el.findtext("duration") or 0) for t, el in onsets(measure) if el.tag == "note"),
                        default=0), divisions)


def _bar(measures: list[ET.Element]) -> Fraction:
    """Quarters in a bar of the time signature in force in the last of measures (4/4 without one)."""
    time = next((m.find("attributes/time") for m in reversed(measures) if m.find("attributes/time") is not None), None)
    found = TIME.fullmatch(f"{time.findtext('beats')}/{time.findtext('beat-type')}") if time is not None else None
    return Fraction(4 * int(found.group(1)), int(found.group(2))) if found else Fraction(4)


def _rest_measure(like: ET.Element, quarters: Fraction, divisions: int) -> ET.Element:
    """A measure of a whole rest in place of like, with its breaks and its changes of key and time."""
    measure = ET.Element("measure", dict(like.attrib))
    measure.extend(copy.deepcopy(p) for p in like.findall("print"))
    for el in like.findall("attributes/key") + like.findall("attributes/time"):
        place(attributes(measure), copy.deepcopy(el))
    rest = ET.SubElement(measure, "note")
    ET.SubElement(rest, "rest", measure="yes")
    ET.SubElement(rest, "duration").text = str(round(quarters * divisions))
    ET.SubElement(rest, "voice").text = "1"
    return measure
