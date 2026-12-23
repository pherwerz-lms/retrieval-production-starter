"""How good is the search? The measures of Retrieval 1, over the 60 questions in data/questions.jsonl.

The questions name passages, not chunks. So the labels are worked out again for every index.
"""

import json

from .database import acting_for
from .search import search_all
from .settings import DATA

KINDS = ["plain", "meaning", "context", "table", "scan", "version", "two", "follow-up", "none"]


def lines(name):
    return [json.loads(line) for line in (DATA / name).read_text(encoding="utf-8").splitlines() if line.strip()]


def questions():
    return lines("questions.jsonl")


def rewrites():
    path = DATA / "rewrites.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def asked(question, how, saved):
    """What is really searched for."""
    rewrite = saved.get(question["id"], {})
    if how == "rewritten":
        return [rewrite.get("alone", question["question"])]
    if how == "several":
        return [rewrite.get("alone", question["question"]), *rewrite.get("several", [])]
    if how == "made_up":
        return [rewrite.get("made_up", question["question"])]
    return [question["question"]]


def labels(db, question):
    """The chunks that hold the passages. db must be allowed to read everything.

    A passage that the change feed changes has several quotes, one for each state of the document."""
    found = []
    for passage in question["passages"]:
        quotes = passage["quote"] if isinstance(passage["quote"], list) else [passage["quote"]]
        found.append({id for (id,) in db.execute("SELECT id FROM chunks WHERE doc = %s AND EXISTS (SELECT FROM unnest(%s::text[]) AS quote WHERE strpos(body, quote) > 0)", (passage["doc"], quotes))})
    return found


def run(app, worker, settings, how=None):
    """One row for each question that has an answer: recall@5, recall@20 and the reciprocal rank."""
    saved, people = rewrites(), {name: {"name": name, "branch": branch, "role": role} for name, branch, role in worker.execute("SELECT name, branch, role FROM users")}
    rows = []
    for question in questions():
        if not question["passages"]:
            continue
        user = people[question["user"]]
        with acting_for(app, user):
            results = [chunk["id"] for chunk in search_all(app, asked(question, how or settings["queries"], saved), settings, limit=20, branch=user["branch"], as_of=question.get("as_of"))]
        wanted = labels(worker, question)
        def recall(k):
            return sum(bool(chunks & set(results[:k])) for chunks in wanted) / len(wanted)
        places = [next((place for place, id in enumerate(results, start=1) if id in chunks), None) for chunks in wanted]
        place = min((place for place in places if place), default=None)
        rows.append({"id": question["id"], "kind": question["kind"], "recall@5": recall(5), "recall@20": recall(20), "place": place, "rr": 1 / place if place else 0.0, "lost": sum(not chunks for chunks in wanted), "places": places, "top": results[:5]})
    return rows


def means(rows):
    return {"questions": len(rows), **{name: round(sum(row[name] for row in rows) / len(rows), 3) for name in ("recall@5", "recall@20")}, "mrr": round(sum(row["rr"] for row in rows) / len(rows), 3)}


def by_kind(rows):
    return {kind: means([row for row in rows if row["kind"] == kind]) for kind in KINDS if any(row["kind"] == kind for row in rows)}


def compare(now, before, allowed=0.01):
    """The lines that a build prints, and whether it may go on. A measure may fall by "allowed", and not by more."""
    found, good = [], True
    for name in ("recall@5", "recall@20", "mrr"):
        fell = before[name] - now[name] > allowed + 1e-9
        good = good and not fell
        found.append(f"{'FAIL' if fell else 'ok  '} {name:<9} {before[name]:.3f} -> {now[name]:.3f}")
    return found, good
