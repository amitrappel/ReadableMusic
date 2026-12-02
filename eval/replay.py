"""Run the pipeline again on the Audiveris results saved in work/samples, without Audiveris
or Claude, and keep everything it writes, so that two versions of the code can be compared.

Usage: uv run python -X utf8 eval/replay.py LABEL [--inputs DIR] [name-substring ...]
Writes work/replay/LABEL/<sample>/: the MusicXML (with its dates and random part ids
evened out), the PDF, a hash of each entry of the Audiveris project as corrected, the
corrected .mxl and the log. Then compare two runs with `diff -r work/replay/A work/replay/B`.

To compare with a committed version, check it out beside the project and put its source
first on the path for one of the runs:
    git worktree add --detach ../before HEAD
    PYTHONPATH=../before/src uv run python -X utf8 eval/replay.py before
Audiveris is replaced by the saved project and export, and the export after the PDF's
corrections returns the saved .mxl, so those corrections show in the project's hashes only.

Claude is never asked, but with --send: then a request the code now makes differently, and
only such a request, is sent, and its answer kept beside the others, so that the next replay
has it (a change to what is asked costs only what is new; run with `uv run --env-file .env`).
Where a run kept Claude's answers (work/claude, since 2026-11-29)
and Audiveris's reading before Claude changed it (<input> - audiveris.mxl), the steps that
ask Claude run again from that reading and get the kept answers, so every step after the
answers is checked; a request the code now makes differently gets none. Older runs replay
without Claude, from the reading as Claude left it.
"""

import argparse
import functools
import hashlib
import os
import re
import shutil
import time
import traceback
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
KEY = os.environ.pop("ANTHROPIC_API_KEY", None)  # used with --send only
os.environ.setdefault("TESSDATA_PREFIX", str(ROOT / "tools" / "tessdata"))

import reportlab.rl_config  # noqa: E402

reportlab.rl_config.invariant = 1  # PDFs without dates or random ids

import readablemusic  # noqa: E402
from readablemusic import audiveris, claude  # noqa: E402
from readablemusic.engrave import to_pdf  # noqa: E402
from readablemusic.pipeline import transcribe  # noqa: E402

ASK = claude.answer  # asks Claude: called only with --send, for a request no answer was kept for
SENT = {"cost": 0.0, "requests": 0}

SAMPLES = ROOT / "work" / "samples"
RAW = ROOT / "samples" / "raw"
OUT = ROOT / "work" / "replay"
RUN = OUT / "run"  # the same folder for every label, so that the logs compare


def normalise(xml: str) -> str:
    xml = re.sub(r"<encoding-date>[^<]*</encoding-date>", "<encoding-date/>", xml)
    ids: dict[str, str] = {}
    for m in re.finditer(r'\bid="(P[0-9a-fA-F]+)"', xml):
        ids.setdefault(m.group(1), f"P{len(ids) + 1}")
    return re.sub(r'\b(id|part)="(P[0-9a-fA-F]+)"', lambda m: f'{m.group(1)}="{ids.get(m.group(2), m.group(2))}"', xml)


def even_ids(log: str) -> str:
    """The log with the random part ids that music21 writes (P and 32 hex digits) numbered
    in their order, so that two logs of one score compare."""
    ids: dict[str, str] = {}
    return re.sub(r"\bP[0-9a-f]{32}\b", lambda m: ids.setdefault(m.group(0), f"P_{len(ids) + 1}"), log)


def hashes(omr: Path) -> str:
    with zipfile.ZipFile(omr) as z:
        return "".join(f"{name} {hashlib.sha1(z.read(name)).hexdigest()}\n" for name in sorted(z.namelist()))


