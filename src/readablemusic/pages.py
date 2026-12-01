"""The pages: the input files (PDFs and images) as grayscale page images scaled for
Audiveris, the spacing of their staff lines ("interline"), and the margins outside the
music, which are whitened before recognition."""

import statistics
from collections.abc import Iterator, Sequence
from pathlib import Path
from typing import NamedTuple

import numpy as np
import pypdfium2 as pdfium
import pypdfium2.raw as pdfium_c
from PIL import Image, ImageOps

# Audiveris works best with about 20-30 px between staff lines (docs/history.md, phase 0).
TARGET_INTERLINE = 24
PROBE_DPI = 200
MIN_DPI, MAX_DPI = 150, 800
MIN_SCALE, MAX_SCALE = 0.5, 3.0
MAX_PIXELS = 19_000_000  # Audiveris rejects pages above 20 megapixels
MAX_RENDER_PIXELS = 100_000_000  # above A4 at MAX_DPI; a PDF can declare any page size
MARGIN_GAP = 3.0  # empty interlines that separate the music from titles and footers
MAX_ABOVE = 6.0  # interlines above the first staff line for chord names, tempo marks, ...
MAX_BELOW = 10.0  # interlines below the last staff line for low notes and several verses
MIN_MATCHES_SHARE = 0.2  # staff matches needed, as a share of the sampled columns
FIRM_FROM = 2.0  # a picture enlarged this many times or more has its thin lines firmed
PICTURE_SHARE = 0.2  # share of a PDF page that a picture covers where the page is one
INK = 40  # darkness, of 255, from which a pixel of an enlarged picture is ink
HALO = 0.15  # interlines of fainter ink on either side of a line, which go with it
WIDE = 2.0  # interlines from which ink along a row is a line: noteheads, dots and letters are narrower
TALL = 3.1  # and down a column: stems 3.2 and more with their heads, barlines 4; accidentals are 3 at most
THIN = 0.45  # interlines: a run of ink across a line up to this long is the line
CHUNK = 256  # columns firmed at a time, which keeps the arrays small


# Loading

def page_count(path: Path) -> int:
    if path.suffix.lower() == ".pdf":
        return len(pdfium.PdfDocument(path))
    with Image.open(path) as img:
        return getattr(img, "n_frames", 1)


def _render(page: pdfium.PdfPage, dpi: float) -> Image.Image:
    width, height = page.get_size()
    scale = min(dpi / 72, (MAX_RENDER_PIXELS / (width * height)) ** 0.5)
    return page.render(scale=scale, grayscale=True).to_pil().convert("L")


def _load_pdf(path: Path) -> list[Image.Image]:
    pdf = pdfium.PdfDocument(path)
    dpi = _pdf_dpi(pdf)
    pages = []
    for i in range(len(pdf)):
        page = _render(pdf[i], dpi)
        if (native := _picture_dpi(pdf[i])) and dpi >= FIRM_FROM * native:
            page = firm_lines(page, TARGET_INTERLINE)
        pages.append(page)
    return pages


def _picture_dpi(page: pdfium.PdfPage) -> float | None:
    """The resolution of the picture a PDF page holds its music in (a scan, or a screenshot
    pasted into a document), None where no picture covers a good part of the page."""
    width, height = page.get_size()
    dpi, largest = None, PICTURE_SHARE * width * height
    for obj in page.get_objects(filter=[pdfium_c.FPDF_PAGEOBJ_IMAGE]):
        left, bottom, right, top = obj.get_bounds()
        if (right - left) * (top - bottom) > largest:
            dpi, largest = obj.get_metadata().horizontal_dpi, (right - left) * (top - bottom)
    return dpi or None


def _pdf_dpi(pdf: pdfium.PdfDocument) -> int:
    """Choose one DPI for the whole PDF from the interline of its first few pages."""
    found = []
    for i in range(min(len(pdf), 3)):
        probe = _render(pdf[i], PROBE_DPI)
        if (interline := estimate_interline(probe)) is not None:
            found.append(interline)
    if not found:
        return 300
    dpi = PROBE_DPI * TARGET_INTERLINE / statistics.median(found)
    return round(min(max(dpi, MIN_DPI), MAX_DPI))


