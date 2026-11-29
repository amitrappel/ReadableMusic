"""Claude counts the systems, staves and measures of every page while Audiveris reads them.
Where Audiveris found fewer, a page is changed in the way that helps it and read again, and
the reading that agrees better with Claude's count is kept.

Claude can correct only the measures Audiveris finds, so a lost staff or barline must be
found by Audiveris (round 9). Audiveris reads the same image the same way every time, so
reading again helps only with a changed image, and only two changes are known to help:

- a staff missing: its lines are firmed (pages.firm_lines), which brought back the system
  of Agni Parthene that Audiveris lost to a pale staff line;
- measures missing, where barlines are drawn only in the gaps between the staves
  (Renaissance style, Fair Phyllis): each is drawn through the staves too.

A barline Audiveris found but put inside a merged measure (a "mid-barline", where it missed
the time signature: BWV 10.7) is found already, and only logged; Claude's reading of the
system splits a measure that adds up to two bars. Counting costs about 2½ cents a page,
while Audiveris reads, and a second reading about a minute a page. Runs only with
ANTHROPIC_API_KEY; any failure leaves Audiveris's first reading.
"""

import math
import os
import re
import shutil
from concurrent.futures import Future, ThreadPoolExecutor
from pathlib import Path

import numpy as np
from PIL import Image

from . import audiveris, claude
from .pages import INK, firm_lines, save_tiff
from .progress import Step

WORKERS = 4  # pages counted at once
SYSTEM = re.compile(r"<system .*?</system>", re.S)
STAFF = re.compile(r'<staff id="\d+" left="(\d+)" right="(\d+)"')
LINE = re.compile(r"<line\b.*?</line>", re.S)
POINT = re.compile(r'<point x="([\d.]+)" y="([\d.]+)"')
STACK = re.compile(r'<stack id="\d+" left="(\d+)" right="(\d+)"')
GAP_COVER = 0.95  # share of the gap between two staves that a barline drawn there covers
EDGE = 0.1  # interlines left out at either end of a gap, for the staff lines' thickness
BAR_WIDTH = 0.4  # interlines: the widest line taken for a barline
NEAR = 1.0  # interlines within which lines are one barline, or are Audiveris's

PROMPT = """This is a page of a choir score. List the systems of music on it, top to bottom.
A system is the group of staves sung together, joined at the left by a bracket, a brace or
a line. For each system give:
- staves: how many five-line staves it has.
- measures: how many measures it has, from its start to its end. A measure cut by the end of
  the system counts here, and its rest on the next system counts there; a pickup counts.
  Barlines may be drawn through the staves, only in the gaps between them, or both; a double
  bar or a repeat sign is a barline too. Where measure numbers are printed at the start of
  the systems, check your count against them, minding first and second endings.
- first: the measure number printed at its start, 0 if none.
Leave out what is not a system of music, such as lines of text. A page without music has no
systems."""

SCHEMA = {
    "type": "object",
    "properties": {"systems": {"type": "array", "items": {
        "type": "object",
        "properties": {"staves": {"type": "integer"}, "measures": {"type": "integer"}, "first": {"type": "integer"}},
        "required": ["staves", "measures", "first"], "additionalProperties": False}}},
    "required": ["systems"],
    "additionalProperties": False,
}

Count = list[tuple[int, int]]  # (staves, measures) of each system of a page


def start(pages: list[Image.Image]) -> list[Future] | None:
    """Ask Claude to count the systems of each page, in the background: for each page, a
    future of (its count or None, cost, why it stopped). None without a key."""
    if not os.environ.get("ANTHROPIC_API_KEY"):
        return None
    try:
        import anthropic

        client = anthropic.Anthropic(timeout=180.0)
        blocks = [claude.image_block(page.convert("L")) for page in pages]
    except Exception:
        return None
    pool = ThreadPoolExecutor(WORKERS)
    futures = [pool.submit(_count, client, block) for block in blocks]
    pool.shutdown(wait=False)
    return futures


def _count(client, block: dict) -> tuple[Count | None, float, str]:
    try:
        got, cost, stop = claude.answer(client, [{"role": "user", "content": [block, {"type": "text", "text": PROMPT}]}],
                                        SCHEMA, 8000, what="count")
    except Exception as e:
        return None, 0.0, str(e)
    if got is None:
        return None, cost, stop
    return [(s["staves"], s["measures"]) for s in got["systems"]], cost, stop


def found(xml: str) -> list[tuple[int, int, int]]:
    """(staves, measures, barlines inside a measure) of each system in a sheet's XML."""
    out = []
    for system in SYSTEM.findall(xml):
        first = system[system.find("<part "):system.find("</part>")]
        out.append((len(STAFF.findall(system)), len(STACK.findall(system)), first.count("<mid-barline")))
    return out


