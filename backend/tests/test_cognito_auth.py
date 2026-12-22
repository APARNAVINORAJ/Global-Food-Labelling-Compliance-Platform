from unittest.mock import MagicMock, patch

import pytest
from jwt.exceptions import InvalidTokenError

from app.auth.cognito import (
    CognitoAuthenticationError,
    CognitoTokenVerifier,
    CognitoUserInfoService,
)


USER_POOL_ID = "ap-southeast-2_TestPool"
CLIENT_ID = "test-client-id"
REGION = "ap-southeast-2"


def create_verifier():
    return CognitoTokenVerifier(
        user_pool_id=USER_POOL_ID,
        client_id=CLIENT_ID,
        region=REGION,
    )


def test_verifier_builds_correct_cognito_urls():
    verifier = create_verifier()

    expected_issuer = (
        "https://cognito-idp.ap-southeast-2.amazonaws.com/"
        "ap-southeast-2_TestPool"
    )

    assert verifier.issuer == expected_issuer
    assert verifier.jwks_url == f"{expected_issuer}/.well-known/jwks.json"


def test_missing_user_pool_id_raises_error(monkeypatch):
    monkeypatch.setattr(
        "app.auth.cognito.get_cognito_user_pool_id",
        lambda: "",
    )

    with pytest.raises(
        CognitoAuthenticationError,
        match="COGNITO_USER_POOL_ID is not configured",
    ):
        CognitoTokenVerifier(
            client_id=CLIENT_ID,
            region=REGION,
        )


def test_missing_client_id_raises_error(monkeypatch):
    monkeypatch.setattr(
        "app.auth.cognito.get_cognito_client_id",
        lambda: "",
    )

    with pytest.raises(
        CognitoAuthenticationError,
        match="COGNITO_CLIENT_ID is not configured",
    ):
        CognitoTokenVerifier(
            user_pool_id=USER_POOL_ID,
            region=REGION,
        )


@patch("app.auth.cognito.jwt.decode")
@patch("app.auth.cognito.PyJWKClient")
def test_valid_access_token_returns_claims(
    mock_jwk_client,
    mock_decode,
):
    mock_signing_key = MagicMock()
    mock_signing_key.key = "public-key"

    mock_jwk_client.return_value.get_signing_key_from_jwt.return_value = (
        mock_signing_key
    )

    expected_claims = {
        "sub": "cognito-user-123",
        "client_id": CLIENT_ID,
        "token_use": "access",
        "exp": 9999999999,
        "iss": (
            "https://cognito-idp.ap-southeast-2.amazonaws.com/"
            "ap-southeast-2_TestPool"
        ),
    }

    mock_decode.return_value = expected_claims

    verifier = create_verifier()

    claims = verifier.verify_access_token("valid-token")

    assert claims == expected_claims

    mock_decode.assert_called_once_with(
        "valid-token",
        "public-key",
        algorithms=["RS256"],
        issuer=verifier.issuer,
        options={
            "verify_aud": False,
            "require": [
                "exp",
                "iss",
                "sub",
                "token_use",
            ],
        },
    )


@patch("app.auth.cognito.jwt.decode")
@patch("app.auth.cognito.PyJWKClient")
def test_wrong_token_use_is_rejected(
    mock_jwk_client,
    mock_decode,
):
    mock_signing_key = MagicMock()
    mock_signing_key.key = "public-key"

    mock_jwk_client.return_value.get_signing_key_from_jwt.return_value = (
        mock_signing_key
    )

    mock_decode.return_value = {
        "sub": "cognito-user-123",
        "client_id": CLIENT_ID,
        "token_use": "id",
        "exp": 9999999999,
        "iss": "test-issuer",
    }

    verifier = create_verifier()

    with pytest.raises(
        CognitoAuthenticationError,
        match="Cognito access token is required",
    ):
        verifier.verify_access_token("id-token")


@patch("app.auth.cognito.jwt.decode")
@patch("app.auth.cognito.PyJWKClient")
def test_wrong_client_id_is_rejected(
    mock_jwk_client,
    mock_decode,
):
    mock_signing_key = MagicMock()
    mock_signing_key.key = "public-key"

    mock_jwk_client.return_value.get_signing_key_from_jwt.return_value = (
        mock_signing_key
    )

    mock_decode.return_value = {
        "sub": "cognito-user-123",
        "client_id": "wrong-client-id",
        "token_use": "access",
        "exp": 9999999999,
        "iss": "test-issuer",
    }

    verifier = create_verifier()

    with pytest.raises(
        CognitoAuthenticationError,
        match="Token was not issued for this application",
    ):
        verifier.verify_access_token("wrong-client-token")


@patch("app.auth.cognito.jwt.decode")
@patch("app.auth.cognito.PyJWKClient")
def test_invalid_token_is_rejected(
    mock_jwk_client,
    mock_decode,
):
    mock_signing_key = MagicMock()
    mock_signing_key.key = "public-key"

    mock_jwk_client.return_value.get_signing_key_from_jwt.return_value = (
        mock_signing_key
    )

    mock_decode.side_effect = InvalidTokenError("Invalid token")

    verifier = create_verifier()

    with pytest.raises(
        CognitoAuthenticationError,
        match="Invalid or expired Cognito token",
    ):
        verifier.verify_access_token("invalid-token")


def test_empty_token_is_rejected():
    verifier = create_verifier()

    with pytest.raises(
        CognitoAuthenticationError,
        match="Authentication token is required",
    ):
        verifier.verify_access_token("")


def test_user_info_service_maps_cognito_attributes():
    client = MagicMock()
    client.get_user.return_value = {
        "UserAttributes": [
            {"Name": "sub", "Value": "cognito-user-123"},
            {"Name": "email", "Value": "authenticated@example.com"},
            {"Name": "given_name", "Value": "Authenticated"},
        ]
    }
    service = CognitoUserInfoService(client=client, region=REGION)

    attributes = service.get_attributes("valid-token")

    client.get_user.assert_called_once_with(AccessToken="valid-token")
    assert attributes == {
        "sub": "cognito-user-123",
        "email": "authenticated@example.com",
        "given_name": "Authenticated",
    }
