"""
Grounded, per-claim nutrition claims checking.

Follows the structure label_check.py established: retrieve separately per
item (here, per claim rather than per label field), merge into one numbered
excerpt list, make one generation call over the merged excerpts, then decide
each item's final status in code rather than trusting the model outright.

Two differences from label_check.py:

1. A claim's nutrient has to actually be declared in the submitted nutrition
   panel before the claim can be evaluated at all. A claim cannot be
   supported by a value that is absent, so this is checked locally and never
   left to the model.
2. Some claims cannot be judged from a nutrition panel at all, whatever it
   declares: comparative claims (reduced fat, light) compare against a
   reference food that is not supplied here; gluten free is a matter of
   ingredients and testing, not a nutrition panel line; no added sugar is
   about processing, and a declared sugars value cannot tell added sugar
   apart from sugar naturally present. These are always REVIEW_REQUIRED,
   decided in code, never left to the model.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from app.schemas.integration import Citation, CheckReason, ComplianceStatus

from .answer import parse_used_excerpts
from .citations import dedupe, to_citation
from .llm import LLM
from .types import Hit

# (claim key, display name), in the order they are reported.
CLAIMS: list[tuple[str, str]] = [
    ("low_fat", "Low fat"),
    ("reduced_fat", "Reduced fat"),
    ("fat_free", "Fat free"),
    ("low_sugar", "Low sugar"),
    ("no_added_sugar", "No added sugar"),
    ("good_source_of_protein", "Good source of protein"),
    ("high_in_fibre", "High in fibre"),
    ("low_sodium", "Low sodium"),
    ("gluten_free", "Gluten free"),
    ("light", "Light"),
]

CLAIM_KEYS = [key for key, _ in CLAIMS]
CLAIM_DISPLAY = {key: display for key, display in CLAIMS}

# Claims that cannot be judged from a nutrition panel at all, whatever it
# declares, mapped to what would actually be needed to judge them. Always
# REVIEW_REQUIRED, decided in code: never COMPLIANT (the panel cannot confirm
# them) and never NON_COMPLIANT (the panel cannot rule them out either).
NOT_ASSESSABLE_FROM_PANEL: dict[str, str] = {
    "reduced_fat": "a reference food to compare against",
    "light": "a reference food to compare against",
    "gluten_free": "the ingredient list and gluten testing",
    "no_added_sugar": "the ingredient list and processing information",
}

STATUSES = ("COMPLIANT", "NON_COMPLIANT", "REVIEW_REQUIRED")

# Retrieval query per claim, aimed at the clause that sets the numeric
# threshold for that claim (the conditions for nutrition content claims),
# rather than at the user's wording for the claim itself.
CLAIM_QUERIES: dict[str, str] = {
    "low_fat": "conditions for nutrition content claims about low fat",
    "reduced_fat": "conditions for comparative claims about reduced fat, reference food",
    "fat_free": "conditions for nutrition content claims about fat free",
    "low_sugar": "conditions for nutrition content claims about low sugar",
    "no_added_sugar": "conditions for claims about no added sugar",
    "good_source_of_protein": "conditions for nutrition content claims about good source of protein",
    "high_in_fibre": "conditions for nutrition content claims about high in fibre, dietary fibre",
    "low_sodium": "conditions for nutrition content claims about low sodium, low salt",
    "gluten_free": "conditions for gluten free claims",
    "light": "conditions for comparative claims about light or lite, reference food",
}

# The nutrient each claim depends on, and the keyword(s) used to detect
# whether it is declared in the free-text nutrition panel supplied. Claims in
# NOT_ASSESSABLE_FROM_PANEL are not covered here: no declared value, present
# or absent, changes their outcome.
CLAIM_NUTRIENT_KEYWORDS: dict[str, list[str]] = {
    "low_fat": ["fat"],
    "fat_free": ["fat"],
    "low_sugar": ["sugar"],
    "good_source_of_protein": ["protein"],
    "high_in_fibre": ["fibre", "fiber"],
    "low_sodium": ["sodium", "salt"],
}

CLAIM_NUTRIENT_LABEL: dict[str, str] = {
    "low_fat": "fat",
    "fat_free": "fat",
    "low_sugar": "sugar",
    "good_source_of_protein": "protein",
    "high_in_fibre": "dietary fibre",
    "low_sodium": "sodium",
}

PROMPT = """You are a food regulatory compliance assistant checking nutrition \
content claims on a food label against the regulation.

