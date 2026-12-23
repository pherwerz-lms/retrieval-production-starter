"""One search: the nearest chunks and the chunks with the same words, joined by rank. As in Retrieval 1, in SQL."""

from .database import as_vector
from .embed import embed_question
from .settings import ALLOWED, TODAY

FETCH = 50      # candidates from each half
K = 60          # the constant of reciprocal rank fusion

HYBRID = """
WITH allowed AS MATERIALIZED (
    SELECT chunks.* FROM chunks JOIN documents ON documents.id = chunks.doc WHERE {where}
), nearest AS (
    SELECT id, row_number() OVER (ORDER BY distance, id) AS place
    FROM (SELECT id, {column} <=> %(vector)s::vector AS distance FROM allowed ORDER BY distance, id LIMIT {fetch}) AS near
), question AS (
    SELECT {words} AS wanted
), matching AS (
    SELECT id, row_number() OVER (ORDER BY rank DESC, id) AS place
    FROM (SELECT id, ts_rank_cd(words, wanted) AS rank FROM allowed, question WHERE words @@ wanted ORDER BY rank DESC, id LIMIT {fetch}) AS found
), joined AS (
    SELECT id, sum(1.0 / ({k} + place)) AS score FROM (SELECT * FROM nearest UNION ALL SELECT * FROM matching) AS both_lists GROUP BY id
)
SELECT chunks.id, chunks.doc, documents.title, chunks.heading, chunks.body, round(joined.score, 5)::float AS score
FROM joined JOIN chunks USING (id) JOIN documents ON documents.id = chunks.doc
ORDER BY joined.score DESC, chunks.id
LIMIT %(limit)s
"""
WORDS = {
    "any": "replace(plainto_tsquery('english', %(question)s)::text, '&', '|')::tsquery",      # as in Retrieval 1
    "all": "plainto_tsquery('english', %(question)s)",
}
NAMES = ("id", "doc", "title", "heading", "body", "score")


def search(db, question, settings, branch=None, limit=10, as_of=None, kind=None):
    """The best chunks as dictionaries, the best first. Who may see what is not decided here, but in the database."""
    column = settings["column"]
    assert column in ALLOWED["column"]
    where, values = ["true"], {"question": question, "limit": limit, "vector": as_vector(embed_question(question, column))}
    if branch:
        where.append("documents.branch = %(branch)s")
        values["branch"] = branch
    if kind:
        where.append("documents.kind = %(kind)s")
        values["kind"] = kind
    if settings["current"] == "on":
        where.append("(valid_from IS NULL OR valid_from <= %(day)s) AND (valid_to IS NULL OR valid_to > %(day)s)")
        values["day"] = as_of or TODAY
    rows = db.execute(HYBRID.format(where=" AND ".join(where), column=column, words=WORDS[settings["words"]], fetch=FETCH, k=K), values).fetchall()
    return [dict(zip(NAMES, row)) for row in rows]


def fuse(lists, limit):
    """Reciprocal rank fusion over the results of several queries. A chunk is kept once."""
    scores, chunks = {}, {}
    for results in lists:
        for place, chunk in enumerate(results, start=1):
            scores[chunk["id"]] = scores.get(chunk["id"], 0) + 1 / (K + place)
            chunks.setdefault(chunk["id"], chunk)
    best = sorted(scores, key=lambda id: (-round(scores[id], 12), id))[:limit]
    return [chunks[id] | {"score": round(scores[id], 5)} for id in best]


def search_all(db, questions, settings, limit=10, **more):
    """One search for each question, joined. With one question, it is an ordinary search."""
    if len(questions) == 1:
        return search(db, questions[0], settings, limit=limit, **more)
    return fuse([search(db, question, settings, limit=FETCH, **more) for question in questions], limit)


def parents(db, ids):
    """Search small, return large: the whole section that each chunk belongs to, each section once, in the order of the hits."""
    rows = db.execute("SELECT id, doc, heading FROM chunks WHERE id = ANY (%s)", (list(ids),)).fetchall()
    place = {id: (doc, heading.split(" > ")[0]) for id, doc, heading in rows}
    wanted = list(dict.fromkeys(place[id] for id in ids if id in place))
    found = []
    for doc, heading in wanted:
        body = db.execute("SELECT string_agg(body, E'\\n' ORDER BY position) FROM chunks WHERE doc = %s AND split_part(heading, ' > ', 1) = %s", (doc, heading)).fetchone()[0]
        found.append({"doc": doc, "heading": heading, "body": body})
    return found