def replay(saved: Path, raw: Path, dest: Path, send: bool = False) -> None:
    stem = raw.stem
    # Claude's steps change Audiveris's reading in place: a run that kept Claude's answers
    # also kept the reading as Audiveris left it, and the steps run again from there.
    answers, audiveris_read = saved / "claude", saved / f"{stem} - audiveris.mxl"
    asks = answers.is_dir() and audiveris_read.is_file() and hasattr(claude, "recorded")
    first = audiveris_read if asks else saved / f"{stem}.mxl"
    if asks and send:
        os.environ["ANTHROPIC_API_KEY"] = KEY or ""

        def answer(client, messages, schema, max_tokens, what="answer"):
            got = claude.recorded(answers, client, messages, schema, max_tokens, what)
            if got[2] != "not recorded":
                return got
            record, claude.RECORD = claude.RECORD, answers  # kept with the sample's own
            try:
                got = ASK(client, messages, schema, max_tokens, what)
            finally:
                claude.RECORD = record
            SENT["cost"] += got[1]
            SENT["requests"] += 1
            return got
        claude.answer = answer
    elif asks:
        os.environ["ANTHROPIC_API_KEY"] = "replay"  # never sent: every answer is a kept one
        claude.answer = functools.partial(claude.recorded, answers)
    else:
        os.environ.pop("ANTHROPIC_API_KEY", None)
        claude.answer = ASK

    def saved_transcribe(image: Path, out_dir: Path) -> list[Path]:
        out_dir.mkdir(parents=True, exist_ok=True)
        mxl, omr = out_dir / f"{image.stem}.mxl", out_dir / f"{image.stem}.omr"
        shutil.copy(saved / f"{stem}.omr", omr)
        shutil.copy(first, mxl)
        audiveris.header_clefs(mxl, omr)
        return [mxl]

    def saved_export(omr: Path, out_dir: Path) -> list[Path]:
        mxl = out_dir / f"{omr.stem}.mxl"
        audiveris.header_clefs(mxl, omr)
        return [mxl]

    audiveris.transcribe, audiveris.export = saved_transcribe, saved_export
    shutil.rmtree(RUN, ignore_errors=True)
    lines = []
    try:
        for xml in transcribe([raw], RUN, log=lambda m: lines.append(str(m))):
            lines.append(f"PDF pages: {to_pdf(xml, xml.with_suffix('.pdf'))}")
            (dest / xml.name).write_text(normalise(xml.read_text(encoding="utf-8")), encoding="utf-8")
            shutil.copy(xml.with_suffix(".pdf"), dest / xml.with_suffix(".pdf").name)
        for omr in (RUN / "work").glob("*.omr"):
            (dest / "omr-entries.txt").write_text(hashes(omr), encoding="utf-8")
        if (mxl := RUN / "work" / f"{stem}.mxl").is_file():  # read here, as the code compared may have no reader
            with zipfile.ZipFile(mxl) as z:
                name = next(n for n in z.namelist() if n.endswith(".xml") and not n.startswith("META-INF"))
                (dest / "work-mxl.xml").write_bytes(z.read(name))
    except Exception:
        lines.append("FAILED\n" + re.sub(r'File "[^"]*[\\/](readablemusic[\\/][^"]*)"', r'File "\1"',
                                         traceback.format_exc()))
    (dest / "log.txt").write_text(even_ids("\n".join(lines)) + "\n", encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description="Replay the saved readings of the samples.")
    parser.add_argument("label", help="the folder in work/replay to write to")
    parser.add_argument("names", nargs="*", help="replay only the samples whose names hold one of these")
    parser.add_argument("--inputs", type=Path, default=RAW, help="the folder of the inputs (default: samples/raw)")
    parser.add_argument("--send", action="store_true", help="send the requests no answer was kept for (paid)")
    args = parser.parse_args()
    if args.send and not KEY:
        parser.error("--send needs ANTHROPIC_API_KEY (uv run --env-file .env ...)")
    label, wanted = args.label, args.names
    print(f"readablemusic from {Path(readablemusic.__file__).parent}", flush=True)
    raws = {p.stem: p for p in args.inputs.iterdir()}
    for folder in sorted(p for p in SAMPLES.iterdir() if p.is_dir()):
        saved = folder / "work"
        if not any(saved.glob("*.mxl")) or (wanted and not any(w in folder.name for w in wanted)):
            continue
        # The reading of the whole input: a run of its first page alone may be saved beside it.
        stem = next((m.stem for m in sorted(saved.glob("*.mxl")) if m.stem in raws), None)
        if stem is None:
            print(f"no input in samples/raw for {folder.name}", flush=True)
            continue
        dest = OUT / label / folder.name
        shutil.rmtree(dest, ignore_errors=True)
        dest.mkdir(parents=True)
        start = time.monotonic()
        before = dict(SENT)
        replay(saved, raws[stem], dest, args.send)
        failed = "FAILED" in (dest / "log.txt").read_text(encoding="utf-8")
        sent = f"  sent {SENT['requests'] - before['requests']} (${SENT['cost'] - before['cost']:.2f})" if args.send else ""
        print(f"{time.monotonic() - start:5.0f}s  {'FAILED' if failed else 'ok    '}  {folder.name}{sent}", flush=True)


if __name__ == "__main__":
    main()
