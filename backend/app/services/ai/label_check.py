"""
Grounded, per-field label compliance checking.

Mirrors answer.py's two rules, applied field by field instead of to one
prose answer:

1. The prompt does not permit the model to judge a field from its own
   knowledge of food regulation. If the retrieved text does not cover a
   field, that field is REVIEW_REQUIRED, never COMPLIANT.
2. Citations are built from chunk metadata, never taken from the model's
   text, and only from the excerpts a field's USED line actually names.

A field submitted empty is always NON_COMPLIANT, decided locally, never left
to the model's judgement.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from app.schemas.integration import Citation, CheckReason, ComplianceStatus

from .answer import parse_used_excerpts
from .citations import dedupe, to_citation
from .llm import LLM
from .types import Hit

# (field key, display name), in the order they must be checked and reported.
FIELDS: list[tuple[str, str]] = [
    ("product_name", "Product name"),
    ("business_name_address", "Business name and address"),
    ("ingredient_list", "Ingredient list"),
    ("allergen_declaration", "Allergen declaration"),
    ("nutrition_information", "Nutrition information"),
    ("country_of_origin", "Country of origin"),
    ("storage_instructions", "Storage instructions"),
    ("net_weight_volume", "Net weight or volume"),
    ("date_marking", "Date marking"),
    ("lot_identification", "Lot identification"),
]

FIELD_KEYS = [key for key, _ in FIELDS]

STATUSES = ("COMPLIANT", "NON_COMPLIANT", "REVIEW_REQUIRED")

# Retrieval query per field, in the regulation's own wording rather than the
# user's. A single query built from submitted values tends to be dominated by
# whatever product the label is for (e.g. "honey") and returns passages about
# that product rather than about labelling requirements, so each field is
# retrieved separately with a query aimed at the clause that governs it.
# Kept as data, not buried in a function, so it can be tuned without touching
# retrieval or prompt logic.
FIELD_QUERIES: dict[str, str] = {
    "product_name": "name of the food, prescribed name, identification of food for sale",
    "business_name_address": "name and address of the supplier",
    "ingredient_list": "statement of ingredients, requirement to list all ingredients",
    "allergen_declaration": "mandatory declarations of certain foods, required name",
    "nutrition_information": "nutrition information panel, what must be on a nutrition information panel",
    "country_of_origin": "country of origin labelling",
    "storage_instructions": "directions for use and statement of storage conditions",
    "net_weight_volume": "measurement marking, net weight",
    "date_marking": "food for sale must be date marked, best before, use by",
    "lot_identification": "lot identification",
}

PROMPT = """You are a food regulatory compliance assistant checking a food label \
against the regulation, field by field.

Judge each field below using ONLY the regulatory excerpts provided. Do not use \
any knowledge of food regulation that is not present in these excerpts.

Do not include regulation numbers, Standard numbers, Schedule numbers or clause \
numbers in your messages or recommendations. References are attached separately \
from the source document.

Choose a status for each field:
- COMPLIANT: the submitted value satisfies what the excerpts require.
- REVIEW_REQUIRED: the excerpts do not say enough to judge this field, or the \
excerpts do not cover it at all.
- NON_COMPLIANT: the submitted value clearly does not satisfy what the excerpts \
require.

Never mark a field COMPLIANT unless the excerpts actually support it. Failing \
to find a relevant rule is not evidence of compliance, so use REVIEW_REQUIRED \
instead.

REGULATORY EXCERPTS
{context}

LABEL FIELDS SUBMITTED
{fields_block}

Reply with exactly one block per field, in this order, and nothing else:

FIELD: {{field key}}
STATUS: COMPLIANT, REVIEW_REQUIRED or NON_COMPLIANT
MESSAGE: one or two sentences explaining the status
RECOMMENDATION: a brief recommendation, or "none"
USED: the excerpt numbers you relied on for this field, e.g. 1, 3, or "none"

