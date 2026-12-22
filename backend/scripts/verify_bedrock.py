import sys
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parents[1]))

from app.services.bedrock_client import (
    BedrockAccessError,
    BedrockClient,
    BedrockModelNotAvailableError,
)


def main():
    client = BedrockClient()

    try:
        result = client.verify_access()

        print("AWS Bedrock verification successful")
        print(f"Region: {result['region']}")
        print(
            "Available foundation models: "
            f"{result['available_model_count']}"
        )

        if result["configured_model_id"]:
            print(
                "Configured model: "
                f"{result['configured_model_id']}"
            )
        else:
            print(
                "No BEDROCK_MODEL_ID is currently configured."
            )

    except BedrockModelNotAvailableError as exc:
        print(f"Bedrock model verification failed: {exc}")

    except BedrockAccessError as exc:
        print(f"Bedrock access verification failed: {exc}")


if __name__ == "__main__":
    main()