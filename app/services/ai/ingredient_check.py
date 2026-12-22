"""
Grounded ingredient list compliance checking.

Follows the structure label_check.py and claims_check.py established:
retrieve separately per item, merge into one numbered excerpt list, make one
generation call over the merged excerpts, then decide each item's final
status in code rather than trusting the model outright.

One important difference: the regulation's rules about a statement of
ingredients are about the statement as a whole (are all ingredients listed,
are they in descending order, and so on), not about any one ingredient. So
the checks here are the six fixed rules below, not one check per ingredient
submitted.

additive_permissions is never judged by the model at all: whether an
additive's use is within its permitted level depends on the additive
schedules, which are not yet parsed in a form this pipeline can query. When
at least one additive is detected, it is always REVIEW_REQUIRED, decided in
code, naming whatever additives were detected. When none are detected there
is nothing unassessed, so the check does not appear at all.

Two more checks depend on optional inputs the ingredient list alone cannot
supply. product_name is needed for percentage_labelling: a characterising
ingredient is one named or implied by the product name, so without it no
characterising ingredient can be identified. allergen_declaration is needed
for allergen_declarations: the declaration is a separate label statement,
not part of the ingredient list, so the list alone cannot show whether one
was made. Neither input is required; when missing, its check is
REVIEW_REQUIRED, decided in code, rather than sent to the model to guess at.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

from app.schemas.integration import Citation, CheckReason, ComplianceStatus

from .answer import parse_used_excerpts
from .citations import dedupe, to_citation
from .llm import LLM
from .types import Hit

DATA_DIR = Path(__file__).parent / "data"

# (check key, display name), in the order they are reported.
CHECKS: list[tuple[str, str]] = [
    ("all_ingredients_listed", "All ingredients listed"),
    ("descending_order", "Descending order by weight"),
    ("compound_ingredients", "Compound ingredients"),
    ("percentage_labelling", "Percentage labelling"),
    ("allergen_declarations", "Allergen declarations"),
    ("additive_permissions", "Additive permissions"),
]

CHECK_KEYS = [key for key, _ in CHECKS]
CHECK_DISPLAY = {key: display for key, display in CHECKS}

# additive_permissions is decided entirely in code (see _additive_permissions_check)
# and never retrieved for or sent to the model.
MODEL_CHECK_KEYS = [key for key in CHECK_KEYS if key != "additive_permissions"]

STATUSES = ("COMPLIANT", "NON_COMPLIANT", "REVIEW_REQUIRED")

# Retrieval query per check, aimed at the clause that states the rule, in the
# regulation's own wording, as label_check.FIELD_QUERIES does.
CHECK_QUERIES: dict[str, str] = {
    "all_ingredients_listed": "requirement to list all ingredients in a statement of ingredients",
    "descending_order": "ingredients listed in descending order of ingoing weight",
    "compound_ingredients": "compound ingredients, declaration of the ingredients of an ingredient",
    "percentage_labelling": "percentage labelling of characterising ingredients, quantitative ingredient declaration",
    "allergen_declarations": "mandatory declaration of substances and foods that must be declared, required form of declaration",
}

PROMPT = """You are a food regulatory compliance assistant checking a product's \
statement of ingredients against the regulation.

Assess the statement of ingredients as a whole against each rule below. Do \
not comment on individual ingredients one by one, only on whether the \
statement as a whole satisfies the rule.

Product name: {product_name}

Ingredient list as submitted:
{raw_list}

Ingredient list normalised (E numbers and INS codes resolved to the name the \
regulation uses, spelling normalised):
{normalized_list}

Allergen declaration as submitted (a separate label statement from the \
ingredient list):
{allergen_declaration}

Judge each check below using ONLY the regulatory excerpts provided. Do not use \
any knowledge of food regulation that is not present in these excerpts.

Do not include regulation numbers, Standard numbers, Schedule numbers or clause \
numbers in your messages or recommendations. References are attached separately \
from the source document.

