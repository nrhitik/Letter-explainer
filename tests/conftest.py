"""Shared test fixtures. Everything here is made up: no real letters are used in tests."""

from pathlib import Path

import pytest

from letter_explainer import synthetic

SAMPLES = Path(__file__).resolve().parents[1] / "samples"


@pytest.fixture(scope="session")
def letter_text() -> str:
    return (SAMPLES / "rundfunk_01.txt").read_text(encoding="utf-8")


@pytest.fixture(scope="session")
def page(letter_text):
    """The made-up Rundfunkbeitrag letter, typeset on a clean A4 page at 300 DPI."""
    return synthetic.render_letter(letter_text)
