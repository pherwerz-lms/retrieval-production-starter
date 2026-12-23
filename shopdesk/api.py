"""The service. Questions come in as POST, so that they do not stand in addresses and access logs."""

import json
import uuid
from contextlib import asynccontextmanager
from datetime import date
from typing import Annotated

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.responses import JSONResponse
from psycopg_pool import ConnectionPool
from pydantic import BaseModel, Field

from .database import read_settings, url
from .embed import NoVector
from .identity import find_user, read_token
from .service import answer_for, search_for

pool = ConnectionPool(url("app"), min_size=1, max_size=5, open=False, kwargs={"autocommit": True})


@asynccontextmanager
async def lifespan(app):
    pool.open()
    yield
    pool.close()


app = FastAPI(title="shopdesk", lifespan=lifespan)


class Question(BaseModel):
    question: str = Field(min_length=1, max_length=500)
    branch: str | None = None           # only read while the setting identity is "asked"
    limit: int = Field(default=5, ge=1, le=20)
    as_of: date | None = None
    kind: str | None = None
    more: list[str] = Field(default=[], max_length=4)      # other wordings of the same question
    graph: bool = False


class Document(BaseModel):
    kind: str
    title: str
    readers: list[str]
    changed: date
    rev: int
    text: str
    series: str | None = None
    valid_from: date | None = None
    valid_to: date | None = None


def database():
    with pool.connection() as connection:
        yield connection


Database = Annotated[object, Depends(database)]


def who(db: Database, authorization: Annotated[str | None, Header()] = None):
    """The person behind the token, or None while the service still believes what it is told."""
    if read_settings(db)["identity"] == "asked":
        return None
    name = read_token((authorization or "").removeprefix("Bearer "))
    user = find_user(db, name) if name else None
    if not user:
        raise HTTPException(401, "a valid token is needed")
    return user


Person = Annotated[dict | None, Depends(who)]


def person(user, asked):
    if user:
        return user
    if not asked.branch:
        raise HTTPException(422, "say which branch")
    return {"name": "unknown", "branch": asked.branch, "role": "unknown"}


@app.exception_handler(NoVector)
def no_vector(request: Request, error: NoVector):
    return JSONResponse({"detail": str(error)}, status_code=503)


@app.get("/health")
def health(db: Database):
    if not db.execute("SELECT to_regclass('settings')").fetchone()[0]:
        return {"status": "empty: run ./shop reset 1"}
    settings = read_settings(db)
    return {"status": "ok", "stage": int(settings["stage"]), "documents": int(settings["documents"]), "chunks": int(settings["chunks"]), "index_version": int(settings["index_version"])}


@app.post("/search")
def search(asked: Question, db: Database, user: Person):
    found = search_for(db, person(user, asked), [asked.question, *asked.more], asked.limit, asked.as_of, asked.kind, asked.graph)
    return {"count": len(found), "results": found}


@app.post("/answer")
def answer(asked: Question, db: Database, user: Person):
    number = uuid.uuid4().hex[:12]
    reply, record = answer_for(db, person(user, asked), asked.question, asked.as_of, number)
    return {"request": number, "answer": reply["answer"], "claims": reply["claims"], "cached": record["cached"], "ms": record["ms"], "cost_usd": record["cost_usd"]}


def manager(user, id):
    if not user or user["role"] != "manager" or not id.startswith(f"{user['branch']}-"):
        raise HTTPException(403, "only the manager of the branch changes its documents")


def queue(db, kind, item):
    return {"job": db.execute("INSERT INTO jobs (kind, item) VALUES (%s, %s) RETURNING id", (kind, json.dumps(item, ensure_ascii=False, default=str))).fetchone()[0]}


@app.put("/documents/{id}", status_code=202)
def put_document(id: str, document: Document, db: Database, user: Person):
    manager(user, id)
    return queue(db, "put", {"id": id, "branch": user["branch"], **document.model_dump()})


@app.delete("/documents/{id}", status_code=202)
def delete_document(id: str, db: Database, user: Person):
    manager(user, id)
    return queue(db, "delete", {"id": id})


@app.get("/jobs/{number}")
def job(number: int, db: Database, user: Person):
    row = db.execute("SELECT id, kind, status, attempts, error FROM jobs WHERE id = %s", (number,)).fetchone()
    if not row:
        raise HTTPException(404, "no such job")
    return dict(zip(("job", "kind", "status", "attempts", "error"), row))