def _staves(system: str) -> list[tuple[int, int, list, list]]:
    """(left, right, top line points, bottom line points) of each staff of a system."""
    out = []
    for staff in re.split(r"(?=<staff id=)", system)[1:]:
        lines = LINE.findall(staff[:staff.find("</lines>")])
        if len(lines) < 2:
            continue
        top, bottom = ([tuple(map(float, p)) for p in POINT.findall(line)] for line in (lines[0], lines[-1]))
        left, right = map(int, STAFF.match(staff).groups())
        out.append((left, right, top, bottom))
    return out


def _y(points: list, xs: np.ndarray) -> np.ndarray:
    return np.interp(xs, [p[0] for p in points], [p[1] for p in points])


def gap_barlines(dark: np.ndarray, system: str, interline: float) -> list[tuple[float, int]]:
    """(x, width) of each line drawn down the gaps between the staves of a system, from one
    staff's bottom line to the next one's top line, in at least half of the gaps, that
    Audiveris did not take for a barline. Lyrics, hyphens and stems fill a gap only in part."""
    staves = _staves(system)
    if len(staves) < 2:
        return []
    left, right = max(s[0] for s in staves), min(s[1] for s in staves)
    xs = np.arange(left, right)
    band = dark[:, left:right]
    wide = band.copy()  # a line a pixel off upright still fills one of three columns
    wide[:, 1:] |= band[:, :-1]
    wide[:, :-1] |= band[:, 1:]
    filled = np.vstack([np.zeros((1, wide.shape[1]), np.int32), np.cumsum(wide, axis=0, dtype=np.int32)])
    lines = []  # (x, width) in any gap
    edge = max(1, round(EDGE * interline))
    columns = np.arange(len(xs))
    for upper, lower in zip(staves, staves[1:]):
        y0 = np.clip(np.rint(_y(upper[3], xs)).astype(int) + edge, 0, dark.shape[0])
        y1 = np.clip(np.rint(_y(lower[2], xs)).astype(int) - edge, 0, dark.shape[0])
        size = y1 - y0
        cover = np.where(size > 0, (filled[y1, columns] - filled[y0, columns]) / np.maximum(size, 1), 0)
        full = np.concatenate(([False], cover >= GAP_COVER, [False])).astype(np.int8)
        edges = np.diff(full)
        for a, b in zip(np.flatnonzero(edges == 1), np.flatnonzero(edges == -1)):
            if b - a <= BAR_WIDTH * interline + 2:
                lines.append((left + (a + b - 1) / 2, int(b - a)))
    known = [float(x) for pair in STACK.findall(system) for x in pair]
    out, near = [], NEAR * interline
    for x, width in sorted(lines):
        if out and x - out[-1][0][-1] <= near:
            out[-1][0].append(x)
            out[-1][1].append(width)
        else:
            out.append(([x], [width]))
    return [(float(np.median(group)), max(1, int(np.median(widths)) - 2)) for group, widths in out
            if len(group) * 2 >= len(staves) - 1 and min(group) - left > near
            and all(abs(np.median(group) - k) > near for k in known)]


def draw_barlines(img: Image.Image, xml: str, interline: float, systems: set[int]) -> tuple[Image.Image, int]:
    """img with the lines found by gap_barlines in the given systems (by index) drawn through
    the staves as well, and how many."""
    a = np.asarray(img.convert("L")).copy()
    dark = a <= 255 - INK
    drawn = 0
    for k, system in enumerate(SYSTEM.findall(xml)):
        if k not in systems:
            continue
        for x, width in gap_barlines(dark, system, interline):
            x0 = round(x - width / 2)
            for _, _, top, bottom in _staves(system):
                ys = _y(top, np.array([x]))[0], _y(bottom, np.array([x]))[0]
                a[math.floor(ys[0]):math.ceil(ys[1]) + 1, x0:x0 + width] = 0
            drawn += 1
    return Image.fromarray(a), drawn


def _lacks(seen: Count, read: list[tuple[int, int, int]]) -> tuple[int, list[int]]:
    """(staves Claude counts that Audiveris did not find; the systems, where both find the
    same systems, in which Audiveris found fewer measures, counting its mid-barlines)."""
    staves = sum(s for s, _ in seen) - sum(s for s, _, _ in read)
    if [s for s, _ in seen] != [s for s, _, _ in read]:
        return staves, []
    return staves, [k for k, ((_, m), (_, n, mid)) in enumerate(zip(seen, read)) if m > n + mid]


