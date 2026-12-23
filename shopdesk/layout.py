"""Reads a PDF page by the position of its text: two columns, headings, and tables with ruled rows.

It was written for the shop's own PDF files. Another layout needs other rules. That is why
parsers that learned to see a layout exist.
"""

from pypdf import PdfReader


def fragments(page):
    """Every piece of text with its place: x from the left, y from the bottom."""
    found = []

    def visit(text, cm, tm, font, size):
        if text.strip():
            name = str((font or {}).get("/BaseFont", ""))
            found.append({"x": round(tm[4]), "y": round(tm[5]), "text": text.strip(), "size": round(size), "bold": "Bold" in name})

    page.extract_text(visitor_text=visit)
    return found


def reading_order(blocks, middle):
    """All of the left column from top to bottom, and then the right one."""
    return sorted(blocks, key=lambda block: (block["x"] >= middle, -block["y"], block["x"]))


def find_tables(blocks):
    """Lines with three pieces or more are rows. Rows that follow each other are a table."""
    lines = {}
    for block in blocks:
        lines.setdefault(block["y"], []).append(block)
    tables, last = [], None
    for y in sorted(lines, reverse=True):
        row = sorted(lines[y], key=lambda block: block["x"])
        if len(row) < 3:
            continue
        if last is None or last - y > 25:
            tables.append([])
        tables[-1].append(row)
        last = y
    return [table for table in tables if len(table) > 1]


def join(blocks):
    """Headings become ##, and lines of one paragraph become one line."""
    parts = []
    for block in blocks:
        if block["bold"]:
            parts.append(f"## {block['text']}")
        elif parts and not parts[-1].startswith("## "):
            parts[-1] += " " + block["text"]
        else:
            parts.append(block["text"])
    return "\n\n".join(parts)


def read_page(page):
    """Markdown, and how many tables were found."""
    blocks = [block for block in fragments(page) if block["size"] > 8]      # small print: header and footer
    tables = find_tables(blocks)
    used = {id(cell) for table in tables for row in table for cell in row}
    captions = []
    for table in tables:
        top = table[0][0]["y"]
        above = [block for block in blocks if id(block) not in used and block["bold"] and 0 < block["y"] - top < 30]
        captions.append(above[0] if above else None)
        used.update(id(block) for block in above[:1])
    rest = [block for block in blocks if id(block) not in used and block["size"] < 14 and not block["text"].startswith("Last changed")]
    text = join(reading_order(rest, float(page.mediabox.width) / 2))
    for table, caption in zip(tables, captions):
        rows = ["| " + " | ".join(cell["text"] for cell in row) + " |" for row in table]
        rows.insert(1, "|" + " --- |" * len(table[0]))
        text += f"\n\n## {caption['text'] if caption else 'Table'}\n\n" + "\n".join(rows)
    return text, len(tables)


def read_pdf(path):
    pages = [read_page(page) for page in PdfReader(path).pages]
    return "\n\n".join(text for text, _ in pages).strip(), sum(count for _, count in pages)
