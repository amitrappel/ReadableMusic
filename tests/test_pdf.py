import re
import zipfile

from reportlab.pdfgen import canvas

from readablemusic.pdf import Char, _text_lines, fix_symbols, fix_text

# Text. A 200 x 100 pt page rendered 2 px per point, so the picture is 400 px wide.
WORDS = """<sheet><page><picture width="400" height="200"/>
<lyric-item kind="Syllable" syllabic="SINGLE" value="wor1d" id="1">
  <bounds x="100" y="80" w="64" h="22"/>
</lyric-item>
<lyric-item kind="Syllable" syllabic="SINGLE" value="-" id="2">
  <bounds x="300" y="80" w="10" h="22"/>
</lyric-item>
<sentence role="PartName"><bounds x="20" y="20" w="70" h="22"/></sentence>
<word value="hdezzo" id="3"><bounds x="20" y="20" w="70" h="22"/></word>
</page></sheet>"""
BOOK = '<book><logical-part id="2" name="hdezzo"/><logical-part id="3" name="S"/></book>'


def test_fix_text_takes_text_from_pdf(tmp_path):
    pdf = tmp_path / "score.pdf"
    c = canvas.Canvas(str(pdf), pagesize=(200, 100))
    c.setFont("Helvetica", 12)
    c.drawString(50, 50, "world")
    c.drawString(12, 82, "Mezzo")
    c.save()
    omr = tmp_path / "score.omr"
    with zipfile.ZipFile(omr, "w") as z:
        z.writestr("book.xml", BOOK)
        z.writestr("sheet#1/sheet#1.xml", WORDS)

    assert fix_text(omr, pdf) == (3, 0)
    with zipfile.ZipFile(omr) as z:
        sheet = z.read("sheet#1/sheet#1.xml").decode()
        assert 'value="world"' in sheet and 'value="Mezzo"' in sheet and 'value="-"' not in sheet
        assert z.read("book.xml").decode() == BOOK.replace("hdezzo", "Mezzo")


# A sharp touching 'doo' hid the d: OCR boxed 'oo' and took it for a verse number.
VERSE_NUMBER = """<sheet><picture width="400" height="200"/><scale><interline main="20"/></scale>
<page><system><sig><inters>
<head-chord staff="6" id="7"><bounds x="104" y="40" w="16" h="30"/></head-chord>
<lyric-line number="1" staff="6" id="8"><bounds x="90" y="80" w="80" h="22"/></lyric-line>
<lyric-item kind="Number" value="oo" staff="6" id="9"><bounds x="110" y="80" w="22" h="22"/></lyric-item>
</inters><relations>
<relation source="8" target="9"><containment grade="1"/></relation>
</relations></sig></system></page></sheet>"""


def test_fix_text_turns_a_word_read_as_verse_number_into_a_syllable(tmp_path):
    pdf = tmp_path / "score.pdf"
    c = canvas.Canvas(str(pdf), pagesize=(200, 100))
    c.setFont("Helvetica", 12)
    c.drawString(50, 50, "doo")
    c.save()
    omr = tmp_path / "score.omr"
    with zipfile.ZipFile(omr, "w") as z:
        z.writestr("book.xml", BOOK)
        z.writestr("sheet#1/sheet#1.xml", VERSE_NUMBER)

    assert fix_text(omr, pdf) == (1, 0)
    with zipfile.ZipFile(omr) as z:
        sheet = z.read("sheet#1/sheet#1.xml").decode()
    assert 'kind="Syllable" syllabic="SINGLE" value="doo"' in sheet
    assert re.search(r'<relation source="7" target="9">\s*<chord-syllable', sheet)


# Words Audiveris missed: a 200 x 100 pt page read at 2 px per point, one staff from y 40 to
# 80 px, and a chord under the centre of each word, two (of two voices) under "God".
MISSED = """<sheet last-persistent-id="30"><picture width="400" height="200"/><scale><interline main="10"/></scale>
<page><system id="1"><part id="1"><staff id="1" left="20" right="380">
<lines><line><point x="20" y="40"/><point x="380" y="40"/></line>
<line><point x="20" y="80"/><point x="380" y="80"/></line></lines></staff></part><sig><inters>
<head-chord staff="1" id="10"><bounds x="{may}" y="50" w="16" h="30"/></head-chord>
<head-chord staff="1" id="11"><bounds x="{god}" y="30" w="16" h="30"/></head-chord>
<head-chord staff="1" id="12"><bounds x="{god}" y="50" w="16" h="30"/></head-chord>
<head-chord staff="1" id="13"><bounds x="{a}" y="50" w="16" h="30"/></head-chord>
<head-chord staff="1" id="14"><bounds x="{gain}" y="50" w="16" h="30"/></head-chord>
{line}<dynamics shape="DYNAMICS_PP" id="20"><bounds x="{god}" y="100" w="16" h="20"/></dynamics>
</inters><relations>
{relation}<relation source="12" target="20"><chord-dynamics grade="1"/></relation>
</relations></sig></system></page></sheet>"""
MAY_READ = """<lyric-line number="1" font="20" staff="1" id="15"><bounds x="60" y="100" w="40" h="16"/></lyric-line>
<lyric-item kind="Syllable" syllabic="SINGLE" value="May" font="20" staff="1" id="16">
<bounds x="60" y="100" w="40" h="16"/><location x="60" y="116"/></lyric-item>
"""
MAY_SUNG = """<relation source="15" target="16"><containment/></relation>
<relation source="10" target="16"><chord-syllable grade="1"/></relation>
"""


