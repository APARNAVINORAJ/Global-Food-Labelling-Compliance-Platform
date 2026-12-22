import boto3
from botocore.exceptions import BotoCoreError, ClientError

from app.core.config import (
    get_cognito_region,
    get_cognito_user_group,
    get_cognito_user_pool_id,
)


class CognitoProvisioningError(Exception):
    """Raised when an approved access request cannot be provisioned."""


class CognitoProvisioningService:
    def __init__(
        self,
        client=None,
        user_pool_id: str | None = None,
        user_group: str | None = None,
        region: str | None = None,
    ):
        self.user_pool_id = user_pool_id or get_cognito_user_pool_id()
        self.user_group = user_group or get_cognito_user_group()
        self.region = region or get_cognito_region()

        if not self.user_pool_id:
            raise CognitoProvisioningError("Cognito user pool is not configured.")
        if not self.user_group:
            raise CognitoProvisioningError("Cognito user group is not configured.")

        try:
            self.client = client or boto3.client(
                "cognito-idp",
                region_name=self.region,
            )
        except (BotoCoreError, ClientError) as exc:
            raise CognitoProvisioningError(
                "Cognito provisioning is unavailable."
            ) from exc

    @staticmethod
    def _name_attributes(full_name: str) -> list[dict[str, str]]:
        parts = full_name.strip().split(maxsplit=1)
        attributes = [{"Name": "name", "Value": full_name.strip()}]
        if parts:
            attributes.append({"Name": "given_name", "Value": parts[0]})
        if len(parts) > 1:
            attributes.append({"Name": "family_name", "Value": parts[1]})
        return attributes

    def provision_user(self, *, email: str, full_name: str) -> str:
        username = email.strip().lower()
        attributes = [
            {"Name": "email", "Value": username},
            {"Name": "email_verified", "Value": "true"},
            *self._name_attributes(full_name),
        ]

        try:
            self.client.admin_create_user(
                UserPoolId=self.user_pool_id,
                Username=username,
                UserAttributes=attributes,
                DesiredDeliveryMediums=["EMAIL"],
            )
        except ClientError as exc:
            code = exc.response.get("Error", {}).get("Code")
            if code != "UsernameExistsException":
                raise CognitoProvisioningError(
                    "Unable to create the Cognito user."
                ) from exc
        except BotoCoreError as exc:
            raise CognitoProvisioningError(
                "Unable to create the Cognito user."
            ) from exc

        try:
            self.client.admin_add_user_to_group(
                UserPoolId=self.user_pool_id,
                Username=username,
                GroupName=self.user_group,
            )
        except (BotoCoreError, ClientError) as exc:
            raise CognitoProvisioningError(
                "Unable to add the Cognito user to the application group."
            ) from exc

        return username
