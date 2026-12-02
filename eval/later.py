"""Run a later page of a sample as the pages before it left the song, for a test of that
page alone without paying again for what the first pages told.

Usage: uv run --env-file .env python -X utf8 eval/later.py [--inputs DIR] [--dry] [name ...]
Each input, "<song> - page 3.pdf", is run with what the run of "<song> - pages 1-2" in
work/samples knew, into "work/samples/<song> - page 3, after pages 1-2/":
- whether the PDF is a notation program's: a later page has no title, by which a run tells;
- Claude's reading of the first page (credits, part labels, whether the words are verses),
  in place of asking it about this page, with the first system's clefs where this page's
  first system shows the same staves (by the clefs Claude read on the page alone): a run
  gives each part those clefs wherever it is shown; and the last meter of the earlier
  pages, which a later page does not print; not their key, which it prints itself;
- the earlier pages' part names, where there are as many parts, and their credits, so that
  text repeating them is a running title;
- bar numbers that go on from theirs.
Claude's answers that an earlier run of this kind or a run of the page alone ("<song> - page
3") kept are used again for the very same requests; only the others are sent, and a run
again keeps every answer it finds in its folder. With --dry none is sent, and the run says
which it would send. The app itself does none of this: an upload is a song of its own.
"""

import argparse
import difflib
import json
import re
import shutil
import sys
import time
import traceback
import xml.etree.ElementTree as ET
from dataclasses import asdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from readablemusic import claude, pipeline  # noqa: E402
from readablemusic.engrave import to_pdf  # noqa: E402
from readablemusic.pagetext import SIMILAR, Item  # noqa: E402
from readablemusic.vision import Reading  # noqa: E402

SAMPLES = ROOT / "work" / "samples"
NO_KEY = 99  # a key no score has: the earlier pages' key is not carried, the page prints its own


def facts(earlier: Path) -> dict:
    """What the run of the earlier pages knew that a later page does not print."""
    log = (earlier / "log.txt").read_text(encoding="utf-8")
    first = json.loads(next((earlier / "work" / "claude").glob("first page *.json")).read_text(encoding="utf-8"))
    root = ET.parse(next(earlier.glob("*.musicxml"))).getroot()
    part = root.find("part")
    times = [f"{t.findtext('beats')}/{t.findtext('beat-type')}" for t in part.iter("time")]
    return {
        "notation": "from the PDF" in log and "Finding the words on the page" not in log,
        "answer": first["answer"],
        "time": times[-1] if times else "",
        "names": [(p.findtext("part-name"), p.findtext("part-abbreviation")) for p in root.iter("score-part")],
        "credits": [("title", root.findtext("work/work-title"))] + [(c.get("type"), c.text) for c in root.iter("creator")],
        "last": int(part.findall("measure")[-1].get("number")),
    }


def same_staves(known: dict, alone: Path) -> bool:
    """Whether this page's first system has the staves of page 1's, by their clefs as Claude
    read them on each (Michtav le-achi: page 3 begins with a solo staff that page 1 hides)."""
    kept = next((alone / "work" / "claude").glob("first page *.json"), None)
    if kept is None:
        return False
    here = json.loads(kept.read_text(encoding="utf-8"))["answer"]["staves"]
    return [s["clef"] for s in here if s["clef"] != "other"] ==         [s["clef"] for s in known["answer"]["staves"] if s["clef"] != "other"]


def kept_reading(known: dict, clefs: bool) -> Reading:
    a = known["answer"]
    credits = {kind: a[kind].strip() for kind in ("title", "subtitle", "composer", "lyricist", "arranger") if a[kind].strip()}
    return Reading([s["clef"] for s in a["staves"]] if clefs else [], NO_KEY, known["time"], credits, tuple(" ".join(n.split()) for n in a["notes"] if n.strip()),
                   a["legibility"], tuple(p.strip() for p in a["problems"] if p.strip()), a["verses"],
                   tuple(s["label"].strip() for s in a["staves"]))


