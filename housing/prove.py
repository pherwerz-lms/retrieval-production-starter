"""Collects the proof for the project from your running service. Each command prints one JSON file for the folder handin/.

    ./shop python -m housing.prove catalogue > handin/catalogue.json

It asks your service from outside, through the API, and counts in your database. You need not change it.
"""

import argparse
import hashlib
import json
import re
import statistics
import sys
import time

import httpx
import psycopg

from shopdesk import graph, many, scorecard
from shopdesk.database import connect, read_settings, url
from shopdesk.identity import USERS, make_token
from shopdesk.ingest import apply_day, put, refresh, remove
from shopdesk.monitor import percentile

API = "http://127.0.0.1:8000"
ROLES = ["caretaker", "officer", "manager"]      # three roles, the one that may read least first. Change this only for documents of your own
CIRCLES = {"everyone": ROLES, "desk": ROLES[1:], "boss": ROLES[2:]}
ASK_MARKER = "Which test marker can I see?"
SHOWN = ("pdf", "text", "words", "queries", "identity", "current", "column", "days")


def ask(name, path, question, **more):
    people = {name: office for name, office, _ in USERS}
    return httpx.post(f"{API}{path}", json={"question": question, "branch": people.get(name), **more}, headers={"Authorization": f"Bearer {make_token(name)}"}, timeout=120)


def tables(db):
    return [name for (name,) in db.execute("SELECT tablename FROM pg_tables WHERE schemaname = 'public' ORDER BY tablename")]


def held(db):
    return [list(row) for row in db.execute("SELECT doc, detail FROM steps WHERE stage = 'check' AND status = 'held' ORDER BY doc")]


def catalogue(args):
    """every document in the index, with its office and readers, and what the parse checks caught"""
    with connect("worker") as db:
        rows = db.execute("SELECT id, branch, readers, rev, (SELECT count(*) FROM chunks WHERE doc = documents.id) FROM documents ORDER BY id").fetchall()
        warned = [list(row) for row in db.execute("SELECT doc, detail FROM steps WHERE stage = 'check' AND status = 'done' AND detail <> '' ORDER BY doc")]
        return {"settings": {name: value for name, value in read_settings(db).items() if name in SHOWN}, "documents": [list(row) for row in rows], "held": held(db), "warnings": warned}


def questions(args):
    """your questions, as one JSON file, because the course page takes no files that end in .jsonl"""
    return {"questions": scorecard.questions()}


def score(args):
    """the scorecard, with the place of each passage: score NAME --against NAME"""
    with connect("worker") as worker, psycopg.connect(url("app"), autocommit=True) as app:
        settings = read_settings(worker)
        rows = scorecard.run(app, worker, settings)
    return {"name": args.name, "against": args.against, "settings": {name: settings[name] for name in SHOWN if name in settings},
            "means": scorecard.means(rows), "rows": [{"id": row["id"], "kind": row["kind"], "places": row["places"], "top": row["top"]} for row in rows]}


def markers():
    offices = sorted({office for _, office, _ in USERS}) + ["all"]
    for office in offices:
        for circle, readers in CIRCLES.items():
            yield {"id": f"{office}-marker-{circle}", "branch": office, "kind": "marker", "title": f"Test marker for {circle}", "readers": readers, "changed": "2026-12-21", "rev": 1, "series": None, "valid_from": None, "valid_to": None,
                   "text": f"## Test marker\n\nThis test marker can be seen by {circle} in {office}."}


