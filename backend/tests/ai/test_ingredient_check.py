"""Tests for app.services.ai.ingredient_check. Retriever and LLM are fakes."""
from dataclasses import dataclass

from app.services.ai.bedrock import Completion
from app.services.ai.ingredient_check import (
    CHECK_QUERIES,
    MODEL_CHECK_KEYS,
    check_ingredients,
    normalize_ingredient,
    split_ingredients,
)
from app.services.ai.types import Hit, RetrievedChunk


def make_chunk(n: int, standard: str, clause: str) -> RetrievedChunk:
    return RetrievedChunk(
        text=f"Excerpt text number {n}.",
        jurisdiction="FSANZ",
        container=standard,
        section=clause,
        page_start=n,
        page_end=n,
    )


class FakeRetriever:
    """Returns `hits` for any query, except queries in `empty_for_keys`
    (check keys whose CHECK_QUERIES query should come back with nothing)."""

    def __init__(self, hits: list[Hit], empty_for_keys: set[str] | None = None) -> None:
        self._hits = hits
        self._empty_queries = {CHECK_QUERIES[key] for key in (empty_for_keys or set())}

    def search(self, question: str, jurisdiction: str = "FSANZ", k: int = 5) -> list[Hit]:
        if question in self._empty_queries:
            return []
        return self._hits


def make_hits(n: int = 2) -> list[Hit]:
    return [Hit(chunk=make_chunk(i, f"Standard {i}.0.0", f"{i}.0.0-1"), score=0.9) for i in range(1, n + 1)]


@dataclass
class FakeLLM:
    reply_text: str

    def complete(self, prompt: str) -> Completion:
        return Completion(
            text=self.reply_text,
            input_tokens=20,
            output_tokens=10,
            model="fake-model",
        )


def block(key: str, status: str, used: str = "1", message: str = "Looks fine.") -> str:
    return (
        f"CHECK: {key}\n"
        f"STATUS: {status}\n"
        f"MESSAGE: {message}\n"
        f"RECOMMENDATION: none\n"
        f"USED: {used}"
    )


def reply_all_compliant() -> str:
    return "\n\n".join(block(key, "COMPLIANT") for key in MODEL_CHECK_KEYS)


def run(
    ingredient_list: str,
    reply: str,
    retriever=None,
    product_name: str = "Test Product",
    allergen_declaration: str = "Contains milk.",
):
    return check_ingredients(
        ingredient_list,
        retriever or FakeRetriever(make_hits()),
        FakeLLM(reply),
        "FSANZ",
        product_name=product_name,
        allergen_declaration=allergen_declaration,
    )


# ---------- splitting ----------

def test_split_keeps_bracketed_sub_ingredients_with_parent():
    text = "Rolled oats, chocolate chips (cocoa mass, sugar, cocoa butter, soy lecithin), honey"
    items = split_ingredients(text)
    assert items == [
        "Rolled oats",
        "chocolate chips (cocoa mass, sugar, cocoa butter, soy lecithin)",
        "honey",
    ]


def test_split_handles_nested_brackets():
    text = "Thickener (modified starch (E1442), gum), water"
    items = split_ingredients(text)
    assert items == ["Thickener (modified starch (E1442), gum)", "water"]


def test_split_empty_string_gives_no_items():
    assert split_ingredients("") == []
    assert split_ingredients("   ") == []


# ---------- E number / spelling normalisation ----------

def test_e_number_resolves_to_regulation_name_and_flags_additive():
    name, is_additive = normalize_ingredient("E202")
    assert name == "potassium sorbate"
    assert is_additive is True


def test_e_number_resolution_is_case_and_space_insensitive():
    for raw in ["E202", "e202", "E 202", " e 202 "]:
        name, is_additive = normalize_ingredient(raw)
        assert name == "potassium sorbate"
        assert is_additive is True


def test_ins_code_resolves_to_regulation_name():
    name, is_additive = normalize_ingredient("INS 330")
    assert name == "citric acid"
    assert is_additive is True


def test_plain_ingredient_is_not_an_additive():
    name, is_additive = normalize_ingredient("Rolled oats")
    assert is_additive is False
    assert name == "Rolled oats"


def test_american_spellings_normalised_to_australian():
    assert normalize_ingredient("natural flavor")[0] == "natural flavour"
    assert normalize_ingredient("sulfur dioxide")[0] == "sulphur dioxide"
    assert normalize_ingredient("fiber")[0] == "fibre"
    assert normalize_ingredient("caramel color")[0] == "caramel colour"


# ---------- additive_permissions: NOT_YET_SUPPORTED ----------

def test_additive_permissions_is_review_required_even_when_model_says_compliant():
    ingredients = "Rolled oats, potassium sorbate (E202)"
    result = run(ingredients, reply_all_compliant())

    check = next(c for c in result.checks if c.item == "Additive permissions")
    assert check.status == "REVIEW_REQUIRED"
    assert check.reason == "NOT_YET_SUPPORTED"
    assert "potassium sorbate" in check.message.lower()
    assert "not" in check.message.lower() and "assessed" in check.message.lower()


def test_additive_permissions_names_multiple_detected_additives():
    ingredients = "Rolled oats, potassium sorbate (E202), citric acid (E330)"
    result = run(ingredients, reply_all_compliant())

    check = next(c for c in result.checks if c.item == "Additive permissions")
    assert check.status == "REVIEW_REQUIRED"
    assert check.reason == "NOT_YET_SUPPORTED"
    assert "potassium sorbate" in check.message.lower()
    assert "citric acid" in check.message.lower()


