"""Text to vectors. The course's texts have saved vectors, so that nobody has to install a model for a practice.

A text that is not saved needs the real model: build the image with MODELS=1, as the project does.
"""

import hashlib
import os
import sqlite3
from functools import cache

import numpy as np

from .settings import DATA

# This model wants the instruction in front of a question, and nothing in front of a document.
QUERY_INSTRUCTION = "Represent this sentence for searching relevant passages: "
MODELS = {
    # column: name, revision, dimensions, file with saved vectors
    "embedding": ("BAAI/bge-small-en-v1.5", "5c38ec7c405ec4b44b94cc5a9bb96e735b38267a", 384, "vectors-small.npz"),
    "embedding_base": ("BAAI/bge-base-en-v1.5", "a5beb1e3e68b9ab74eb54cfd186867f64f240e1a", 768, "vectors-base.npz"),
}


class NoVector(LookupError):
    pass


def key(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


@cache
def saved(column):
    path = DATA / MODELS[column][3]
    if not path.exists():
        return {}
    with np.load(path) as file:
        return dict(zip(file["keys"].tolist(), file["vectors"].astype(np.float32)))


@cache
def model(column):
    try:
        from sentence_transformers import SentenceTransformer
    except ImportError:
        return None
    name, revision, _, _ = MODELS[column]
    return SentenceTransformer(name, revision=revision, device="cpu")


@cache
def own():
    """Vectors that the model has made here before. They lie beside the model, so a second reset is quick."""
    db = sqlite3.connect(os.path.join(os.environ.get("HF_HOME", "."), "vectors.db"), autocommit=True, check_same_thread=False, timeout=30)
    db.execute("CREATE TABLE IF NOT EXISTS vectors (name TEXT PRIMARY KEY, vector BLOB NOT NULL)")
    return db


def embed(texts, column="embedding"):
    """One vector for each text: a saved one if there is one, else from the model."""
    known = saved(column)
    missing = list(dict.fromkeys(text for text in texts if key(text) not in known))
    if missing:
        for text in missing:
            row = own().execute("SELECT vector FROM vectors WHERE name = ?", (f"{column} {key(text)}",)).fetchone()
            if row:
                known[key(text)] = np.frombuffer(row[0], np.float32)
        missing = [text for text in missing if key(text) not in known]
    if missing:
        if model(column) is None:
            raise NoVector(f"no saved vector for {missing[0].removeprefix(QUERY_INSTRUCTION)[:60]!r}, and no model is installed")
        for text, vector in zip(missing, model(column).encode(missing, normalize_embeddings=True, batch_size=32)):
            known[key(text)] = vector
            own().execute("INSERT OR REPLACE INTO vectors VALUES (?, ?)", (f"{column} {key(text)}", vector.astype(np.float32).tobytes()))
    return [known[key(text)] for text in texts]


def embed_question(question, column="embedding"):
    return embed([QUERY_INSTRUCTION + question], column)[0]
