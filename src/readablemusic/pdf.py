"""What a PDF exported from notation software holds for sure: its text and its drawing.

Its text layer gives the characters of the page (text_chars), which pagetext.py and
chords.py also read, and of each the font: some programs draw notes as text in a music font.

Audiveris reads the rendered page and keeps what it recognised in its project (.omr), each
item with its box in page pixels; the PDF corrects that project, which is then exported
again (see audiveris.export). Sheet n of the project must be page n of the PDF.

- Text (fix_text): the PDF text inside a lyric syllable's or word's box (part names,
  directions) replaces the OCR'd value. A syllable takes its whole word, though OCR may
  have boxed only part of it, and a word taken for a verse number becomes a syllable of the
  chord above it. Lyric syllables with no text under them (symbols read as text) are
  removed. A word under a staff that Audiveris did not detect at all (Irish Blessing's
  last system, where the high notes of the staff below reach into the line) joins the
  lyric line at its height, or, two or more of them, makes a new lyric line; each syllable
  goes to the chord above it, and a dynamic read in its letters ('you' as pp) is removed.
- Symbols (fix_symbols): notation programs print accidentals as characters of a music font
  and draw ties as filled curves. Audiveris misses some of them: an accidental that touches
  a lyric is taken into the text, and a tie that runs along a staff line is lost with it.
  Each accidental character is matched to the notehead to its right at the height of its
  origin, and each flat curve to the noteheads at its ends; what Audiveris lacks or misread
  is written into its project. A tie across a system break is drawn in two halves, which
  are paired by part and pitch. Fonts: Finale's Maestro and the fonts that copy its layout
  (notehead 'œ', sharp '#'), and SMuFL fonts (Leland, Bravura, Finale Maestro). MuseScore 2
  and LilyPond fonts are not read.
- Slurs (fix_symbols): on a page that draws its ties and slurs as curves, a flat curve that
  no slur or tie of Audiveris lies on, from one chord of a staff to another, becomes a
  slur; a slur of Audiveris's that lies on no curve at all (a mark read as a slur) is
  removed. A page that draws none (Irish Blessing) keeps Audiveris's slurs.
"""

import ctypes
import html
import re
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path
from typing import NamedTuple

import pypdfium2 as pdfium
import pypdfium2.raw as pdfium_c

from .audiveris import INTERLINE, PICTURE, read_project, sheet_number, write_project

TEXT_ITEM = re.compile(
    r'(<(?:lyric-item|word) [^>]*?value=")([^"]*)("[^>]*>\s*<bounds x="(\d+)" y="(\d+)" w="(\d+)" h="(\d+)"/>)'
    r'|<sentence [^>]*?role="(?P<role>\w+)"')
LYRIC_BOX = re.compile(r'<lyric-item [^>]*?id="(\d+)">\s*<bounds x="(\d+)" y="(\d+)" w="(\d+)" h="(\d+)"/>')
CHORD_BOX = re.compile(r'<head-chord [^>]*?staff="(\d+)" id="(\d+)">\s*<bounds x="(\d+)" y="\d+" w="(\d+)"')
PAD = 0.15  # share of the box height by which a character centre may fall outside the box
SPACE = 0.2  # a gap of this many font heights between letters is a word space
HYPHENS = "-‐"
MUSIC_GLYPHS = set("œ˙Œ∑‰")  # Finale-style music fonts map noteheads and rests to these
DROP = "\x00drop"  # marks a lyric item to remove
INVISIBLE = 3  # text render mode of the OCR layer that scanners put under a scanned image

FINALE_ACCIDENTALS = {"#": "SHARP", "b": "FLAT", "n": "NATURAL", "Ü": "DOUBLE_SHARP", "º": "DOUBLE_FLAT"}
FINALE_NOTEHEAD = "œ"
SMUFL_ACCIDENTALS = {"": "SHARP", "": "FLAT", "": "NATURAL", "": "DOUBLE_SHARP",
                     "": "DOUBLE_FLAT"}
ATTRS = re.compile(r'([\w-]+)="([^"]*)"')
BOUNDS = re.compile(r'\s*<bounds x="(-?\d+)" y="(-?\d+)" w="(\d+)" h="(\d+)"/>')
RELATION = re.compile(r'<relation source="(\d+)" target="(\d+)">\s*<([\w-]+)([^>]*)/>')
# In interlines:
SAME_HEIGHT = 0.4  # between an accidental's origin and the centre of its notehead
ACCIDENTAL_REACH = 1.6  # from an accidental's right edge to its notehead (chords stack them)
TIE_REACH = 1.5  # from the end of a tie to its notehead
TIE_WIDTH = 0.8  # least width of a tie
STAFF_END = 2.0  # from the end of half a tie to the end of its staff
FLAT = 0.5  # a tie's height is at most this share of its width
SLUR_REACH = 2.0  # from the end of a slur to the box of its chord (the head, or the stem's end)
ON_CURVE = 1.5  # from the ends of a slur's box to the ends of the curve it lies on
TALL = 2.0  # a curve higher than this many times its width is no slur (a brace)
LYRICS_BELOW = 10  # the farthest a lyric line lies below the last staff of its system
LETTER_HEIGHT = 0.65  # of a text line's font height: the box of a word's letters
SYLLABIC = {(False, False): "SINGLE", (False, True): "BEGIN", (True, True): "MIDDLE", (True, False): "END"}


class Char(NamedTuple):
    x0: float
    x1: float
    y: float  # centre, downwards from the top of the page
    size: float  # loose box height; the font size some PDFs report is in other units
    c: str

    @property
    def x(self) -> float:
        return (self.x0 + self.x1) / 2


