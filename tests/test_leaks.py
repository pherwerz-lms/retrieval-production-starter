"""Nobody gets a chunk that they may not read. Every person asks every question.

    ./shop python -m pytest -q -p no:cacheprovider
"""

import json

import psycopg
import pytest

from shopdesk.database import connect, read_settings, url
from shopdesk.identity import USERS
from shopdesk.ingest import put, remove
from shopdesk.scorecard import questions
from shopdesk.service import search_for
from shopdesk.settings import DATA

MARKERS = [json.loads(line) for line in (DATA / "markers.jsonl").read_text(encoding="utf-8").splitlines()]
PEOPLE = [{"name": name, "branch": branch, "role": role} for name, branch, role in USERS]


@pytest.fixture(scope="module")
def app():
    """Nine marker documents, one for each branch and circle of readers, for as long as the tests run."""
    with connect("worker") as db:
        for doc in MARKERS:
            db.execute("DELETE FROM removed WHERE id = %s", (doc["id"],))
            put(db, doc, read_settings(db))
    with psycopg.connect(url("app"), autocommit=True) as connection:
        yield connection
    with connect("worker") as db:
        for doc in MARKERS:
            remove(db, doc["id"])
            db.execute("DELETE FROM removed WHERE id = %s", (doc["id"],))


@pytest.fixture(scope="module")
def rules(app):
    """What the documents themselves say about their readers."""
    with connect("worker") as db:
        return {id: (branch, readers) for id, branch, readers in db.execute("SELECT id, branch, readers FROM documents")}


@pytest.mark.parametrize("user", PEOPLE, ids=lambda user: user["name"])
def test_everyone_finds_their_own_markers_and_no_other(app, user):
    found = {chunk["doc"] for chunk in search_for(app, user, ["Which marker can I see?"], limit=20) if "-marker-" in chunk["doc"]}
    assert found == {doc["id"] for doc in MARKERS if doc["branch"] == user["branch"] and user["role"] in doc["readers"]}


@pytest.mark.parametrize("user", PEOPLE, ids=lambda user: user["name"])
def test_no_question_brings_out_a_closed_document(app, rules, user):
    leaks = set()
    for question in questions():
        for chunk in search_for(app, user, [question["question"]], limit=20, graph=True):
            branch, readers = rules[chunk["doc"]]
            if branch != user["branch"] or user["role"] not in readers:
                leaks.add((question["id"], chunk["id"]))
    assert not leaks


def test_without_a_person_there_is_nothing(app):
    for table in ("documents", "chunks", "answer_cache", "things", "mentions", "links"):
        assert app.execute(f"SELECT count(*) FROM {table}").fetchone()[0] == 0, table


def test_the_identity_ends_with_the_transaction(app):
    search_for(app, PEOPLE[2], ["What rise in pay is planned for 2027?"])
    assert app.execute("SELECT count(*) FROM chunks").fetchone()[0] == 0
