"""The commands behind ./shop. `./shop` alone lists them."""

import argparse
import json
import os
import sys
import time

import httpx
import psycopg

from . import checks, graph, loop, many, migrate, monitor, scorecard
from .database import acting_for, connect, read_settings, url, write_setting
from .identity import USERS, make_token
from .ingest import apply_day, catalogue, columns, load_all
from .parse import parse
from .settings import ALLOWED, DATA, SQL, stage

API = os.environ.get("API", "http://127.0.0.1:8000")


def reset(args):
    """builds the service as it is at the beginning of a module: ./shop reset 3"""
    if not 1 <= args.stage <= 9:
        raise SystemExit("a stage is a number from 1 to 9")
    settings = stage(args.stage) | {name: value for name, value in (("pdf", args.pdf), ("text", args.text)) if value}
    with connect("owner") as owner:
        owner.execute("SET client_min_messages = warning")
        owner.execute((SQL / "schema.sql").read_text(encoding="utf-8"))
        for name, value in settings.items():
            write_setting(owner, name, value)
        with owner.cursor() as cursor:
            cursor.executemany("INSERT INTO users VALUES (%s, %s, %s)", USERS)
        if settings["column"] == migrate.NEW:
            migrate.add(owner)
    with connect("worker") as db:
        load_all(db, settings)
        for day in range(1, int(settings["days"]) + 1):
            apply_day(db, day, settings)
        if args.stage >= 4:
            graph.load(db)
    if args.stage >= 6:
        with connect("owner") as owner:
            owner.execute("SET client_min_messages = warning")
            owner.execute((SQL / "rules.sql").read_text(encoding="utf-8"))
    with psycopg.connect(url("owner"), autocommit=True) as owner:
        owner.execute("ANALYZE documents, chunks")
    status(args)


def status(args):
    """what is in the index, and how the service is set"""
    with connect("worker") as db:
        settings = read_settings(db)
        held = db.execute("SELECT count(*) FROM steps WHERE stage = 'check' AND status = 'held'").fetchone()[0]
    print(f"stage {settings['stage']}: {settings['documents']} documents, {settings['chunks']} chunks, {held} held back, index version {settings['index_version']}")
    print("  ".join(f"{name}={settings[name]}" for name in (*ALLOWED, "days")))


def steps(args):
    """what each stage did: ./shop steps DOCUMENT, or ./shop steps --held, or ./shop steps --warnings"""
    where = "stage = 'check' AND status = 'held'" if args.held else "stage = 'check' AND status = 'done' AND detail <> ''" if args.warnings else "doc = %(doc)s"
    with connect("worker") as db:
        rows = db.execute(f"SELECT doc, stage, rev, status, detail FROM steps WHERE {where} ORDER BY doc, at, array_position(ARRAY['parse','check','chunk','embed','index'], stage)", {"doc": args.doc}).fetchall()
    for doc, name, rev, state, detail in rows:
        print(f"{doc:<26} {name:<6} rev {rev}  {state:<5} {detail}".rstrip())


def show(args):
    """prints one document as the parser reads it: ./shop show yaba-price-ports --pdf layout"""
    entry = next((entry for entry in catalogue() if entry["id"] == args.doc), None)
    if not entry:
        raise SystemExit(f"no document {args.doc}")
    found = parse(entry, args.pdf)
    print(found["text"])
    print(f"--- pages {found['pages']}, tables {found['tables']}, odd characters {checks.odd_share(found['text']):.1%}, confidence {found['confidence']}")


def setting(args):
    """changes one setting: ./shop set queries rewritten"""
    if args.value not in ALLOWED.get(args.name, []):
        raise SystemExit(f"{args.name} can be one of {ALLOWED.get(args.name, list(ALLOWED))}")
    with connect("worker") as db:
        write_setting(db, args.name, args.value)
    print(f"{args.name}={args.value}")
    if args.name in ("pdf", "text"):
        print("This takes effect for documents that are read from now on.")