def has_text(pdf_path: Path) -> bool:
    """Whether the PDF has visible text; a scanner's invisible OCR layer does not count."""
    pdf = pdfium.PdfDocument(pdf_path)
    return any(pdfium_c.FPDFTextObj_GetTextRenderMode(obj.raw) != INVISIBLE
               for n in range(len(pdf)) for obj in pdf[n].get_objects(filter=[pdfium_c.FPDF_PAGEOBJ_TEXT]))


def fix_text(omr: Path, pdf_path: Path) -> tuple[int, int]:
    """Rewrite the lyric syllables and words in omr from the PDF's text, and add the lyric
    syllables Audiveris missed; return how many changed and how many were added.

    Sheet n of the project must be page n of the PDF.
    """
    pdf = pdfium.PdfDocument(pdf_path)
    changed = added = 0
    renames: dict[str, Counter] = defaultdict(Counter)  # OCR'd part-name word -> PDF text
    entries = read_project(omr)
    for e, (info, data) in enumerate(entries):
        if (n := sheet_number(info.filename)) is not None and n <= len(pdf):
            xml, k = _fix_sheet(data.decode("utf-8"), pdf[n - 1], renames)
            xml, a = _add_lyrics(xml, pdf[n - 1])
            entries[e], changed, added = (info, xml.encode("utf-8")), changed + k, added + a
    for e, (info, data) in enumerate(entries):
        if info.filename == "book.xml":
            entries[e] = (info, _rename_parts(data.decode("utf-8"), renames).encode("utf-8"))
    write_project(omr, entries)
    return changed, added


def _rename_parts(book: str, renames: dict[str, Counter]) -> str:
    """Audiveris exports the part names kept in book.xml, not the words on the sheets."""
    def rename(m: re.Match) -> str:
        words = html.unescape(m.group(2)).split(" ")
        words = [renames[w].most_common(1)[0][0] if w in renames else w for w in words]
        return m.group(1) + html.escape(" ".join(words)) + '"'
    return re.sub(r'(<(?:logical-part|part) [^>]*?name=")([^"]*)"', rename, book)


def _inside(ch: Char, box: tuple[float, float, float, float]) -> bool:
    x, y, w, h = box
    pad = h * PAD
    return x - pad <= ch.x <= x + w + pad and y - pad <= ch.y <= y + h + pad


def _whole_words(chars: list[Char], picked: set[int], claimed: set[int]) -> set[int]:
    """Add the letters that continue the words of the picked ones, unless a syllable has
    claimed them: OCR leaves a letter out of its box when an accidental touches it.

    A word grows only into its neighbours in text order, so a space ends it even where
    the words are set closer than SPACE.
    """
    todo = list(picked)
    while todo:
        j = todo.pop()
        for i in (j - 1, j + 1):
            if i in picked or i in claimed or not 0 <= i < len(chars):
                continue
            ch, near = chars[i], chars[j]
            if (ch.c.strip() and ch.c.isprintable() and ch.c not in HYPHENS
                    and abs(ch.y - near.y) < near.size / 2
                    and max(ch.x0 - near.x1, near.x0 - ch.x1) < SPACE * max(ch.size, near.size)):
                picked.add(i)
                todo.append(i)
    return picked


def _link_syllables(xml: str, items: list[tuple[str, str, float]]) -> str:
    """Attach syllables to the chord above them; items are (id, staff, centre x in pixels).

    A chord that already has a syllable of the same lyric line keeps it.
    """
    interline = int(m.group(1)) if (m := INTERLINE.search(xml)) else 20
    chords = CHORD_BOX.findall(xml)
    contains = re.findall(r'<relation source="(\d+)" target="(\d+)">\s*<containment', xml)
    sung = set(re.findall(r'<relation source="(\d+)" target="(\d+)">\s*<chord-syllable', xml))
    contains = set(contains)
    for item, staff, x in items:
        line = {t for s, t in contains if (s, item) in contains}  # the syllables of its lyric line
        near = [(abs(int(cx) + int(cw) / 2 - x), cid) for st, cid, cx, cw in chords
                if st == staff and abs(int(cx) + int(cw) / 2 - x) <= interline
                and not any((cid, t) in sung for t in line)]
        if not near:
            continue
        chord = min(near)[1]
        end = xml.index("</relations>", xml.index(f'id="{item}"'))  # the relations of its system
        xml = (xml[:end] + f'  <relation source="{chord}" target="{item}">\n'
               f'            <chord-syllable grade="1"/>\n          </relation>\n        ' + xml[end:])
    return xml


