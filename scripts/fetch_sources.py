"""Download the background pages listed in knowledge/sources.yaml, once.

Each page is saved as plain-text sections in knowledge/pages/<id>.json, and
the original file in knowledge/pages/raw/ (both git-ignored: the texts belong
to their publishers). Pages already saved are skipped unless --refresh is
given; --reparse turns the saved originals into text again, without
downloading, e.g. after the text extraction has been improved. The script
follows each site's robots.txt, waits a second between requests, and sends a
generic name, never anything about you or your letters.

Usage (from the project folder):
    .venv\\Scripts\\python.exe -m scripts.fetch_sources
    .venv\\Scripts\\python.exe -m scripts.fetch_sources --reparse
    .venv\\Scripts\\python.exe -m scripts.fetch_sources --refresh
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import sys
import time
import urllib.error
import urllib.request
import urllib.robotparser
from pathlib import Path
from urllib.parse import urlsplit

import yaml

from letter_explainer.web_text import html_to_sections, pdf_to_sections

ROOT = Path(__file__).resolve().parents[1]
SOURCES = ROOT / "knowledge" / "sources.yaml"
PAGES = ROOT / "knowledge" / "pages"
RAW = PAGES / "raw"
USER_AGENT = "LetterExplainer/0.2 (personal, non-commercial; downloads each page once)"


def allowed_by_robots(url: str, cache: dict) -> bool:
    site = "{0.scheme}://{0.netloc}".format(urlsplit(url))
    if site not in cache:
        robots = urllib.robotparser.RobotFileParser(site + "/robots.txt")
        try:
            robots.read()
        except (urllib.error.URLError, OSError):
            robots = None  # no robots.txt to be had: allowed
        cache[site] = robots
    return cache[site] is None or cache[site].can_fetch(USER_AGENT, url)


def download(url: str) -> tuple[bytes, str]:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept-Language": "de"})
    with urllib.request.urlopen(request, timeout=30) as response:
        return response.read(), response.headers.get("Content-Type", "")


def decode(data: bytes, content_type: str) -> str:
    charset = re.search(r"charset=([\w-]+)", content_type) or re.search(rb'<meta[^>]+charset=["\']?([\w-]+)', data[:4000], re.I)
    name = charset.group(1) if charset else "utf-8"
    return data.decode(name.decode() if isinstance(name, bytes) else name, errors="replace")


def save_text(source: dict, data: bytes, is_pdf: bool, fetched: str, content_type: str = "") -> str:
    title, sections = pdf_to_sections(data) if is_pdf else html_to_sections(decode(data, content_type))
    page = {**source, "title": title, "fetched": fetched, "sections": sections}
    (PAGES / f"{source['id']}.json").write_text(json.dumps(page, ensure_ascii=False, indent=1), encoding="utf-8")
    return f"{len(sections)} sections, {sum(len(s['text'].split()) for s in sections)} words"


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--refresh", action="store_true", help="download again pages already saved")
    parser.add_argument("--reparse", action="store_true", help="turn the saved originals into text again, no download")
    args = parser.parse_args()

    RAW.mkdir(parents=True, exist_ok=True)
    robots: dict = {}
    for source in yaml.safe_load(SOURCES.read_text(encoding="utf-8")):
        raw = next(RAW.glob(f"{source['id']}.*"), None)
        if args.reparse:
            if raw is None:
                print(f"{source['id']}: no saved original, run without --reparse first")
                continue
            fetched = json.loads((PAGES / f"{source['id']}.json").read_text(encoding="utf-8")).get("fetched", "")
            print(f"{source['id']}: read again, {save_text(source, raw.read_bytes(), raw.suffix == '.pdf', fetched)}")
            continue
        if raw is not None and not args.refresh:
            print(f"{source['id']}: already saved")
            continue
        if not allowed_by_robots(source["url"], robots):
            print(f"{source['id']}: skipped, the site's robots.txt does not allow it")
            continue
        try:
            data, content_type = download(source["url"])
        except (urllib.error.URLError, OSError) as exc:
            print(f"{source['id']}: failed ({getattr(exc, 'code', None) or type(exc).__name__})")
            continue
        is_pdf = "pdf" in content_type or source["url"].lower().endswith(".pdf")
        (RAW / f"{source['id']}.{'pdf' if is_pdf else 'html'}").write_bytes(data)
        print(f"{source['id']}: saved, {save_text(source, data, is_pdf, dt.date.today().isoformat(), content_type)}")
        time.sleep(1)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
