"""One record for each request, and what a list of records tells you."""

from .answer import NOT_FOUND

NEEDED = ("request", "user", "branch", "role", "question", "chunks", "scores", "versions", "ms", "tokens_in", "tokens_out", "cost_usd", "refused", "citations_ok", "cached")
# US dollars for a million tokens: a small model, as in settings.py of AI engineering 2.
PRICE_IN, PRICE_OUT = 0.10, 0.50


def cost(tokens_in, tokens_out):
    return round((tokens_in * PRICE_IN + tokens_out * PRICE_OUT) / 1e6, 6)


def make_record(**fields):
    """Refuses a record that has a gap: a gap is noticed on the day you need the number."""
    missing = [name for name in NEEDED if fields.get(name) is None]
    if missing:
        raise ValueError(f"the record has no {', '.join(missing)}")
    return {name: fields[name] for name in NEEDED}


def percentile(values, p):
    """The smallest value that at least p percent of the values do not exceed."""
    ordered = sorted(values)
    return ordered[max(-(-len(ordered) * p // 100), 1) - 1]


def signals(records):
    """Numbers that need no labels."""
    count = len(records)
    top = [record["scores"][0] for record in records if record["scores"]]
    return {
        "requests": count,
        "no result": sum(not record["chunks"] for record in records) / count,
        "refused": sum(record["refused"] for record in records) / count,
        "bad citations": sum(not record["citations_ok"] for record in records) / count,
        "median top score": percentile(top, 50) if top else 0.0,
    }


__all__ = ["NOT_FOUND", "cost", "make_record", "percentile", "signals"]