def _fix_sheet(xml: str, page: pdfium.PdfPage, renames: dict[str, Counter]) -> tuple[str, int]:
    width = PICTURE.search(xml)
    if not width:
        return xml, 0
    k = page.get_width() / int(width.group(1))  # PDF points per image pixel
    chars = text_chars(page)
    lyric_boxes = [tuple(int(v) * k for v in box) for _, *box in LYRIC_BOX.findall(xml)]
    claimed = {i for i, ch in enumerate(chars) if any(_inside(ch, b) for b in lyric_boxes)}
    changed = found = 0
    role = None  # role of the sentence the following words belong to
    to_link = []  # words that OCR took for verse numbers, which become syllables

    def replace(m: re.Match) -> str:
        nonlocal changed, found, role
        if m.group("role"):
            role = m.group("role")
            return m.group(0)
        old = html.unescape(m.group(2))
        box = tuple(int(v) * k for v in m.groups()[3:7])
        picked = {i for i, ch in enumerate(chars) if _inside(ch, box) and ch.c.isprintable()}  # some PDFs hold control characters
        lyric = m.group(0).startswith("<lyric-item")
        if lyric and picked:
            picked = _whole_words(chars, picked, claimed)
            claimed.update(picked)
        text = "".join(chars[i].c for i in sorted(picked))
        if not text.strip() and lyric:
            return DROP + m.group(0)  # a symbol read as a syllable ('x' for a double sharp)
        found += 1
        text = " ".join(text.split()).strip("-‐ ")  # hyphens between syllables are separate items
        start = m.group(1)
        ids = re.search(r' staff="(\d+)".*? id="(\d+)"', m.group(0))
        if lyric and ids and 'kind="Number"' in start and any(c.isalpha() for c in text):
            start = start.replace('kind="Number"', 'kind="Syllable" syllabic="SINGLE"')
            to_link.append((ids.group(2), ids.group(1), (box[0] + box[2] / 2) / k))
        elif not text or text == old:
            return m.group(0)
        if role == "PartName" and m.group(0).startswith("<word"):
            renames[old][text] += 1
        changed += 1
        return start + html.escape(text or old) + m.group(3)

    xml = _link_syllables(TEXT_ITEM.sub(replace, xml), to_link)
    dropped = xml.count(DROP)
    # Drop the text-less syllables only where the page's lyrics are text: in a PDF mixing
    # text and scanned pages, a scanned page's syllables have no text under them either.
    xml = re.sub(rf"\s*{DROP}<lyric-item .*?</lyric-item>", "", xml, flags=re.S) if found > dropped \
        else xml.replace(DROP, "")
    return xml, changed + (dropped if found > dropped else 0)