def test_additive_permissions_absent_when_no_additives_detected():
    ingredients = "Rolled oats, honey, salt"
    result = run(ingredients, reply_all_compliant())

    assert all(c.item != "Additive permissions" for c in result.checks)


def test_overall_compliant_reachable_with_no_additives_and_all_checks_passing():
    ingredients = "Rolled oats, honey, salt"
    result = run(ingredients, reply_all_compliant())

    assert result.overall_status == "COMPLIANT"


# ---------- optional inputs: product_name, allergen_declaration -> INSUFFICIENT_INPUT ----------

def test_percentage_labelling_review_required_without_product_name():
    result = run("Rolled oats, honey", reply_all_compliant(), product_name="")

    check = next(c for c in result.checks if c.item == "Percentage labelling")
    assert check.status == "REVIEW_REQUIRED"
    assert check.reason == "INSUFFICIENT_INPUT"
    assert "product name" in check.message.lower()


def test_percentage_labelling_judged_normally_when_product_name_given():
    result = run("Rolled oats, honey", reply_all_compliant(), product_name="Rolled Oat Honey Bar")

    check = next(c for c in result.checks if c.item == "Percentage labelling")
    assert check.status == "COMPLIANT"
    assert check.reason == "SATISFIED"


def test_allergen_declarations_review_required_without_allergen_declaration():
    result = run("Rolled oats, honey", reply_all_compliant(), allergen_declaration="")

    check = next(c for c in result.checks if c.item == "Allergen declarations")
    assert check.status == "REVIEW_REQUIRED"
    assert check.reason == "INSUFFICIENT_INPUT"
    assert "allergen declaration" in check.message.lower()


def test_allergen_declarations_judged_normally_when_declaration_given():
    result = run("Rolled oats, honey", reply_all_compliant(), allergen_declaration="Contains oats.")

    check = next(c for c in result.checks if c.item == "Allergen declarations")
    assert check.status == "COMPLIANT"


# ---------- empty ingredient list: NOT_PROVIDED / INSUFFICIENT_INPUT ----------

def test_empty_ingredient_list_is_non_compliant_not_provided():
    result = run("", reply_all_compliant())

    listed_check = next(c for c in result.checks if c.item == "All ingredients listed")
    assert listed_check.status == "NON_COMPLIANT"
    assert listed_check.reason == "NOT_PROVIDED"
    assert "no ingredients" in listed_check.message.lower()

    order_check = next(c for c in result.checks if c.item == "Descending order by weight")
    assert order_check.status == "REVIEW_REQUIRED"
    assert order_check.reason == "INSUFFICIENT_INPUT"

    # No ingredients means no additives detected either, so the check does
    # not appear at all rather than reporting REVIEW_REQUIRED with nothing to
    # name.
    assert all(c.item != "Additive permissions" for c in result.checks)


# ---------- no retrieved excerpts: NO_EVIDENCE_RETRIEVED ----------

def test_check_with_no_retrieved_excerpts_is_review_required():
    ingredients = "Rolled oats, honey"
    retriever = FakeRetriever(make_hits(), empty_for_keys={"descending_order"})
    result = run(ingredients, reply_all_compliant(), retriever=retriever)

    order_check = next(c for c in result.checks if c.item == "Descending order by weight")
    assert order_check.status == "REVIEW_REQUIRED"
    assert order_check.reason == "NO_EVIDENCE_RETRIEVED"
    assert order_check.citations == []

    listed_check = next(c for c in result.checks if c.item == "All ingredients listed")
    assert listed_check.status == "COMPLIANT"


def test_no_index_hits_never_compliant():
    result = run("Rolled oats, honey", reply_all_compliant(), retriever=FakeRetriever([]))

    check = next(c for c in result.checks if c.item == "All ingredients listed")
    assert check.status == "REVIEW_REQUIRED"
    assert check.reason == "NO_EVIDENCE_RETRIEVED"


# ---------- model judgement: CONTRADICTED ----------

def test_model_non_compliant_is_contradicted():
    reply = "\n\n".join(
        block(key, "NON_COMPLIANT" if key == "descending_order" else "COMPLIANT")
        for key in MODEL_CHECK_KEYS
    )
    result = run("Rolled oats, honey", reply)
    check = next(c for c in result.checks if c.item == "Descending order by weight")
    assert check.status == "NON_COMPLIANT"
    assert check.reason == "CONTRADICTED"


# ---------- overall status precedence ----------

def test_overall_status_non_compliant_when_any_check_fails():
    reply = "\n\n".join(
        block(key, "NON_COMPLIANT" if key == "descending_order" else "COMPLIANT")
        for key in MODEL_CHECK_KEYS
    )
    result = run("Rolled oats, honey", reply)
    assert result.overall_status == "NON_COMPLIANT"


def test_overall_status_review_required_when_none_fail_but_additive_permissions_needs_review():
    # An additive is present, so additive_permissions is emitted and always
    # REVIEW_REQUIRED, keeping the overall status from reaching COMPLIANT
    # even though every model-judged check passed.
    result = run("Rolled oats, potassium sorbate (E202)", reply_all_compliant())
    assert result.overall_status == "REVIEW_REQUIRED"
