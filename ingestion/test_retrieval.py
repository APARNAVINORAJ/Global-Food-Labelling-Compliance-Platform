"""Plain-assert tests for retriever.py. Run with: python test_retrieval.py"""
import os
from dataclasses import dataclass

from retriever import Retriever, extract_references, rewrite_query, rrf_merge
from store import Chunk, Hit, LocalVectorStore


class Skip(Exception):
    pass


def test_hyphen_form():
    refs = extract_references("See 1.2.4-5 for the exception.")
    assert refs == [("section", "1.2.4-5")], refs


def test_en_dash_form():
    refs = extract_references("See 1.2.4–5 for the exception.")
    assert refs == [("section", "1.2.4-5")], refs


def test_em_dash_form():
    refs = extract_references("See 1.2.4—5 for the exception.")
    assert refs == [("section", "1.2.4-5")], refs


def test_reference_buried_in_subparagraph():
    refs = extract_references("as set out in subparagraph 1.2.4-5(6)(b)(i) of the Code.")
    assert refs == [("section", "1.2.4-5")], refs


def test_schedule_clause_reference():
    refs = extract_references("in accordance with the table to section S9-3.")
    assert refs == [("schedule", "9")], refs


def test_bare_standard_reference():
    refs = extract_references("subject to Standard 1.2.1.")
    assert refs == [("section", "1.2.1")], refs


def test_schedule_reference():
    refs = extract_references("as permitted by Schedule 15.")
    assert refs == [("schedule", "15")], refs


def test_no_references():
    refs = extract_references("Plain text with no cross reference at all.")
    assert refs == [], refs


def test_deduplication_preserves_first_seen_order():
    text = "See Schedule 15. Also see Standard 1.2.1 and again Schedule 15."
    refs = extract_references(text)
    assert refs == [("schedule", "15"), ("section", "1.2.1")], refs


# ---------- rewrite_query ----------

@dataclass
class FakeCompletion:
    text: str


@dataclass
class FakeLLM:
    reply_text: str

    def complete(self, prompt: str) -> FakeCompletion:
        return FakeCompletion(text=self.reply_text)


@dataclass
class RaisingLLM:
    def complete(self, prompt: str) -> FakeCompletion:
        raise RuntimeError("the API is down")


def test_rewrite_query_returns_original_first():
    llm = FakeLLM("Mandatory declaration of certain foods on a label\nAllergen labelling requirements")
    rewrites = rewrite_query("Which ingredients must be declared as allergens?", llm, n=3)
    assert rewrites[0] == "Which ingredients must be declared as allergens?", rewrites
    assert len(rewrites) == 3, rewrites


def test_rewrite_query_returns_only_original_when_llm_raises():
    rewrites = rewrite_query("Which ingredients must be declared as allergens?", RaisingLLM(), n=3)
    assert rewrites == ["Which ingredients must be declared as allergens?"], rewrites


def test_rewrite_query_returns_only_original_on_empty_reply():
    rewrites = rewrite_query("A question?", FakeLLM("   \n   \n"), n=3)
    assert rewrites == ["A question?"], rewrites


# ---------- rrf_merge ----------

def make_chunk(tag: str) -> Chunk:
    return Chunk(
        jurisdiction="FSANZ",
        document_id="fsanz-food-standards-code",
        document_version="March 2025 compilation",
        container="Standard 1.2.3",
        standard="1.2.3",
        schedule=None,
        section=f"1.2.3-{tag}",
        section_title=None,
        page_start=1,
        page_end=1,
        text=f"chunk {tag}",
    )


def test_rrf_merge_rewards_consistent_mid_rank_over_single_first_place():
    consistent = make_chunk("consistent")
    one_hit_wonder = make_chunk("one-hit-wonder")
    filler = [make_chunk(f"filler-{i}") for i in range(3)]

    # Ranked 3rd in every list.
    list_a = [Hit(chunk=filler[0], score=0.9), Hit(chunk=filler[1], score=0.8),
              Hit(chunk=consistent, score=0.7)]
    list_b = [Hit(chunk=filler[2], score=0.9), Hit(chunk=one_hit_wonder, score=0.85),
              Hit(chunk=consistent, score=0.6)]
    list_c = [Hit(chunk=consistent, score=0.95), Hit(chunk=filler[0], score=0.5),
              Hit(chunk=filler[1], score=0.4)]

    merged = rrf_merge([list_a, list_b, list_c], k=5)
    order = [h.chunk.section for h in merged]
    assert order.index(consistent.section) < order.index(one_hit_wonder.section), order


def test_rrf_merge_respects_k():
    chunks = [make_chunk(str(i)) for i in range(10)]
    ranked = [Hit(chunk=c, score=1.0) for c in chunks]
    merged = rrf_merge([ranked], k=3)
    assert len(merged) == 3, merged


# ---------- integration ----------

def test_search_with_references_finds_schedule_9_for_allergens():
    index_dir = os.getenv("INDEX_DIR", "index")
    try:
        store = LocalVectorStore.load(index_dir)
    except FileNotFoundError:
        raise Skip(f"no index found at '{index_dir}', run build_index.py first")

    from embedder import Embedder
    retriever = Retriever(store, Embedder())
    hits = retriever.search_with_references(
        "Which ingredients must be declared as allergens on a food label?"
    )
    in_schedule_9 = [h for h in hits if h.chunk.schedule == "9"]
    assert in_schedule_9, [h.chunk.container for h in hits]


def test_search_multi_finds_1_2_3_4_for_allergen_phrasings():
    index_dir = os.getenv("INDEX_DIR", "index")
    try:
        store = LocalVectorStore.load(index_dir)
    except FileNotFoundError:
        raise Skip(f"no index found at '{index_dir}', run build_index.py first")

    from embedder import Embedder
    retriever = Retriever(store, Embedder())
    questions = [
        "Which ingredients must be declared as allergens?",
        "Mandatory declaration of certain foods on a label",
    ]
    hits = retriever.search_multi(questions, k=3)
    top_sections = [h.chunk.section for h in hits]
    assert any(s and s.startswith("1.2.3-4") for s in top_sections), top_sections


if __name__ == "__main__":
    tests = [
        test_hyphen_form,
        test_en_dash_form,
        test_em_dash_form,
        test_reference_buried_in_subparagraph,
        test_schedule_clause_reference,
        test_bare_standard_reference,
        test_schedule_reference,
        test_no_references,
        test_deduplication_preserves_first_seen_order,
        test_rewrite_query_returns_original_first,
        test_rewrite_query_returns_only_original_when_llm_raises,
        test_rewrite_query_returns_only_original_on_empty_reply,
        test_rrf_merge_rewards_consistent_mid_rank_over_single_first_place,
        test_rrf_merge_respects_k,
        test_search_with_references_finds_schedule_9_for_allergens,
        test_search_multi_finds_1_2_3_4_for_allergen_phrasings,
    ]
    failed = 0
    for t in tests:
        try:
            t()
            print(f"PASS {t.__name__}")
        except Skip as e:
            print(f"SKIP {t.__name__} ({e})")
        except AssertionError as e:
            failed += 1
            print(f"FAIL {t.__name__} ({e})")
    print(f"\n{len(tests)} tests run, {failed} failed")
