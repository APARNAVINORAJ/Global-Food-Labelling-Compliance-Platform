"""Create complementary retrieval queries without supplying answer evidence."""
from __future__ import annotations

import json
import re

from .llm import LLM

MAX_QUERIES = 4
MAX_QUERY_LENGTH = 240

PROMPT = """You prepare search queries for a regulatory document index.

Return a JSON array containing up to three short search queries that complement
the user's original question. Cover different useful retrieval angles such as
the governing rule, definitions, referenced tables or schedules, conditions,
exceptions, and exhaustive lists when relevant.

Do not answer the question. Do not state facts as evidence. Use only plain JSON
strings, with no markdown or explanation.

USER QUESTION
{question}
"""


def _json_array(text: str) -> list[str]:
    candidate = text.strip()
    fenced = re.search(r"```(?:json)?\s*(\[.*?\])\s*```", candidate, re.DOTALL)
    if fenced:
        candidate = fenced.group(1)
    else:
        start = candidate.find("[")
        end = candidate.rfind("]")
        if start < 0 or end <= start:
            return []
        candidate = candidate[start:end + 1]

    try:
        value = json.loads(candidate)
    except (TypeError, ValueError):
        return []
    if not isinstance(value, list):
        return []
    return [item.strip() for item in value if isinstance(item, str) and item.strip()]


def plan_queries(question: str, llm: LLM) -> list[str]:
    """Keep the original question and safely add model-produced variants."""
    original = question.strip()
    if not original:
        return []

    result = llm.complete(PROMPT.format(question=original))
    planned = [original]
    for query in _json_array(result.text):
        query = " ".join(query.split())[:MAX_QUERY_LENGTH].strip()
        if query and query.casefold() not in {item.casefold() for item in planned}:
            planned.append(query)
        if len(planned) >= MAX_QUERIES:
            break
    return planned
