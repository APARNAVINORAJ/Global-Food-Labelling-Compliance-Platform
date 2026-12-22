"""Tests for app.services.ai.claims_check. Retriever and LLM are fakes."""
from dataclasses import dataclass

from app.services.ai.bedrock import Completion
from app.services.ai.claims_check import CLAIM_QUERIES, NOT_ASSESSABLE_FROM_PANEL, check_claims
from app.services.ai.types import Hit, RetrievedChunk

NUTRITION_INFO = (
    "Per 100g: Energy 1850kJ, Protein 6.2g, Fat 14.1g, Saturated Fat 5.3g, "
    "Carbohydrate 58.4g, Sugars 22.1g, Dietary Fibre 7.5g"
)  # no sodium declared, deliberately, for the undeclared-nutrient test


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
    (claim keys whose CLAIM_QUERIES query should come back with nothing)."""

    def __init__(self, hits: list[Hit], empty_for_keys: set[str] | None = None) -> None:
        self._hits = hits
        self._empty_queries = {CLAIM_QUERIES[key] for key in (empty_for_keys or set())}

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
        f"CLAIM: {key}\n"
        f"STATUS: {status}\n"
        f"MESSAGE: {message}\n"
        f"RECOMMENDATION: none\n"
        f"USED: {used}"
    )


def reply_all_compliant(claims: list[str]) -> str:
    return "\n\n".join(block(key, "COMPLIANT") for key in claims)


def run(claims: list[str], reply: str, retriever=None, nutrition_info: str = NUTRITION_INFO):
    return check_claims(
        "Choc Chip Muesli Bars",
        "Cereal bar",
        nutrition_info,
        claims,
        retriever or FakeRetriever(make_hits()),
        FakeLLM(reply),
        "FSANZ",
    )


# ---------- undeclared nutrient: NOT_PROVIDED ----------

def test_undeclared_nutrient_is_non_compliant_not_provided():
    claims = ["low_sodium", "low_fat"]
    result = run(claims, reply_all_compliant(claims))

    sodium_check = next(c for c in result.checks if c.item == "Low sodium")
    assert sodium_check.status == "NON_COMPLIANT"
    assert sodium_check.reason == "NOT_PROVIDED"
    assert sodium_check.citations == []

    fat_check = next(c for c in result.checks if c.item == "Low fat")
    assert fat_check.status == "COMPLIANT"
    assert fat_check.reason == "SATISFIED"


def test_undeclared_nutrient_is_non_compliant_even_with_no_index():
    claims = ["low_sodium"]
    result = run(claims, reply_all_compliant(claims), retriever=FakeRetriever([]))

    check = next(c for c in result.checks if c.item == "Low sodium")
    assert check.status == "NON_COMPLIANT"
    assert check.reason == "NOT_PROVIDED"


# ---------- claims not assessable from a nutrition panel: INSUFFICIENT_INPUT ----------

def test_not_assessable_claims_are_review_required_regardless_of_model_status():
    for key, reason_text in NOT_ASSESSABLE_FROM_PANEL.items():
        for model_status in ("COMPLIANT", "NON_COMPLIANT", "REVIEW_REQUIRED"):
            claims = [key]
            reply = block(key, model_status)
            result = run(claims, reply)

            check = result.checks[0]
            assert check.status == "REVIEW_REQUIRED", (key, model_status, check.status)
            assert check.reason == "INSUFFICIENT_INPUT", (key, check.reason)
            assert reason_text in check.message


# ---------- no retrieved excerpts: NO_EVIDENCE_RETRIEVED ----------

def test_claim_with_no_retrieved_excerpts_is_review_required():
    claims = ["low_fat", "good_source_of_protein"]
    retriever = FakeRetriever(make_hits(), empty_for_keys={"good_source_of_protein"})
    result = run(claims, reply_all_compliant(claims), retriever=retriever)

    protein_check = next(c for c in result.checks if c.item == "Good source of protein")
    assert protein_check.status == "REVIEW_REQUIRED"
    assert protein_check.reason == "NO_EVIDENCE_RETRIEVED"
    assert protein_check.citations == []

    fat_check = next(c for c in result.checks if c.item == "Low fat")
    assert fat_check.status == "COMPLIANT"


def test_no_index_hits_never_compliant():
    claims = ["low_fat"]
    result = run(claims, reply_all_compliant(claims), retriever=FakeRetriever([]))

    check = next(c for c in result.checks if c.item == "Low fat")
    assert check.status == "REVIEW_REQUIRED"
    assert check.reason == "NO_EVIDENCE_RETRIEVED"


# ---------- model judgement: CONTRADICTED ----------

def test_model_non_compliant_is_contradicted():
    claims = ["low_fat"]
    reply = block("low_fat", "NON_COMPLIANT")
    result = run(claims, reply)
    check = result.checks[0]
    assert check.status == "NON_COMPLIANT"
    assert check.reason == "CONTRADICTED"


# ---------- overall status precedence ----------

def test_overall_status_non_compliant_when_any_claim_fails():
    claims = ["low_fat", "low_sodium"]  # sodium not declared -> NON_COMPLIANT
    result = run(claims, reply_all_compliant(claims))
    assert result.overall_status == "NON_COMPLIANT"


def test_overall_status_review_required_when_none_fail_but_one_needs_review():
    claims = ["low_fat", "reduced_fat"]  # reduced_fat always REVIEW_REQUIRED
    result = run(claims, reply_all_compliant(claims))
    assert result.overall_status == "REVIEW_REQUIRED"


def test_overall_status_compliant_when_all_compliant():
    claims = ["low_fat", "good_source_of_protein"]
    result = run(claims, reply_all_compliant(claims))
    assert result.overall_status == "COMPLIANT"


def test_no_claims_submitted_is_compliant_with_no_checks():
    result = run([], "")
    assert result.overall_status == "COMPLIANT"
    assert result.checks == []
