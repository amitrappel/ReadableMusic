"""Tidy what Audiveris read: its OCR'd lyrics (ligatures and vowel points, words left open,
lines of marks read as words), and what a cappella users do not want in the output, chord
symbols read by Audiveris (chords.py reads them better) and long text directions."""

import re
import unicodedata

import music21 as m21

from .chords import CHORD_NAME  # read as text
from .parts import system_starts

NIQQUD = re.compile(r"[֑-ׇ]")  # Hebrew cantillation marks and vowel points
OPEN = ("begin", "middle")  # syllables that a later syllable of the same word must follow
MAX_STRAY_SYLLABLES = 2  # a system's lyric line this short, of lone letters, is marks read as text
STRAY = re.compile(r"\s*[a-zA-Z]?\s*")  # fermatas read as 'm', dynamics as 'f'; a lone Hebrew letter is sung
MAX_DIRECTION_WORDS = 4  # Audiveris's longer "directions" are titles and credits that slipped through


def clean_text(text: str) -> str:
    """Undo OCR ligatures ('ﬁ' -> 'fi') and drop niqqud, which we never output."""
    return NIQQUD.sub("", unicodedata.normalize("NFKC", text)).strip()


def clean_lyrics(score: m21.stream.Score) -> m21.stream.Score:
    for n in score.recurse().notes:
        for lyric in list(n.lyrics):
            text = clean_text(lyric.text or "")
            if text:
                lyric.text = text
            else:
                n.lyrics.remove(lyric)
    for part in score.parts:
        close_words(part)
    return score


def drop_stray_lines(score: m21.stream.Score) -> m21.stream.Score:
    """Drop lyric lines of a lone Latin letter or two, then number each system's lines from 1.

    Tesseract reads fermatas as 'm'; Audiveris gives each such mark a lyric line of its own,
    which pushes the real line to verse 2 in that system only. Run before parts are merged,
    while the score still knows where systems start.
    """
    for part in score.parts:
        measures = list(part.getElementsByClass(m21.stream.Measure))
        starts = system_starts(part) + [len(measures)]
        for start, end in zip(starts, starts[1:]):
            lines: dict[int, list[tuple[m21.note.NotRest, m21.note.Lyric]]] = {}
            for m in measures[start:end]:
                for n in m.recurse().notes:
                    for lyric in n.lyrics:
                        lines.setdefault(lyric.number, []).append((n, lyric))
            kept = []
            for number in sorted(lines):
                found = lines[number]
                if len(found) <= MAX_STRAY_SYLLABLES and all(STRAY.fullmatch(ly.text or "") for _, ly in found):
                    for n, lyric in found:
                        n.lyrics.remove(lyric)
                else:
                    kept.append(found)
            for number, found in enumerate(kept, start=1):
                for _, lyric in found:
                    lyric.number = number
    return score


def close_words(part: m21.stream.Part) -> None:
    """End words that OCR left open, which engravers draw as hyphens up to the next syllable.

    'pa...' with an extension line is often read as the start of a word. A word that goes on
    in another voice (the alto's, after a chord both parts sang) ends in a printed hyphen,
    since the engraver draws hyphens only between syllables of one voice.
    """
    verses: dict[int, list[tuple[m21.note.Lyric, str]]] = {}
    for n in part.recurse().notes:
        voice = str(n.activeSite.id) if isinstance(n.activeSite, m21.stream.Voice) else "1"
        for lyric in n.lyrics:
            verses.setdefault(lyric.number, []).append((lyric, voice))
    for lyrics in verses.values():
        for (lyric, voice), (after, other) in zip(lyrics, lyrics[1:] + [(None, None)]):
            if lyric.syllabic not in OPEN:
                continue
            if lyric.text.endswith(("...", "…", "_")) or after is None or after.syllabic not in ("middle", "end"):
                lyric.syllabic = "single" if lyric.syllabic == "begin" else "end"
            elif other != voice:
                lyric.text += "-"
                lyric.syllabic = "single" if lyric.syllabic == "begin" else "end"
                after.syllabic = "begin" if after.syllabic == "middle" else "single"


def mark_words(score: m21.stream.Score, rewritten: set) -> None:
    """Mark the directions of the (part, measure) indices rewritten as Claude's, which leaves
    out titles and credits: tidy keeps its long ones."""
    parts = list(score.parts)
    for p, k in rewritten:
        measures = parts[p].getElementsByClass(m21.stream.Measure) if p < len(parts) else []
        if k < len(measures):
            for el in measures[k].recurse().getElementsByClass(m21.expressions.TextExpression):
                el.editorial.claude = True


def tidy(score: m21.stream.Score) -> m21.stream.Score:
    """Drop chord symbols (also when read as text) and Audiveris's long text directions, in place."""
    for el in list(score.recurse().getElementsByClass((m21.harmony.Harmony, m21.expressions.TextExpression))):
        if (isinstance(el, m21.harmony.Harmony) or CHORD_NAME.fullmatch(el.content.strip())
                or (len(el.content.split()) > MAX_DIRECTION_WORDS and not el.editorial.get("claude"))):
            el.activeSite.remove(el)
    return score