def load_pages(inputs: list[Path]) -> list[Image.Image]:
    """Load all pages of all inputs, in order, as grayscale images with the target interline."""
    pages: list[Image.Image] = []
    images: list[Image.Image] = []
    for path in inputs:
        if path.suffix.lower() == ".pdf":
            pages.extend(_load_pdf(path))
        else:
            loaded = _load_image(path)
            images.extend(loaded)
            pages.extend(loaded)
    if images:
        interline = image_interline(images)
        k = min(max(TARGET_INTERLINE / interline, MIN_SCALE), MAX_SCALE) if interline else 1.0
        scaled = {id(img): firm_lines(_resize(img, k), interline * k) if k >= FIRM_FROM else _resize(img, k)
                  for img in images}
        pages = [scaled.get(id(p), p) for p in pages]
    return [_resize(p, min(1.0, (MAX_PIXELS / (p.width * p.height)) ** 0.5)) for p in pages]


def image_interline(images: list[Image.Image]) -> float | None:
    """The interline of scanned or photographed pages, None without staves: one for all, from
    the page with the most staff evidence, as a mostly empty page gives an unreliable estimate."""
    interline, support = max(map(staff_evidence, images), key=lambda e: e[1])
    return interline if support else None


def uploaded_interline(inputs: list[Path]) -> float | None:
    """The interline of the images among inputs at their own size, before load_pages scales
    them; None without images or staves."""
    images = [img for path in inputs if path.suffix.lower() != ".pdf" for img in _load_image(path)]
    return image_interline(images) if images else None


def _resize(img: Image.Image, k: float) -> Image.Image:
    if abs(k - 1) < 0.01:
        return img
    return img.resize((round(img.width * k), round(img.height * k)), Image.LANCZOS)


def firm_lines(img: Image.Image, interline: float) -> Image.Image:
    """An enlarged picture smears a thin line that fell between two rows of its pixels over
    both, pale, and twice as thick as the others once Audiveris turns it black, which it then
    does not take for a staff line: with one line short, a whole system was lost (Agni
    Parthene, a 102 DPI screenshot). Each short run of ink across a line becomes a black run
    that holds as much ink, centred where it was, so that every line is as thick as its ink,
    with the fainter ink around it (a pale band left beside a line becomes a stub that
    Audiveris reads as a tenuto). The lines along the rows (staff lines, ledger lines, ties)
    are firmed first, then those down the columns (barlines, stems): next to black staff
    lines, Audiveris broke pale barlines into dashes and lost them."""
    a = _firm_lines(np.asarray(img.convert("L")), interline, WIDE)
    return Image.fromarray(_firm_lines(a.T, interline, TALL).T)


def _firm_lines(a: np.ndarray, interline: float, line: float) -> np.ndarray:
    """a with its lines along the rows firmed. Only lines are, runs down a column all of
    whose ink goes on along its row for line interlines: a dot that fell between two
    columns would lose half its height, a stem half its length, and a stem or a notehead on
    a line would be cut by it. The fainter ink goes with a line only up to the next ink,
    which keeps a dot apart from the line under it: joined, Audiveris reads no dot."""
    ink = a < 255 - INK
    wide = np.zeros_like(ink)
    for y in range(0, a.shape[0], CHUNK):
        flat = _rows(ink[y:y + CHUNK], False)
        starts, ends = _runs(flat)
        long = ends - starts >= line * interline
        wide[y:y + CHUNK] = _cover(starts[long], ends[long], flat.size).reshape(-1, a.shape[1] + 1)[:, :-1]
    out = a.copy()
    for x in range(0, a.shape[1], CHUNK):
        out[:, x:x + CHUNK] = _firm(a[:, x:x + CHUNK], wide[:, x:x + CHUNK], THIN * interline,
                                    round(HALO * interline))
    return out


def _rows(a: np.ndarray, end) -> np.ndarray:
    """The rows of a, each followed by end, as one flat array: no run crosses from a row to the next."""
    out = np.full((a.shape[0], a.shape[1] + 1), end, dtype=a.dtype)
    out[:, :-1] = a
    return out.ravel()


