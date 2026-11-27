"""End-to-end reading with real Tesseract OCR. Skipped if Tesseract is not installed."""

import cv2
import pytest

from letter_explainer import config, reading, synthetic

try:
    config.find_tesseract()
except FileNotFoundError:
    pytest.skip("Tesseract is not installed", allow_module_level=True)


def test_reads_key_facts_from_a_clean_page(tmp_path, page):
    path = tmp_path / "clean.jpg"
    synthetic.save_jpg(page, path)
    document = reading.read_letter([path])
    assert document.pages[0].source == "ocr"
    assert "55,08" in document.text
    assert "123 456 789" in document.text


def test_sideways_page_is_turned_upright(tmp_path, page):
    path = tmp_path / "sideways.jpg"
    synthetic.save_jpg(cv2.rotate(page, cv2.ROTATE_90_COUNTERCLOCKWISE), path)
    document = reading.read_letter([path])
    assert document.pages[0].notes["rotation"] == 90
    assert "55,08" in document.text


def test_digital_pdf_skips_ocr(tmp_path, letter_text):
    path = tmp_path / "digital.pdf"
    synthetic.digital_pdf(letter_text, path)
    document = reading.read_letter([path])
    assert document.pages[0].source == "pdf_text"
    assert "Beitragsnummer: 123 456 789" in document.text
