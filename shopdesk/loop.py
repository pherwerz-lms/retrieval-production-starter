"""Search as a tool: a model asks for searches, this loop carries them out, and a fixed budget ends it. Module 4.

`./shop trace two-facts` plays the turns that are saved in data/traces.json. The turns were written for the course,
and the searches are real. With your own model, "ask" is a call to its API with TOOL, as in AI engineering 2.
"""

import json

from .chunks import tokens
from .settings import DATA

TOOL = {
    "name": "search",
    "description": "Searches the documents of the shop that this person may read. Returns up to 3 passages. Ask for one thing at a time.",
    "input_schema": {
        "type": "object",
        "properties": {"query": {"type": "string", "description": "A short question or a few words"}},
        "required": ["query"],
        "additionalProperties": False,
    },
}
BUDGET = 4      # searches for one question


def run_loop(question, ask, search, budget=BUDGET):
    """ask(messages) gives the next turn of the model: {"search": query} or {"answer": text}. Returns the answer and the trace."""
    messages, trace, seen = [{"role": "user", "content": question}], [], set()
    while True:
        turn = ask(messages)
        if "answer" in turn:
            return turn["answer"], trace
        if len(trace) == budget:
            return None, trace      # the caller answers from what was found, or says that it was not enough
        found = search(turn["search"])
        new = [chunk["id"] for chunk in found if chunk["id"] not in seen]
        seen.update(new)
        trace.append({"query": turn["search"], "found": [chunk["id"] for chunk in found], "new": new, "tokens": sum(tokens(chunk["body"]) for chunk in found)})
        messages += [{"role": "assistant", "content": turn}, {"role": "user", "content": [chunk["body"] for chunk in found]}]


def saved(name):
    """The user, the question, and a stand-in for the model that plays the saved turns."""
    entry = json.loads((DATA / "traces.json").read_text(encoding="utf-8"))[name]
    turns = iter(entry["turns"])
    return entry["user"], entry["question"], lambda messages: next(turns)
