"""Is this parse good enough to be indexed? Each check gives a sentence, or nothing."""

import re

TABLES = {"price": 2, "handbook": 1}      # how many tables a document of this kind has
CONFIDENCE = 75                           # below this mean, a person looks at the scan first
ODD = 0.02                                # the largest share of characters that do not belong in English text


def odd_share(text):
    """The share of characters that are neither ordinary text nor signs that the shop uses."""
    odd = re.findall(r"[^\x20-\x7e\n₦–’‘“”°é]", text)
    return len(odd) / len(text) if text else 0.0


def holds(entry, parsed):
    """Reasons to keep a document out of the index until a person has looked."""
    reasons = []
    if len(parsed["text"].replace("#", "").split()) < 5 * parsed["pages"]:
        reasons.append("no text on the page: a scan?")
    if odd_share(parsed["text"]) > ODD:
        reasons.append(f"{odd_share(parsed['text']):.0%} odd characters: a wrong encoding?")
    if parsed["confidence"] is not None and parsed["confidence"] < CONFIDENCE:
        reasons.append(f"OCR confidence {parsed['confidence']}")
    return reasons


def warnings(entry, parsed, chunks):
    """Reasons to look, but not to wait."""
    found = []
    wanted = TABLES.get(entry["kind"], 0)
    if parsed["tables"] < wanted:
        found.append(f"{parsed['tables']} of {wanted} tables found")
    tiny = [chunk["id"] for chunk in chunks if len(chunk["body"].split()) < 5]
    if tiny:
        found.append(f"{len(tiny)} tiny chunks")
    return found
