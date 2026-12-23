"""Moves the service to a second embedding model while it runs. Module 7.

add -> fill -> shadow -> switch, and back or drop. Every step can be stopped and run again.
"""

from .database import as_vector, read_settings, write_setting
from .embed import MODELS, embed
from .ingest import columns

NEW = "embedding_base"
OLD = "embedding"


def add(owner):
    """The new column may be empty for now. From here on, ingestion writes both columns, because it asks the table which it has."""
    size = MODELS[NEW][2]
    owner.execute(f"ALTER TABLE chunks ADD COLUMN IF NOT EXISTS {NEW} vector({size})")
    return size


def left(db):
    return db.execute(f"SELECT count(*) FROM chunks WHERE {NEW} IS NULL").fetchone()[0]


def fill(db, batch=200):
    """One batch, in the order of the ids. The empty rows themselves say where to go on. Returns how many were filled."""
    rows = db.execute(f"SELECT id, searched FROM chunks WHERE {NEW} IS NULL ORDER BY id LIMIT %s FOR UPDATE", (batch,)).fetchall()
    vectors = embed([searched for _, searched in rows], NEW)
    with db.cursor() as cursor:
        cursor.executemany(f"UPDATE chunks SET {NEW} = %s WHERE id = %s", [(as_vector(vector), id) for vector, (id, _) in zip(vectors, rows)])
    return len(rows)


def switch(db, column):
    """Only the setting changes. The next request reads the other column."""
    if column not in columns(db):
        raise SystemExit(f"there is no column {column}")
    if column == NEW and left(db):
        raise SystemExit(f"{left(db)} rows have no vector in {NEW} yet: fill them first")
    write_setting(db, "column", column)
    return read_settings(db)["column"]


def drop(owner, column):
    if read_settings(owner)["column"] == column:
        raise SystemExit(f"the service still reads {column}")
    owner.execute(f"ALTER TABLE chunks DROP COLUMN IF EXISTS {column}")