Product: {product_name} ({product_type})

Declared nutrition information:
{nutrition_info}

Judge each claim below using ONLY the regulatory excerpts provided. Do not use \
any knowledge of food regulation that is not present in these excerpts.

Do not include regulation numbers, Standard numbers, Schedule numbers or clause \
numbers in your messages or recommendations. References are attached separately \
from the source document.

Choose a status for each claim:
- COMPLIANT: the declared nutrition information satisfies the conditions in \
the excerpts for making this claim.
- REVIEW_REQUIRED: the excerpts do not say enough to judge this claim, or the \
excerpts do not cover it at all.
- NON_COMPLIANT: the declared nutrition information clearly does not satisfy \
the conditions in the excerpts.

Never mark a claim COMPLIANT unless the excerpts actually support it. Failing \
to find a relevant rule is not evidence that the claim is valid, so use \
REVIEW_REQUIRED instead.

REGULATORY EXCERPTS
{context}

CLAIMS SUBMITTED
{claims_block}

Reply with exactly one block per claim, in this order, and nothing else:

CLAIM: {{claim key}}
STATUS: COMPLIANT, REVIEW_REQUIRED or NON_COMPLIANT
MESSAGE: one or two sentences explaining the status
RECOMMENDATION: a brief recommendation, or "none"
USED: the excerpt numbers you relied on for this claim, e.g. 1, 3, or "none"