def missed_words(tmp_path, line="", relation=""):
    """Run fix_text on words drawn under the staff of MISSED; return its count and the sheet."""
    pdf, omr = tmp_path / "score.pdf", tmp_path / "score.omr"
    c = canvas.Canvas(str(pdf), pagesize=(200, 100))
    c.setFont("Helvetica", 12)
    c.drawString(20, 92, "Title")  # above the staff: not lyrics
    centres = {}
    for word, x in [("May", 30), ("God", 70), ("a", 110), ("-", 122), ("gain", 135)]:
        c.drawString(x, 40, word)
        centres[word] = round(2 * (x + c.stringWidth(word, "Helvetica", 12) / 2)) - 8
    c.save()
    with zipfile.ZipFile(omr, "w") as z:
        z.writestr("book.xml", BOOK)
        z.writestr("sheet#1/sheet#1.xml", MISSED.format(may=centres["May"], god=centres["God"], a=centres["a"],
                                                        gain=centres["gain"], line=line, relation=relation))
    fixed = fix_text(omr, pdf)
    with zipfile.ZipFile(omr) as z:
        return fixed, z.read("sheet#1/sheet#1.xml").decode()


def test_words_audiveris_missed_under_a_staff_become_a_lyric_line(tmp_path):
    fixed, sheet = missed_words(tmp_path)
    assert fixed == (0, 4)
    assert re.search(r'<lyric-line number="1" [^>]*staff="1" id="31">', sheet)
    items = re.findall(r'<lyric-item kind="Syllable" syllabic="(\w+)" value="([^"]*)" [^>]*id="(\d+)">', sheet)
    assert sorted((value, syllabic) for syllabic, value, _ in items) == [
        ("God", "SINGLE"), ("May", "SINGLE"), ("a", "BEGIN"), ("gain", "END")]
    chord = {value: re.search(rf'<relation source="(\d+)" target="{i}">\s*<chord-syllable', sheet).group(1)
             for _, value, i in items}
    assert chord == {"May": "10", "God": "12", "a": "13", "gain": "14"}  # the lower voice under "God"
    assert all(re.search(rf'<relation source="31" target="{i}">\s*<containment', sheet) for *_, i in items)
    assert "DYNAMICS_PP" not in sheet and 'target="20"' not in sheet  # "God" read as pp
    assert 'last-persistent-id="35"' in sheet and "Title" not in sheet


def test_a_syllable_audiveris_missed_joins_its_lyric_line(tmp_path):
    fixed, sheet = missed_words(tmp_path, MAY_READ, MAY_SUNG)
    assert fixed == (0, 3)
    assert sheet.count("<lyric-line ") == 1
    added = re.findall(r'value="([^"]*)" [^>]*id="(3\d)">', sheet)
    assert sorted(value for value, _ in added) == ["God", "a", "gain"]
    assert all(re.search(rf'<relation source="15" target="{i}">\s*<containment', sheet) for _, i in added)


# Symbols. A 200 x 100 pt page read at 2 px per point, with an interline of 20 px.
SYMBOLS = """<sheet last-persistent-id="20"><picture width="400" height="200"/><scale><interline main="20"/></scale>
<page><system><sig><inters>
<head pitch="2" shape="NOTEHEAD_BLACK" staff="1" id="10"><bounds x="118" y="90" w="16" h="14"/></head>
<head pitch="4" shape="NOTEHEAD_BLACK" staff="1" id="11"><bounds x="200" y="150" w="16" h="14"/></head>
<head pitch="4" shape="NOTEHEAD_BLACK" staff="1" id="12"><bounds x="300" y="150" w="16" h="14"/></head>
{alter}</inters><relations>
{relation}</relations></sig></system></page></sheet>"""
FLAT = '<alter pitch="2" shape="FLAT" staff="1" id="13"><bounds x="100" y="80" w="12" h="40"/></alter>\n'
FLAT_HEAD = '<relation source="13" target="10"><alter-head dx="0.3" dy="0" grade="1"/></relation>\n'


