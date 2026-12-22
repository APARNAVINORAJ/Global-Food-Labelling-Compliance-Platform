"""Tests for app.services.ai.llm.BedrockLLM.

None of these tests contact AWS: credential and region resolution only
happens inside the real Converse call (see converse() in bedrock.py), which
none of these tests make - they only exercise the missing-model-id guard and
explicit argument handling. They must pass with no AWS credentials
configured at all.

app.core.config reads BEDROCK_MODEL_ID once at import time (a class
attribute, not a function-time read), so these tests patch the getters
llm.py imported rather than the environment, which would arrive too late.
"""
import pytest

from app.services.ai import llm as llm_module
from app.services.ai.llm import BedrockLLM
from app.services.integration_errors import IntegrationModelUnavailableError

DUMMY_REGION = "us-east-1"


def test_missing_bedrock_model_is_rejected_clearly(monkeypatch):
    monkeypatch.setattr(llm_module, "get_bedrock_model_id", lambda: "")
    monkeypatch.setattr(llm_module, "get_aws_region", lambda: DUMMY_REGION)

    with pytest.raises(IntegrationModelUnavailableError) as excinfo:
        BedrockLLM()
    assert "BEDROCK_MODEL_ID" in str(excinfo.value)


def test_explicit_model_argument_overrides_config(monkeypatch):
    monkeypatch.setattr(llm_module, "get_bedrock_model_id", lambda: "config-model-should-be-ignored")
    monkeypatch.setattr(llm_module, "get_aws_region", lambda: DUMMY_REGION)

    instance = BedrockLLM(model="explicit-model-id")
    assert instance.model == "explicit-model-id"


def test_explicit_region_argument_overrides_config(monkeypatch):
    monkeypatch.setattr(llm_module, "get_bedrock_model_id", lambda: "some-model")
    monkeypatch.setattr(llm_module, "get_aws_region", lambda: "config-region-should-be-ignored")

    instance = BedrockLLM(region=DUMMY_REGION)
    assert instance.region == DUMMY_REGION


def test_model_and_region_come_from_config_by_default(monkeypatch):
    monkeypatch.setattr(llm_module, "get_bedrock_model_id", lambda: "amazon.nova-lite-v1:0")
    monkeypatch.setattr(llm_module, "get_aws_region", lambda: DUMMY_REGION)

    instance = BedrockLLM()
    assert instance.model == "amazon.nova-lite-v1:0"
    assert instance.region == DUMMY_REGION