Choose a status for each check:
- COMPLIANT: the statement of ingredients satisfies the rule described in the \
excerpts.
- REVIEW_REQUIRED: the excerpts do not say enough to judge this rule, or the \
excerpts do not cover it at all.
- NON_COMPLIANT: the statement of ingredients clearly does not satisfy the \
rule described in the excerpts.

Never mark a check COMPLIANT unless the excerpts actually support it. Failing \
to find a relevant rule is not evidence of compliance, so use REVIEW_REQUIRED \
instead.

REGULATORY EXCERPTS
{context}

CHECKS TO ASSESS
{checks_block}

Reply with exactly one block per check, in this order, and nothing else:

CHECK: {{check key}}
STATUS: COMPLIANT, REVIEW_REQUIRED or NON_COMPLIANT
MESSAGE: one or two sentences explaining the status
RECOMMENDATION: a brief recommendation, or "none"
USED: the excerpt numbers you relied on for this check, e.g. 1, 3, or "none"

Check keys, in the order to report them: {check_keys}"""


@dataclass
class IngredientCheck:
    item: str
    status: ComplianceStatus
    reason: CheckReason
    message: str
    citations: list[Citation] = field(default_factory=list)
    recommendation: str | None = None


@dataclass
class IngredientsResult:
    overall_status: ComplianceStatus
    summary: str
    checks: list[IngredientCheck]
    model: str
    input_tokens: int
    output_tokens: int


# ---------- parsing and normalisation ----------

def split_ingredients(text: str) -> list[str]:
    """Split a pasted ingredient list into individual ingredients.

    Splits on commas at the top level only: a bracketed group of sub
    ingredients, e.g. "chocolate chips (cocoa mass, sugar, cocoa butter)",
    stays attached to its parent as one item rather than being split apart.
    """
    items = []
    current: list[str] = []
    depth = 0
    for ch in text:
        if ch in "([":
            depth += 1
            current.append(ch)
        elif ch in ")]":
            depth = max(0, depth - 1)
            current.append(ch)
        elif ch == "," and depth == 0:
            items.append("".join(current).strip())
            current = []
        else:
            current.append(ch)
    tail = "".join(current).strip()
    if tail:
        items.append(tail)
    return [item.rstrip(". ").strip() for item in items if item.strip()]


def _load_enumber_map() -> dict[str, str]:
    path = DATA_DIR / "enumber_map.json"
    with open(path, encoding="utf-8") as f:
        raw_map: dict[str, str] = json.load(f)
    # Keyed with whitespace stripped out entirely and upper-cased, so
    # "E202", "e 202" and "E 202" all resolve the same way, and "INS 202",
    # "ins202" and "INS  202" all resolve the same way too.
    return {re.sub(r"\s+", "", key).upper(): name for key, name in raw_map.items()}


ENUMBER_LOOKUP = _load_enumber_map()

# American spelling -> Australian spelling. Matched as a substring so
# derived forms (flavors, coloured, fibrous is left alone deliberately since
# it is not a derived form of fiber) are covered without a word list.
SPELLING_SUBSTITUTIONS: list[tuple[str, str]] = [
    ("sulfur", "sulphur"),
    ("flavor", "flavour"),
    ("fiber", "fibre"),
    ("color", "colour"),
]


def normalize_spelling(text: str) -> str:
    result = text
    for us, au in SPELLING_SUBSTITUTIONS:
        result = re.sub(us, au, result, flags=re.IGNORECASE)
    return result


# Matches a bare E number or INS code, whether the whole ingredient is just
# the code ("E202") or the code is parenthesised after a name written out in
# full ("potassium sorbate (E202)").
CODE_RE = re.compile(r"\b(?:INS\s*\d+[a-z]?|E\d+[a-z]?)\b", re.IGNORECASE)


def resolve_additive(raw: str) -> str | None:
    """The name the regulation uses, if `raw` is or contains an E number or
    INS code, otherwise None."""
    whole = re.sub(r"\s+", "", raw.strip()).upper()
    if whole in ENUMBER_LOOKUP:
        return ENUMBER_LOOKUP[whole]
    for m in CODE_RE.finditer(raw):
        code = re.sub(r"\s+", "", m.group(0)).upper()
        if code in ENUMBER_LOOKUP:
            return ENUMBER_LOOKUP[code]
    return None


def normalize_ingredient(raw: str) -> tuple[str, bool]:
    """Returns (normalised name, is_additive). An ingredient that resolved
    through the E number map is an additive; anything else just gets its
    American spellings swapped for Australian ones."""
    additive_name = resolve_additive(raw)
    if additive_name:
        return additive_name, True
    return normalize_spelling(raw), False


# ---------- retrieval ----------

def _chunk_key(hit: Hit) -> tuple:
    c = hit.chunk
    return (c.container, c.section, c.page_start, c.page_end, c.text)


def retrieve_per_check(
    check_keys: list[str], retriever, jurisdiction: str, k: int = 3
) -> tuple[list[Hit], dict[str, list[int]]]:
    """Retrieve separately for each check, using that check's own query, then
    merge into one deduplicated, numbered excerpt list. Mirrors
    label_check.retrieve_per_field and claims_check.retrieve_per_claim."""
    merged: list[Hit] = []
    index_of: dict[tuple, int] = {}
    check_excerpts: dict[str, list[int]] = {}

    for key in check_keys:
        hits = retriever.search(CHECK_QUERIES[key], jurisdiction=jurisdiction, k=k)
        indices = []
        for hit in hits:
            dedupe_key = _chunk_key(hit)
            idx = index_of.get(dedupe_key)
            if idx is None:
                merged.append(hit)
                idx = len(merged)
                index_of[dedupe_key] = idx
            indices.append(idx)
        check_excerpts[key] = indices

    return merged, check_excerpts


def build_labeled_context(hits: list[Hit], check_excerpts: dict[str, list[int]]) -> str:
    """Same excerpt numbering as answer.py's build_context, with each excerpt
    additionally labelled with the check(s) it was retrieved for."""
    labels_by_index: dict[int, list[str]] = {}
    for key, indices in check_excerpts.items():
        display = CHECK_DISPLAY[key]
        for idx in indices:
            labels_by_index.setdefault(idx, []).append(display)

    parts = []
    for i, hit in enumerate(hits, start=1):
        text = " ".join(hit.chunk.text.split())
        labels = labels_by_index.get(i, [])
        suffix = f" (retrieved for: {', '.join(labels)})" if labels else ""
        parts.append(f"[Excerpt {i}]{suffix}\n{text}")
    return "\n\n".join(parts)


# Extra instruction appended after a check's name in the checks block, for a
# check where naming it alone was not enough to get the right judgement out
# of the model. percentage_labelling is a rule about the product name, not
# just the ingredient list, and without this the model has been seen to
# retrieve the correct clause and still reason past it.
CHECK_INSTRUCTIONS: dict[str, str] = {
    "percentage_labelling": (
        "First identify any ingredient named or implied by the product "
        "name; that is a characterising ingredient. Then check whether the "
        "ingredient list declares a percentage for it. If such an "
        "ingredient is named or implied but the ingredient list carries no "
        "percentage for it, this check fails."
    ),
}


def build_checks_block(check_keys: list[str]) -> str:
    lines = []
    for key in check_keys:
        line = f"{key} ({CHECK_DISPLAY[key]})"
        instruction = CHECK_INSTRUCTIONS.get(key)
        if instruction:
            line += f": {instruction}"
        lines.append(line)
    return "\n".join(lines)


# ---------- model reply parsing ----------

CHECK_BLOCK_RE = re.compile(r'^CHECK:\s*(\S+)\s*$', re.IGNORECASE | re.MULTILINE)
STATUS_RE = re.compile(
    r'^status\s*:\s*(compliant|non_compliant|review_required)\s*$', re.IGNORECASE | re.MULTILINE
)
MESSAGE_RE = re.compile(r'^message\s*:\s*(.*)$', re.IGNORECASE | re.MULTILINE)
RECOMMENDATION_RE = re.compile(r'^recommendation\s*:\s*(.*)$', re.IGNORECASE | re.MULTILINE)


def split_check_blocks(text: str) -> dict[str, str]:
    """Split the model's reply into one text block per check key, keyed by
    the (lowercased) check key named on each "CHECK: <key>" line."""
    matches = list(CHECK_BLOCK_RE.finditer(text))
    blocks: dict[str, str] = {}
    for i, m in enumerate(matches):
        key = m.group(1).strip().lower()
        start = m.end()
        end = matches[i + 1].start() if i + 1 < len(matches) else len(text)
        blocks[key] = text[start:end].strip()
    return blocks


def parse_block(block: str) -> tuple[str, str, str | None]:
    """Parse STATUS/MESSAGE/RECOMMENDATION out of a check block (the USED
    line, if any, has already been stripped off by parse_used_excerpts)."""
    m = STATUS_RE.search(block)
    status = m.group(1).upper() if m else "REVIEW_REQUIRED"

    m = MESSAGE_RE.search(block)
    message = m.group(1).strip() if m else "The model did not return a message for this check."

    m = RECOMMENDATION_RE.search(block)
    recommendation = m.group(1).strip() if m else None
    if recommendation and recommendation.lower() in ("none", "n/a", "-"):
        recommendation = None

    return status, message, recommendation


def build_summary(checks: list[IngredientCheck]) -> str:
    n_fail = sum(1 for c in checks if c.status == "NON_COMPLIANT")
    n_warn = sum(1 for c in checks if c.status == "REVIEW_REQUIRED")
    n = len(checks)
    if n_fail:
        return f"{n_fail} of {n} checks failed, {n_warn} need review."
    if n_warn:
        return f"{n_warn} of {n} checks need review; none failed outright."
    return f"All {n} checks passed."


def overall_status_of(checks: list[IngredientCheck]) -> ComplianceStatus:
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


def _empty_list_check(key: str) -> IngredientCheck:
    if key == "all_ingredients_listed":
        return IngredientCheck(
            item=CHECK_DISPLAY[key],
            status="NON_COMPLIANT",
            reason="NOT_PROVIDED",
            message="No ingredients were provided.",
            citations=[],
            recommendation="List every ingredient present in the product.",
        )
    return IngredientCheck(
        item=CHECK_DISPLAY[key],
        status="REVIEW_REQUIRED",
        reason="INSUFFICIENT_INPUT",
        message="No ingredients were provided to check this against.",
        citations=[],
    )


def _missing_input_check(key: str, reason: str) -> IngredientCheck:
    return IngredientCheck(
        item=CHECK_DISPLAY[key],
        status="REVIEW_REQUIRED",
        reason="INSUFFICIENT_INPUT",
        message=reason,
        citations=[],
    )


def conditional_unavailable(product_name: str, allergen_declaration: str) -> dict[str, str]:
    """Checks that cannot be judged at all without an optional input, mapped
    to the reason why, decided in code rather than sent to the model."""
    unavailable: dict[str, str] = {}
    if not (product_name or "").strip():
        unavailable["percentage_labelling"] = (
            "The product name is needed to identify characterising "
            "ingredients: one is named or implied by the product name, "
            "which was not provided."
        )
    if not (allergen_declaration or "").strip():
        unavailable["allergen_declarations"] = (
            "The allergen declaration itself is needed to assess this; the "
            "ingredient list alone cannot show whether one was made, and "
            "no declaration was provided."
        )
    return unavailable


def _no_evidence_check(key: str) -> IngredientCheck:
    return IngredientCheck(
        item=CHECK_DISPLAY[key],
        status="REVIEW_REQUIRED",
        reason="NO_EVIDENCE_RETRIEVED",
        message="No regulatory text was retrieved to check this against.",
        citations=[],
    )


def _additive_permissions_check(additives: list[str]) -> IngredientCheck | None:
    """Always REVIEW_REQUIRED, decided in code, when at least one additive
    was detected: whether an additive is used within its permitted level
    depends on the additive schedules, which are not yet parsed in a form
    this pipeline can query, so this can never be COMPLIANT or
    NON_COMPLIANT, only a flag that it still needs manual assessment. With no
    additives detected there is nothing unassessed, so no check is emitted
    at all: this is what lets a fully compliant list reach an overall
    COMPLIANT."""
    if not additives:
        return None
    names = ", ".join(sorted(set(additives)))
    message = (
        f"Detected additive(s): {names}. Their permitted levels are not "
        f"yet assessed, because the additive schedules are not yet "
        f"parsed in a form that supports it."
    )
    return IngredientCheck(
        item=CHECK_DISPLAY["additive_permissions"],
        status="REVIEW_REQUIRED",
        reason="NOT_YET_SUPPORTED",
        message=message,
        citations=[],
        recommendation="Have additive levels checked against the additive schedules manually.",
    )


def check_ingredients(
    ingredient_list: str,
    retriever,
    llm: LLM,
    jurisdiction: str,
    product_name: str = "",
    allergen_declaration: str = "",
    k: int = 3,
) -> IngredientsResult:
    raw_items = split_ingredients(ingredient_list or "")
    normalized = [normalize_ingredient(item) for item in raw_items]
    additives = [name for name, is_additive in normalized if is_additive]

    # percentage_labelling and allergen_declarations each depend on an
    # optional input the ingredient list alone cannot supply. Missing either
    # is decided in code, the same way additive_permissions is: never sent
    # to the model to guess at.
    unavailable = conditional_unavailable(product_name, allergen_declaration)
    model_keys = [key for key in MODEL_CHECK_KEYS if key not in unavailable]
    results: dict[str, IngredientCheck] = {
        key: _missing_input_check(key, reason) for key, reason in unavailable.items()
    }

    def finish(model: str, input_tokens: int, output_tokens: int) -> IngredientsResult:
        additive_check = _additive_permissions_check(additives)
        if additive_check:
            results["additive_permissions"] = additive_check
        checks = [results[key] for key in CHECK_KEYS if key in results]
        return IngredientsResult(
            overall_status=overall_status_of(checks),
            summary=build_summary(checks),
            checks=checks,
            model=model,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
        )

    if not raw_items:
        for key in model_keys:
            results[key] = _empty_list_check(key)
        return finish("none", 0, 0)

    hits, check_excerpts = retrieve_per_check(model_keys, retriever, jurisdiction, k=k)

    if not hits:
        for key in model_keys:
            results[key] = _no_evidence_check(key)
        return finish("none", 0, 0)

    prompt = PROMPT.format(
        product_name=product_name.strip() or "(not provided)",
        raw_list="; ".join(raw_items),
        normalized_list="; ".join(name for name, _ in normalized),
        allergen_declaration=allergen_declaration.strip() or "(not provided)",
        context=build_labeled_context(hits, check_excerpts),
        checks_block=build_checks_block(model_keys),
        check_keys=", ".join(model_keys),
    )
    result = llm.complete(prompt)
    blocks = split_check_blocks(result.text)

    for key in model_keys:
        if not check_excerpts.get(key):
            results[key] = _no_evidence_check(key)
            continue

        block = blocks.get(key, "")
        if not block:
            results[key] = IngredientCheck(
                item=CHECK_DISPLAY[key],
                status="REVIEW_REQUIRED",
                reason="NO_EVIDENCE_RETRIEVED",
                message="The model did not return a result for this check.",
                citations=[],
            )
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

        results[key] = IngredientCheck(
            item=CHECK_DISPLAY[key],
            status=status,
            reason=_reason_for(status),
            message=message,
            citations=citations,
            recommendation=recommendation,
        )

    return finish(result.model, result.input_tokens, result.output_tokens)
