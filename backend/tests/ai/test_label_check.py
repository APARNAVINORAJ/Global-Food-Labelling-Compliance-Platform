"""Tests for app.services.ai.label_check. Retriever and LLM are fakes."""
from dataclasses import dataclass

from app.services.ai.bedrock import Completion
from app.services.ai.label_check import FIELD_QUERIES, FIELDS, check_label
from app.services.ai.types import Hit, RetrievedChunk


def make_chunk(n: int, standard: str, clause: str) -> RetrievedChunk:
    return RetrievedChunk(
        text=f"Excerpt text number {n}.",
        jurisdiction="FSANZ",
        container=standard,
        section=clause,
        section_title=f"Title {n}",
        page_start=n,
        page_end=n,
        document_version="March 2025 compilation",
    )


class FakeRetriever:
    """Returns `hits` for any query, except queries in `empty_for_keys`
    (field keys whose FIELD_QUERIES query should come back with nothing)."""

    def __init__(self, hits: list[Hit], empty_for_keys: set[str] | None = None) -> None:
        self._hits = hits
        self._empty_queries = {FIELD_QUERIES[key] for key in (empty_for_keys or set())}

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


def all_fields(**overrides) -> dict:
    fields = {key: f"some {key} value" for key, _ in FIELDS}
    fields.update(overrides)
    return fields


def block(key: str, status: str, used: str = "1", message: str = "Looks fine.") -> str:
    return (
        f"FIELD: {key}\n"
        f"STATUS: {status}\n"
        f"MESSAGE: {message}\n"
        f"RECOMMENDATION: none\n"
        f"USED: {used}"
    )


def reply_all_compliant() -> str:
    return "\n\n".join(block(key, "COMPLIANT") for key, _ in FIELDS)


# ---------- empty field: NOT_PROVIDED ----------

def test_empty_field_is_non_compliant_not_provided():
    fields = all_fields(product_name="")
    result = check_label(fields, FakeRetriever(make_hits()), FakeLLM(reply_all_compliant()), "FSANZ")

    product_check = next(c for c in result.checks if c.item == "Product name")
    assert product_check.status == "NON_COMPLIANT"
    assert product_check.reason == "NOT_PROVIDED"
    assert "not provided" in product_check.message.lower()
    assert product_check.citations == []


def test_whitespace_only_field_is_non_compliant():
    fields = all_fields(net_weight_volume="   ")
    result = check_label(fields, FakeRetriever(make_hits()), FakeLLM(reply_all_compliant()), "FSANZ")

    check = next(c for c in result.checks if c.item == "Net weight or volume")
    assert check.status == "NON_COMPLIANT"
    assert check.reason == "NOT_PROVIDED"


# ---------- model judgement: SATISFIED / CONTRADICTED ----------

def test_model_compliant_is_satisfied():
    fields = all_fields()
    result = check_label(fields, FakeRetriever(make_hits()), FakeLLM(reply_all_compliant()), "FSANZ")
    check = next(c for c in result.checks if c.item == "Product name")
    assert check.status == "COMPLIANT"
    assert check.reason == "SATISFIED"


def test_model_non_compliant_is_contradicted():
    reply_lines = [
        block(key, "NON_COMPLIANT" if key == "date_marking" else "COMPLIANT")
        for key, _ in FIELDS
    ]
    fields = all_fields()
    result = check_label(fields, FakeRetriever(make_hits()), FakeLLM("\n\n".join(reply_lines)), "FSANZ")
    check = next(c for c in result.checks if c.item == "Date marking")
    assert check.status == "NON_COMPLIANT"
    assert check.reason == "CONTRADICTED"


# ---------- no supporting excerpts: NO_EVIDENCE_RETRIEVED ----------

def test_no_used_excerpts_is_review_required_not_compliant():
    reply_lines = []
    for key, _ in FIELDS:
        if key == "allergen_declaration":
            reply_lines.append(block(key, "COMPLIANT", used="none"))
        else:
            reply_lines.append(block(key, "COMPLIANT"))
    reply = "\n\n".join(reply_lines)

    fields = all_fields()
    result = check_label(fields, FakeRetriever(make_hits()), FakeLLM(reply), "FSANZ")

    check = next(c for c in result.checks if c.item == "Allergen declaration")
    assert check.status == "REVIEW_REQUIRED"
    assert check.reason == "NO_EVIDENCE_RETRIEVED"
    assert check.citations == []


