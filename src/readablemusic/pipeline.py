"""Scan to MusicXML, shared by the command line and the web worker."""

import json
import shutil
from collections.abc import Callable
from concurrent.futures import Future
from dataclasses import asdict, dataclass, field
from pathlib import Path

import music21 as m21
import pypdfium2 as pdfium
from PIL import Image

from . import audiveris, claude
from .chords import Chord, add_chords, text_chords
from .clefs import fix_clefs
from .engrave import line_breaks
from .fresh import poor, read_fresh
from .musicxml import begin_parts, inline_offsets
from .notation import beam, metronomes, open_endings
from .ocr import read_scan_text, repair_hebrew_credits
from .pages import (
    blank_outside_music,
    load_pages,
    music_band,
    save_tiff,
    staff_evidence,
    uploaded_interline,
    whiten,
)
from .pagetext import (
    CREDITS,
    Bounds,
    Item,
    add_directions,
    drop_repeated_text,
    measure_places,
    read_page_text,
    stacked_names,
    write_page_text,
)
from .parts import merge_parts, name_staves, number_pickup, standardize_names
from .pdf import fix_symbols, fix_text, has_text
from .progress import Step
from .reader import SYSTEM_COST, page_systems, read_again
from .staves import print_accidentals
from .structure import settle, start
from .tidy import clean_lyrics, drop_stray_lines, join_words, mark_words, tidy
from .vision import Reading, ask, correct

MIN_STAFF_SHARE = 0.1  # pages with less staff evidence than this share of the best page may hold no music
# Pixels between staff lines in an uploaded image: what Audiveris needs alone. Claude read two images of 4.4
# nearly without mistakes (Imagine, Poor Wayfaring Stranger), and one of 6 worse, so with it they do not count.
MIN_INTERLINE = 7
KEPT = "first page.json"  # Claude's first-page reading, kept by a run the check stopped for the next


@dataclass
class Book:
    """What a run knows of the pages of inputs, step by step."""

    inputs: list[Path]
    work: Path  # Audiveris's project, and what the run keeps for itself
    log: Callable
    pages: list[Image.Image]  # as loaded; then whitened, and only those Audiveris read
    first_page: Image.Image | None  # as printed, for Claude; sheet 1 of Audiveris's project
    support: list[int]  # the staff evidence of each page loaded
    interline: float
    kept: list[int]  # page of each of Audiveris's sheets
    counting: list[Future] | None  # Claude's count of each page's systems, staves and measures
    text_pdf: bool = False  # a PDF that holds its text as text
    items: list[Item] = field(default_factory=list)  # the text on the pages
    scanned: bool = True  # no credits in the PDF's text, so the text is read as on a scan
    points: list[float] = field(default_factory=list)  # PDF points per pixel of each page
    mxls: list[Path] = field(default_factory=list)  # Audiveris's reading, one file per score
    reading: Reading | None = None  # Claude's, of the first page
    too_poor: str = ""  # why Audiveris's reading of a scan cannot be Claude's draft
    rewritten: set = field(default_factory=set)  # (part, measure) indices Claude wrote
    chords: list[Chord] = field(default_factory=list)

    @property
    def omr(self) -> Path:
        return self.work / f"{self.inputs[0].stem}.omr"

    @property
    def every_page(self) -> bool:
        """Audiveris read every page: its sheet n is page n."""
        return len(self.pages) == len(self.support)

    def sheets(self) -> list[Image.Image]:
        return _sheets(self.inputs, self.kept)


class PoorImage(Exception):
    """The pages look too poor to read well. problems say why, for the person who uploaded
    them; cost is about what Claude's reading of them would cost, None where it does not run."""

    def __init__(self, problems: list[str], cost: float | None):
        super().__init__(problems, cost)
        self.problems, self.cost = problems, cost


def _read_text(source: Path, pages: list, interline: float, points: list[float]) -> list[Item]:
    bounds = []
    for page, k in zip(pages, points):
        band = music_band(page, interline)
        bounds.append(Bounds(band.top * k, band.first * k, band.last * k, band.bottom * k) if band else None)
    return read_page_text(source, bounds)


def _measures(mxl: Path) -> int:
    """How many measures the first part of a compressed MusicXML file has."""
    xml = audiveris.read_mxl(mxl)[1]
    return xml[:xml.find("</part>")].count("<measure ")


def _sheets(inputs: list[Path], kept: list[int]) -> list:
    """The pages Audiveris read, as loaded and before any text was whitened."""
    pages = load_pages(inputs)
    return [pages[k] for k in kept]


def _uploaded(inputs: list[Path]) -> list[list]:
    return [[path.name, path.stat().st_size] for path in inputs]


def _keep(work: Path, inputs: list[Path], reading: Reading) -> None:
    (work / KEPT).write_text(json.dumps({"inputs": _uploaded(inputs), "reading": asdict(reading)}), encoding="utf-8")