def call(args, path, **body):
    """Asks the running API, as the person named."""
    people = {name: branch for name, branch, _ in USERS}
    if args.user not in people:
        raise SystemExit(f"people: {', '.join(people)}")
    reply = httpx.post(f"{API}{path}", json={"question": args.question, "branch": people[args.user], "as_of": args.as_of, **body}, headers={"Authorization": f"Bearer {make_token(args.user)}"}, timeout=120)
    if reply.status_code != 200:
        raise SystemExit(f"{reply.status_code} {reply.json()['detail']}")
    return reply.json()


def search(args):
    """searches as one person: ./shop search bola "What does the fast lane cost?" """
    found = call(args, "/search", limit=args.limit, kind=args.kind, more=args.more, graph=args.graph)["results"]
    for place, chunk in enumerate(found, start=1):
        print(f"{place:>2}  {chunk['score']:.5f}  {chunk['id']}")
        if args.text:
            print("    " + chunk["body"].replace("\n", "\n    "))
    print(f"{len(found)} results")


def ask(args):
    """answers one question as one person: ./shop ask bola "What does the fast lane cost?" """
    reply = call(args, "/answer")
    print(reply["answer"])
    for claim in reply["claims"]:
        print(f"  [{claim['source']}] {claim['chunk']}: \"{claim['quote']}\" ({claim['check']})")
    print(f"cached: {'yes' if reply['cached'] else 'no'}")


def measure(how):
    with connect("worker") as worker, psycopg.connect(url("app"), autocommit=True) as app:
        settings = read_settings(worker)
        return scorecard.run(app, worker, settings, how)


def card(args):
    """measures the search on the marked questions"""
    rows = measure(args.queries)
    total = scorecard.means(rows)
    if args.json:
        print(json.dumps(total))
        return
    groups = scorecard.by_kind(rows) if args.kinds else {}
    print(f"{'':<10}{'questions':>9}{'recall@5':>10}{'recall@20':>11}{'mrr':>7}")
    for name, row in [*groups.items(), ("all", total)]:
        print(f"{name:<10}{row['questions']:>9}{row['recall@5']:>10.3f}{row['recall@20']:>11.3f}{row['mrr']:>7.3f}")
    if args.each:
        for row in rows:
            print(f"{row['id']} {row['kind']:<10} place {row['place'] or '-'}")


def check(args):
    """compares the scorecard with baseline.json and ends with 1 when a measure fell"""
    path = DATA / "baseline.json"
    lines, good = scorecard.compare(scorecard.means(measure(None)), json.loads(path.read_text(encoding="utf-8")))
    print("\n".join(lines))
    print("scorecard: ok" if good else "scorecard: a measure fell, the build stops here")
    sys.exit(0 if good else 1)


def feed(args):
    """applies one day of the change feed: ./shop feed 2"""
    with connect("worker") as db:
        counts = apply_day(db, args.day, read_settings(db))
        if db.execute("SELECT count(*) FROM things").fetchone()[0]:
            graph.load(db)
        write_setting(db, "days", str(max(args.day, int(read_settings(db)["days"]))))
    print(", ".join(f"{name}: {count}" for name, count in sorted(counts.items())))
    status(args)


def delete(args):
    """deletes a document through the service, as a manager, and waits for the job: ./shop delete kemi DOCUMENT"""
    headers = {"Authorization": f"Bearer {make_token(args.user)}"}
    reply = httpx.delete(f"{API}/documents/{args.doc}", headers=headers, timeout=30)
    if reply.status_code != 202:
        raise SystemExit(f"{reply.status_code} {reply.json()['detail']}")
    number = reply.json()["job"]
    for _ in range(120):
        job = httpx.get(f"{API}/jobs/{number}", headers=headers, timeout=30).json()
        if job["status"] in ("done", "failed"):
            break
        time.sleep(0.25)
    print(f"job {job['job']}: {job['status']}")


LEFT = {
    "documents": "SELECT count(*) FROM documents WHERE id = %s",
    "chunks": "SELECT count(*) FROM chunks WHERE doc = %s",
    "mentions": "SELECT count(*) FROM mentions WHERE split_part(chunk, '#', 1) = %s",
    "links": "SELECT count(*) FROM links WHERE split_part(chunk, '#', 1) = %s",
    "steps": "SELECT count(*) FROM steps WHERE doc = %s",
    "jobs with text": "SELECT count(*) FROM jobs WHERE item->>'id' = %s AND item ? 'text'",
    "answer_cache": "SELECT count(*) FROM answer_cache WHERE %s = ANY (docs)",
    "requests": "SELECT count(*) FROM requests WHERE EXISTS (SELECT FROM jsonb_array_elements_text(record->'chunks') AS chunk WHERE split_part(chunk, '#', 1) = %s)",
    "removed": "SELECT count(*) FROM removed WHERE id = %s",
}