def symbols_pdf(path):
    c = canvas.Canvas(str(path), pagesize=(200, 100))
    c.setFont("Helvetica", 12)
    c.drawString(150, 10, "œ")  # a notehead: the font is laid out like Finale's Maestro
    c.drawString(50, 50, "#")  # sharp, its origin at the height of head 10
    p = c.beginPath()  # tie from head 11 to head 12, arching upwards
    p.moveTo(110, 24)
    p.curveTo(120, 28.5, 139, 28.5, 149, 24)
    p.curveTo(139, 27.5, 120, 27.5, 110, 24)
    c.drawPath(p, fill=1, stroke=0)
    c.save()


def fix_symbols_of(tmp_path, sheet):
    pdf, omr = tmp_path / "score.pdf", tmp_path / "score.omr"
    symbols_pdf(pdf)
    with zipfile.ZipFile(omr, "w") as z:
        z.writestr("sheet#1/sheet#1.xml", sheet)
    fixed = fix_symbols(omr, pdf)
    with zipfile.ZipFile(omr) as z:
        return fixed, z.read("sheet#1/sheet#1.xml").decode()


def test_missing_accidental_and_tie_are_added(tmp_path):
    fixed, sheet = fix_symbols_of(tmp_path, SYMBOLS.format(alter="", relation=""))
    assert fixed == (1, 1, 0, 0)
    assert re.search(r'<alter pitch="2" shape="SHARP" [^>]*staff="1" id="21">', sheet)
    assert re.search(r'<relation source="21" target="10">\s*<alter-head', sheet)
    assert re.search(r'<slur above="true" tie="true" [^>]*id="22">', sheet)
    assert re.search(r'<relation source="22" target="11">\s*<slur-head side="LEFT"', sheet)
    assert re.search(r'<relation source="22" target="12">\s*<slur-head side="RIGHT"', sheet)
    assert 'last-persistent-id="22"' in sheet


def test_misread_accidental_is_corrected(tmp_path):
    fixed, sheet = fix_symbols_of(tmp_path, SYMBOLS.format(alter=FLAT, relation=FLAT_HEAD))
    assert fixed == (1, 1, 0, 0)
    assert 'shape="SHARP" staff="1" id="13"' in sheet and 'shape="FLAT"' not in sheet


def system(n, staff, head_id, head_x):
    return (f'<system id="{n}"><part id="1"><staff id="{staff}" left="20" right="380"/></part><sig><inters>\n'
            f'<head pitch="0" shape="NOTEHEAD_VOID" staff="{staff}" id="{head_id}">'
            f'<bounds x="{head_x}" y="{90 + 100 * (n - 1)}" w="16" h="14"/></head>\n'
            f'</inters><relations>\n</relations></sig></system>')


def half_tie(c, height, top, end):
    """Half a tie arching downwards, top points below the top of a page height points high,
    at the end or at the start of a staff."""
    x0, x1 = (160, 189) if end else (20, 29)
    y = height - top
    p = c.beginPath()
    p.moveTo(x0, y)
    p.curveTo(x0 + 5, y - 2.5, x1 - 5, y - 2.5, x1, y)
    p.curveTo(x1 - 5, y - 1.5, x0 + 5, y - 1.5, x0, y)
    c.drawPath(p, fill=1, stroke=0)


def test_tie_across_a_page_break_is_added_in_halves(tmp_path):
    pdf, omr = tmp_path / "score.pdf", tmp_path / "score.omr"
    c = canvas.Canvas(str(pdf), pagesize=(200, 100))
    half_tie(c, 100, 48, end=True)  # from the last note of page 1
    c.showPage()
    half_tie(c, 100, 48, end=False)  # to the first note of page 2
    c.save()
    head = '<sheet last-persistent-id="20"><picture width="400" height="200"/><scale><interline main="20"/></scale><page>'
    with zipfile.ZipFile(omr, "w") as z:
        z.writestr("sheet#1/sheet#1.xml", head + system(1, 1, 10, 300) + "</page></sheet>")
        z.writestr("sheet#2/sheet#2.xml", head + system(1, 1, 10, 60) + "</page></sheet>")

    assert fix_symbols(omr, pdf) == (0, 1, 0, 0)
    with zipfile.ZipFile(omr) as z:
        first, second = (z.read(f"sheet#{n}/sheet#{n}.xml").decode() for n in (1, 2))
    assert re.search(r'<relation source="21" target="10">\s*<slur-head side="LEFT"', first)
    assert re.search(r'<relation source="21" target="10">\s*<slur-head side="RIGHT"', second)
    assert "extension" not in first + second  # Audiveris joins halves across pages itself


