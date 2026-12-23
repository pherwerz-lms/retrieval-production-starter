"""Things and links in two tables, and a walk over them. Module 4.

The facts come from data/facts.jsonl. Each names the chunk that it was read from, so a fact is open to the
people who may read that chunk, and it goes when the chunk goes.
"""

import json

from .settings import DATA

DROPPED = {"ltd", "parts", "the", "samsung"}      # words that people leave out of a name
ALIASES = {"greenfield": "greenfield screens"}    # what no rule finds, a person writes down


def name_key(name):
    """Two names with the same key are the same thing."""
    key = " ".join(word for word in name.lower().split() if word not in DROPPED)
    return ALIASES.get(key, key)


def merge(facts):
    """Returns the things as {(kind, key): name}, and the links with keys in place of names. The longest name stays."""
    things, links = {}, []
    for fact in facts:
        ends = []
        for end in ("source", "target"):
            place = (fact[f"{end}_kind"], name_key(fact[end]))
            things[place] = max(things.get(place, ""), fact[end], key=lambda name: (len(name), name))
            ends.append(place)
        links.append((ends[0], fact["relation"], ends[1], fact["chunk"]))
    return things, links


def load(db):
    """Fills the tables again from the facts whose chunk is still there."""
    chunks = {id for (id,) in db.execute("SELECT id FROM chunks")}
    facts = [json.loads(line) for line in (DATA / "facts.jsonl").read_text(encoding="utf-8").splitlines()]
    things, links = merge([fact for fact in facts if fact["chunk"] in chunks])
    numbers = {place: number for number, place in enumerate(sorted(things), start=1)}
    db.execute("DELETE FROM things")      # links and mentions go with them
    with db.cursor() as cursor:
        cursor.executemany("INSERT INTO things (id, name, kind) VALUES (%s, %s, %s)", [(numbers[place], things[place], place[0]) for place in numbers])
        cursor.executemany("INSERT INTO links (source, relation, target, chunk) VALUES (%s, %s, %s, %s) ON CONFLICT DO NOTHING",
                           [(numbers[source], relation, numbers[target], chunk) for source, relation, target, chunk in links])
        cursor.executemany("INSERT INTO mentions (thing, chunk) VALUES (%s, %s) ON CONFLICT DO NOTHING",
                           [(numbers[end], chunk) for source, _, target, chunk in links for end in (source, target)])
    return len(facts), len(numbers), db.execute("SELECT count(*) FROM links").fetchone()[0]


WALK = """
WITH RECURSIVE reached (id, steps) AS (
    SELECT id, 0 FROM things WHERE name = %(name)s
  UNION
    SELECT CASE WHEN links.source = reached.id THEN links.target ELSE links.source END, steps + 1
    FROM reached JOIN links ON reached.id IN (links.source, links.target)
    WHERE steps < %(most)s
)
SELECT min(steps) AS steps, kind, name FROM reached JOIN things USING (id) GROUP BY id, kind, name ORDER BY steps, kind, name
"""


def walk(db, name, most=2):
    """Everything within "most" links of one thing, in either direction."""
    return db.execute(WALK, {"name": name, "most": most}).fetchall()


WIDEN = """
WITH start AS (
    SELECT DISTINCT thing FROM mentions WHERE chunk = ANY (%(first)s)
), near AS (
    SELECT CASE WHEN links.source = start.thing THEN links.target ELSE links.source END AS thing
    FROM start JOIN links ON start.thing IN (links.source, links.target)
)
SELECT chunks.id, chunks.doc, documents.title, chunks.heading, chunks.body, 0.0::float AS score
FROM mentions JOIN near USING (thing) JOIN chunks ON chunks.id = mentions.chunk JOIN documents ON documents.id = chunks.doc
WHERE chunks.branch = %(branch)s AND NOT chunks.id = ANY (%(found)s)
GROUP BY chunks.id, documents.id ORDER BY count(*) DESC, chunks.id LIMIT %(limit)s
"""


def widen(db, found, limit=3, first=3):
    """Adds up to "limit" chunks that share a link with the best chunks of a search."""
    if not found:
        return found
    ids = [chunk["id"] for chunk in found]
    branch = ids[0].split("-")[0]
    rows = db.execute(WIDEN, {"found": ids, "first": ids[:first], "branch": branch, "limit": limit}).fetchall()
    return found + [dict(zip(("id", "doc", "title", "heading", "body", "score"), row)) for row in rows]
