"""Tests for app.services.ai.answer. No AWS credentials needed: LLM is a fake."""
from dataclasses import dataclass

from app.services.ai.answer import NOT_COVERED, build_context, generate, parse_used_excerpts
from app.services.ai.bedrock import Completion
from app.services.ai.types import Hit, RetrievedChunk


def test_normal_line():
    text = "Some answer text.\nUSED: 1, 3"
    stripped, used = parse_used_excerpts(text, n_hits=3)
    assert stripped == "Some answer text."
    assert used == {1, 3}


def test_trailing_full_stop():
    text = "Some answer text.\nUSED: 1, 3."
    stripped, used = parse_used_excerpts(text, n_hits=3)
    assert stripped == "Some answer text."
    assert used == {1, 3}


def test_lowercase_used():
    text = "Some answer text.\nused: 2"
    stripped, used = parse_used_excerpts(text, n_hits=3)
    assert stripped == "Some answer text."
    assert used == {2}


def test_numbers_out_of_range():
    text = "Some answer text.\nUSED: 1, 5, 9"
    stripped, used = parse_used_excerpts(text, n_hits=3)
    assert stripped == "Some answer text."
    assert used == {1}


def test_no_used_line_at_all():
    text = "Some answer text with no trailing marker."
    stripped, used = parse_used_excerpts(text, n_hits=3)
    assert stripped == text
    assert used is None


def test_used_line_with_no_numbers():
    text = "Some answer text.\nUSED:"
    stripped, used = parse_used_excerpts(text, n_hits=3)
    assert stripped == "Some answer text."
    assert used == set()


def test_used_line_with_trailing_blank_lines():
    text = "Some answer text.\nUSED: 1, 2\n\n"
    stripped, used = parse_used_excerpts(text, n_hits=3)
    assert stripped == "Some answer text."
    assert used == {1, 2}


def test_used_line_bold_markdown():
    text = "Some answer text.\n**USED: 1, 3**"
    stripped, used = parse_used_excerpts(text, n_hits=3)
    assert stripped == "Some answer text."
    assert used == {1, 3}
    assert "*" not in stripped


def test_used_line_double_underscore_markdown():
    text = "Some answer text.\n__USED: 2__"
    stripped, used = parse_used_excerpts(text, n_hits=3)
    assert stripped == "Some answer text."
    assert used == {2}
    assert "_" not in stripped


def test_used_line_single_asterisk_markdown():
    text = "Some answer text.\n*USED: 1*"
    stripped, used = parse_used_excerpts(text, n_hits=3)
    assert stripped == "Some answer text."
    assert used == {1}
    assert "*" not in stripped


# ---------- generate() ----------

def make_hit(n: int, standard: str, clause: str) -> Hit:
    chunk = RetrievedChunk(
        text=f"Excerpt text number {n}.",
        jurisdiction="FSANZ",
        container=standard,
        section=clause,
        section_title=f"Title {n}",
        page_start=n,
        page_end=n,
        document_version="March 2025 compilation",
    )
    return Hit(chunk=chunk, score=0.9 - n * 0.01)


def make_hits() -> list[Hit]:
    return [
        make_hit(1, "Standard 1.3.1", "1.3.1-5"),
        make_hit(2, "Standard 1.3.1", "1.3.1-6"),
    ]


@dataclass
class FakeLLM:
    """Implements the LLM Protocol, returning a canned Completion."""
    reply_text: str

    def complete(self, prompt: str) -> Completion:
        return Completion(
            text=self.reply_text,
            input_tokens=10,
            output_tokens=5,
            model="fake-model",
        )


def test_generate_not_covered_gives_no_citations():
    result = generate("A question?", make_hits(), FakeLLM(NOT_COVERED), "FSANZ")
    assert result.citations == []
    assert result.insufficient_evidence is True


def test_generate_no_used_line_cites_every_hit():
    result = generate("A question?", make_hits(), FakeLLM("An answer with no marker."), "FSANZ")
    assert len(result.citations) == 2
    assert result.insufficient_evidence is False


def test_generate_used_line_cites_only_named_hit():
    result = generate("A question?", make_hits(), FakeLLM("An answer.\nUSED: 2"), "FSANZ")
    assert len(result.citations) == 1
    assert result.citations[0].page_start == 2
    assert result.insufficient_evidence is False


def test_generate_used_none_gives_no_citations():
    result = generate("A question?", make_hits(), FakeLLM("An answer.\nUSED: none"), "FSANZ")
    assert result.citations == []
    assert result.insufficient_evidence is True


def test_generate_skips_hits_with_no_container():
    """A chunk with no container has no citation to make: it is skipped
    entirely rather than producing a Citation with an empty standard."""
    chunk = RetrievedChunk(text="No provenance.", container=None)
    hit = Hit(chunk=chunk, score=0.5)
    result = generate("A question?", [hit], FakeLLM("An answer with no marker."), "FSANZ")
    assert result.citations == []


def test_generate_no_hits_is_insufficient_evidence():
    result = generate("A question?", [], FakeLLM("unused"), "FSANZ")
    assert result.citations == []
    assert result.insufficient_evidence is True


def test_context_includes_provenance_for_split_source_material():
    context = build_context(make_hits())

    assert "Standard 1.3.1 | 1.3.1-5 | Title 1 | pages 1-1" in context
