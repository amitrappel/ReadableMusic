import music21 as m21
import pytest
from PIL import Image, ImageDraw

from readablemusic import claude, pipeline
from readablemusic.audiveris import AudiverisError, write_mxl
from readablemusic.musicxml import begin_parts, inline_offsets, parse
from readablemusic.pipeline import PoorImage, _keep, _kept, _problems, transcribe
from readablemusic.vision import Reading


def staves(path, interline: int) -> None:
    """A page of staves with interline pixels between their lines."""
    img = Image.new("L", (40 * interline, 60 * interline), 255)
    draw = ImageDraw.Draw(img)
    for top in range(2 * interline, 55 * interline, 8 * interline):
        for k in range(5):
            draw.line((interline, top + k * interline, 39 * interline, top + k * interline), fill=0)
    img.save(path)


def audiveris(image, out_dir):
    """Audiveris reading one measure of C; its export holds the score as an .xml file, as Audiveris's does."""
    mxl = out_dir / f"{image.stem}.mxl"
    score = m21.stream.Score([m21.stream.Part([m21.stream.Measure([m21.note.Note("C4", quarterLength=4)])])])
    write_mxl(mxl, f"{image.stem}.xml", score.write("musicxml", out_dir / "score.musicxml").read_text(encoding="utf-8"))
    return [mxl]


def test_with_claude_the_pixels_of_an_image_do_not_count(tmp_path, monkeypatch):
    # Imagine, 4.4 pixels between its lines, was read without a mistake.
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test")
    monkeypatch.setattr(pipeline, "start", lambda pages: None)

    def audiveris_runs(*args):
        raise AudiverisError("ran")
    monkeypatch.setattr(pipeline.audiveris, "transcribe", audiveris_runs)
    monkeypatch.setattr(pipeline, "read_scan_text", lambda pages, bands: [])
    staves(tmp_path / "small.png", 5)
    with pytest.raises(AudiverisError, match="ran"):
        transcribe([tmp_path / "small.png"], tmp_path, log=lambda m: None, check=True)


