import json

from app.services.embedding_service import BedrockEmbeddingService


class ResponseBody:
    def read(self):
        return json.dumps({"embedding": [0.1, 0.2]}).encode("utf-8")


class CapturingBedrockClient:
    def __init__(self):
        self.request = None

    def invoke_model(self, **kwargs):
        self.request = kwargs
        return {"body": ResponseBody()}


def test_titan_embedding_request_sets_shared_dimension_and_normalization():
    client = CapturingBedrockClient()
    service = BedrockEmbeddingService(
        bedrock_client=client,
        model_id="amazon.titan-embed-text-v2:0",
        dimensions=1024,
        normalize=True,
    )

    assert service.generate_embedding(" regulatory text ") == [0.1, 0.2]
    assert client.request["modelId"] == "amazon.titan-embed-text-v2:0"
    assert json.loads(client.request["body"]) == {
        "inputText": "regulatory text",
        "dimensions": 1024,
        "normalize": True,
    }