Claim keys, in the order to report them: {claim_keys}"""


@dataclass
class ClaimCheck:
    item: str
    status: ComplianceStatus
    reason: CheckReason
    message: str
    citations: list[Citation] = field(default_factory=list)
    recommendation: str | None = None


@dataclass
class ClaimsResult:
    overall_status: ComplianceStatus
    summary: str
    checks: list[ClaimCheck]
    model: str
    input_tokens: int
    output_tokens: int


def nutrient_declared(nutrition_info: str, key: str) -> bool:
    """Whether the nutrient a claim depends on appears in the submitted
    nutrition panel text at all. Case-insensitive substring match; the panel
    is free text, not a parsed structure, so this is deliberately loose."""
    text = (nutrition_info or "").lower()
    return any(kw in text for kw in CLAIM_NUTRIENT_KEYWORDS[key])


def _chunk_key(hit: Hit) -> tuple:
    c = hit.chunk
    return (c.container, c.section, c.page_start, c.page_end, c.text)


def retrieve_per_claim(
    claims: list[str], retriever, jurisdiction: str, k: int = 3
) -> tuple[list[Hit], dict[str, list[int]]]:
    """Retrieve separately for each submitted claim, using that claim's own
    query, then merge into one deduplicated, numbered excerpt list. Mirrors
    label_check.retrieve_per_field."""
    merged: list[Hit] = []
    index_of: dict[tuple, int] = {}
    claim_excerpts: dict[str, list[int]] = {}

    for key in claims:
        hits = retriever.search(CLAIM_QUERIES[key], jurisdiction=jurisdiction, k=k)
        indices = []
        for hit in hits:
            dedupe_key = _chunk_key(hit)
            idx = index_of.get(dedupe_key)
            if idx is None:
                merged.append(hit)
                idx = len(merged)
                index_of[dedupe_key] = idx
            indices.append(idx)
        claim_excerpts[key] = indices

    return merged, claim_excerpts


def build_labeled_context(hits: list[Hit], claim_excerpts: dict[str, list[int]]) -> str:
    """Same excerpt numbering as answer.py's build_context, with each excerpt
    additionally labelled with the claim(s) it was retrieved for."""
    labels_by_index: dict[int, list[str]] = {}
    for key, indices in claim_excerpts.items():
        display = CLAIM_DISPLAY[key]
        for idx in indices:
            labels_by_index.setdefault(idx, []).append(display)

    parts = []
    for i, hit in enumerate(hits, start=1):
        text = " ".join(hit.chunk.text.split())
        labels = labels_by_index.get(i, [])
        suffix = f" (retrieved for: {', '.join(labels)})" if labels else ""
        parts.append(f"[Excerpt {i}]{suffix}\n{text}")
    return "\n\n".join(parts)


def build_claims_block(claims: list[str]) -> str:
    lines = []
    for key in claims:
        lines.append(f"{key} ({CLAIM_DISPLAY[key]})")
    return "\n".join(lines)


CLAIM_BLOCK_RE = re.compile(r'^CLAIM:\s*(\S+)\s*$', re.IGNORECASE | re.MULTILINE)
STATUS_RE = re.compile(
    r'^status\s*:\s*(compliant|non_compliant|review_required)\s*$', re.IGNORECASE | re.MULTILINE
)
MESSAGE_RE = re.compile(r'^message\s*:\s*(.*)$', re.IGNORECASE | re.MULTILINE)
RECOMMENDATION_RE = re.compile(r'^recommendation\s*:\s*(.*)$', re.IGNORECASE | re.MULTILINE)


def split_claim_blocks(text: str) -> dict[str, str]:
    """Split the model's reply into one text block per claim key, keyed by
    the (lowercased) claim key named on each "CLAIM: <key>" line."""
    matches = list(CLAIM_BLOCK_RE.finditer(text))
    blocks: dict[str, str] = {}
    for i, m in enumerate(matches):
        key = m.group(1).strip().lower()
        start = m.end()
        end = matches[i + 1].start() if i + 1 < len(matches) else len(text)
        blocks[key] = text[start:end].strip()
    return blocks


def parse_block(block: str) -> tuple[str, str, str | None]:
    """Parse STATUS/MESSAGE/RECOMMENDATION out of a claim block (the USED
    line, if any, has already been stripped off by parse_used_excerpts)."""
    m = STATUS_RE.search(block)
    status = m.group(1).upper() if m else "REVIEW_REQUIRED"

    m = MESSAGE_RE.search(block)
    message = m.group(1).strip() if m else "The model did not return a message for this claim."

    m = RECOMMENDATION_RE.search(block)
    recommendation = m.group(1).strip() if m else None
    if recommendation and recommendation.lower() in ("none", "n/a", "-"):
        recommendation = None

    return status, message, recommendation


def build_summary(checks: list[ClaimCheck]) -> str:
    if not checks:
        return "No claims were submitted for review."
    n_fail = sum(1 for c in checks if c.status == "NON_COMPLIANT")
    n_warn = sum(1 for c in checks if c.status == "REVIEW_REQUIRED")
    n = len(checks)
    if n_fail:
        return f"{n_fail} of {n} claims failed, {n_warn} need review."
    if n_warn:
        return f"{n_warn} of {n} claims need review; none failed outright."
    return f"All {n} claims passed."


def overall_status_of(checks: list[ClaimCheck]) -> ComplianceStatus:
    if any(c.status == "NON_COMPLIANT" for c in checks):
        return "NON_COMPLIANT"
    if any(c.status == "REVIEW_REQUIRED" for c in checks):
        return "REVIEW_REQUIRED"
    return "COMPLIANT"


def _reason_for(status: str) -> CheckReason:
    return {
        "COMPLIANT": "SATISFIED",
        "NON_COMPLIANT": "CONTRADICTED",
        "REVIEW_REQUIRED": "NO_EVIDENCE_RETRIEVED",
    }[status]


def _undeclared_check(key: str) -> ClaimCheck:
    nutrient = CLAIM_NUTRIENT_LABEL[key]
    return ClaimCheck(
        item=CLAIM_DISPLAY[key],
        status="NON_COMPLIANT",
        reason="NOT_PROVIDED",
        message=f"This claim requires {nutrient} to be declared in the nutrition "
                f"information, but it was not found there.",
        citations=[],
        recommendation=f"Declare {nutrient} in the nutrition information panel, "
                        f"or remove the {CLAIM_DISPLAY[key].lower()} claim.",
    )


def _not_assessable_check(key: str, hits: list[Hit], claim_excerpts: dict[str, list[int]],
                           jurisdiction: str) -> ClaimCheck:
    reason = NOT_ASSESSABLE_FROM_PANEL[key]
    indices = claim_excerpts.get(key, [])
    citations = dedupe([
        c for c in (to_citation(hits[i - 1].chunk, hits[i - 1].score, jurisdiction) for i in indices)
        if c is not None
    ])
    return ClaimCheck(
        item=CLAIM_DISPLAY[key],
        status="REVIEW_REQUIRED",
        reason="INSUFFICIENT_INPUT",
        message=f"The nutrition information panel is not sufficient evidence for "
                f"this claim; {reason} would be needed to verify it.",
        citations=citations,
        recommendation=f"Provide {reason} so this claim can be verified.",
    )


def _no_evidence_check(key: str) -> ClaimCheck:
    return ClaimCheck(
        item=CLAIM_DISPLAY[key],
        status="REVIEW_REQUIRED",
        reason="NO_EVIDENCE_RETRIEVED",
        message="No regulatory text was retrieved to check this claim against.",
        citations=[],
    )


def check_claims(
    product_name: str,
    product_type: str,
    nutrition_info: str,
    claims: list[str],
    retriever,
    llm: LLM,
    jurisdiction: str,
    k: int = 3,
) -> ClaimsResult:
    claims = [key for key in claims if key in CLAIM_DISPLAY]

    if not claims:
        return ClaimsResult(
            overall_status="COMPLIANT",
            summary=build_summary([]),
            checks=[],
            model="none",
            input_tokens=0,
            output_tokens=0,
        )

    hits, claim_excerpts = retrieve_per_claim(claims, retriever, jurisdiction, k=k)

    def local_checks() -> list[ClaimCheck]:
        """Decide every claim without calling the model: a claim not
        assessable from a panel at all, or an undeclared nutrient, is always
        decided in code, and with no hits at all nothing else can be judged
        either."""
        checks = []
        for key in claims:
            if key in NOT_ASSESSABLE_FROM_PANEL:
                checks.append(_not_assessable_check(key, hits, claim_excerpts, jurisdiction))
            elif not nutrient_declared(nutrition_info, key):
                checks.append(_undeclared_check(key))
            else:
                checks.append(_no_evidence_check(key))
        return checks

    if not hits:
        checks = local_checks()
        return ClaimsResult(
            overall_status=overall_status_of(checks),
            summary=build_summary(checks),
            checks=checks,
            model="none",
            input_tokens=0,
            output_tokens=0,
        )

    prompt = PROMPT.format(
        product_name=product_name or "(not provided)",
        product_type=product_type or "(not provided)",
        nutrition_info=nutrition_info.strip() or "(not provided)",
        context=build_labeled_context(hits, claim_excerpts),
        claims_block=build_claims_block(claims),
        claim_keys=", ".join(claims),
    )
    result = llm.complete(prompt)
    blocks = split_claim_blocks(result.text)

    checks = []
    for key in claims:
        if key in NOT_ASSESSABLE_FROM_PANEL:
            checks.append(_not_assessable_check(key, hits, claim_excerpts, jurisdiction))
            continue

        if not nutrient_declared(nutrition_info, key):
            checks.append(_undeclared_check(key))
            continue

        if not claim_excerpts.get(key):
            checks.append(_no_evidence_check(key))
            continue

        block = blocks.get(key, "")
        if not block:
            checks.append(ClaimCheck(
                item=CLAIM_DISPLAY[key],
                status="REVIEW_REQUIRED",
                reason="NO_EVIDENCE_RETRIEVED",
                message="The model did not return a result for this claim.",
                citations=[],
            ))
            continue

        remaining, used = parse_used_excerpts(block, len(hits))
        status, message, recommendation = parse_block(remaining)
        if status not in STATUSES:
            status = "REVIEW_REQUIRED"

        if not used:
            status = "REVIEW_REQUIRED"
            citations: list[Citation] = []
        else:
            citations = dedupe([
                c for c in (
                    to_citation(h.chunk, h.score, jurisdiction)
                    for i, h in enumerate(hits, start=1) if i in used
                )
                if c is not None
            ])

        checks.append(ClaimCheck(
            item=CLAIM_DISPLAY[key],
            status=status,
            reason=_reason_for(status),
            message=message,
            citations=citations,
            recommendation=recommendation,
        ))

    return ClaimsResult(
        overall_status=overall_status_of(checks),
        summary=build_summary(checks),
        checks=checks,
        model=result.model,
        input_tokens=result.input_tokens,
        output_tokens=result.output_tokens,
    )