def test_an_image_with_too_few_pixels_is_stopped_before_audiveris(tmp_path, monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.setattr(pipeline.audiveris, "transcribe", lambda *a: pytest.fail("Audiveris ran"))
    staves(tmp_path / "small.png", 5)
    with pytest.raises(PoorImage, match="5 pixels apart") as stop:
        transcribe([tmp_path / "small.png"], tmp_path, check=True)
    assert stop.value.cost is None


def test_pages_without_staff_lines_are_stopped_before_anything_is_paid_for(tmp_path, monkeypatch):
    monkeypatch.setattr(pipeline, "start", lambda pages: pytest.fail("Claude counted"))
    monkeypatch.setattr(pipeline.audiveris, "transcribe", lambda *a: pytest.fail("Audiveris ran"))
    Image.new("L", (400, 600), 255).save(tmp_path / "blank.png")
    with pytest.raises(RuntimeError, match="^No staff lines were found on the pages.$"):
        transcribe([tmp_path / "blank.png"], tmp_path / "out", log=lambda m: None, check=True)


@pytest.mark.parametrize("names", [["page", "blank"], ["blank", "page"]])
def test_a_blank_page_is_left_out_where_audiveris_fails_on_it(tmp_path, monkeypatch, names):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    staves(tmp_path / "page.png", 24)
    Image.new("L", (960, 1440), 255).save(tmp_path / "blank.png")
    read, asked, sheets = [], [], []

    def fails_on_a_blank_page(image, out_dir):
        with Image.open(image) as book:
            read.append(book.n_frames)
        if read[-1] == 2:
            raise AudiverisError("no staves")
        return audiveris(image, out_dir)

    def read_again(mxl, omr, load_sheets, log, **kwargs):
        sheets.extend(load_sheets())
        return set(), []

    monkeypatch.setattr(pipeline.audiveris, "transcribe", fails_on_a_blank_page)
    monkeypatch.setattr(pipeline, "read_scan_text", lambda pages, bands: [])
    monkeypatch.setattr(pipeline, "ask", lambda page, omr, log: asked.append(page))
    monkeypatch.setattr(pipeline, "read_again", read_again)
    assert transcribe([tmp_path / f"{name}.png" for name in names], tmp_path / "out", log=lambda m: None)
    assert read == [2, 1]
    # Claude reads the sheet of music only, and its first page only where that is the sheet.
    assert [sheet.getextrema() for sheet in sheets] == [(0, 255)]
    assert len(asked) == (names[0] == "page")


def test_audiveris_reading_is_kept_as_it_was_before_claude_changes_it(tmp_path, monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    staves(tmp_path / "page.png", 24)

    seen = {}

    def read_again(mxl, omr, load_sheets, log, **kwargs):  # where Claude would change the reading
        seen["kept"] = (mxl.parent / f"{mxl.stem} - audiveris.mxl").read_bytes() == mxl.read_bytes()
        seen["answers"] = claude.RECORD
        return set(), []

    monkeypatch.setattr(pipeline.audiveris, "transcribe", audiveris)
    monkeypatch.setattr(pipeline, "read_scan_text", lambda pages, bands: [])
    monkeypatch.setattr(pipeline, "read_again", read_again)
    transcribe([tmp_path / "page.png"], tmp_path / "out", log=lambda m: None)
    assert seen == {"kept": True, "answers": tmp_path / "out" / "work" / "claude"}
    assert claude.RECORD is None  # the answers of the next run go to its own folder


def test_a_scan_audiveris_reads_little_of_is_stopped_before_claude_reads_it(tmp_path, monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    staves(tmp_path / "page.png", 24)
    reading = Reading([], 0, "", {}, legibility="partly", problems=("blur",))
    monkeypatch.setattr(pipeline.audiveris, "transcribe", audiveris)
    monkeypatch.setattr(pipeline, "read_scan_text", lambda pages, bands: [])
    monkeypatch.setattr(pipeline, "ask", lambda page, omr, log: reading)
    monkeypatch.setattr(pipeline, "correct", lambda mxl, reading, scan: "")
    monkeypatch.setattr(pipeline, "poor", lambda mxl, omr: "61 notes and 200 rests")
    monkeypatch.setattr(pipeline, "read_again", lambda *a, **k: pytest.fail("Claude read the systems"))
    with pytest.raises(PoorImage) as stop:
        transcribe([tmp_path / "page.png"], tmp_path / "out", log=lambda m: None, check=True)
    assert stop.value.problems == ["Audiveris, which recognises the music, could read little of it.", "Blur"]
    assert stop.value.cost is None
    # Claude's view of the first page waits for the run that goes on regardless.
    assert _kept(tmp_path / "out" / "work", [tmp_path / "page.png"]) == reading


def test_a_part_the_first_system_does_not_show_begins_with_its_clef():
    # Imagine: the solo enters on the second system, and its staff began without a clef.
    def part(name, *measures):
        return f"<part id='{name}'>" + "".join(f"<measure number='{k}'>{m}<note><rest/></note></measure>"
                                               for k, m in enumerate(measures, 1)) + "</part>"
    clef, key = "<clef><sign>G</sign><line>2</line></clef>", "<key><fifths>1</fifths></key>"
    time = "<time><beats>4</beats><beat-type>4</beat-type></time>"
    solo = part("P1", "<attributes><divisions>1</divisions></attributes>", "", f"<attributes>{key}{clef}</attributes>")
    choir = part("P2", f"<attributes><divisions>1</divisions>{key}{time}{clef}</attributes>", "", "")
    out = parse(begin_parts(f"<?xml version='1.0'?><score-partwise>{choir}{solo}</score-partwise>"))[1]
    said = [[[el.tag for el in a] for a in m.findall("attributes")] for m in out.findall("part")[1].findall("measure")]
    assert said == [[["divisions", "key", "time", "clef"]], [], [[]]]
    same = f"<?xml version='1.0'?><score-partwise>{choir}</score-partwise>"
    assert begin_parts(same) == same


def test_a_direction_far_into_a_measure_of_fine_divisions_is_put_at_its_note():
    # Verovio reads an offset over 32,767 as a negative one.
    def measure(offset):
        return ("<?xml version='1.0'?><score-partwise><part id='P1'><measure number='1'><direction><direction-type><dynamics>"
                f"<mf/></dynamics></direction-type><offset>{offset}</offset></direction>"
                + "".join(f"<note><rest/><duration>{d}</duration><voice>1</voice></note>" for d in (30240, 5040, 5040))
                + "<backup><duration>40320</duration></backup><note><rest/><duration>40320</duration><voice>2</voice></note>"
                "</measure></part></score-partwise>")
    assert inline_offsets(measure(25200)) == measure(25200)
    moved = parse(inline_offsets(measure(35280)))[1].find(".//measure")
    assert [c.tag for c in moved] == ["note", "note", "direction", "note", "backup", "note"] and moved.find(".//offset") is None
    late = parse(inline_offsets(measure(37800)))[1].find(".//measure")
    assert late[2].findtext("offset") == "2520"


def test_a_scan_is_poor_where_audiveris_reads_little_or_claude_little():
    partly = Reading([], 0, "", {}, legibility="partly", problems=("part names cut off at the left",))
    assert _problems(partly, "") == []
    assert _problems(partly, "4 systems on the page, 3 in the score") == [
        "Audiveris, which recognises the music, could read little of it.", "Part names cut off at the left"]
    assert _problems(Reading([], 0, "", {}), "61 notes and 200 rests") == [
        "Audiveris, which recognises the music, could read little of it."]
    assert _problems(Reading([], 0, "", {}, legibility="poor"), "") == ["Claude could not read much of the page."]
    assert _problems(None, "") == []


def test_the_first_page_reading_kept_by_a_stopped_run_goes_to_the_next_of_the_same_pages(tmp_path):
    reading = Reading(["treble"], -2, "3/4", {"title": "A"}, ("note",), "partly", ("blur",))
    page = tmp_path / "page.png"
    page.write_bytes(b"one")
    _keep(tmp_path, [page], reading)
    assert _kept(tmp_path, [page]) == reading
    assert _kept(tmp_path, [page]) is None
    _keep(tmp_path, [page], reading)
    page.write_bytes(b"another")
    assert _kept(tmp_path, [page]) is None
