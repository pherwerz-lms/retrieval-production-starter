"""Documents in, chunks out, one stage after the other. Each stage leaves a row in the table steps.

Everything here is safe to run twice. A document is replaced in one transaction, and an older
version never replaces a newer one, or brings back a document that was removed.
"""

import hashlib
import json
from functools import cache

from . import checks
from .chunks import chunk_text, searched_text
from .database import as_vector
from .embed import NoVector, embed
from .parse import parse
from .settings import DATA, DOCS, FEED

COLUMNS = ("id", "branch", "kind", "title", "readers", "changed", "rev", "series", "valid_from", "valid_to")


def catalogue():
    """What the shop's file store says about each document."""
    return [json.loads(line) for line in (DOCS / "index.jsonl").read_text(encoding="utf-8").splitlines()]


@cache
def contexts():
    path = DATA / "contexts.jsonl"
    return {row["id"]: row["context"] for row in map(json.loads, path.read_text(encoding="utf-8").splitlines())} if path.exists() else {}


def step(db, entry, stage, status, detail=""):
    db.execute("INSERT INTO steps (doc, stage, rev, status, detail) VALUES (%s, %s, %s, %s, %s) ON CONFLICT (doc, stage) "
               "DO UPDATE SET rev = excluded.rev, status = excluded.status, detail = excluded.detail, at = now()", (entry["id"], stage, entry["rev"], status, detail))


def newest(db, id):
    """The highest version that the index knows, also of a document that is gone."""
    return db.execute("SELECT greatest((SELECT rev FROM documents WHERE id = %(id)s), (SELECT rev FROM removed WHERE id = %(id)s), 0)", {"id": id}).fetchone()[0]


def forget_answers(db, id):
    """Saved answers that were made from this document are worthless now."""
    return db.execute("DELETE FROM answer_cache WHERE %s = ANY (docs)", (id,)).rowcount


def prepare(db, entry, settings):
    """Parse, check, chunk and embed. Returns text and chunks, or None when the document is held back."""
    parsed = {"text": entry["text"], "pages": 1, "tables": 0, "confidence": None} if "text" in entry else parse(entry, settings["pdf"])
    step(db, entry, "parse", "done", f"{len(parsed['text'])} characters")
    reasons = checks.holds(entry, parsed)
    if reasons:
        step(db, entry, "check", "held", "; ".join(reasons))
        return None
    chunks = chunk_text(entry["id"], entry["title"], parsed["text"], by_row=entry.get("file", "").endswith(".pdf"))
    step(db, entry, "check", "done", "; ".join(checks.warnings(entry, parsed, chunks)))
    for chunk in chunks:
        chunk["searched"] = searched_text(chunk, entry["title"], settings["text"], contexts())
    step(db, entry, "chunk", "done", f"{len(chunks)} chunks")
    for column in columns(db):
        for chunk, vector in zip(chunks, embed([chunk["searched"] for chunk in chunks], column)):
            chunk[column] = as_vector(vector)
    step(db, entry, "embed", "done", f"{len(chunks)} vectors")
    return parsed["text"], chunks


def columns(db):
    """The vector columns that the table has at the moment: one, or two during a move."""
    rows = db.execute("SELECT attname FROM pg_attribute WHERE attrelid = 'chunks'::regclass AND attname LIKE 'embedding%' AND NOT attisdropped ORDER BY attnum").fetchall()
    return [name for (name,) in rows]


def put(db, entry, settings):
    """Adds or replaces one document. Returns what happened."""
    if entry["rev"] <= newest(db, entry["id"]):
        return "nothing to do"
    ready = prepare(db, entry, settings)
    with db.transaction():
        db.execute("DELETE FROM documents WHERE id = %s", (entry["id"],))      # its chunks, links and mentions go with it
        forget_answers(db, entry["id"])
        if ready is None:
            return "held"
        body, chunks = ready
        values = [entry[name] for name in COLUMNS] + [hashlib.sha256(body.encode("utf-8")).hexdigest(), body]
        db.execute(f"INSERT INTO documents ({', '.join(COLUMNS)}, hash, body) VALUES ({', '.join(['%s'] * len(values))})", values)
        names = ["id", "doc", "position", "heading", "body", "searched", *columns(db)]
        with db.cursor() as cursor:
            cursor.executemany(f"INSERT INTO chunks (branch, {', '.join(names)}) VALUES ({', '.join(['%s'] * (len(names) + 1))})",
                               [[entry["branch"], *(chunk[name] for name in names)] for chunk in chunks])
        step(db, entry, "index", "done", f"{len(chunks)} rows")
    return "stored"


def remove(db, id, rev=None):
    """Takes a document out of every table that was made from it, and remembers that it is gone."""
    rev = rev or newest(db, id) + 1
    if rev <= newest(db, id):
        return "nothing to do"
    with db.transaction():
        db.execute("DELETE FROM documents WHERE id = %s", (id,))
        forget_answers(db, id)
        db.execute("DELETE FROM steps WHERE doc = %s", (id,))
        db.execute("DELETE FROM jobs WHERE status = 'done' AND item->>'id' = %s", (id,))
        db.execute("INSERT INTO removed (id, rev) VALUES (%s, %s) ON CONFLICT (id) DO UPDATE SET rev = excluded.rev, at = now()", (id, rev))
    return "removed"


def refresh(db):
    """After a change: a new version of the index, and the counts that /health shows."""
    db.execute("UPDATE settings SET value = (value::int + 1)::text WHERE name = 'index_version'")
    for table in ("documents", "chunks"):
        db.execute(f"UPDATE settings SET value = (SELECT count(*) FROM {table})::text WHERE name = '{table}'")


def load_all(db, settings):
    for entry in catalogue():
        put(db, entry, settings)
    refresh(db)


def apply_day(db, day, settings):
    """One day of the change feed. Returns a count for each result."""
    counts = {}
    for line in (FEED / f"day-{day}.jsonl").read_text(encoding="utf-8").splitlines():
        item = json.loads(line)
        result = put(db, item["doc"], settings) if item["op"] == "put" else remove(db, item["id"], item["rev"])
        counts[result] = counts.get(result, 0) + 1
    if set(counts) != {"nothing to do"}:
        refresh(db)
    return counts


__all__ = ["NoVector", "apply_day", "catalogue", "columns", "load_all", "newest", "put", "refresh", "remove"]