def _runs(flat: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Where each run of True values in flat starts, and where it ends (one past its last)."""
    edges = np.diff(flat.astype(np.int8), prepend=0, append=0)
    return np.flatnonzero(edges == 1), np.flatnonzero(edges == -1)


def _firm(a: np.ndarray, wide: np.ndarray, longest: float, halo: int) -> np.ndarray:
    """a with the short runs of ink down each column that are all wide firmed."""
    h, w = a.shape
    flat = _rows(255.0 - a.T, 0.0)  # the darkness of the columns, as rows
    starts, ends = _runs(flat > INK)
    narrow = np.concatenate(([0], np.cumsum(~_rows(wide.T, True))))
    lines = (ends - starts <= longest) & (narrow[ends] == narrow[starts])
    # With the fainter ink around them, up to the next ink and within their column.
    column = starts // (h + 1) * (h + 1)
    before, after = np.concatenate(([0], ends))[:-1], np.concatenate((starts, [flat.size]))[1:]
    starts = np.maximum.reduce([starts - halo, before, column])[lines]
    ends = np.minimum.reduce([ends + halo, after, column + h])[lines]
    total = np.concatenate(([0.0], np.cumsum(flat)))
    moment = np.concatenate(([0.0], np.cumsum(flat * np.arange(flat.size))))
    mass = total[ends] - total[starts]
    length = np.maximum(np.rint(mass / 255), 1).astype(np.int64)  # a faint line stays a line
    # floor, not rint: rint rounds halves to even, which zigzags a line centred between two pixels
    first = np.floor((moment[ends] - moment[starts]) / mass - (length - 1) / 2 + 0.5).astype(np.int64)
    first = np.clip(first, starts, ends - length)
    flat[_cover(starts, ends, flat.size)] = 0
    flat[_cover(first, first + length, flat.size)] = 255
    return (255 - flat.reshape(w, h + 1)[:, :h].T).astype(np.uint8)


def _cover(starts: np.ndarray, ends: np.ndarray, size: int) -> np.ndarray:
    """Which of size places lie in one of the runs starts[i]..ends[i]."""
    edges = np.zeros(size + 1, dtype=np.int64)
    np.add.at(edges, starts, 1)
    np.add.at(edges, ends, -1)
    return np.cumsum(edges[:-1]) > 0


def _load_image(path: Path) -> list[Image.Image]:
    """The pages of an image file, turned upright: a phone often stores a photo on its side,
    with a tag that says how to turn it."""
    pages = []
    with Image.open(path) as img:
        for frame in range(getattr(img, "n_frames", 1)):
            img.seek(frame)
            pages.append(ImageOps.exif_transpose(img).convert("L"))
    return pages


def save_tiff(pages: list[Image.Image], dest: Path) -> Path:
    """Write pages as one multi-page TIFF, which Audiveris loads as a single book."""
    pages[0].save(dest, save_all=True, append_images=pages[1:], compression="tiff_lzw")
    return dest


# Staff lines

def _dark(img: Image.Image) -> np.ndarray:
    a = np.asarray(img.convert("L"))
    return a <= _otsu(a)  # Otsu puts levels up to and including t in the dark class


def _otsu(a: np.ndarray) -> int:
    hist = np.bincount(a.ravel(), minlength=256).astype(np.float64)
    if np.count_nonzero(hist) < 2:
        return -1  # a blank page: no level is dark
    total = hist.sum()
    cum = np.cumsum(hist)
    cum_mean = np.cumsum(hist * np.arange(256))
    w0 = cum / total
    w1 = 1 - w0
    with np.errstate(divide="ignore", invalid="ignore"):
        m0 = cum_mean / cum
        m1 = (cum_mean[-1] - cum_mean) / (total - cum)
        between = w0 * w1 * (m0 - m1) ** 2
    return int(np.nanargmax(between))


def _columns(black: np.ndarray, columns: int) -> Iterator[tuple[np.ndarray, np.ndarray]]:
    """For each of a sample of pixel columns with five dark runs or more: the rows where the
    runs start, and the gaps between them four at a time, as five lines of a staff make them."""
    w = black.shape[1]
    for x in np.linspace(0, w - 1, min(columns, w)).astype(int):
        col = black[:, x].astype(np.int8)
        edges = np.flatnonzero(np.diff(col)) + 1
        starts = edges[col[edges] == 1]  # white -> black transitions
        if len(starts) >= 5:
            yield starts, np.lib.stride_tricks.sliding_window_view(np.diff(starts), 4)


def estimate_interline(img: Image.Image, columns: int = 300) -> float | None:
    """Return the most common distance in pixels between staff lines, or None if no staves."""
    return staff_evidence(img, columns)[0]


def staff_evidence(img: Image.Image, columns: int = 300) -> tuple[float | None, int]:
    """Return (interline, support): support counts the staff-like samples behind the estimate.

    Scans a sample of pixel columns. In each column, a black run followed by a white
    run spans one line plus one gap, so the most frequent black+white length is the
    interline. This is the classic OMR scale estimation. To ignore scan noise, a
    period only counts when it repeats over four consecutive gaps, as in a staff.
    """
    black = _dark(img)
    counts = np.zeros(black.shape[0] + 1, dtype=np.int64)
    for _, window in _columns(black, columns):
        staff_like = window.max(axis=1) <= window.min(axis=1) * 1.15
        np.add.at(counts, window[staff_like, 0], 1)
    counts[:4] = 0  # ignore noise-sized periods
    if counts.sum() == 0:
        return None, 0
    peak = int(counts.argmax())
    # Refine with a weighted mean around the peak, since true spacing is fractional.
    lo, hi = max(peak - 1, 0), peak + 2
    return float(np.average(np.arange(lo, hi), weights=counts[lo:hi])), int(counts[lo:hi].sum())


def staff_extent(black: np.ndarray, interline: float, columns: int = 300) -> tuple[int, int] | None:
    """Return the rows of the first and the last staff line on the page.

    Works column by column, like the scale estimate, so slightly skewed scans still work:
    in each sampled column, five line starts spaced one interline apart make a staff.
    Banners, rules and text do not, and the 1st/99th percentiles drop stray matches.
    """
    tops, bottoms = [], []
    for starts, window in _columns(black, columns):
        staff = (np.abs(window - interline) <= 0.2 * interline).all(axis=1)
        k = np.flatnonzero(staff)
        tops.extend(starts[k])
        bottoms.extend(starts[k + 4])
    if len(tops) < MIN_MATCHES_SHARE * columns:  # too few to trust, e.g. a noisy scan
        return None
    return int(np.percentile(tops, 1)), int(np.percentile(bottoms, 99))


# The margins outside the music

class Band(NamedTuple):
    first: int  # first staff line
    last: int  # last staff line
    top: int  # rows top..bottom are kept for OMR
    bottom: int


def music_band(img: Image.Image, interline: float) -> Band | None:
    black = _dark(img)
    extent = staff_extent(black, interline)
    if extent is None:
        return None
    first, last = extent
    empty = black.sum(axis=1) <= black.shape[1] // 200  # tolerate scan specks
    gap = max(1, round(MARGIN_GAP * interline))
    top = max(_gap(empty, first, -1, gap), round(first - MAX_ABOVE * interline))
    bottom = min(_gap(empty, last, +1, gap), round(last + MAX_BELOW * interline))
    return Band(first, last, top, bottom)


def _gap(empty: np.ndarray, start: int, step: int, gap: int) -> int:
    """Walk from row start by step; return the music-side row of the first run of gap empty
    rows, or the page edge if there is none."""
    run = 0
    y = start
    while 0 <= y < len(empty):
        run = run + 1 if empty[y] else 0
        if run == gap:
            return y - step * (gap - 1)
        y += step
    return 0 if step < 0 else len(empty)


def blank_outside_music(img: Image.Image, interline: float, keep: Sequence[tuple] = ()) -> Image.Image:
    """Whiten titles, headers and footers, which Audiveris otherwise reads as lyrics.

    From the first and the last staff line, walk away from the music to the first band
    of MARGIN_GAP empty interlines, or at most MAX_ABOVE / MAX_BELOW interlines for tight
    layouts; everything beyond is blanked.
    """
    band = music_band(img, interline)
    if band is None:
        return img
    original = np.asarray(img.convert("L"))
    out = original.copy()
    out[:max(band.top, 0)] = 255
    out[band.bottom:] = 255
    for x0, y0, x1, y1 in keep:  # text known to belong to the music
        rows, columns = slice(max(round(y0), 0), max(round(y1), 0)), slice(max(round(x0), 0), max(round(x1), 0))
        out[rows, columns] = original[rows, columns]
    return Image.fromarray(out)


def whiten(img: Image.Image, boxes: list[tuple[float, float, float, float]]) -> Image.Image:
    """Whiten boxes given in pixels as (x0, y0, x1, y1)."""
    if not boxes:
        return img
    out = np.asarray(img.convert("L")).copy()
    for x0, y0, x1, y1 in boxes:
        out[max(round(y0), 0):max(round(y1), 0), max(round(x0), 0):max(round(x1), 0)] = 255
    return Image.fromarray(out)
