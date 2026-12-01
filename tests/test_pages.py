from pathlib import Path

import numpy as np
import pypdfium2 as pdfium
from PIL import Image

from readablemusic.pages import (
    MAX_RENDER_PIXELS,
    _load_image,
    _picture_dpi,
    _render,
    blank_outside_music,
    firm_lines,
    page_count,
    staff_evidence,
)


def test_huge_declared_page_is_rendered_within_the_pixel_limit():
    pdf = pdfium.PdfDocument.new()
    page = pdf.new_page(14400, 14400)  # the largest page PDF allows, 200 inches square
    image = _render(page, 800)
    assert image.width * image.height <= MAX_RENDER_PIXELS * 1.01


def test_a_page_of_one_gray_level_has_no_staves():
    for level in (0, 200, 255):
        assert staff_evidence(Image.new("L", (300, 400), level)) == (None, 0)


def test_small_page_keeps_the_requested_dpi():
    pdf = pdfium.PdfDocument.new()
    image = _render(pdf.new_page(72, 72), 300)
    assert (image.width, image.height) == (300, 300)


def test_page_count(tmp_path: Path):
    pdf = pdfium.PdfDocument.new()
    pdf.new_page(72, 72)
    pdf.new_page(72, 72)
    pdf.save(tmp_path / "a.pdf")
    Image.new("L", (8, 8)).save(tmp_path / "a.png")
    frames = [Image.new("L", (8, 8)) for _ in range(3)]
    frames[0].save(tmp_path / "a.tif", save_all=True, append_images=frames[1:])
    assert page_count(tmp_path / "a.pdf") == 2
    assert page_count(tmp_path / "a.png") == 1
    assert page_count(tmp_path / "a.tif") == 3


def test_a_photo_stored_on_its_side_is_turned_upright(tmp_path: Path):
    img = Image.new("L", (400, 300), 255)
    exif = img.getexif()
    exif[0x0112] = 6  # turn 90 degrees clockwise to view, as phones tag a portrait photo
    img.save(tmp_path / "photo.jpg", exif=exif)
    assert _load_image(tmp_path / "photo.jpg")[0].size == (300, 400)


# Enlarged pictures

def test_a_line_smeared_over_two_rows_is_as_thick_as_a_sharp_one():
    a = np.full((60, 100), 255, dtype=np.uint8)
    a[10:13, :] = [[128], [0], [128]]  # sharp: 2 pixels of ink, with soft edges
    a[30:38, :] = 191  # fell between two rows, enlarged: 8 pale pixels, also 2 of ink
    out = np.asarray(firm_lines(Image.fromarray(a), interline=24))
    assert (out[:, 0] < 128).nonzero()[0].tolist() == [11, 12, 33, 34]
    assert set(np.unique(out)) == {0, 255}


def test_noteheads_and_dots_are_left_alone():
    a = np.full((80, 40), 255, dtype=np.uint8)
    a[20:40, 20:30] = 60  # a notehead
    a[50:55, 33:35] = 150  # a dot between two columns
    assert (np.asarray(firm_lines(Image.fromarray(a), interline=24)) == a).all()


def test_a_pale_barline_is_firmed_whole_but_not_a_natural():
    a = np.full((120, 40), 255, dtype=np.uint8)
    a[5:105, 10:12] = 191  # 4 interlines, between two columns: half a pixel of ink in each row
    a[5:70, 30:32] = 191  # a natural's stroke, under 3 interlines
    out = np.asarray(firm_lines(Image.fromarray(a), interline=24))
    assert (out[5:105, 10] == 255).all() and (out[5:105, 11] == 0).all()
    assert (out[:, 30:32] == a[:, 30:32]).all()


def test_a_dot_on_a_line_stays_apart_and_a_stem_across_it_whole():
    a = np.full((60, 100), 255, dtype=np.uint8)
    a[30:37, :] = 191  # a smeared line
    a[26:29, 50:53] = 0  # a dot just above it
    a[29, 50:53] = 230  # its faint edge, touching the line
    a[5:55, 80] = 0  # a stem across the line
    out = np.asarray(firm_lines(Image.fromarray(a), interline=24))
    assert (out[26:29, 50:53] == 0).all()
    assert (out[29:32, 50:53] == 255).all()  # white between the dot and the line
    assert (out[5:55, 80] == 0).all()
    assert (out[:, 20] < 128).nonzero()[0].tolist() == [33, 34]


def test_the_resolution_of_a_pdf_page_made_of_a_picture():
    pdf = pdfium.PdfDocument.new()
    page = pdf.new_page(595, 842)
    image = pdfium.PdfImage.new(pdf)
    image.set_bitmap(pdfium.PdfBitmap.from_pil(Image.new("RGB", (510, 680), "white")))
    image.set_matrix(pdfium.PdfMatrix().scale(360, 480).translate(36, 300))  # 5 x 6.7 inches: 102 DPI
    page.insert_obj(image)
    page.gen_content()
    assert round(_picture_dpi(page)) == 102
    assert _picture_dpi(pdf.new_page(595, 842)) is None


# Blanking the margins

IL = 24


def text(a, y, x0=100, x1=700):
    """Draw a line of 'words': short dark blocks, the size of lyrics."""
    for x in range(x0, x1, 40):
        a[y:y + 16, x:x + 25] = 0


def page():
    a = np.full((1400, 1000), 255, np.uint8)
    text(a, 100)  # title
    for top in (400, 700):  # two staves
        for k in range(5):
            a[top + k * IL:top + k * IL + 2, 50:950] = 0
    text(a, 540)  # lyrics under the first staff
    text(a, 840)  # lyrics under the last staff
    text(a, 1250)  # footer
    return a


def test_blanks_title_and_footer_only():
    a = page()
    b = np.asarray(blank_outside_music(Image.fromarray(a), IL))
    assert (b[90:130] == 255).all() and (b[1240:1280] == 255).all()
    assert (b[300:900] == a[300:900]).all()


def test_leaves_page_without_staves_alone():
    a = np.full((1400, 1000), 255, np.uint8)
    text(a, 100)
    text(a, 700)
    b = np.asarray(blank_outside_music(Image.fromarray(a), IL))
    assert (b == a).all()