def left(args):
    """counts what is left of a document in every table: ./shop left DOCUMENT"""
    with connect("worker") as db:
        for name, query in LEFT.items():
            print(f"{name:<15}{db.execute(query, (args.doc,)).fetchone()[0]:>4}")


def signals(args):
    """numbers from the table requests that need no labels"""
    with connect("worker") as db:
        records = [record for (record,) in db.execute("SELECT record FROM requests ORDER BY id")]
    if not records:
        raise SystemExit("no requests yet")
    for name, value in monitor.signals(records).items():
        print(f"{name:<18}{value if isinstance(value, int) else round(value, 4)}")


def token(args):
    """prints a token for one person"""
    print(make_token(args.user))


def facts(args):
    """loads the graph, or walks over it: ./shop graph   ./shop graph --walk "Adex Mobile Parts" --user tunde"""
    if not args.walk:
        with connect("worker") as db:
            print("{} facts, {} things, {} links".format(*graph.load(db)))
        return
    people = {name: {"name": name, "branch": branch, "role": role} for name, branch, role in USERS}
    with psycopg.connect(url("app"), autocommit=True) as db, acting_for(db, people[args.user]):
        for steps_away, kind, name in graph.walk(db, args.walk, args.steps):
            print(f"{steps_away}  {kind:<9} {name}")


def trace(args):
    """plays a saved search loop with real searches: ./shop trace two-facts   (compare, nothing, one-search)"""
    user, question, model = loop.saved(args.name)
    args.user, args.as_of = user, None

    def find(query):
        args.question = query
        return call(args, "/search", limit=3)["results"]

    answer, made = loop.run_loop(question, model, find, args.budget)
    print(f"{user}: {question}")
    for number, one in enumerate(made, start=1):
        print(f"search {number}: {one['query']}")
        for id in one["found"]:
            print(f"    {'new ' if id in one['new'] else 'seen'} {id}")
    print(f"answer: {answer or 'none, the budget is spent'}")
    print(f"{len(made)} searches, about {sum(one['tokens'] for one in made)} tokens of passages")


def move(args):
    """moves to the second embedding model: ./shop migrate add | fill | status | shadow | switch | back | drop"""
    if args.step == "add":
        with connect("owner") as owner:
            print(f"column {migrate.NEW}: vector({migrate.add(owner)})")
    if args.step == "fill":
        done = 0
        while args.batches is None or done < args.batches:
            with connect("worker") as db:      # one transaction for each batch, so nothing is lost when it stops
                count = migrate.fill(db, args.batch)
            if not count:
                break
            done += 1
            print(f"batch {done}: {count} rows")
    if args.step == "shadow":
        with connect("worker") as worker, psycopg.connect(url("app"), autocommit=True) as app:
            if migrate.left(worker):
                raise SystemExit(f"{migrate.left(worker)} rows are not filled yet")
            for column in columns(worker):
                row = scorecard.means(scorecard.run(app, worker, read_settings(worker) | {"column": column}))
                print(f"{column:<15} recall@5 {row['recall@5']:.3f}  recall@20 {row['recall@20']:.3f}  mrr {row['mrr']:.3f}")
    if args.step in ("switch", "back"):
        with connect("worker") as db:
            print(f"the service reads {migrate.switch(db, migrate.NEW if args.step == 'switch' else migrate.OLD)}")
    if args.step == "drop":
        with connect("owner") as owner:
            migrate.drop(owner, migrate.OLD)
        print(f"column {migrate.OLD} is gone")
    if args.step in ("add", "fill", "status"):
        with connect("worker") as db:
            print(f"filled: {db.execute(f'SELECT count({migrate.NEW}) FROM chunks').fetchone()[0]}, left: {migrate.left(db)}, the service reads {read_settings(db)['column']}")