def leaks(args):
    """asks every question as every person, and looks for documents that this person may not read"""
    asked = [question["question"] for question in scorecard.questions()]
    with connect("worker") as db:
        settings = read_settings(db)
        for doc in markers():
            db.execute("DELETE FROM removed WHERE id = %s", (doc["id"],))
            put(db, doc, settings)
        db.execute("DELETE FROM answer_cache")
        refresh(db)
    people = {}
    try:
        for name, office, role in USERS:
            seen = {id for question in asked for id in (chunk["doc"] for chunk in ask(name, "/search", question, limit=20).raise_for_status().json()["results"])}
            found = {chunk["doc"] for chunk in ask(name, "/search", ASK_MARKER, limit=20).raise_for_status().json()["results"]}
            cached = [ask(name, "/answer", ASK_MARKER).raise_for_status().json()["cached"] for _ in range(2)]
            people[name] = {"office": office, "role": role, "asked": len(asked), "documents": sorted(id for id in seen if "-marker-" not in id), "markers": sorted(id for id in found if "-marker-" in id), "cached": cached}
        with psycopg.connect(url("app"), autocommit=True) as app:
            readable = [name for name in tables(app) if app.execute("SELECT has_table_privilege(%s, 'SELECT')", (name,)).fetchone()[0]]
            alone = {name: app.execute(f"SELECT count(*) FROM {name}").fetchone()[0] for name in readable}
            rules = {name: [on, forced] for name, on, forced in app.execute("SELECT relname, relrowsecurity, relforcerowsecurity FROM pg_class WHERE relnamespace = 'public'::regnamespace AND relkind = 'r' ORDER BY relname")}
        name = USERS[0][0]
        wrong = httpx.post(f"{API}/search", json={"question": ASK_MARKER, "branch": USERS[0][1]}, headers={"Authorization": f"Bearer {make_token(name)[:-4]}AAAA"}, timeout=30).status_code
        none = httpx.post(f"{API}/search", json={"question": ASK_MARKER, "branch": USERS[0][1]}, timeout=30).status_code
    finally:
        with connect("worker") as db:
            for doc in markers():
                remove(db, doc["id"])
                db.execute("DELETE FROM removed WHERE id = %s", (doc["id"],))
            refresh(db)
    return {"roles": ROLES, "people": people, "rules": rules, "rows_without_a_person": alone, "status_with_a_wrong_token": wrong, "status_without_a_token": none}


def state(db):
    """How many rows each table has, and one fingerprint of all documents and chunks."""
    counts = {name: db.execute(f"SELECT count(*) FROM {name}").fetchone()[0] for name in tables(db) if name not in ("settings", "users", "requests", "jobs", "many")}
    rows = db.execute("SELECT id, rev::text, hash, array_to_string(readers, ',') FROM documents UNION ALL SELECT id, doc, md5(searched), heading FROM chunks ORDER BY 1, 2").fetchall()
    return {"counts": counts, "fingerprint": hashlib.sha256(json.dumps([list(row) for row in rows]).encode("utf-8")).hexdigest()[:16]}


def week(args):
    """applies the seven days, and then all seven once more. Begin with a fresh ./shop reset"""
    with connect("worker") as db:
        settings = read_settings(db)
        if settings["days"] != "0":
            raise SystemExit("the feed has been applied already. Run ./shop reset first, with days=0 in your settings")
    rounds = []
    for number in (1, 2):
        days = []
        for day in range(1, 8):
            with connect("worker") as db:
                done = apply_day(db, day, settings)
                if db.execute("SELECT count(*) FROM things").fetchone()[0]:
                    graph.load(db)
            with connect("worker") as db:
                days.append({"day": day, "done": done, **state(db)})
        rounds.append(days)
    with connect("worker") as db:
        db.execute("UPDATE settings SET value = '7' WHERE name = 'days'")
    return {"first": rounds[0], "again": rounds[1]}


def traces(db, id, phrase):
    """In how many rows of each table the id or the words of the document still stand."""
    border = rf"(^|[^a-z0-9-]){re.escape(id)}($|[^a-z0-9-])"
    return {name: {"id": db.execute(f"SELECT count(*) FROM {name} AS row WHERE row::text ~ %s", (border,)).fetchone()[0],
                   "words": db.execute(f"SELECT count(*) FROM {name} AS row WHERE position(%s in row::text) > 0", (phrase,)).fetchone()[0]} for name in tables(db) if name != "many"}