def _kept(work: Path, inputs: list[Path]) -> Reading | None:
    """The first-page reading that a run of the same inputs, stopped by the check, kept;
    it goes to this run only."""
    if not (path := work / KEPT).is_file():
        return None
    data = json.loads(path.read_text(encoding="utf-8"))
    path.unlink()
    if data["inputs"] != _uploaded(inputs):
        return None
    return Reading(**{key: tuple(v) if key in ("notes", "problems", "labels", "later", "later_labels") else v for key, v in data["reading"].items()})


def _problems(reading: Reading | None, why: str) -> list[str]:
    """What makes a scan too poor to read well, for the person who uploaded it: Audiveris's
    reading too poor to correct (why), or Claude's view of the page; [] if neither."""
    if not why and not (reading and reading.legibility == "poor"):
        return []
    problems = ["Audiveris, which recognises the music, could read little of it."] if why else []
    if reading and reading.legibility != "clear":
        problems += [p[0].upper() + p[1:] for p in reading.problems] or ["Claude could not read much of the page."]
    return problems


def transcribe(inputs: list[Path], out_dir: Path, log=print, check: bool = False, reuse: bool = False) -> list[Path]:
    """Recognise the pages in inputs and write one cleaned MusicXML per score Audiveris finds.
    With check, raise PoorImage instead where the pages look too poor to read well, before
    Claude reads them. Claude's answers are kept in out_dir/work/claude, for eval/replay.py;
    with reuse, an answer kept there for the very same request is used instead of asking
    again (a job the site restarts)."""
    claude.record(out_dir / "work" / "claude", reuse)
    try:
        return _transcribe(inputs, out_dir, log, check)
    finally:
        claude.record(None)


def _transcribe(inputs: list[Path], out_dir: Path, log, check: bool) -> list[Path]:
    """The steps of docs/design.md, "A conversion, step by step", by their numbers there."""
    if check and not claude.available() and (found := uploaded_interline(inputs)) and found < MIN_INTERLINE:  # 8
        raise PoorImage([f"The staff lines are only {found:.0f} pixels apart in the image, too few for the notes."],
                        None)
    book = _load(inputs, out_dir / "work", log)  # 1, and 5 begun
    _separate_text(book)  # 2
    _recognise(book)  # 3 to 5
    if book.text_pdf and book.every_page:
        _correct_from_pdf(book)  # 6
    _save_reading(book)
    _check_first_page(book, check)  # 7 and 8
    _read_systems(book)  # 9
    return _assemble(book, out_dir)  # 10 and 11; the caller engraves the PDF, 12


def _load(inputs: list[Path], work: Path, log) -> Book:
    """Load the pages, and start Claude counting their systems, staves and measures, which
    it does while Audiveris reads them. Pages without any staff lines stop here, before
    anything is paid for."""
    pages = load_pages(inputs)
    log(f"{len(pages)} page(s) loaded, first page {pages[0].width}x{pages[0].height}")
    support = [staff_evidence(page)[1] for page in pages]
    # All pages share one scale (see pages.py), so the best page's interline holds for all.
    interline = staff_evidence(pages[support.index(max(support))])[0]
    if interline is None:
        raise RuntimeError("No staff lines were found on the pages.")  # the web app shows it as it is
    counting = start(pages)
    work.mkdir(parents=True, exist_ok=True)
    return Book(inputs, work, log, pages, pages[0], support, interline, list(range(len(pages))), counting)


def _separate_text(book: Book) -> None:
    """Find the text on the pages, to set it apart from the music. PDFs from notation
    software carry it as text."""
    source, pages, log = book.inputs[0], book.pages, book.log
    book.text_pdf = len(book.inputs) == 1 and source.suffix.lower() == ".pdf" and has_text(source)
    if book.text_pdf:
        pdf = pdfium.PdfDocument(source)
        book.points = [pdf[n].get_width() / page.width for n, page in enumerate(pages)]
        book.items = _read_text(source, pages, book.interline, book.points)
    # A PDF can hold text that is no use here: music symbols, or none of the credits.
    book.scanned = not any(i.kind in CREDITS for i in book.items)
    if book.scanned:
        book.points = [1.0] * len(pages)
        # OCR just above a staff can read high notes as letters; whitening them would lose music.
        log(Step("Finding the words on the page", "Titles, credits and lyrics are set apart before the music is "
                 "recognised, so that they are not taken for notes."))
        book.items = [i for i in read_scan_text(pages, [music_band(page, book.interline) for page in pages])
                      if i.kind != "direction"]
    elif (repaired := repair_hebrew_credits(book.items, pages, book.points)):
        log(f"Restored letters missing from the PDF's text in {repaired} credit(s)")
    if book.items:
        log("Text on the page: " + "; ".join(f"{i.kind}: {i.text}" for i in book.items if i.kind in CREDITS))


