"""Turn an Analysis into things to show: highlighted pages and plain-English labels."""

from __future__ import annotations

from collections import defaultdict

import numpy as np

from .evidence import draw_highlights, line_boxes
from .pipeline import Analysis

# Highlight colour per kind of fact (BGR, as OpenCV uses) and its name for the legend
COLORS = {
    "sender": ((160, 160, 160), "grey"),
    "letter_date": ((230, 160, 40), "blue"),
    "references": ((200, 90, 200), "purple"),
    "amounts": ((0, 165, 255), "orange"),
    "deadlines": ((60, 60, 230), "red"),
    "actions": ((80, 190, 60), "green"),
}
KIND_NAMES = {
    "sender": "Sender",
    "letter_date": "Letter date",
    "references": "Reference",
    "amounts": "Amount",
    "deadlines": "Deadline",
    "actions": "Action",
}
LETTER_TYPES = {
    "health_insurance": "Health insurance",
    "broadcasting_fee": "Broadcasting fee (Rundfunkbeitrag)",
    "bank": "Bank",
    "other": "Other",
}
AMOUNT_CATEGORIES = {
    "pay": "you pay",
    "receive": "you receive",
    "only_if": "only if something happens",
    "info": "for information",
}
EVIDENCE_STATUS = {
    "exact": "✅ found in the letter",
    "close": "☑️ found in the letter (small differences)",
    "not found": "⚠️ not found in the letter: check this yourself",
}


def kind(field: str) -> str:
    """'amounts[2]' -> 'amounts'."""
    return field.split("[")[0]


def field_label(analysis: Analysis, field: str) -> str:
    """A short label for one fact, e.g. 'Amount: 55,08 Euro'."""
    f = analysis.fields
    name = kind(field)
    index = int(field[field.index("[") + 1 : -1]) if "[" in field else None
    detail = {
        "sender": lambda: f.sender.value,
        "letter_date": lambda: f.letter_date.value,
        "references": lambda: f"{f.references[index].label} {f.references[index].value}",
        "amounts": lambda: f.amounts[index].amount,
        "deadlines": lambda: f.deadlines[index].task,
        "actions": lambda: f.actions[index].value,
    }[name]()
    return f"{KIND_NAMES[name]}: {detail}"


def highlighted_pages(analysis: Analysis, fields: set[str] | None = None) -> list[np.ndarray]:
    """Every page with the found quotes highlighted; only `fields` if given."""
    boxes: dict[tuple[int, tuple[int, int, int]], list] = defaultdict(list)
    for ev in analysis.evidence:
        if ev.match and (fields is None or ev.field in fields):
            color = COLORS[kind(ev.field)][0]
            for page, box in line_boxes(ev.match.words):
                boxes[(page, color)].append(box)

    pages = []
    for page in analysis.document.pages:
        image = page.image
        for (page_index, color), page_boxes in boxes.items():
            if page_index == page.index:
                image = draw_highlights(image, page_boxes, color)
        pages.append(image)
    return pages