def gone(args):
    """deletes one document through the API and looks for what is left: gone MANAGER DOCUMENT "QUESTION THAT IT ANSWERS" """
    with connect("worker") as db:
        row = db.execute("SELECT body FROM documents WHERE id = %s", (args.document,)).fetchone()
        if not row:
            raise SystemExit(f"{args.document} is not in the index")
    plain = [part for part in re.findall(r"[A-Za-z0-9 ,.]{25,}", row[0]) if part.strip()]
    phrase = max(plain, key=len).strip()[:60]
    ask(args.manager, "/answer", args.question).raise_for_status()
    found = [chunk["doc"] for chunk in ask(args.manager, "/search", args.question).raise_for_status().json()["results"]]
    with connect("worker") as db:
        before = traces(db, args.document, phrase)
    headers = {"Authorization": f"Bearer {make_token(args.manager)}"}
    number = httpx.delete(f"{API}/documents/{args.document}", headers=headers, timeout=30).raise_for_status().json()["job"]
    for _ in range(120):
        job = httpx.get(f"{API}/jobs/{number}", headers=headers, timeout=30).json()
        if job["status"] in ("done", "failed"):
            break
        time.sleep(0.25)
    with connect("worker") as db:
        after = traces(db, args.document, phrase)
        settings = read_settings(db)
        for day in range(1, 8):
            apply_day(db, day, settings)
    answer = ask(args.manager, "/answer", args.question).raise_for_status().json()
    with connect("worker") as db:
        later = traces(db, args.document, phrase)
    return {"document": args.document, "manager": args.manager, "question": args.question, "found_before": found, "before": before, "job": job["status"], "after": after,
            "after_the_feed_once_more": later, "found_after": [chunk["doc"] for chunk in ask(args.manager, "/search", args.question).raise_for_status().json()["results"]], "answer_after": answer["answer"], "cached_after": answer["cached"]}


def index(args):
    """100 searches over the table many, without the index and with three settings: index 10 40 100 --recall 0.95 --p95 50 --choose 40"""
    asked = [many.as_text(vector) for vector in many.queries(100)]
    query = "SELECT id FROM many ORDER BY embedding <=> %s::vector LIMIT 10"

    def measure(db):
        db.execute(query, (asked[0],), prepare=False).fetchall()      # prepare=False: a saved plan would ignore the settings below
        found, times = [], []
        for vector in asked:
            start = time.perf_counter()
            found.append([id for (id,) in db.execute(query, (vector,), prepare=False)])
            times.append(round((time.perf_counter() - start) * 1000, 2))
        return {"found": found, "ms": times}

    with connect("owner") as db:
        if not db.execute("SELECT to_regclass('many')").fetchone()[0]:
            raise SystemExit("make the table first: ./shop many, and then an HNSW index on it, as in module 7")
        rows = db.execute("SELECT count(*) FROM many").fetchone()[0]
        built = [definition for (definition,) in db.execute("SELECT indexdef FROM pg_indexes WHERE tablename = 'many'")]
        db.execute("SET LOCAL enable_indexscan = off")
        exact = measure(db)
        db.execute("SET LOCAL enable_indexscan = on")
        settings = []
        for ef in args.ef:
            db.execute(f"SET LOCAL hnsw.ef_search = {int(ef)}")
            plan = " ".join(line for (line,) in db.execute(f"EXPLAIN {query}", (asked[0],)))
            if "Index Scan" not in plan:
                raise SystemExit("the search does not use an index: the operator <=> needs an index with vector_cosine_ops")
            settings.append({"ef_search": ef, **measure(db)})
    for one in settings:
        right = statistics.mean(len(set(a) & set(b)) / 10 for a, b in zip(one["found"], exact["found"]))
        print(f"ef_search {one['ef_search']:>4}: recall {right:.3f}, p95 {percentile(one['ms'], 95)} ms", file=sys.stderr)
    return {"rows": rows, "indexes": built, "targets": {"recall": args.recall, "p95_ms": args.p95}, "chosen": args.choose, "exact": exact, "settings": settings}


def requests(args):
    """the last 40 request records"""
    with connect("worker") as db:
        rows = db.execute("SELECT record FROM requests ORDER BY id DESC LIMIT 40").fetchall()
    return {"records": [record for (record,) in reversed(rows)]}


def main():
    parser = argparse.ArgumentParser(prog="./shop python -m housing.prove")
    commands = parser.add_subparsers(dest="command", required=True)
    for run in (questions, catalogue, score, leaks, week, gone, index, requests):
        command = commands.add_parser(run.__name__, help=run.__doc__)
        command.set_defaults(run=run)
        if run is score:
            command.add_argument("name")
            command.add_argument("--against")
        if run is gone:
            command.add_argument("manager")
            command.add_argument("document")
            command.add_argument("question")
        if run is index:
            command.add_argument("ef", nargs=3, type=int)
            command.add_argument("--recall", type=float, required=True)
            command.add_argument("--p95", type=float, required=True)
            command.add_argument("--choose", type=int, required=True)
    args = parser.parse_args()
    print(json.dumps(args.run(args), ensure_ascii=False, separators=(",", ":"), default=str))


if __name__ == "__main__":
    main()
