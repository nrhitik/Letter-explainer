import pytest
from PIL import Image

from letter_explainer import loading, synthetic


def test_digital_pdf_uses_its_own_text(tmp_path, letter_text):
    path = tmp_path / "digital.pdf"
    synthetic.digital_pdf(letter_text, path)
    [raw] = loading.load_letter([path])
    assert raw.words is not None
    assert "55,08" in [w.text for w in raw.words]
    height, width = raw.image.shape[:2]
    for x0, y0, x1, y1 in (w.box for w in raw.words):  # boxes fit the rendered page image
        assert 0 <= x0 < x1 <= width and 0 <= y0 < y1 <= height


def test_scanned_pdf_needs_ocr(tmp_path, page):
    path = tmp_path / "scanned.pdf"
    synthetic.scanned_pdf(page, path)
    [raw] = loading.load_letter([path])
    assert raw.words is None
    assert raw.image.shape[1] == pytest.approx(2480, abs=2)  # A4 width at 300 DPI


def test_photo_is_turned_the_way_the_phone_showed_it(tmp_path):
    path = tmp_path / "photo.jpg"
    exif = Image.Exif()
    exif[0x0112] = 6  # "turn 90 degrees clockwise to view"
    Image.new("RGB", (300, 200), "white").save(path, exif=exif)
    [raw] = loading.load_letter([path])
    assert raw.image.shape[:2] == (300, 200)  # stored landscape, shown portrait


def test_pages_come_in_file_name_order(tmp_path):
    for name in ["Scanned-0526.jpg", "Scanned-0526(1).jpg", "answers.yaml", "notes.txt"]:
        (tmp_path / name).write_bytes(b"")
    assert [p.name for p in loading.letter_files(tmp_path)] == ["Scanned-0526(1).jpg", "Scanned-0526.jpg"]


def test_unsupported_file_type_is_refused(tmp_path):
    path = tmp_path / "letter.docx"
    path.write_bytes(b"")
    with pytest.raises(ValueError):
        loading.load_letter([path])
