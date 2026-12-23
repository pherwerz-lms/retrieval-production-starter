"""The key of a saved answer. Everything that can change the answer is in it, above all who is asking."""

import hashlib
import json

from .answer import PROMPT_VERSION


def cache_key(question, user, settings, index_version):
    parts = [" ".join(question.lower().split()), user["branch"], user["role"], settings["text"], settings["words"], settings["column"], settings["current"], PROMPT_VERSION, str(index_version)]
    return hashlib.sha256(json.dumps(parts, ensure_ascii=False).encode("utf-8")).hexdigest()[:32]
