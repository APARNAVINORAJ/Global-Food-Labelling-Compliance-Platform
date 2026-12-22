"""
Grounded answer generation.

Two rules, both carried over unchanged from the phase one pipeline:

1. The prompt does not permit the model to answer from its own knowledge.
   If the retrieved text does not cover the question, it says so.
2. Citations are built from chunk metadata, never taken from the model's
   text. A regulatory reference can only appear if it was actually retrieved.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from app.schemas.integration import Citation

from .citations import dedupe, to_citation
from .llm import LLM
from .types import Hit

NOT_COVERED = "NOT_COVERED"

PROMPT = """You are a food regulatory compliance assistant.

Answer the question using ONLY the regulatory excerpts provided below. Do not \
use any knowledge of food regulation that is not present in these excerpts.

Treat adjacent excerpts as continuous source material. Tables may be split \
across excerpts: preserve the relationship between headings, columns, rows and \
continuations. For questions asking what or which items apply, include every \
item supported by the excerpts. Distinguish the main rule from its scope, \
conditions and exceptions. Do not rely on an excerpt that merely mentions the \
topic when another excerpt directly states the applicable requirement.

If the excerpts do not contain enough information to answer, reply with exactly \
this and nothing else:
{not_covered}

Do not include regulation numbers, Standard numbers or clause numbers in your \
answer. References are attached separately from the source document.

After your answer, end your reply with a final line in exactly this form, \
listing the excerpt numbers you actually relied on:
USED: 1, 3

List only the excerpts whose content you actually drew on. This must be the \
last line of your reply.

REGULATORY EXCERPTS
{context}

QUESTION
{question}

Answer in plain English for a food business. Be specific about any limits, \
conditions or exceptions stated in the excerpts. Keep it under 200 words."""


@dataclass
class Answer:
    answer: str
    citations: list[Citation] = field(default_factory=list)
    insufficient_evidence: bool = False
    model: str = "none"
    input_tokens: int = 0
    output_tokens: int = 0


def build_context(hits: list[Hit]) -> str:
    parts = []
    for i, hit in enumerate(hits, start=1):
        text = " ".join(hit.chunk.text.split())
        provenance = " | ".join(
            value for value in [
                hit.chunk.container,
                hit.chunk.section,
                hit.chunk.section_title,
                (
                    f"pages {hit.chunk.page_start}-{hit.chunk.page_end}"
                    if hit.chunk.page_start is not None and hit.chunk.page_end is not None
                    else None
                ),
            ]
            if value
        )
        heading = f"[Excerpt {i}{' | ' + provenance if provenance else ''}]"
        parts.append(f"{heading}\n{text}")
    return "\n\n".join(parts)


USED_LINE_RE = re.compile(r'^used\s*:\s*(.*?)\.?$', re.IGNORECASE)


def parse_used_excerpts(text: str, n_hits: int) -> tuple[str, set[int] | None]:
    """Split a trailing "USED: 1, 3" line off the model's reply.

    Returns the text with that line removed, and the set of excerpt numbers
    it named (filtered to 1..n_hits). None means the model gave no USED line
    at all, which is different from an empty set (the model said it used
    nothing).
    """
    lines = text.splitlines()

    last_idx = None
    for i in range(len(lines) - 1, -1, -1):
        if lines[i].strip():
            last_idx = i
            break

    if last_idx is None:
        return text, None

    candidate = lines[last_idx].strip(" \t\r\n*_")
    m = USED_LINE_RE.match(candidate)
    if not m:
        return text, None

    numbers = set()
    for tok in re.split(r'[,\s]+', m.group(1).strip()):
        if tok.isdigit():
            n = int(tok)
            if 1 <= n <= n_hits:
                numbers.add(n)

    remaining = lines[:last_idx] + lines[last_idx + 1:]
    return "\n".join(remaining).rstrip(), numbers


def generate(question: str, hits: list[Hit], llm: LLM, jurisdiction: str) -> Answer:
    if not hits:
        return Answer(
            answer="The regulation does not appear to cover this question.",
            citations=[],
            insufficient_evidence=True,
        )

    prompt = PROMPT.format(
        not_covered=NOT_COVERED,
        context=build_context(hits),
        question=question,
    )
    result = llm.complete(prompt)
    text = result.text.strip()

    insufficient = NOT_COVERED in text
    if insufficient:
        text = (
            "The retrieved sections of the regulation do not contain enough "
            "information to answer this question. This does not mean the "
            "regulation is silent on it, only that it was not found here."
        )
        used_hits: list[Hit] = []
    else:
        text, used = parse_used_excerpts(text, len(hits))
        if used is None:
            # The model gave no USED line, so we cannot tell which excerpts
            # it actually drew on. Cite everything retrieved rather than
            # leave the answer with no references at all.
            used_hits = hits
        elif not used:
            # An answer grounded in no excerpt cannot have come from the
            # regulation, so treat it the same as NOT_COVERED.
            insufficient = True
            text = (
                "The retrieved sections of the regulation do not contain enough "
                "information to answer this question. This does not mean the "
                "regulation is silent on it, only that it was not found here."
            )
            used_hits = []
        else:
            used_hits = [h for i, h in enumerate(hits, start=1) if i in used]

    citations = dedupe([
        c for c in (to_citation(h.chunk, h.score, jurisdiction) for h in used_hits)
        if c is not None
    ])

    return Answer(
        answer=text,
        citations=citations,
        insufficient_evidence=insufficient,
        model=result.model,
        input_tokens=result.input_tokens,
        output_tokens=result.output_tokens,
    )
