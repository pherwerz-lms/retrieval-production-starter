"""From a document to chunks: one for each section, cut by size only when a section is long. As in Retrieval 1.

New: a table from a PDF becomes one chunk for each row, and a text without headings is cut by size.
"""

import re

SIZE = 200      # the most estimated tokens in one chunk
WORDS = 60      # the size of a chunk when there are no headings


def tokens(text):
    return len(text) // 4


def slug(text):
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def sections(markdown):
    """(heading path, text) for every part between two headings."""
    path, lines, found = [], [], []
    for line in markdown.splitlines() + ["# end"]:
        heading = re.match(r"(#+) (.+)", line)
        if not heading:
            lines.append(line)
            continue
        text = "\n".join(lines).strip()
        if text:
            found.append((list(path), text))
        level = len(heading[1])
        path = path[:max(level - 2, 0)] + [heading[2].strip()]
        lines = []
    return found


def split_long(text, size=SIZE):
    parts, now = [], ""
    for paragraph in text.split("\n\n"):
        joined = f"{now}\n\n{paragraph}" if now else paragraph
        if now and tokens(joined) > size:
            parts.append(now)
            now = paragraph
        else:
            now = joined
    return parts + [now]


def table_rows(text):
    """The rows of a Markdown table as (first cell, 'heading: value; heading: value')."""
    lines = [[cell.strip() for cell in line.strip("| ").split("|")] for line in text.splitlines() if line.startswith("|")]
    head, rows = lines[0], [line for line in lines[1:] if not set("".join(line)) <= set("-: ")]
    return [(row[0], "; ".join(f"{name}: {cell}" for name, cell in zip(head, row))) for row in rows]


def chunk_text(id, title, markdown, by_row=False):
    """Dictionaries with id, position, heading and body."""
    found, seen = [], {}

    def add(name, heading, body):
        base = f"{id}#{slug(name)}"
        seen[base] = seen.get(base, 0) + 1
        found.append({"id": base if seen[base] == 1 else f"{base}-{seen[base]}", "doc": id, "position": len(found), "heading": heading, "body": body})

    for path, text in sections(markdown):
        if not path:
            words = text.split()
            for start in range(0, len(words), WORDS):
                add("text", title, " ".join(words[start:start + WORDS]))
        elif by_row and text.startswith("|"):
            for first, row in table_rows(text):
                add(f"{path[-1]} {first}", " > ".join(path), f"{title}, {path[-1]}. {row}")
        else:
            for part in split_long(text):
                add(path[-1], " > ".join(path), f"{path[-1]}\n{part}")
    return found


def searched_text(chunk, title, how, contexts):
    """What is embedded and indexed. The body stays as it is: that is what the model reads."""
    if how == "title":
        return f"{title} > {chunk['heading']}\n{chunk['body']}"
    if how == "context" and chunk["id"] in contexts:
        return f"{contexts[chunk['id']]}\n{chunk['body']}"
    return chunk["body"]
