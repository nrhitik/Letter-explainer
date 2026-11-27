"""Settings that depend on the computer the tool runs on."""

from __future__ import annotations

import os
import shutil
from pathlib import Path

OCR_LANGUAGE = "deu"
RENDER_DPI = 300  # PDF pages are turned into images at this resolution
LLM_MODEL = os.environ.get("LETTER_EXPLAINER_MODEL", "gemma3:4b")

_WINDOWS_TESSERACT = Path(r"C:\Program Files\Tesseract-OCR\tesseract.exe")


def find_tesseract() -> str:
    """Path to the Tesseract program.

    Looks in this order: the LETTER_EXPLAINER_TESSERACT environment variable,
    the PATH, then the default Windows install folder.
    """
    from_env = os.environ.get("LETTER_EXPLAINER_TESSERACT")
    if from_env:
        return from_env
    on_path = shutil.which("tesseract")
    if on_path:
        return on_path
    if _WINDOWS_TESSERACT.exists():
        return str(_WINDOWS_TESSERACT)
    raise FileNotFoundError(
        "Tesseract OCR was not found. Install it (with German language data) "
        "or set LETTER_EXPLAINER_TESSERACT to the full path of tesseract.exe."
    )
