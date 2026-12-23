"""Takes jobs from the table jobs, one at a time. The method is the one of APIs and services with Python."""

import time

import psycopg

from .database import read_settings, url
from .ingest import put, refresh, remove

LEASE = 60      # seconds: a job that a dead worker left behind is taken up again after this time
MOST = 3        # attempts, then a person must look


def take(db):
    """The next job, marked as running. SKIP LOCKED lets two workers take two different jobs."""
    return db.execute("""
        UPDATE jobs SET status = 'running', attempts = attempts + 1, not_before = now() + make_interval(secs => %s)
        WHERE id = (SELECT id FROM jobs WHERE status IN ('queued', 'running') AND not_before <= now() ORDER BY id LIMIT 1 FOR UPDATE SKIP LOCKED)
        RETURNING id, kind, item, attempts""", (LEASE,)).fetchone()


def work(db, job):
    """Does one job. The change and the word "done" are saved together, or not at all."""
    number, kind, item, attempts = job
    try:
        with db.transaction():
            result = put(db, item, read_settings(db)) if kind == "put" else remove(db, item["id"])
            refresh(db)
            db.execute("UPDATE jobs SET status = 'done', error = NULL, item = jsonb_build_object('id', item->>'id') WHERE id = %s", (number,))
        return result
    except Exception as error:
        status = "failed" if attempts >= MOST else "queued"
        db.execute("UPDATE jobs SET status = %s, error = %s, not_before = now() + make_interval(secs => %s) WHERE id = %s",
                   (status, f"{type(error).__name__}: {error}"[:200], 2 ** attempts, number))
        return status


def main():
    print("worker: ready", flush=True)
    while True:
        try:
            with psycopg.connect(url("worker"), autocommit=True) as db:
                while True:
                    job = take(db)
                    if job:
                        print(f"worker: job {job[0]} {job[1]} {job[2].get('id')}: {work(db, job)}", flush=True)
                    else:
                        time.sleep(0.5)
        except (psycopg.OperationalError, psycopg.errors.UndefinedTable):
            time.sleep(2)      # the database restarts, or ./shop reset is making new tables


if __name__ == "__main__":
    main()
