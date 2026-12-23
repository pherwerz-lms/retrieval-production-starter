"""What /search and /answer do for one person. The API calls it, and so do the tests."""

import json
import time

from .answer import NOT_FOUND, PROMPT_VERSION, answer
from .cache_key import cache_key
from .database import acting_for, read_settings
from .graph import widen
from .monitor import cost, make_record
from .search import search_all


def search_for(db, user, questions, limit=10, as_of=None, kind=None, graph=False):
    """The chunks that this person may read, the best first."""
    settings = read_settings(db)
    with acting_for(db, user):
        # With "asked", nothing but this filter keeps the branches apart. With "token", the database does it.
        branch = user["branch"] if settings["identity"] == "asked" else None
        found = search_all(db, questions, settings, limit=limit, branch=branch, as_of=as_of, kind=kind)
        return widen(db, found, limit=3) if graph else found


def answer_for(db, user, question, as_of=None, number="r-0"):
    """The reply and the record of the request. db is a connection of shop_app."""
    start = time.perf_counter()
    settings = read_settings(db)
    version = int(settings["index_version"])
    key = cache_key(f"{question} {as_of or ''}", user, settings, version)
    with acting_for(db, user):
        row = db.execute("SELECT reply FROM answer_cache WHERE key = %s", (key,)).fetchone()
    if row:
        reply, chunks, times = row[0], [], {"search": 0.0, "answer": 0.0}
    else:
        chunks = search_for(db, user, [question], limit=8, as_of=as_of)
        searched = time.perf_counter()
        reply = answer(question, chunks)
        times = {"search": round((searched - start) * 1000, 1), "answer": round((time.perf_counter() - searched) * 1000, 1)}
        with acting_for(db, user):
            db.execute("INSERT INTO answer_cache (key, branch, role, docs, reply) VALUES (%s, %s, %s, %s, %s) ON CONFLICT (key) DO NOTHING",
                       (key, user["branch"], user["role"], reply["docs"], json.dumps(reply, ensure_ascii=False)))
    times["all"] = round((time.perf_counter() - start) * 1000, 1)
    tokens_in, tokens_out = (0, 0) if row else (reply["tokens_in"], reply["tokens_out"])
    record = make_record(
        request=number, user=user["name"], branch=user["branch"], role=user["role"], question=question,
        chunks=reply["sources"], scores=[chunk["score"] for chunk in chunks],
        versions={"index": version, "embedding": settings["column"], "text": settings["text"], "prompt": PROMPT_VERSION, "model": reply["model"]},
        ms=times, tokens_in=tokens_in, tokens_out=tokens_out, cost_usd=cost(tokens_in, tokens_out),
        refused=reply["answer"] == NOT_FOUND, citations_ok=all(claim["check"] == "ok" for claim in reply["claims"]), cached=bool(row))
    db.execute("INSERT INTO requests (record) VALUES (%s)", (json.dumps(record, ensure_ascii=False),))
    return reply, record


__all__ = ["answer_for", "search_for"]