def renumber(xml: Path, last: int) -> None:
    """Bars numbered on from the earlier pages' last."""
    text = xml.read_text(encoding="utf-8")
    out = []
    for chunk in re.split(r"(?=<part id=)", text):
        count = iter(range(last + 1, last + 100000))
        out.append(re.sub(r'(<measure\b[^>]*?\bnumber=")[^"]*"', lambda m: f'{m.group(1)}{next(count)}"', chunk))
    xml.write_text("".join(out), encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description="Run later pages as the pages before them left the song.")
    parser.add_argument("names", nargs="*", help="run only the files whose names hold one of these")
    parser.add_argument("--inputs", type=Path, default=ROOT / "samples" / "page-3")
    parser.add_argument("--dry", action="store_true", help="send nothing; say what would be sent")
    args = parser.parse_args()
    ask, here = claude.answer, {}

    def answer(client, messages, schema, max_tokens, what="answer"):
        """The answer kept for this very request, by an earlier run of this page after the
        first ones or by the run of the page alone, or Claude's."""
        claude.RECORD.mkdir(parents=True, exist_ok=True)
        for kept in (claude.RECORD, here["alone"] / "work" / "claude"):
            if kept.is_dir() and (got := claude.recorded(kept, client, messages, schema, max_tokens, what))[2] != "not recorded":
                if kept != claude.RECORD:
                    shutil.copy(next(kept.glob(f"* {claude._fingerprint(messages, schema, max_tokens)}.json")), claude.RECORD)
                here["reused"] += 1
                return got  # with what it cost then, so that the cap of a notation program's PDF counts it
        here["new"].append(what)
        if args.dry:
            return None, 0.0, "not sent (--dry)"
        got = ask(client, messages, schema, max_tokens, what)
        here["paid"] += got[1]
        return got

    read_text, check_first, standardize = pipeline._read_text, pipeline._check_first_page, pipeline.standardize_names

    def text(source, pages, interline, points):
        items = read_text(source, pages, interline, points)
        # A later page's text that repeats a credit is a running title (as pagetext's
        # _settle_later_pages has it), which this run, taking the page for the first, would print.
        credits = [t.lower() for _, t in here["known"]["credits"] if t]
        for item in items:
            if item.kind not in pipeline.CREDITS and any(
                    difflib.SequenceMatcher(None, item.text.lower(), t).ratio() >= SIMILAR for t in credits):
                item.kind = "furniture"
        if here["known"]["notation"] and not any(i.kind in pipeline.CREDITS for i in items):
            # The credits of page 1, by which the run tells a notation program's PDF; a box of
            # one point in the corner, where whitening or reading it again takes nothing.
            items += [Item(kind, text, 0, (0, 0, 1, 1), 0) for kind, text in here["known"]["credits"]
                      if kind in pipeline.CREDITS and text and text.strip()]
        return items

    def first_page(book, check):
        check_first(book, check)  # with the kept reading: a scan takes its meter here
        if not book.scanned and (changed := pipeline.correct(book.mxls[0], Reading([], NO_KEY, here["known"]["time"], {}))):
            book.log(f"Read again with the meter of the earlier pages: {changed}")

    def names(score, stacked=None):
        footnotes = standardize(score, stacked)
        known = here["known"]["names"]
        if len(known) == len(score.parts):
            for part, (name, abbreviation) in zip(score.parts, known):
                part.partName, part.partAbbreviation = name, abbreviation
        else:
            here["notes"].append(f"names not carried: {len(score.parts)} parts here, {len(known)} before")
        return footnotes

    claude.answer, pipeline._read_text, pipeline._check_first_page, pipeline.standardize_names = answer, text, first_page, names
    if args.dry:
        import os
        os.environ.setdefault("ANTHROPIC_API_KEY", "dry-run")
        os.environ["ANTHROPIC_BASE_URL"] = "http://127.0.0.1:9"  # nothing leaves the machine
    for src in sorted(args.inputs.glob("*.pdf")):
        if args.names and not any(w in src.name for w in args.names):
            continue
        song = src.stem.rsplit(" - page", 1)[0]
        earlier, alone = SAMPLES / f"{song} - pages 1-2", SAMPLES / src.stem
        dest = SAMPLES / f"{src.stem}, after pages 1-2"
        if not (earlier / "log.txt").is_file():
            print(f"        no run of {earlier.name}: skipped")
            continue
        # What an earlier run here paid for stays (work/claude); the rest is made again.
        for path in [*dest.glob("*"), *(dest / "work").glob("*")] if dest.exists() else []:
            if path.name not in ("work", "claude"):
                shutil.rmtree(path) if path.is_dir() else path.unlink()
        known = facts(earlier)
        here.update(known=known, alone=alone, reused=0, new=[], paid=0.0, notes=[])
        (dest / "work").mkdir(parents=True, exist_ok=True)
        (dest / "work" / pipeline.KEPT).write_text(json.dumps(
            {"inputs": pipeline._uploaded([src]), "reading": asdict(kept_reading(known, clefs := same_staves(known, alone)))}),
            encoding="utf-8")
        start, lines = time.monotonic(), [f"Taken from {earlier.name}: a {'notation program' if known['notation'] else 'scanned'} "
                                          f"PDF, meter {known['time'] or 'none'}, {len(known['names'])} part names, "
                                          f"bars after {known['last']}, the first page's reading"
                                          f"{', with its clefs' if clefs else ''}"]
        try:
            for xml in pipeline.transcribe([src], dest, log=lines.append):
                renumber(xml, known["last"])
                if not args.dry:
                    to_pdf(xml, xml.with_suffix(".pdf"))
            state = "ok"
        except Exception:
            (dest / "error.log").write_text(traceback.format_exc(), encoding="utf-8")
            state = "FAILED"
        lines += here["notes"]
        (dest / "log.txt").write_text("\n".join(map(str, lines)) + "\n", encoding="utf-8")
        print(f"{time.monotonic() - start:5.0f}s  {state:6}  {src.name}: {here['reused']} answer(s) used again, "
              f"{len(here['new'])} {'to send' if args.dry else 'sent'} {sorted(set(here['new']))}, ${here['paid']:.2f}",
              flush=True)


if __name__ == "__main__":
    main()