def _gap(seen: Count, read: list[tuple[int, int, int]]) -> tuple[int, int]:
    """How far Audiveris's reading of a page is from Claude's count: staves, then measures."""
    staves = abs(len(seen) - len(read)) + abs(sum(s for s, _ in seen) - sum(s for s, _, _ in read))
    if len(seen) == len(read):
        return staves, sum(abs(m - n) for (_, m), (_, n, _) in zip(seen, read))
    return staves, abs(sum(m for _, m in seen) - sum(n for _, n, _ in read))


def _describe(systems: list) -> str:
    if not systems:
        return "no systems"
    staves = sorted({s[0] for s in systems})
    return (f"{len(systems)} system{'s' if len(systems) > 1 else ''} of {'/'.join(map(str, staves))} staves, "
            f"{'+'.join(str(s[1]) for s in systems)} measures")


def settle(counting: list[Future] | None, mxls: list[Path], omr: Path, pages: list[Image.Image], kept: list[int],
           interline: float, log=print) -> list[Path]:
    """Compare Audiveris's reading in omr (sheet n is pages[n], page kept[n] of those
    counted) with Claude's count; where a change to a page may bring back what it lacks,
    read the book again with the pages changed, and keep that reading if it agrees better.
    Return the .mxl files of the reading kept."""
    if not counting:
        return mxls
    try:
        counted = [f.result() for f in counting]
        cost = sum(c for _, c, _ in counted)
        seen = [counted[k][0] for k in kept]
        log(f"Claude counted the systems of {sum(c is not None for c, _, _ in counted)} of {len(counted)} page(s) "
            f"(${cost:.3f})")
        for n, (count, _, why) in enumerate(counted, 1):
            if count is None:
                log(f"Page {n} not counted: {why}")
        xmls = audiveris.sheets(omr)
        if len(xmls) != len(pages):
            return mxls
        read = [found(xml) for xml in xmls]
        changed, why = list(pages), set()
        for n, (ours, theirs, xml) in enumerate(zip(seen, read, xmls)):
            if ours is None or _gap(ours, theirs) == (0, 0):
                continue
            log(f"Page {kept[n] + 1}: Claude counts {_describe(ours)}; Audiveris found {_describe(theirs)}"
                + (f", {sum(m for _, _, m in theirs)} barline(s) inside measures" if any(m for _, _, m in theirs)
                   else ""))
            staves, systems = _lacks(ours, theirs)
            page = np.asarray(pages[n].convert("L"))
            if staves > 0 and np.median(page) > 255 - INK:  # firming takes grey paper for ink
                firmed = firm_lines(pages[n], interline)
                if not np.array_equal(np.asarray(firmed), page):
                    changed[n] = firmed
                    why.add("staff")
            elif systems:
                drawn, count = draw_barlines(pages[n], xml, interline, set(systems))
                if count:
                    changed[n] = drawn
                    why.add("barline")
                    log(f"Page {kept[n] + 1}: drew {count} barline(s) printed only between the staves through them")
        if not why:
            return mxls
        redo = [kept[n] + 1 for n in range(len(pages)) if changed[n] is not pages[n]]
        log(Step(f"Recognising page{'s' if len(redo) > 1 else ''} {', '.join(map(str, redo))} again",
                 "Claude counted more " + " and ".join(sorted({"staff": "staves", "barline": "measures"}[w]
                                                              for w in why))
                 + " than recognition found, so the page is made clearer where recognition stumbled and read "
                 "again, and the reading that agrees better with Claude's count is kept."))
        again = omr.parent / "again"
        shutil.rmtree(again, ignore_errors=True)
        again.mkdir()
        try:
            new = audiveris.transcribe(save_tiff(changed, again / f"{omr.stem}.tif"), again)
        except audiveris.AudiverisError as e:
            log(f"Keeping the first reading; recognising again failed: {e}")
            return mxls
        xmls = audiveris.sheets(again / omr.name)
        reread = [found(xml) for xml in xmls] if len(xmls) == len(pages) else []
        before = [_gap(s, r) for s, r in zip(seen, read) if s is not None]
        after = [_gap(s, r) for s, r in zip(seen, reread) if s is not None]
        if not reread or any(b > a for a, b in zip(before, after)) or after == before:
            log("Keeping the first reading; the second agrees no better with Claude's count")
            return mxls
        for mxl in mxls:
            mxl.unlink()
        moved = []
        for path in again.iterdir():
            path.replace(omr.parent / path.name)
            if path.suffix == ".mxl":
                moved.append(omr.parent / path.name)
        again.rmdir()
        for n in range(len(pages)):
            if changed[n] is not pages[n]:
                log(f"Page {kept[n] + 1} read again: Audiveris now finds {_describe(reread[n])}")
        return sorted(moved)
    except Exception as e:  # the score is complete without this step
        log(f"Could not compare Claude's count of the systems with recognition's: {e}")
        return mxls