def big(args):
    """loads 100,000 vectors for module 7, or measures an index on them: ./shop many   ./shop many --recall 40"""
    with psycopg.connect(url("owner"), autocommit=True) as owner:
        if args.recall is None:
            print(f"{many.load(owner)} rows")
            return
        hits, times = 0, []
        with owner.transaction():
            owner.execute("SELECT set_config('hnsw.ef_search', '40', true) FROM (SELECT '[1]'::vector) AS loaded")
            plan = str(owner.execute("EXPLAIN SELECT id FROM many ORDER BY embedding <=> %s::vector LIMIT 10", (many.as_text(next(iter(many.queries()))),)).fetchall())
        if "Index Scan" not in plan:
            print("no index is used: every query below is an exact search")
        for query in many.queries():
            text = many.as_text(query)
            with owner.transaction():
                owner.execute("SET LOCAL enable_indexscan = off")
                exact = {id for (id,) in owner.execute("SELECT id FROM many ORDER BY embedding <=> %s::vector LIMIT 10", (text,))}
            with owner.transaction():
                owner.execute("SELECT set_config('hnsw.ef_search', %s, true)", (str(args.recall),))
                start = time.perf_counter()
                near = {id for (id,) in owner.execute("SELECT id FROM many ORDER BY embedding <=> %s::vector LIMIT 10", (text,))}
                times.append((time.perf_counter() - start) * 1000)
            hits += len(exact & near)
        print(f"ef_search {args.recall}: recall@10 {hits / (10 * len(times)):.3f}, p50 {monitor.percentile(times, 50):.1f} ms, p95 {monitor.percentile(times, 95):.1f} ms")


def main():
    parser = argparse.ArgumentParser(prog="./shop")
    commands = parser.add_subparsers(required=True, metavar="command")

    def command(name, run, *options):
        one = commands.add_parser(name, help=run.__doc__.strip(), description=run.__doc__.strip())
        for names, more in options:
            one.add_argument(*names.split(), **more)
        one.set_defaults(run=run)

    user = ("user", {"help": "bola, tunde, kemi, amaka, musa, ngozi, yinka, sade or femi"})
    question = ("question", {})
    day = ("--as-of", {"help": "a day like 2025-06-01"})
    command("reset", reset, ("stage", {"type": int}), ("--pdf", {"choices": ALLOWED["pdf"]}), ("--text", {"choices": ALLOWED["text"]}))
    command("status", status)
    command("steps", steps, ("doc", {"nargs": "?"}), ("--held", {"action": "store_true"}), ("--warnings", {"action": "store_true"}))
    command("show", show, ("doc", {}), ("--pdf", {"choices": ALLOWED["pdf"], "default": "plain"}))
    command("set", setting, ("name", {}), ("value", {}))
    command("search", search, user, question, day, ("--limit", {"type": int, "default": 5}), ("--kind", {}), ("--more", {"action": "append", "default": []}), ("--graph", {"action": "store_true"}), ("--text", {"action": "store_true"}))
    command("ask", ask, user, question, day)
    command("scorecard", card, ("--queries", {"choices": ALLOWED["queries"]}), ("--kinds", {"action": "store_true"}), ("--each", {"action": "store_true"}), ("--json", {"action": "store_true"}))
    command("check", check)
    command("feed", feed, ("day", {"type": int, "choices": range(1, 6)}))
    command("delete", delete, user, ("doc", {}))
    command("left", left, ("doc", {}))
    command("signals", signals)
    command("token", token, user)
    command("graph", facts, ("--walk", {"metavar": "NAME"}), ("--user", {"default": "tunde"}), ("--steps", {"type": int, "default": 2}))
    command("trace", trace, ("name", {}), ("--budget", {"type": int, "default": loop.BUDGET}))
    command("migrate", move, ("step", {"choices": ["add", "fill", "status", "shadow", "switch", "back", "drop"]}), ("--batch", {"type": int, "default": 200}), ("--batches", {"type": int}))
    command("many", big, ("--recall", {"type": int, "metavar": "EF_SEARCH"}))
    args = parser.parse_args()
    args.run(args)


if __name__ == "__main__":
    main()
