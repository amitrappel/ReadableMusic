# Sample scans

Put sample sheets in `samples/raw/`: `.pdf`, `.png`, `.jpg`, `.tif`. Everything in this
folder except this README is git-ignored, because sheet music is often copyrighted and
this repository is public.

`uv run python eval/samples.py [name ...]` converts them into `work/samples/<name>/`,
which is where the results are read and compared with the originals. There are no answer
keys for these; the answer-key evaluation uses Bach chorales from music21 (see
[docs/design.md](../docs/design.md), "Testing").

Useful variety: separate staff per voice, two voices sharing one staff, Hebrew lyrics,
English lyrics, mixed, several verses, phone photos, photocopies, low-resolution scans,
handwriting.