def _recognise(book: Book) -> None:
    """Whiten the text and all but the music on the pages, and have Audiveris recognise
    them; then mend its reading where it lacks what Claude counted."""
    log, support = book.log, book.support

    def boxes(n: int, music: bool) -> list[tuple]:
        return [tuple(v / book.points[n] for v in i.box) for i in book.items
                if i.page == n and (i.kind == "music") == music]

    book.pages = [whiten(blank_outside_music(page, book.interline, keep=boxes(n, True)), boxes(n, False))
                  for n, page in enumerate(book.pages)]
    log(Step(f"Recognising the music of {len(book.pages)} page{'s' if len(book.pages) > 1 else ''}",
             "Audiveris finds the staves, notes, rests and lyrics: the reading that the next steps check and "
             "correct. It takes about a minute a page."))
    tif = book.work / f"{book.inputs[0].stem}.tif"
    try:
        book.mxls = audiveris.transcribe(save_tiff(book.pages, tif), book.work)
    except audiveris.AudiverisError:
        # Audiveris fails the whole book on a page without staves (e.g. lyrics only).
        # Noisy music pages can look just as empty, so drop such pages only on failure.
        kept = [k for k, s in enumerate(support) if s >= MIN_STAFF_SHARE * max(support)]
        music = [book.pages[k] for k in kept]
        if len(music) == len(book.pages):
            raise
        log(f"Audiveris failed; retrying without {len(book.pages) - len(music)} page(s) that look staff-less")
        log(Step("Recognising the music again", "Audiveris failed on the whole book, as it does where a page has no "
                 "staves, so the pages that look as if they hold none are left out."))
        book.mxls = audiveris.transcribe(save_tiff(music, tif), book.work)
        book.pages, book.kept = music, kept
        if support[0] < MIN_STAFF_SHARE * max(support):
            book.first_page = None  # Audiveris's first sheet is another page
    # A staff or barline Audiveris missed is mended in its reading, where a change to the page helps.
    book.mxls = settle(book.counting, book.mxls, book.omr, book.pages, book.kept, book.interline, log)


def _correct_from_pdf(book: Book) -> None:
    """Take the real lyrics, words, accidentals, ties and slurs from the PDF's text and
    drawing; sheet n must be page n."""
    log, omr, source = book.log, book.omr, book.inputs[0]
    fixed, added = fix_text(omr, source)
    accidentals, ties, slurs, not_slurs = fix_symbols(omr, source)
    if not (fixed or added or accidentals or ties or slurs or not_slurs):
        return
    log(Step("Taking the words and accidentals from the PDF", "This PDF holds its words and symbols as such, "
             "which are surer than recognition's reading of them."))
    try:
        book.mxls = audiveris.export(omr, book.work)
        log(f"Corrected {fixed} lyric syllable(s) or word(s) from the PDF text")
        if added:
            log(f"Added {added} lyric syllable(s) from the PDF text that recognition missed")
        log(f"Corrected {accidentals} accidental(s) and added {ties} tie(s) from the PDF drawing")
        if slurs or not_slurs:
            log(f"Added {slurs} slur(s) from the PDF drawing and removed {not_slurs} mark(s) read as slurs")
    except audiveris.AudiverisError as e:
        log(f"Keeping Audiveris's first reading; re-export failed: {e}")


def _save_reading(book: Book) -> None:
    """Keep a copy of Audiveris's reading, which the steps below change in place, for
    eval/replay.py to start again from; then write as rests the measures it left out of a part."""
    shutil.copy(book.mxls[0], book.mxls[0].with_name(f"{book.mxls[0].stem} - audiveris.mxl"))
    for mxl in book.mxls:
        for part, numbers in audiveris.complete_parts(mxl).items():
            book.log(f"Audiveris left out measure(s) {', '.join(numbers)} of part {part}: written as rests")


def _check_first_page(book: Book, check: bool) -> None:
    """Claude checks the first system's clefs, key and time, and reads credits better than
    OCR. A scan's reading is corrected now, before Claude reads its systems; with check,
    PoorImage stops the run where the scan looks too poor to read well."""
    log, work, inputs = book.log, book.work, book.inputs
    book.reading = reading = _kept(work, inputs) or (ask(book.first_page, book.omr, log) if book.first_page else None)
    if reading and reading.legibility != "clear":
        log(f"Claude can read the page {reading.legibility}: {'; '.join(reading.problems) or 'no reason given'}")
    if not book.scanned:
        return  # a notation program's PDF is corrected as written, in _assemble
    if reading and (changed := correct(book.mxls[0], reading, scan=True)):
        log(f"Read again as Claude saw the first system: {changed}")
    book.too_poor = poor(book.mxls[0], book.omr)
    if check and (problems := _problems(reading, book.too_poor)):
        if reading:
            _keep(work, inputs, reading)
        raise PoorImage(problems, SYSTEM_COST * len(page_systems(book.omr)) if claude.available() else None)
    if reading and (reading.credits or reading.notes or reading.verses):
        # OCR takes a footnote close to the music for lyrics, and keeps only the rest of it;
        # lines of verse above the first system it takes for footnotes.
        notes = ("note", "rights") if reading.notes or reading.verses else ()
        replaced = (CREDITS if reading.credits else ()) + notes
        book.items = [i for i in book.items if i.kind not in replaced] + reading.items(0)


