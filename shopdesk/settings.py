"""Everything that can be switched, in one place.

A stage is the service as it stands at the beginning of a module. `./shop reset 5` builds the
service as it is at the beginning of module 5, so every practice starts from the same state.
"""

import os
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DOCS, FEED, DATA, SQL = ROOT / "docs", ROOT / "feed", ROOT / "data", ROOT / "sql"

# The day that the service takes for today. Fixed, so that everyone gets the same results.
TODAY = date.fromisoformat(os.environ.get("SHOP_TODAY", "2026-12-21"))
TOKEN_KEY = os.environ.get("TOKEN_KEY", "only-for-practice-at-least-32-bytes-long")

# pdf:       how PDF files are read: plain (pypdf), layout (pypdf with positions) or docling (saved output)
# text:      what is embedded and searched: plain, title (title and heading first) or context (a written context first)
# words:     any or all: a chunk matches with any word of the question, or only with all of them
# queries:   what is searched for: plain, rewritten, several or made_up (all from data/rewrites.json)
# identity:  asked (the caller names a branch) or token (the caller proves who they are)
# current:   off or on: leave out documents that are not in force on the day asked about
# column:    embedding or embedding_base: the vectors that searches read
# days:      how many days of the change feed have been applied
# index_version, documents and chunks are counted by the service itself
FIRST = {"pdf": "plain", "text": "plain", "words": "any", "queries": "plain", "identity": "asked", "current": "off", "column": "embedding", "days": "0"}
CHANGES = {
    3: {"pdf": "layout"},
    4: {"text": "title", "words": "all"},
    6: {"identity": "token"},
    7: {"current": "on", "days": "5"},
    8: {"column": "embedding_base"},
}
ALLOWED = {
    "pdf": ["plain", "layout", "docling"], "text": ["plain", "title", "context"], "words": ["any", "all"], "queries": ["plain", "rewritten", "several", "made_up"],
    "identity": ["asked", "token"], "current": ["off", "on"], "column": ["embedding", "embedding_base"],
}


def stage(number):
    values = dict(FIRST)
    for module, change in CHANGES.items():
        if module <= number:
            values.update(change)
    return values | {"stage": str(number), "index_version": "0", "documents": "0", "chunks": "0"}
