"""Tests for app.services.ai.bedrock's Converse -> Completion mapping.

None of these tests contact AWS. Bedrock credential and region resolution
only happens inside the real Converse call, which these tests never make -
they only exercise the pure Converse -> Completion mapping. They must pass
with no AWS credentials configured at all.
"""
from app.services.ai.bedrock import completion_from_converse

CANNED_CONVERSE_RESPONSE = {
    "output": {
        "message": {
            "role": "assistant",
            "content": [{"text": "Made in New Zealand from at least 70% NZ ingredients"}],
        }
    },
    "stopReason": "end_turn",
    "usage": {"inputTokens": 403, "outputTokens": 14, "totalTokens": 417},
}


def test_completion_from_converse_maps_text_and_tokens():
    result = completion_from_converse(CANNED_CONVERSE_RESPONSE, "amazon.nova-lite-v1:0")
    assert result.text == "Made in New Zealand from at least 70% NZ ingredients"
    assert result.input_tokens == 403
    assert result.output_tokens == 14
    assert result.model == "amazon.nova-lite-v1:0"


def test_completion_from_converse_joins_multiple_text_blocks():
    # Converse can return more than one content block; a model is free to
    # split its reply across several, and all of it belongs in the text.
    response = {
        "output": {"message": {"content": [{"text": "first line\n"}, {"text": "second line"}]}},
        "usage": {"inputTokens": 5, "outputTokens": 6},
    }
    result = completion_from_converse(response, "some-model")
    assert result.text == "first line\nsecond line"


def test_completion_from_converse_ignores_non_text_blocks():
    # A content block without a "text" key (e.g. a tool-use block) must not
    # break the mapping or be silently turned into the string "None".
    response = {
        "output": {"message": {"content": [{"text": "kept"}, {"toolUse": {"name": "x"}}]}},
        "usage": {"inputTokens": 1, "outputTokens": 1},
    }
    result = completion_from_converse(response, "some-model")
    assert result.text == "kept"