Field keys, in the order to report them: {field_keys}"""


@dataclass
class FieldCheck:
    item: str
    status: ComplianceStatus
    reason: CheckReason
    message: str
    citations: list[Citation] = field(default_factory=list)
    recommendation: str | None = None


@dataclass
class LabelResult:
    overall_status: ComplianceStatus
    summary: str
    checks: list[FieldCheck]
    model: str
    input_tokens: int
    output_tokens: int


def _chunk_key(hit: Hit) -> tuple:
    c = hit.chunk
    return (c.container, c.section, c.page_start, c.page_end, c.text)


def retrieve_per_field(
    fields: dict[str, str], retriever, jurisdiction: str, k: int = 3
) -> tuple[list[Hit], dict[str, list[int]]]:
    """Retrieve separately for each submitted field, using that field's own
    query, then merge into one deduplicated, numbered excerpt list.

    Fields submitted empty are skipped, since they are already decided as
    NON_COMPLIANT without needing any evidence. Returns the merged hits
    alongside a map from field key to the (1-based) excerpt numbers retrieved
    for it, so a field whose own query returned nothing can be told apart
    from one that merely shares excerpts retrieved for another field.
    """
    merged: list[Hit] = []
    index_of: dict[tuple, int] = {}
    field_excerpts: dict[str, list[int]] = {}

    for key, _ in FIELDS:
        value = (fields.get(key) or "").strip()
        if not value:
            continue

        hits = retriever.search(FIELD_QUERIES[key], jurisdiction=jurisdiction, k=k)
        indices = []
        for hit in hits:
            dedupe_key = _chunk_key(hit)
            idx = index_of.get(dedupe_key)
            if idx is None:
                merged.append(hit)
                idx = len(merged)
                index_of[dedupe_key] = idx
            indices.append(idx)
        field_excerpts[key] = indices

    return merged, field_excerpts


def build_labeled_context(hits: list[Hit], field_excerpts: dict[str, list[int]]) -> str:
    """Same excerpt numbering as answer.py's build_context, with each excerpt
    additionally labelled with the field(s) it was retrieved for, to help the
    model attribute excerpts to the right field in its USED lines."""
    labels_by_index: dict[int, list[str]] = {}
    for key, indices in field_excerpts.items():
        display = dict(FIELDS)[key]
        for idx in indices:
            labels_by_index.setdefault(idx, []).append(display)

    parts = []
    for i, hit in enumerate(hits, start=1):
        text = " ".join(hit.chunk.text.split())
        labels = labels_by_index.get(i, [])
        suffix = f" (retrieved for: {', '.join(labels)})" if labels else ""
        parts.append(f"[Excerpt {i}]{suffix}\n{text}")
    return "\n\n".join(parts)


def build_fields_block(fields: dict[str, str]) -> str:
    lines = []
    for key, display in FIELDS:
        value = (fields.get(key) or "").strip()
        lines.append(f"{key} ({display}): {value or '(not provided)'}")
    return "\n".join(lines)


FIELD_BLOCK_RE = re.compile(r'^FIELD:\s*(\S+)\s*$', re.IGNORECASE | re.MULTILINE)
STATUS_RE = re.compile(
    r'^status\s*:\s*(compliant|non_compliant|review_required)\s*$', re.IGNORECASE | re.MULTILINE
)
MESSAGE_RE = re.compile(r'^message\s*:\s*(.*)$', re.IGNORECASE | re.MULTILINE)
RECOMMENDATION_RE = re.compile(r'^recommendation\s*:\s*(.*)$', re.IGNORECASE | re.MULTILINE)


def split_field_blocks(text: str) -> dict[str, str]:
    """Split the model's reply into one text block per field key, keyed by
    the (lowercased) field key named on each "FIELD: <key>" line."""
    matches = list(FIELD_BLOCK_RE.finditer(text))
    blocks: dict[str, str] = {}
    for i, m in enumerate(matches):
        key = m.group(1).strip().lower()
        start = m.end()
        end = matches[i + 1].start() if i + 1 < len(matches) else len(text)
        blocks[key] = text[start:end].strip()
    return blocks


def parse_block(block: str) -> tuple[str, str, str | None]:
    """Parse STATUS/MESSAGE/RECOMMENDATION out of a field block (the USED
    line, if any, has already been stripped off by parse_used_excerpts)."""
    m = STATUS_RE.search(block)
    status = m.group(1).upper() if m else "REVIEW_REQUIRED"

    m = MESSAGE_RE.search(block)
    message = m.group(1).strip() if m else "The model did not return a message for this field."

    m = RECOMMENDATION_RE.search(block)
    recommendation = m.group(1).strip() if m else None
    if recommendation and recommendation.lower() in ("none", "n/a", "-"):
        recommendation = None

    return status, message, recommendation


def build_summary(checks: list[FieldCheck]) -> str:
    n_fail = sum(1 for c in checks if c.status == "NON_COMPLIANT")
    n_warn = sum(1 for c in checks if c.status == "REVIEW_REQUIRED")
    n = len(checks)
    if n_fail:
        return f"{n_fail} of {n} fields failed, {n_warn} need review."
    if n_warn:
        return f"{n_warn} of {n} fields need review; none failed outright."
    return f"All {n} fields passed."


def overall_status_of(checks: list[FieldCheck]) -> ComplianceStatus:
    if any(c.status == "NON_COMPLIANT" for c in checks):
        return "NON_COMPLIANT"
    if any(c.status == "REVIEW_REQUIRED" for c in checks):
        return "REVIEW_REQUIRED"
    return "COMPLIANT"


def check_label(
    fields: dict[str, str],
    retriever,
    llm: LLM,
    jurisdiction: str,
    k: int = 3,
) -> LabelResult:
    hits, field_excerpts = retrieve_per_field(fields, retriever, jurisdiction, k=k)

    if not hits:
        checks = [_empty_index_check(display, fields.get(key)) for key, display in FIELDS]
        return LabelResult(
            overall_status=overall_status_of(checks),
            summary=build_summary(checks),
            checks=checks,
            model="none",
            input_tokens=0,
            output_tokens=0,
        )

    prompt = PROMPT.format(
        context=build_labeled_context(hits, field_excerpts),
        fields_block=build_fields_block(fields),
        field_keys=", ".join(FIELD_KEYS),
    )
    result = llm.complete(prompt)
    blocks = split_field_blocks(result.text)

    checks = []
    for key, display in FIELDS:
        value = (fields.get(key) or "").strip()

        if not value:
            checks.append(FieldCheck(
                item=display,
                status="NON_COMPLIANT",
                reason="NOT_PROVIDED",
                message=f"{display} was not provided.",
                citations=[],
                recommendation=f"Add {display.lower()} to the label.",
            ))
            continue

        if not field_excerpts.get(key):
            # This field's own query returned nothing. Failing to find a
            # relevant rule is not evidence of compliance, and the model
            # should not be trusted to have judged this field against
            # excerpts retrieved for something else, so decide it locally.
            checks.append(FieldCheck(
                item=display,
                status="REVIEW_REQUIRED",
                reason="NO_EVIDENCE_RETRIEVED",
                message="No regulatory text was retrieved to check this field against.",
                citations=[],
            ))
            continue

        block = blocks.get(key, "")
        if not block:
            checks.append(FieldCheck(
                item=display,
                status="REVIEW_REQUIRED",
                reason="NO_EVIDENCE_RETRIEVED",
                message="The model did not return a result for this field.",
                citations=[],
            ))
            continue

        remaining, used = parse_used_excerpts(block, len(hits))
        status, message, recommendation = parse_block(remaining)
        if status not in STATUSES:
            status = "REVIEW_REQUIRED"

        if not used:
            # No excerpt was named as actually used, whether because the
            # model gave no USED line or named none. Either way there is no
            # evidence behind this field, so it cannot stand as COMPLIANT or
            # NON_COMPLIANT.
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

        checks.append(FieldCheck(
            item=display,
            status=status,
            reason=_reason_for(status),
            message=message,
            citations=citations,
            recommendation=recommendation,
        ))

    return LabelResult(
        overall_status=overall_status_of(checks),
        summary=build_summary(checks),
        checks=checks,
        model=result.model,
        input_tokens=result.input_tokens,
        output_tokens=result.output_tokens,
    )


def _reason_for(status: str) -> CheckReason:
    """Reason for a status decided by the model's own judgement (as opposed
    to one of the locally-decided cases above, which each name their reason
    directly). REVIEW_REQUIRED here means the model itself found the
    excerpts insufficient, which is the same "our retrieval didn't surface
    enough" situation as finding no excerpts at all."""
    return {
        "COMPLIANT": "SATISFIED",
        "NON_COMPLIANT": "CONTRADICTED",
        "REVIEW_REQUIRED": "NO_EVIDENCE_RETRIEVED",
    }[status]


def _empty_index_check(display: str, value: str | None) -> FieldCheck:
    value = (value or "").strip()
    if not value:
        return FieldCheck(
            item=display,
            status="NON_COMPLIANT",
            reason="NOT_PROVIDED",
            message=f"{display} was not provided.",
            citations=[],
            recommendation=f"Add {display.lower()} to the label.",
        )
    return FieldCheck(
        item=display,
        status="REVIEW_REQUIRED",
        reason="NO_EVIDENCE_RETRIEVED",
        message="No regulatory text was retrieved to check this field against.",
        citations=[],
    )
