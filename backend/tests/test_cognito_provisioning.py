from botocore.exceptions import ClientError
import pytest

from app.services.cognito_provisioning import (
    CognitoProvisioningError,
    CognitoProvisioningService,
)


class FakeCognitoClient:
    def __init__(self, create_error: str | None = None, group_error: bool = False):
        self.create_error = create_error
        self.group_error = group_error
        self.created = []
        self.grouped = []

    def admin_create_user(self, **kwargs):
        self.created.append(kwargs)
        if self.create_error:
            raise ClientError(
                {"Error": {"Code": self.create_error, "Message": "failed"}},
                "AdminCreateUser",
            )

    def admin_add_user_to_group(self, **kwargs):
        self.grouped.append(kwargs)
        if self.group_error:
            raise ClientError(
                {"Error": {"Code": "InternalErrorException", "Message": "failed"}},
                "AdminAddUserToGroup",
            )


def make_service(client):
    return CognitoProvisioningService(
        client=client,
        user_pool_id="pool-id",
        user_group="User",
        region="ap-southeast-2",
    )


def test_provisioning_creates_user_sends_email_and_adds_group():
    client = FakeCognitoClient()
    username = make_service(client).provision_user(
        email=" Customer@Example.com ",
        full_name="Customer Person",
    )
    assert username == "customer@example.com"
    assert client.created[0]["DesiredDeliveryMediums"] == ["EMAIL"]
    assert {item["Name"]: item["Value"] for item in client.created[0]["UserAttributes"]} == {
        "email": "customer@example.com",
        "email_verified": "true",
        "name": "Customer Person",
        "given_name": "Customer",
        "family_name": "Person",
    }
    assert client.grouped[0]["GroupName"] == "User"


def test_existing_cognito_user_is_still_added_to_group():
    client = FakeCognitoClient(create_error="UsernameExistsException")
    make_service(client).provision_user(
        email="customer@example.com",
        full_name="Customer Person",
    )
    assert len(client.grouped) == 1


def test_unexpected_create_failure_stops_provisioning():
    client = FakeCognitoClient(create_error="InvalidParameterException")
    with pytest.raises(CognitoProvisioningError):
        make_service(client).provision_user(
            email="customer@example.com",
            full_name="Customer Person",
        )
    assert client.grouped == []


def test_group_failure_is_reported_for_retry():
    client = FakeCognitoClient(group_error=True)
    with pytest.raises(CognitoProvisioningError):
        make_service(client).provision_user(
            email="customer@example.com",
            full_name="Customer Person",
        )
