"""From a file to Markdown, with what is needed to check the result."""

import json
import re
from html.parser import HTMLParser

from pypdf import PdfReader

from . import layout
from .settings import DATA, DOCS


class PageText(HTMLParser):
    """Collects the headings and paragraphs of a page, and skips menus. As in Retrieval 1."""

    SKIP = {"script", "style", "nav", "footer"}
    KEEP = {"h1": "# ", "h2": "## ", "h3": "### ", "p": "", "li": "- "}

    def __init__(self):
        super().__init__()
        self.blocks, self.words, self.tag, self.skipping = [], [], None, 0

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP:
            self.skipping += 1
        elif tag in self.KEEP and not self.skipping:
            self.tag, self.words = tag, []

    def handle_endtag(self, tag):
        if tag in self.SKIP:
            self.skipping -= 1
        elif tag == self.tag:
            text = " ".join("".join(self.words).split())
            if text:
                self.blocks.append(self.KEEP[tag] + text)
            self.tag = None

    def handle_data(self, data):
        if self.tag and not self.skipping:
            self.words.append(data)


def after_date(text):
    """What follows the title and the line "Last changed"."""
    return re.sub(r"\A.*?^Last changed: \S+\s*", "", text, count=1, flags=re.S | re.M).strip()


def parse(entry, pdf="plain"):
    """entry: a line of docs/index.jsonl. Returns text, pages, tables and confidence (None if nobody guessed)."""
    path = DOCS / entry["file"]
    found = {"text": "", "pages": 1, "tables": 0, "confidence": None}
    if path.name.endswith(".ocr.json"):
        pages = json.loads(path.read_text(encoding="utf-8"))["pages"]
        return found | {"text": f"## {entry['title']}\n\n" + "\n\n".join(page["text"] for page in pages), "pages": len(pages), "confidence": min(page["confidence"] for page in pages)}
    if path.suffix == ".pdf":
        pages = len(PdfReader(path).pages)
        if pdf == "layout":
            text, tables = layout.read_pdf(path)
        elif pdf == "docling":
            text = (DATA / "docling" / f"{entry['id']}.md").read_text(encoding="utf-8").replace("<!-- image -->", "")
            tables = len(re.findall(r"^\|[-| ]+\|$", text, re.M))
            text = after_date(text)
        else:
            text, tables = "\n".join(page.extract_text() for page in PdfReader(path).pages), 0
        return found | {"text": text, "pages": pages, "tables": tables}
    raw = path.read_text(encoding="utf-8")
    if path.suffix == ".html":
        page = PageText()
        page.feed(raw)
        raw = "\n\n".join(page.blocks)
    text = after_date(raw)
    return found | {"text": text if text.startswith("## ") else f"## {entry['title']}\n\n{text}"}
