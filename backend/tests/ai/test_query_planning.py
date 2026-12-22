from dataclasses import dataclass

from app.services.ai.bedrock import Completion
from app.services.ai.query_planning import plan_queries


@dataclass
class FakeLLM:
    text: str

    def complete(self, prompt: str) -> Completion:
        return Completion(
            text=self.text,
            input_tokens=1,
            output_tokens=1,
            model="fake-model",
        )


def test_plan_queries_keeps_original_and_parses_json_variants():
    llm = FakeLLM(
        '["governing labelling rule", "referenced table and exceptions"]'
    )

    queries = plan_queries("What must the label contain?", llm)

    assert queries == [
        "What must the label contain?",
        "governing labelling rule",
        "referenced table and exceptions",
    ]


def test_plan_queries_accepts_fenced_json_and_deduplicates():
    llm = FakeLLM(
        '```json\n["What must the label contain?", "definitions"]\n```'
    )

    assert plan_queries("What must the label contain?", llm) == [
        "What must the label contain?",
        "definitions",
    ]


def test_plan_queries_falls_back_to_original_when_output_is_not_json():
    assert plan_queries("A question?", FakeLLM("This is not JSON.")) == [
        "A question?"
    ]
