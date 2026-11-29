import zipfile
from concurrent.futures import Future

import numpy as np
from PIL import Image, ImageDraw

from readablemusic import audiveris, structure

TOPS = (100, 200, 300)  # three staves, 10 pixels between their lines


def _sheet(stacks: tuple[int, ...] = (20, 300, 580), mid: bool = False) -> str:
    staves = ""
    for n, top in enumerate(TOPS, 1):
        lines = "".join(f'<line><point x="20" y="{top + 10 * k}"/><point x="580" y="{top + 10 * k}"/></line>'
                        for k in range(5))
        staves += f'<staff id="{n}" left="20" right="580"><lines>{lines}</lines></staff>'
    found = "".join(f'<stack id="{k}" left="{a}" right="{b}"/>' for k, (a, b) in enumerate(zip(stacks, stacks[1:]), 1))
    measure = "<measure><mid-barline/></measure>" if mid else "<measure/>"
    return f'<sheet><system id="1">{found}<part id="1">{staves}{measure}</part></system></sheet>'


def _page() -> Image.Image:
    img = Image.new("L", (600, 400), 255)
    draw = ImageDraw.Draw(img)
    for top in TOPS:
        for k in range(5):
            draw.line([(20, top + 10 * k), (580, top + 10 * k)], fill=0)
    for x in (150, 300):  # barlines down both gaps only; Audiveris has the one at 300
        for top in TOPS[:2]:
            draw.rectangle([x, top + 41, x + 1, top + 99], fill=0)
    draw.rectangle([400, 141, 401, 199], fill=0)  # down one gap of two
    draw.rectangle([500, 241, 500, 270], fill=0)  # a stem halfway down a gap
    return img


def test_audiveris_counts_staves_measures_and_barlines_inside_measures():
    assert structure.found(_sheet()) == [(3, 2, 0)]
    assert structure.found(_sheet(mid=True)) == [(3, 2, 1)]


def test_barlines_drawn_only_between_the_staves_are_found_and_drawn_through_them():
    dark = np.asarray(_page()) < 128
    system = structure.SYSTEM.findall(_sheet())[0]
    assert [round(x) for x, _ in structure.gap_barlines(dark, system, 10.0)] == [150, 400]
    drawn, count = structure.draw_barlines(_page(), _sheet(), 10.0, {0})
    a = np.asarray(drawn)
    assert count == 2
    assert a[115, 150] == 0 and a[315, 400] == 0  # within the staves now
    assert a[115, 500] == 255 and a[315, 300] == 255  # not the stem, nor Audiveris's barline


def test_what_audiveris_lacks_against_claudes_count():
    assert structure._lacks([(3, 4)], [(3, 2, 0)]) == (0, [0])
    assert structure._lacks([(3, 3)], [(3, 2, 1)]) == (0, [])  # it found the barline, inside a measure
    assert structure._lacks([(4, 6), (4, 5)], [(4, 6, 0)]) == (4, [])
    assert structure._gap([(4, 6), (4, 5)], [(4, 6, 0)]) == (5, 5)
    assert structure._gap([(3, 4)], [(3, 2, 0)]) == (0, 2)


def _project(path, sheet: str) -> None:
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("sheet#1/sheet#1.xml", sheet)


def _counted(count) -> list[Future]:
    future = Future()
    future.set_result((count, 0.04, "end_turn"))
    return [future]


def test_a_page_read_again_with_its_barlines_drawn_is_kept_where_it_agrees_better(tmp_path, monkeypatch):
    omr, mxl = tmp_path / "song.omr", tmp_path / "song.mxl"
    _project(omr, _sheet())
    mxl.write_text("first")
    sent = []

    def transcribe(image, out_dir):
        sent.append(np.asarray(Image.open(image)))
        _project(out_dir / "song.omr", _sheet(stacks=(20, 150, 300, 400, 580)))
        (out_dir / "song.mxl").write_text("again")
        return [out_dir / "song.mxl"]

    monkeypatch.setattr(audiveris, "transcribe", transcribe)
    log = []
    assert structure.settle(_counted([(3, 4)]), [mxl], omr, [_page()], [0], 10.0, log.append) == [mxl]
    assert mxl.read_text() == "again" and sent[0][115, 150] == 0
    assert structure.found(audiveris.sheet(omr, 1)) == [(3, 4, 0)]
    assert not (tmp_path / "again").exists()


def test_the_first_reading_stays_where_the_second_agrees_no_better(tmp_path, monkeypatch):
    omr, mxl = tmp_path / "song.omr", tmp_path / "song.mxl"
    _project(omr, _sheet())
    mxl.write_text("first")

    def transcribe(image, out_dir):
        _project(out_dir / "song.omr", _sheet())
        (out_dir / "song.mxl").write_text("again")
        return [out_dir / "song.mxl"]

    monkeypatch.setattr(audiveris, "transcribe", transcribe)
    log = []
    assert structure.settle(_counted([(3, 4)]), [mxl], omr, [_page()], [0], 10.0, log.append) == [mxl]
    assert mxl.read_text() == "first"
    assert any("no better" in str(line) for line in log)


def test_nothing_is_read_again_where_claude_counts_as_audiveris_found_or_did_not_count(tmp_path, monkeypatch):
    omr, mxl = tmp_path / "song.omr", tmp_path / "song.mxl"
    _project(omr, _sheet(mid=True))
    monkeypatch.setattr(audiveris, "transcribe", lambda *a: 1 / 0)
    for count in ([(3, 2)], [(3, 3)], None):  # the same; a barline Audiveris put inside a measure; no answer
        assert structure.settle(_counted(count), [mxl], omr, [_page()], [0], 10.0, lambda m: None) == [mxl]
    assert structure.settle(None, [mxl], omr, [_page()], [0], 10.0) == [mxl]
