"""Three ways into the database, for three jobs. The passwords are only for practice."""

import os
from contextlib import contextmanager

import psycopg

HOST = os.environ.get("DB_HOST", "db")
ROLES = {"owner": "shop_owner", "worker": "shop_worker", "app": "shop_app"}


def url(who):
    return f"postgresql://{ROLES[who]}:practice@{HOST}:5432/shop"


def connect(who):
    """owner makes tables, worker writes documents, app answers questions."""
    return psycopg.connect(url(who))


@contextmanager
def acting_for(connection, user):
    """One transaction for one person. The settings end together with the transaction."""
    with connection.transaction():
        connection.execute("SELECT set_config('app.branch', %s, true), set_config('app.role', %s, true)", (user["branch"], user["role"]))
        yield connection


def as_vector(numbers):
    """pgvector reads a vector as text: [0.1,0.2,0.3]"""
    return "[" + ",".join(f"{float(number):.6g}" for number in numbers) + "]"


def read_settings(db):
    return dict(db.execute("SELECT name, value FROM settings").fetchall())


def write_setting(db, name, value):
    db.execute("INSERT INTO settings VALUES (%s, %s) ON CONFLICT (name) DO UPDATE SET value = excluded.value", (name, value))