def _add_lyrics(xml: str, page: pdfium.PdfPage) -> tuple[str, int]:
    """Add as lyric syllables the words under a staff that no text item of the sheet holds;
    return the sheet and how many were added."""
    width, staves = PICTURE.search(xml), _staff_spans(xml)
    if not width or not staves or "last-persistent-id" not in xml:
        return xml, 0
    k = page.get_width() / int(width.group(1))  # PDF points per image pixel
    interline = int(m.group(1)) if (m := INTERLINE.search(xml)) else 20
    boxes = [tuple(int(v) * k for v in m.groups()[3:7]) for m in TEXT_ITEM.finditer(xml) if m.group(2) is not None]
    contains, sung = defaultdict(set), {}
    for source, target, kind, _ in RELATION.findall(xml):
        if kind == "containment":
            contains[source].add(target)
        elif kind == "chord-syllable":
            sung[target] = source
    lines = [line for line in _inters(xml, "lyric-line") if contains[line.attrs["id"]]]  # Audiveris leaves some empty
    chords, dynamics = _inters(xml, "head-chord"), _inters(xml, "dynamics")
    fonts = Counter(i.attrs["font"] for i in _inters(xml, "lyric-item") if "font" in i.attrs)
    sheet, added = _Sheet(xml), 0
    new_lines: dict[str, list[float]] = defaultdict(list)  # staff -> centre heights of the lines added
    for text in _text_lines(text_chars(page)):
        words = [(chs, syllabic) for chs, syllabic in text
                 if any(ch.c.isalpha() for ch in chs) and not any(_inside(ch, b) for ch in chs for b in boxes)]
        if not words:
            continue
        every = [ch for chs, _ in words for ch in chs]
        y = sorted(ch.y for ch in every)[len(every) // 2] / k
        staff = _staff_above(staves, interline, (min(ch.x0 for ch in every) + max(ch.x1 for ch in every)) / 2 / k, y)
        line = next((ln for ln in lines if ln.attrs.get("staff") == staff
                     and ln.y - interline / 2 <= y <= ln.y + ln.h + interline / 2), None)
        if staff is None or (line is None and len(words) < 2):
            continue
        taken = {sung[t] for t in contains[line.attrs["id"]] if t in sung} if line else set()
        placed = []
        for chs, syllabic in words:
            box = _box(chs, k)
            if chord := _chord_above(chords, staff, box, interline, taken):
                taken.add(chord.attrs["id"])
                placed.append(("".join(ch.c for ch in chs), syllabic, box, chord))
        if not placed or (line is None and len(placed) < 2):
            continue
        font = fonts.most_common(1)[0][0] if fonts else str(placed[0][2][3])
        if line is None:
            line_id = sheet.reserve()
            x0, y0 = min(b[0] for _, _, b, _ in placed), min(b[1] for _, _, b, _ in placed)
            x1, y1 = max(b[0] + b[2] for _, _, b, _ in placed), max(b[1] + b[3] for _, _, b, _ in placed)
            number = 1 + sum(ln.attrs.get("staff") == staff and ln.cy < y for ln in lines) \
                + sum(c < y for c in new_lines[staff])
            sheet.add(placed[0][3], f'<lyric-line number="{number}" font="{font}" role="Lyrics" grade="0.8" '
                      f'ctx-grade="0.8" staff="{staff}" id="{{id}}">\n'
                      f'            <bounds x="{x0}" y="{y0}" w="{x1 - x0}" h="{y1 - y0}"/>\n          </lyric-line>',
                      [], new=line_id)
            new_lines[staff].append(y)
        else:
            line_id = line.attrs["id"]
        for text, syllabic, (bx, by, bw, bh), chord in placed:
            value = html.escape(text).replace("{", "{{").replace("}", "}}")
            sheet.add(chord, f'<lyric-item kind="Syllable" syllabic="{syllabic}" value="{value}" font="{font}" '
                      f'shape="LYRICS" grade="0.8" ctx-grade="0.8" staff="{staff}" id="{{id}}">\n'
                      f'            <bounds x="{bx}" y="{by}" w="{bw}" h="{bh}"/>\n'
                      f'            <location x="{bx}" y="{by + bh}"/>\n          </lyric-item>',
                      [(line_id, "{id}", "<containment/>"), (chord.attrs["id"], "{id}", '<chord-syllable grade="1"/>')])
            added += 1
            for d in [d for d in dynamics if bx <= d.cx <= bx + bw and by - bh / 2 <= d.cy <= by + bh * 1.5]:
                _remove(sheet, d)  # a dynamic read in the word's letters
                dynamics.remove(d)
    for staff, heights in new_lines.items():  # the lines below a line added move down a number
        for ln in lines:
            if ln.attrs.get("staff") == staff and (n := sum(c < ln.cy for c in heights)):
                sheet.set(ln, "number", str(int(ln.attrs["number"]) + n))
    return sheet.result(), added


def _text_lines(chars: list[Char]) -> list[list[tuple[list[Char], str]]]:
    """The page's text as lines, top to bottom, of syllables left to right: each its characters
    in text order (Hebrew's are right to left) and its syllabic, a hyphen between two words
    making them syllables of one."""
    lines: list[list[tuple[int, Char]]] = []
    for n, ch in sorted(((n, ch) for n, ch in enumerate(chars) if ch.c.strip() and ch.c.isprintable()),
                        key=lambda nc: nc[1].y):
        if lines and ch.y - lines[-1][0][1].y < max(ch.size, lines[-1][0][1].size) / 2:
            lines[-1].append((n, ch))
        else:
            lines.append([(n, ch)])
    out = []
    for line in lines:
        line.sort(key=lambda nc: nc[1].x0)
        tokens: list[list[tuple[int, Char]] | None] = []  # None for a hyphen
        for i, (n, ch) in enumerate(line):
            before = line[i - 1][1]
            if ch.c in HYPHENS:
                tokens.append(None)
            elif i and tokens[-1] is not None and ch.x0 - before.x1 < SPACE * max(ch.size, before.size):
                tokens[-1].append((n, ch))
            else:
                tokens.append([(n, ch)])
        syllables = []
        for i, t in enumerate(tokens):
            if t is not None:
                left, right = i > 0 and tokens[i - 1] is None, i + 1 < len(tokens) and tokens[i + 1] is None
                rtl = any(unicodedata.bidirectional(ch.c) in ("R", "AL") for _, ch in t)
                syllables.append(([ch for _, ch in sorted(t)], SYLLABIC[(right, left) if rtl else (left, right)]))
        out.append(syllables)
    return out


def _box(chars: list[Char], k: float) -> tuple[int, int, int, int]:
    """The box of a word's letters in image pixels, as Audiveris's OCR draws it."""
    h = round(LETTER_HEIGHT * max(ch.size for ch in chars) / k)
    y = round(sorted(ch.y for ch in chars)[len(chars) // 2] / k - h / 2)
    x = round(min(ch.x0 for ch in chars) / k)
    return x, y, round(max(ch.x1 for ch in chars) / k) - x, h


def _staff_spans(xml: str) -> list[tuple[str, int, float, float, int, int]]:
    """(staff id, system on the sheet, top, bottom, left, right) of each staff, in page order."""
    systems = [m.start() for m in re.finditer(r"<system ", xml)]
    out = []
    for m in re.finditer(r'<staff id="(\d+)" left="(\d+)" right="(\d+)">\s*<lines>(.*?)</lines>', xml, re.S):
        ys = [float(y) for y in re.findall(r'<point x="[^"]*" y="([^"]*)"', m.group(4))]
        if ys:
            out.append((m.group(1), sum(at < m.start() for at in systems) - 1, min(ys), max(ys),
                        int(m.group(2)), int(m.group(3))))
    return out


def _staff_above(staves: list[tuple[str, int, float, float, int, int]], interline: float, x: float,
                 y: float) -> str | None:
    """The staff whose lyrics a text line at x, y (its centre) would be: below it, and above
    the next staff of its system or, under the last, nearer to it than to the next system."""
    for i, (staff, system, _, bottom, left, right) in enumerate(staves):
        if not (bottom < y and left - interline <= x <= right + interline):
            continue
        after = staves[i + 1] if i + 1 < len(staves) else None
        if after and after[1] == system:
            if y < after[2]:
                return staff
        elif y - bottom <= LYRICS_BELOW * interline and (after is None or y - bottom < after[2] - y):
            return staff
    return None


def _chord_above(chords: list["Inter"], staff: str, box: tuple[int, int, int, int], interline: float,
                 taken: set[str]) -> "Inter | None":
    """The chord a syllable is sung on: of the free chords of its staff nearest it across, the
    lowest, as Audiveris links them (on a staff of two voices, the lower one)."""
    x, reach = box[0] + box[2] / 2, max(interline, box[2] / 2)
    near = [(abs(c.cx - x), c) for c in chords
            if c.attrs.get("staff") == staff and c.attrs["id"] not in taken and abs(c.cx - x) <= reach]
    if not near:
        return None
    best = min(d for d, _ in near)
    return max((c for d, c in near if d <= best + interline / 2), key=lambda c: c.y + c.h)


def _remove(sheet: "_Sheet", inter: "Inter") -> None:
    """Remove inter and its relations from the sheet."""
    end = sheet.xml.index(f"</{inter.tag}>", inter.at) + len(f"</{inter.tag}>")
    sheet.edits.append((inter.at, end - inter.at, ""))
    for m in re.finditer(r'<relation source="(\d+)" target="(\d+)">.*?</relation>', sheet.xml, re.S):
        if inter.attrs["id"] in m.groups():
            sheet.edits.append((m.start(), m.end() - m.start(), ""))


def text_chars(page: pdfium.PdfPage) -> list[Char]:
    """Return the page's characters in text order, without music-font symbols.

    Some notation programs draw notes and accidentals as text in a music font; any font
    that holds a notehead character, or a private-use one as SMuFL fonts do, is taken to
    be one.
    """
    textpage, height = page.get_textpage(), page.get_height()
    chars = []
    for i in range(textpage.count_chars()):
        _, bottom, _, top = textpage.get_charbox(i)
        # The loose box spans the advance width and the font's height, the same for all letters.
        left, low, right, high = textpage.get_charbox(i, loose=True)
        chars.append((_font(textpage, i), Char(left, right, height - (bottom + top) / 2, high - low,
                                               textpage.get_text_range(i, 1))))
    music = {font for font, ch in chars if ch.c in MUSIC_GLYPHS or "" <= ch.c <= ""}
    return [ch for font, ch in chars if font not in music]


def _font(textpage: pdfium.PdfTextPage, i: int) -> bytes:
    """The name of the font of character i."""
    name = ctypes.create_string_buffer(128)
    pdfium_c.FPDFText_GetFontInfo(textpage.raw, i, name, len(name), None)
    return name.value


class Glyph(NamedTuple):
    shape: str
    x0: float  # left, right and origin height in PDF points from the top left
    x1: float
    y: float


class Curve(NamedTuple):
    left: tuple[float, float]  # end points in PDF points from the top left
    right: tuple[float, float]
    above: bool  # arches upwards


class Inter(NamedTuple):
    tag: str
    attrs: dict
    x: int  # bounds in sheet pixels
    y: int
    w: int
    h: int
    at: int  # position in the sheet XML

    @property
    def cx(self) -> float:
        return self.x + self.w / 2

    @property
    def cy(self) -> float:
        return self.y + self.h / 2


class Half(NamedTuple):
    """Half of a tie across a system break: side LEFT leaves its system at the end, from
    head; side RIGHT enters the next one at the start, to head."""
    sheet: int
    system: int
    part: str
    side: str
    head: Inter
    ends: tuple | None  # (x1, y1, x2, y2, above) of a curve to add; None for Audiveris's own half
    slur: Inter | None


def accidentals(page: pdfium.PdfPage) -> list[Glyph]:
    """The accidentals printed as music-font characters, by their origin, which notation
    fonts put at the height of the note."""
    textpage, height = page.get_textpage(), page.get_height()
    chars = []
    for i in range(textpage.count_chars()):
        chars.append((_font(textpage, i), i, textpage.get_text_range(i, 1)))
    finale = {font for font, _, c in chars if c == FINALE_NOTEHEAD}
    glyphs = []
    for font, i, c in chars:
        shape = FINALE_ACCIDENTALS.get(c) if font in finale else SMUFL_ACCIDENTALS.get(c)
        if shape:
            x, y = ctypes.c_double(), ctypes.c_double()
            pdfium_c.FPDFText_GetCharOrigin(textpage.raw, i, x, y)
            left, _, right, _ = textpage.get_charbox(i)
            glyphs.append(Glyph(shape, left, right, height - y.value))
    return glyphs


def curves(page: pdfium.PdfPage, flat: float = FLAT) -> list[Curve]:
    """The flat filled curves on the page, which notation programs draw ties and slurs with:
    their height at most flat times their width."""
    height = page.get_height()
    found = []
    for obj in page.get_objects(filter=[pdfium_c.FPDF_PAGEOBJ_PATH], max_depth=4):
        segments = [pdfium_c.FPDFPath_GetPathSegment(obj.raw, j)
                    for j in range(pdfium_c.FPDFPath_CountSegments(obj.raw))]
        if not any(pdfium_c.FPDFPathSegment_GetType(s) == pdfium_c.FPDF_SEGMENT_BEZIERTO for s in segments):
            continue
        points = []
        for s in segments:
            x, y = ctypes.c_float(), ctypes.c_float()
            pdfium_c.FPDFPathSegment_GetPoint(s, x, y)
            point, holder = (x.value, y.value), obj
            while holder is not None:  # into page space, through any enclosing forms
                point = holder.get_matrix().on_point(*point)
                holder = holder.container
            points.append((point[0], height - point[1]))
        left, right = min(points), max(points)
        xs, ys = [p[0] for p in points], [p[1] for p in points]
        ends = (left[1] + right[1]) / 2
        if max(ys) - min(ys) <= flat * (max(xs) - min(xs)):
            found.append(Curve(left, right, above=ends - min(ys) > max(ys) - ends))
    return found


def _inters(xml: str, tag: str) -> list[Inter]:
    out = []
    for m in re.finditer(rf"<{tag} ([^>]*)>", xml):
        if (b := BOUNDS.match(xml, m.end())):
            out.append(Inter(tag, dict(ATTRS.findall(m.group(1))), *map(int, b.groups()), m.start()))
    return out


def _staves(xml: str) -> dict[str, tuple[int, str, int, int]]:
    """Staff id -> (system on the sheet, part in the system, left, right)."""
    systems = [m.start() for m in re.finditer(r"<system ", xml)]
    parts = [(m.start(), m.group(1)) for m in re.finditer(r'<part id="(\d+)"', xml)]
    out = {}
    for m in re.finditer(r'<staff id="(\d+)" left="(\d+)" right="(\d+)"', xml):
        system = sum(at < m.start() for at in systems) - 1
        part = max((p for p in parts if p[0] < m.start()), default=(0, "0"))[1]
        out[m.group(1)] = (system, part, int(m.group(2)), int(m.group(3)))
    return out


class _Sheet:
    """An Audiveris sheet to which inters and relations are added."""

    def __init__(self, xml: str):
        self.xml = xml
        self.next_id = int(re.search(r'last-persistent-id="(\d+)"', xml).group(1)) + 1
        self.edits: list[tuple[int, int, str]] = []  # (position, characters replaced, text)

    def reserve(self) -> str:
        self.next_id += 1
        return str(self.next_id - 1)

    def add(self, near: Inter, inter: str, relations: list[tuple[str, str, str]], new: str | None = None) -> str:
        """Add inter (XML with {id} for its id) in the system of near, and relations
        (source, target, element) with {id} for the new id; return the id."""
        new = new or self.reserve()
        self.edits.append((self.xml.index("</inters>", near.at), 0, "  " + inter.format(id=new) + "\n        "))
        for source, target, element in relations:
            text = (f'  <relation source="{source.format(id=new)}" target="{target.format(id=new)}">\n'
                    f"            {element}\n          </relation>\n        ")
            self.edits.append((self.xml.index("</relations>", near.at), 0, text))
        return new

    def insert(self, at: int, text: str) -> None:
        self.edits.append((at, 0, text))

    def set(self, inter: Inter, name: str, value: str) -> None:
        old = f'{name}="{inter.attrs[name]}"'
        self.edits.append((self.xml.index(old, inter.at), len(old), f'{name}="{value}"'))

    def result(self) -> str:
        xml = self.xml
        for at, length, text in sorted(self.edits, key=lambda e: e[0], reverse=True):  # stable: keeps order at one spot
            xml = xml[:at] + text + xml[at + length:]
        return re.sub(r'last-persistent-id="\d+"', f'last-persistent-id="{self.next_id - 1}"', xml, count=1)


def _fix_accidentals(sheet: _Sheet, glyphs: list[Glyph], k: float, interline: float) -> int:
    heads = _inters(sheet.xml, "head")
    alters = {a.attrs["id"]: a for a in _inters(sheet.xml, "alter")}
    keys = _inters(sheet.xml, "key")
    relations = RELATION.findall(sheet.xml)
    alter_of = {target: alters[source] for source, target, kind, _ in relations
                if kind == "alter-head" and source in alters}
    fixed = 0
    for g in glyphs:
        x0, x1, y = g.x0 / k, g.x1 / k, g.y / k
        if any(key.x - interline / 2 <= x0 <= key.x + key.w + interline / 2
               and key.y - interline <= y <= key.y + key.h + interline for key in keys):
            continue  # a key signature
        near = [h for h in heads if abs(h.cy - y) <= SAME_HEIGHT * interline
                and -interline / 2 <= h.x - x1 <= ACCIDENTAL_REACH * interline]
        if not near:
            continue
        head = min(near, key=lambda h: h.x)
        hid = head.attrs["id"]
        if hid in alter_of:
            if (old := alter_of[hid]) is not None and old.attrs["shape"] != g.shape:
                sheet.set(old, "shape", g.shape)
                fixed += 1
            continue
        if any(a.x < x1 and x0 < a.x + a.w and abs(a.cy - y) < interline for a in alters.values()):
            continue  # Audiveris read it, but for another notehead
        box = f'<bounds x="{round(x0)}" y="{round(head.y - interline)}" w="{max(1, round(x1 - x0))}" h="{round(head.h + 2 * interline)}"/>'
        sheet.add(head, f'<alter pitch="{head.attrs["pitch"]}" shape="{g.shape}" grade="0.9" '
                        f'staff="{head.attrs["staff"]}" id="{{id}}">\n            {box}\n          </alter>',
                  [("{id}", hid, f'<alter-head dx="{(head.x - x1) / interline:.3f}" dy="0" grade="0.9"/>')])
        alter_of[hid] = None  # one accidental per notehead
        fixed += 1
    return fixed


def _slur(x1: float, y1: float, x2: float, y2: float, above: bool, interline: float, extra: str = "",
          tie: bool = True) -> str:
    x1, y1, x2, y2 = round(x1), round(y1), round(x2), round(y2)
    bend = -interline if above else interline
    top, bottom = min(y1, y2, y1 + bend), max(y1, y2, y1 + bend)
    shape = "SLUR_ABOVE" if above else "SLUR_BELOW"
    kind = ' tie="true"' if tie else ""
    return (f'<slur above="{str(above).lower()}"{kind}{extra} shape="{shape}" grade="0.9" id="{{id}}">\n'
            f'            <bounds x="{x1}" y="{top}" w="{x2 - x1}" h="{bottom - top}"/>\n'
            f'            <curve x1="{x1}" y1="{y1}" ctrlx1="{x1 + (x2 - x1) / 4:.1f}" ctrly1="{y1 + bend:.1f}" '
            f'ctrlx2="{x2 - (x2 - x1) / 4:.1f}" ctrly2="{y2 + bend:.1f}" x2="{x2}" y2="{y2}"/>\n'
            f'          </slur>')


def _fix_ties(sheet: _Sheet, ties: list[Curve], k: float, interline: float, n: int) -> tuple[int, list[Half]]:
    """Add the ties within systems of sheet n; return how many, and the halves of ties across
    system breaks: those Audiveris has without their other half, and those it lacks."""
    heads = _inters(sheet.xml, "head")
    by_id = {h.attrs["id"]: h for h in heads}
    staves = _staves(sheet.xml)
    slurs = {s.attrs["id"]: s for s in _inters(sheet.xml, "slur")}
    relations = RELATION.findall(sheet.xml)
    slurred = {(target, attrs) for source, target, kind, attrs in relations
               if kind == "slur-head" and source in slurs}
    reach = TIE_REACH * interline

    def distance(h: Inter, x: float, y: float) -> float:
        return max(0.0, h.x - x, x - h.x - h.w) + abs(h.cy - y)

    def has_slur(h: Inter, side: str) -> bool:
        return any(t == h.attrs["id"] and f'side="{side}"' in s for t, s in slurred)

    def at_edge(h: Inter, side: str) -> bool:
        """Whether h is the last (LEFT) or the first (RIGHT) notehead of its staff."""
        sign = 1 if side == "LEFT" else -1
        return h.attrs["staff"] in staves and not has_slur(h, side) and not any(
            o.attrs["staff"] == h.attrs["staff"] and sign * (o.cx - h.cx) > interline / 2 for o in heads)

    def half(h: Inter, side: str, ends: tuple | None, slur: Inter | None) -> Half:
        system, part, _, _ = staves[h.attrs["staff"]]
        return Half(n, system, part, side, h, ends, slur)

    fixed, halves = 0, []
    for c in ties:
        (lx, ly), (rx, ry) = [(x / k, y / k) for x, y in (c.left, c.right)]
        if rx - lx < TIE_WIDTH * interline:
            continue
        lefts = [h for h in heads if distance(h, lx, ly) <= reach and h.cx <= lx + interline / 2]
        rights = [h for h in heads if distance(h, rx, ry) <= reach and h.cx >= rx - interline / 2]
        pairs = [(distance(a, lx, ly) + distance(b, rx, ry), a, b) for a in lefts for b in rights
                 if a is not b and a.attrs["staff"] == b.attrs["staff"] and a.attrs["pitch"] == b.attrs["pitch"]]
        if not pairs:
            # Half a tie, if it runs from the last note to the end of the staff, or from the
            # start of the staff to the first note; a slur's half is told apart by pairing.
            ends = [h for h in lefts if at_edge(h, "LEFT") and rx >= staves[h.attrs["staff"]][3] - STAFF_END * interline]
            starts = [h for h in rights if at_edge(h, "RIGHT") and lx < h.x]
            if ends:
                halves.append(half(min(ends, key=lambda h: distance(h, lx, ly)), "LEFT", (lx, ly, rx, ry, c.above), None))
            elif starts:
                halves.append(half(min(starts, key=lambda h: distance(h, rx, ry)), "RIGHT", (lx, ly, rx, ry, c.above), None))
            continue
        _, a, b = min(pairs, key=lambda p: p[0])
        between = [h for h in heads if h.attrs["staff"] == a.attrs["staff"] and a.cx + interline / 2 < h.cx < b.cx - interline / 2]
        if between or has_slur(a, "LEFT") or has_slur(b, "RIGHT"):
            continue  # notes in between make it a slur; or Audiveris has a tie or slur there
        sheet.add(a, _slur(lx, ly, rx, ry, c.above, interline),
                  [("{id}", a.attrs["id"], '<slur-head side="LEFT" grade="0.9"/>'),
                   ("{id}", b.attrs["id"], '<slur-head side="RIGHT" grade="0.9"/>')])
        slurred |= {(a.attrs["id"], 'side="LEFT"'), (b.attrs["id"], 'side="RIGHT"')}
        fixed += 1
    # Audiveris's own halves that still lack their other half
    for sid, s in slurs.items():
        ends = [(target, attrs) for source, target, kind, attrs in relations if source == sid and kind == "slur-head"]
        if (s.attrs.get("tie") == "true" and len(ends) == 1 and ends[0][0] in by_id
                and by_id[ends[0][0]].attrs["staff"] in staves
                and "left-extension" not in s.attrs and "right-extension" not in s.attrs):
            halves.append(half(by_id[ends[0][0]], "LEFT" if 'side="LEFT"' in ends[0][1] else "RIGHT", None, s))
    return fixed, halves


def _join_halves(sheets: dict[int, _Sheet], halves: list[Half], interlines: dict[int, float]) -> int:
    """Pair each LEFT half with the RIGHT half of the same part and pitch at the start of the
    next system, add the halves Audiveris lacks, and return how many ties were completed.
    Halves on one sheet are linked as Audiveris links them; across pages it joins them itself."""
    systems = {n: 1 + max((s for s, *_ in _staves(sheet.xml).values()), default=0) for n, sheet in sheets.items()}
    starts = {(h.sheet, h.system, h.part, h.head.attrs["pitch"]): h for h in halves if h.side == "RIGHT"}
    joined = 0
    for h in (h for h in halves if h.side == "LEFT"):
        following = (h.sheet, h.system + 1) if h.system + 1 < systems[h.sheet] else (h.sheet + 1, 0)
        other = starts.get((*following, h.part, h.head.attrs["pitch"]))
        if other is None or (h.slur and other.slur):
            continue
        ids = [x.slur.attrs["id"] if x.slur else sheets[x.sheet].reserve() for x in (h, other)]
        for x, partner, link in ((h, ids[1], "right-extension"), (other, ids[0], "left-extension")):
            extra = f' {link}="{partner}"' if h.sheet == other.sheet else ""
            sheet = sheets[x.sheet]
            if x.slur is None:
                sheet.add(x.head, _slur(*x.ends, interlines[x.sheet], extra),
                          [("{id}", x.head.attrs["id"], f'<slur-head side="{x.side}" grade="0.9"/>')],
                          ids[0] if x is h else ids[1])
            elif extra:
                sheet.insert(x.slur.at + len("<slur"), extra)
        joined += 1
    return joined


def _fix_slurs(sheet: _Sheet, flat: list[Curve], every: list[Curve], k: float, interline: float) -> tuple[int, int]:
    """On a page that draws curves (flat: those as flat as ties; every: all but the tall),
    add a slur for each flat curve from one chord of a staff to another that no slur or tie
    of Audiveris lies on, and remove Audiveris's slurs that lie on no curve; return how many
    were added and removed. Ties added from the drawing are in the sheet already."""
    if not flat:
        return 0, 0

    def ends(cs: list[Curve]) -> list[tuple[tuple[float, float], tuple[float, float], bool]]:
        return [((c.left[0] / k, c.left[1] / k), (c.right[0] / k, c.right[1] / k), c.above) for c in cs]

    def lies_on(s: Inter, left: tuple[float, float], right: tuple[float, float]) -> bool:
        r = ON_CURVE * interline
        return (abs(left[0] - s.x) <= r and abs(right[0] - s.x - s.w) <= r
                and all(s.y - r <= y <= s.y + s.h + r for y in (left[1], right[1])))

    slurs = _inters(sheet.xml, "slur")
    removed = 0
    for s in slurs:
        if s.attrs.get("tie") != "true" and not any(lies_on(s, a, b) for a, b, _ in ends(every)):
            _remove(sheet, s)  # a mark read as a slur
            removed += 1
    heads = {h.attrs["id"]: h for h in _inters(sheet.xml, "head")}
    held: dict[str, list[Inter]] = defaultdict(list)  # chord id -> its heads
    for source, target, kind, _ in RELATION.findall(sheet.xml):
        if kind == "containment" and target in heads:
            held[source].append(heads[target])
    chords = [c for c in _inters(sheet.xml, "head-chord") if held[c.attrs["id"]]]
    added = 0
    for left, right, above in ends(flat):
        if right[0] - left[0] < TIE_WIDTH * interline or any(lies_on(s, left, right) for s in slurs):
            continue
        a, b = _chord_at(chords, left, above, interline), _chord_at(chords, right, above, interline)
        if not a or not b or a is b or a.attrs.get("staff") != b.attrs.get("staff"):
            continue  # half a slur at a system break, or not between notes
        ha = min(held[a.attrs["id"]], key=lambda h: abs(h.cy - left[1]))
        hb = min(held[b.attrs["id"]], key=lambda h: abs(h.cy - right[1]))
        sheet.add(ha, _slur(*left, *right, above, interline, tie=False),
                  [("{id}", ha.attrs["id"], '<slur-head side="LEFT" grade="0.9"/>'),
                   ("{id}", hb.attrs["id"], '<slur-head side="RIGHT" grade="0.9"/>')])
        added += 1
    return added, removed


def _chord_at(chords: list[Inter], point: tuple[float, float], above: bool, interline: float) -> Inter | None:
    """The chord the end of a slur at point leaves from or arrives at: the nearest whose box
    (heads and stem) is within SLUR_REACH, the slur's end not on the far side of it."""
    x, y = point
    near = []
    for c in chords:
        if (above and y > c.y + c.h) or (not above and y < c.y):
            continue
        far = max(0.0, c.x - x, x - c.x - c.w) + max(0.0, c.y - y, y - c.y - c.h)
        if far <= SLUR_REACH * interline:
            near.append((far, c))
    return min(near, key=lambda fc: fc[0])[1] if near else None


def fix_symbols(omr: Path, pdf_path: Path) -> tuple[int, int, int, int]:
    """Add or correct accidentals, add ties and slurs, and remove marks read as slurs in omr
    from the PDF's drawing; return how many accidentals, ties, slurs added and slurs
    removed. Sheet n of the project must be page n of the PDF."""
    pdf = pdfium.PdfDocument(pdf_path)
    entries = read_project(omr)
    sheets: dict[int, _Sheet] = {}
    where: dict[int, int] = {}  # sheet number -> entry
    interlines: dict[int, float] = {}
    halves: list[Half] = []
    fixed_accidentals = fixed_ties = slurs_added = slurs_removed = 0
    for e, (info, data) in enumerate(entries):
        if (n := sheet_number(info.filename)) is None or n > len(pdf):
            continue
        xml = data.decode("utf-8")
        width, interline = PICTURE.search(xml), INTERLINE.search(xml)
        if not (width and interline):
            continue
        page = pdf[n - 1]
        k = page.get_width() / int(width.group(1))  # PDF points per sheet pixel
        sheet = _Sheet(xml)
        fixed_accidentals += _fix_accidentals(sheet, accidentals(page), k, int(interline.group(1)))
        sheet = _Sheet(sheet.result())  # the positions have moved
        ties, found = _fix_ties(sheet, curves(page), k, int(interline.group(1)), n)
        fixed_ties += ties
        halves += found
        sheets[n], where[n], interlines[n] = sheet, e, int(interline.group(1))
    fixed_ties += _join_halves(sheets, halves, interlines)
    for n, sheet in sheets.items():
        page, width = pdf[n - 1], PICTURE.search(sheet.xml)
        sheet = _Sheet(sheet.result())  # with the ties added
        added, removed = _fix_slurs(sheet, curves(page), curves(page, flat=TALL), page.get_width() / int(width.group(1)),
                                    interlines[n])
        slurs_added, slurs_removed = slurs_added + added, slurs_removed + removed
        entries[where[n]] = (entries[where[n]][0], sheet.result().encode("utf-8"))
    if fixed_accidentals or fixed_ties or slurs_added or slurs_removed:
        write_project(omr, entries)
    return fixed_accidentals, fixed_ties, slurs_added, slurs_removed