def test_no_used_line_at_all_is_review_required():
    good = block("product_name", "COMPLIANT")
    no_used_block = (
        "FIELD: ingredient_list\n"
        "STATUS: COMPLIANT\n"
        "MESSAGE: Looks fine.\n"
        "RECOMMENDATION: none"
    )
    reply_lines = [good, no_used_block]
    for key, _ in FIELDS:
        if key not in ("product_name", "ingredient_list"):
            reply_lines.append(block(key, "COMPLIANT"))
    reply = "\n\n".join(reply_lines)

    fields = all_fields()
    result = check_label(fields, FakeRetriever(make_hits()), FakeLLM(reply), "FSANZ")

    check = next(c for c in result.checks if c.item == "Ingredient list")
    assert check.status == "REVIEW_REQUIRED"
    assert check.reason == "NO_EVIDENCE_RETRIEVED"
    assert check.citations == []


def test_field_with_no_retrieved_excerpts_is_review_required_not_compliant():
    fields = all_fields()
    retriever = FakeRetriever(make_hits(), empty_for_keys={"country_of_origin"})
    result = check_label(fields, retriever, FakeLLM(reply_all_compliant()), "FSANZ")

    check = next(c for c in result.checks if c.item == "Country of origin")
    assert check.status == "REVIEW_REQUIRED"
    assert check.reason == "NO_EVIDENCE_RETRIEVED"
    assert check.citations == []

    other_check = next(c for c in result.checks if c.item == "Product name")
    assert other_check.status == "COMPLIANT"


def test_no_index_hits_never_compliant():
    fields = all_fields(country_of_origin="")
    result = check_label(fields, FakeRetriever([]), FakeLLM(reply_all_compliant()), "FSANZ")

    origin_check = next(c for c in result.checks if c.item == "Country of origin")
    assert origin_check.status == "NON_COMPLIANT"
    assert origin_check.reason == "NOT_PROVIDED"

    other_check = next(c for c in result.checks if c.item == "Product name")
    assert other_check.status == "REVIEW_REQUIRED"
    assert other_check.reason == "NO_EVIDENCE_RETRIEVED"
    assert result.overall_status == "NON_COMPLIANT"


# ---------- overall status ----------

def test_overall_status_non_compliant_when_any_field_fails():
    fields = all_fields(lot_identification="")
    result = check_label(fields, FakeRetriever(make_hits()), FakeLLM(reply_all_compliant()), "FSANZ")
    assert result.overall_status == "NON_COMPLIANT"


def test_overall_status_review_required_when_none_fail_but_one_needs_review():
    reply_lines = []
    for key, _ in FIELDS:
        if key == "date_marking":
            reply_lines.append(block(key, "REVIEW_REQUIRED"))
        else:
            reply_lines.append(block(key, "COMPLIANT"))
    reply = "\n\n".join(reply_lines)

    fields = all_fields()
    result = check_label(fields, FakeRetriever(make_hits()), FakeLLM(reply), "FSANZ")
    assert result.overall_status == "REVIEW_REQUIRED"


def test_overall_status_compliant_when_all_compliant():
    fields = all_fields()
    result = check_label(fields, FakeRetriever(make_hits()), FakeLLM(reply_all_compliant()), "FSANZ")
    assert result.overall_status == "COMPLIANT"


# ---------- citations limited to a field's own USED excerpts ----------

def test_citations_limited_to_fields_own_used_excerpts():
    hits = make_hits(3)
    reply_lines = []
    for key, _ in FIELDS:
        if key == "storage_instructions":
            reply_lines.append(block(key, "COMPLIANT", used="2"))
        else:
            reply_lines.append(block(key, "COMPLIANT", used="1, 3"))
    reply = "\n\n".join(reply_lines)

    fields = all_fields()
    result = check_label(fields, FakeRetriever(hits), FakeLLM(reply), "FSANZ")

    storage_check = next(c for c in result.checks if c.item == "Storage instructions")
    assert len(storage_check.citations) == 1
    assert storage_check.citations[0].page_start == 2

    other_check = next(c for c in result.checks if c.item == "Product name")
    assert len(other_check.citations) == 2
    assert {c.page_start for c in other_check.citations} == {1, 3}


def test_citation_has_no_clause_for_a_schedule_hit():
    """A Schedule citation must not carry an invented clause: `clause` stays
    None, the common case for a Schedule row, not an edge case."""
    schedule_chunk = RetrievedChunk(
        text="Schedule row text.",
        jurisdiction="FSANZ",
        container="Schedule 15",
        section=None,
        page_start=422,
        page_end=426,
    )
    hits = [Hit(chunk=schedule_chunk, score=0.9)]
    reply = block("product_name", "COMPLIANT", used="1")
    fields = {"product_name": "Some value"}
    result = check_label(fields, FakeRetriever(hits), FakeLLM(reply), "FSANZ")

    check = next(c for c in result.checks if c.item == "Product name")
    assert check.status == "COMPLIANT"
    assert len(check.citations) == 1
    assert check.citations[0].standard == "Schedule 15"
    assert check.citations[0].clause is None