def test_tie_across_a_system_break_is_linked(tmp_path):
    pdf, omr = tmp_path / "score.pdf", tmp_path / "score.omr"
    c = canvas.Canvas(str(pdf), pagesize=(200, 200))
    half_tie(c, 200, 48, end=True)  # from the last note of the first system
    half_tie(c, 200, 98, end=False)  # to the first note of the second
    c.save()
    sheet = ('<sheet last-persistent-id="20"><picture width="400" height="400"/><scale><interline main="20"/></scale>'
             f'<page>{system(1, 1, 10, 300)}{system(2, 2, 11, 60)}</page></sheet>')
    with zipfile.ZipFile(omr, "w") as z:
        z.writestr("sheet#1/sheet#1.xml", sheet)

    assert fix_symbols(omr, pdf) == (0, 1, 0, 0)
    with zipfile.ZipFile(omr) as z:
        sheet = z.read("sheet#1/sheet#1.xml").decode()
    assert re.search(r'<slur [^>]*right-extension="22"[^>]*id="21"', sheet)
    assert re.search(r'<slur [^>]*left-extension="21"[^>]*id="22"', sheet)


def test_a_hebrew_word_keeps_its_letters_in_text_order():
    # של-ום as printed: text order runs right to left, the hyphen between the syllables.
    chars = [Char(x, x + 6, 50, 12, c) for x, c in [(50, "ש"), (44, "ל"), (36, "-"), (26, "ו"), (20, "ם")]]
    assert [("".join(ch.c for ch in chs), syllabic) for chs, syllabic in _text_lines(chars)[0]] == [
        ("ום", "END"), ("של", "BEGIN")]


# Slurs: three chords of one note each on staff 1, and a slur Audiveris read where the PDF
# draws none.
SLURS = """<sheet last-persistent-id="40"><picture width="400" height="200"/><scale><interline main="20"/></scale>
<page><system><sig><inters>
<head pitch="2" shape="NOTEHEAD_BLACK" staff="1" id="10"><bounds x="100" y="100" w="16" h="14"/></head>
<head pitch="0" shape="NOTEHEAD_BLACK" staff="1" id="11"><bounds x="200" y="110" w="16" h="14"/></head>
<head pitch="4" shape="NOTEHEAD_BLACK" staff="1" id="12"><bounds x="300" y="100" w="16" h="14"/></head>
<head-chord staff="1" id="20"><bounds x="100" y="100" w="16" h="14"/></head-chord>
<head-chord staff="1" id="21"><bounds x="200" y="110" w="16" h="14"/></head-chord>
<head-chord staff="1" id="22"><bounds x="300" y="100" w="16" h="14"/></head-chord>
<slur above="false" shape="SLUR_BELOW" id="30"><bounds x="200" y="150" w="60" h="10"/></slur>
</inters><relations>
<relation source="20" target="10"><containment/></relation>
<relation source="21" target="11"><containment/></relation>
<relation source="22" target="12"><containment/></relation>
<relation source="30" target="11"><slur-head side="LEFT" grade="1"/></relation>
</relations></sig></system></page></sheet>"""


def test_a_curve_over_notes_becomes_a_slur_and_a_slur_on_no_curve_goes(tmp_path):
    pdf, omr = tmp_path / "score.pdf", tmp_path / "score.omr"
    c = canvas.Canvas(str(pdf), pagesize=(200, 100))
    p = c.beginPath()  # from above head 10 to above head 12, arching upwards
    p.moveTo(54, 55)
    p.curveTo(80, 60, 128, 60, 154, 55)
    p.curveTo(128, 59, 80, 59, 54, 55)
    c.drawPath(p, fill=1, stroke=0)
    c.save()
    with zipfile.ZipFile(omr, "w") as z:
        z.writestr("sheet#1/sheet#1.xml", SLURS)
    assert fix_symbols(omr, pdf) == (0, 0, 1, 1)
    with zipfile.ZipFile(omr) as z:
        sheet = z.read("sheet#1/sheet#1.xml").decode()
    assert re.search(r'<slur above="true" shape="SLUR_ABOVE" [^>]*id="41">', sheet)
    assert re.search(r'<relation source="41" target="10">\s*<slur-head side="LEFT"', sheet)
    assert re.search(r'<relation source="41" target="12">\s*<slur-head side="RIGHT"', sheet)
    assert 'id="30"' not in sheet and 'source="30"' not in sheet
