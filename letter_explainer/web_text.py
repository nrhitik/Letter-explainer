"""Turn a downloaded web page or PDF into plain-text sections: a heading and its paragraphs.

Only the standard library's HTML parser: no extra dependency. It keeps the
page's main content (inside <main> when the page has one) and drops what is
not content: scripts, menus, headers, footers, forms, cookie banners,
breadcrumbs and anything marked hidden.
"""

from __future__ import annotations

import re
from html.parser import HTMLParser

import pymupdf

SKIP_TAGS = {"script", "style", "noscript", "nav", "header", "footer", "aside", "form", "svg", "select",
             "template", "iframe", "dialog"}
# Containers whose class or id contains one of these words are menus, banners and the like. Only whole
# blocks are dropped this way, never a word inside a sentence (rundfunkbeitrag.de puts glossary words
# such as "Wohnung" in buttons).
NOISE = ("cookie", "consent", "breadcrumb", "skip", "social", "share", "newsletter", "banner", "teaser", "related",
         "footer", "header", "navigation", "menu", "sidebar", "print")
BLOCKS = {"p", "li", "dd", "dt", "td", "th", "blockquote", "pre", "div", "section", "article", "tr", "table", "ul",
          "ol", "dl", "main", "figcaption", "caption", "details", "summary"}
HEADINGS = {"h1", "h2", "h3", "h4", "h5", "h6"}
VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}
NAVIGATION = {"zurück", "weiter", "nach oben", "zum seitenanfang", "seitenanfang", "drucken", "teilen", "mehr erfahren",
              "mehr anzeigen", "weiterlesen", "choose a section", "inhaltsverzeichnis"}
MIN_WORDS = 10  # fewer words than this: the noise filter threw the content away


def is_noise(marker: str) -> bool:
    """'site-header', 'cookie_banner' or 'breadcrumbs' are noise; 'jnheader' is not.

    Name parts are compared, not substrings: gesetze-im-internet.de puts a law's title
    ("§ 10 Familienversicherung") in a box called "jnheader".
    """
    parts = [part for token in marker.split() for part in re.split(r"[-_]", token)]
    return any(part.startswith(word) for part in parts for word in NOISE)


class _Parser(HTMLParser):
    def __init__(self, has_main: bool, drop_noise: bool = True):
        super().__init__(convert_charrefs=True)
        self.has_main = has_main
        self.drop_noise = drop_noise
        self.stack: list[tuple[str, bool]] = []  # open tags, and whether each one is skipped
        self.parts: list[str] = []  # text of the current block
        self.blocks: list[tuple[str, str]] = []  # ("heading" | "text", text)
        self.title = ""
        self._in_title = False

    @property
    def _collecting(self) -> bool:
        if any(skip for _, skip in self.stack):
            return False
        return not self.has_main or any(tag == "main" for tag, _ in self.stack)

    def _flush(self, kind: str = "text") -> None:
        text = " ".join(" ".join(self.parts).replace("\xad", "").split())  # \xad: invisible soft hyphens inside words
        self.parts = []
        if text and text.lower() not in NAVIGATION:
            self.blocks.append((kind, text))

    def handle_starttag(self, tag, attrs):
        if tag == "title":
            self._in_title = True
        if tag in VOID:
            if tag == "br":
                self.parts.append(" ")
            return
        values = dict(attrs)
        marker = f"{values.get('class') or ''} {values.get('id') or ''} {values.get('role') or ''}".lower()
        noisy = self.drop_noise and tag in BLOCKS | SKIP_TAGS and is_noise(marker)
        # a <template> with shadowrootmode is shown by the browser (gkv-spitzenverband.de puts its text there)
        shown_template = tag == "template" and ("shadowrootmode" in values or "shadowroot" in values)
        skip = (tag in SKIP_TAGS and not shown_template) or noisy or "hidden" in values or values.get("aria-hidden") == "true"
        if tag in BLOCKS or tag in HEADINGS:
            self._flush()
        self.stack.append((tag, skip))

    def handle_endtag(self, tag):
        if tag == "title":
            self._in_title = False
        if tag in VOID or not any(open_tag == tag for open_tag, _ in self.stack):
            return
        if tag in HEADINGS:
            self._flush("heading")
        elif tag in BLOCKS:
            self._flush()
        while self.stack:  # close everything left open inside this tag, too
            if self.stack.pop()[0] == tag:
                break

    def handle_data(self, data):
        if self._in_title:
            self.title += data
        elif self._collecting:
            self.parts.append(data)


def sections_from_blocks(blocks: list[tuple[str, str]]) -> list[dict]:
    """[("heading", "A"), ("text", "x"), ("text", "y")] -> [{"heading": "A", "text": "x\\ny"}]"""
    sections, heading, paragraphs = [], "", []
    for kind, text in blocks:
        if kind == "heading":
            if paragraphs:
                sections.append({"heading": heading, "text": "\n".join(paragraphs)})
            heading, paragraphs = text, []
        elif not paragraphs or paragraphs[-1] != text:  # the same line twice in a row: once
            paragraphs.append(text)
    if paragraphs:
        sections.append({"heading": heading, "text": "\n".join(paragraphs)})
    return sections


def _parse(html: str, has_main: bool, drop_noise: bool) -> _Parser:
    parser = _Parser(has_main, drop_noise)
    parser.feed(html)
    parser.close()
    parser._flush()
    return parser


def html_to_sections(html: str) -> tuple[str, list[dict]]:
    """(page title, sections) of an HTML page.

    If the noise filter leaves almost nothing (on gkv-spitzenverband.de a container
    around the whole page has such a class), the page is read again without it.
    """
    has_main = bool(re.search(r"<main[\s>]", html, re.I))
    for main_only, drop_noise in ((has_main, True), (has_main, False), (False, False)):
        parser = _parse(html, main_only, drop_noise)
        if sum(len(text.split()) for kind, text in parser.blocks if kind == "text") >= MIN_WORDS:
            break
    title = " ".join(parser.title.replace("\xad", "").split())
    first_heading = next((text for kind, text in parser.blocks if kind == "heading"), "")
    return first_heading or title, sections_from_blocks(parser.blocks)


def pdf_to_sections(data: bytes) -> tuple[str, list[dict]]:
    """(title, sections) of a PDF: one section per page, headed "Seite n"."""
    with pymupdf.open(stream=data, filetype="pdf") as pdf:
        title = (pdf.metadata or {}).get("title") or ""
        sections = []
        for number, page in enumerate(pdf, 1):
            paragraphs = [" ".join(block.split()) for block in page.get_text().split("\n\n")]
            text = " ".join(p for p in paragraphs if p)
            # rejoin words split at the end of a line: "Kranken- versicherung" -> "Krankenversicherung"
            text = re.sub(r"(\w)- (\w)", lambda m: m.group(1) + m.group(2) if m.group(2).islower() else m.group(0), text)
            if text:
                sections.append({"heading": f"Seite {number}", "text": text})
    return title, sections