def _read_systems(book: Book) -> None:
    """On a scan Claude reads each system again, with Audiveris's reading as its draft, and
    its chord symbols; a notation program prints them as text. Claude's pitches are as
    printed, so the notes are read under the right clef and key before, not after. Where
    Audiveris's reading is too poor to be a draft, Claude reads the systems itself. On a
    notation program's PDF it reads only the systems with measures that do not add up,
    for at most reader.CAP dollars, and those measures take its notes in Audiveris's octaves."""
    log, mxl, omr, verses = book.log, book.mxls[0], book.omr, bool(book.reading and book.reading.verses)
    if not book.scanned:
        if book.every_page:
            book.chords = text_chords(book.inputs[0], omr, _measures(mxl))
        book.rewritten, _ = read_again(mxl, omr, book.sheets, log, verses=verses, printed=True)
    elif claude.available() and book.too_poor:
        log(f"Claude reads the systems itself, as Audiveris's reading is too poor to correct ({book.too_poor})")
        book.rewritten, book.chords = read_fresh(mxl, omr, book.sheets, log)
    else:
        book.rewritten, book.chords = read_again(mxl, omr, book.sheets, log, verses=verses)


def _assemble(book: Book, out_dir: Path) -> list[Path]:
    """Join the staves of each system into one part for each voice, tidy the lyrics and the
    words above the staves, and write one MusicXML file for each score."""
    log, scanned, reading, items = book.log, book.scanned, book.reading, book.items
    whole = scanned and bool(book.rewritten)  # every system read by Claude, its slurs and pitches its own
    stacked = stacked_names(book.inputs[0]) if book.text_pdf else {}
    log(Step("Putting the score together", "The staves of each system are joined into one part for each voice, "
             "and the lyrics and the words above the staves are tidied."))
    results = []
    for n, mxl in enumerate(book.mxls):
        raw = m21.converter.parse(mxl)
        if n == 0:
            beam(raw, book.rewritten)
            if scanned:  # on a notation program's PDF the words are Audiveris's
                mark_words(raw, book.rewritten)
                if reading and not book.too_poor:  # else Claude named the staves of every system
                    stacked = name_staves(raw, reading.labels)
                    stacked.update(name_staves(raw, reading.later_labels, hidden=True) if reading.later_labels else {})
        # Only the first score is known to start on the first page.
        places = measure_places(raw, book.interline) if n == 0 and book.every_page else []
        # Slurs and hairpins: Claude's on a scan it read whole, Audiveris's on a notation program's PDF.
        score = merge_parts(drop_stray_lines(raw), slurs=(n == 0 and whole) or not scanned)
        if (clefs := fix_clefs(score, move=not whole)):
            log(f"{'Gave' if whole else 'Reread'} {clefs} stretch(es) of music the clef of the rest of their part")
        footnotes = standardize_names(score, stacked)
        score = drop_repeated_text(tidy(clean_lyrics(score)), items)
        if (words := join_words(score)):
            log(f"Hyphenated {words} word(s) as elsewhere in the song")
        if (directions := add_directions(score, items, places, book.points)):
            log(f"Printed {directions} direction(s) from above the staves")
        if n == 0 and (added := add_chords(score, book.chords)):
            log(f"Printed {added} chord symbol(s)")
        number_pickup(score)  # after the directions, which are placed by Audiveris's numbers
        dest = out_dir / mxl.with_suffix(".musicxml").name
        score.write("musicxml", dest, makeNotation=False)  # Audiveris output is already notated
        open_endings(dest)  # Claude's, or Audiveris's kept by merge_parts
        metronomes(dest)
        write_page_text(dest, items if n == 0 else [], footnotes)
        if n == 0 and reading and not scanned and (changed := correct(dest, reading)):
            log(f"Read again as Claude saw the first system: {changed}")
        xml = inline_offsets(begin_parts(dest.read_text(encoding="utf-8")))
        dest.write_text(line_breaks(print_accidentals(xml)), encoding="utf-8")
        log(f"Wrote {dest} ({len(score.parts)} parts)")
        results.append(dest)
    return results
