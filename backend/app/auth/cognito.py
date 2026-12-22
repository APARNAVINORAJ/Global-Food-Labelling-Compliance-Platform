from typing import Any

import boto3
import jwt
from botocore.exceptions import BotoCoreError, ClientError
from jwt import PyJWKClient
from jwt.exceptions import ExpiredSignatureError, PyJWTError

from app.core.config import (
    get_cognito_client_id,
    get_cognito_region,
    get_cognito_user_pool_id,
)


class CognitoAuthenticationError(Exception):
    """Raised when Cognito authentication fails."""


class CognitoTokenExpiredError(CognitoAuthenticationError):
    """Raised when a Cognito token has expired."""


class CognitoUserInfoUnavailableError(Exception):
    """Raised when Cognito cannot return attributes for a verified user."""


class CognitoUserInfoService:
    """Resolve user attributes using a verified Cognito access token."""

    def __init__(self, client=None, region: str | None = None):
        self._client = client
        self.region = region or get_cognito_region()

    @property
    def client(self):
        if self._client is None:
            self._client = boto3.client("cognito-idp", region_name=self.region)
        return self._client

    def get_attributes(self, access_token: str) -> dict[str, str]:
        try:
            response = self.client.get_user(AccessToken=access_token)
        except ClientError as exc:
            code = exc.response.get("Error", {}).get("Code", "")
            if code in {"NotAuthorizedException", "UserNotFoundException"}:
                raise CognitoAuthenticationError(
                    "Invalid or expired Cognito token."
                ) from exc
            raise CognitoUserInfoUnavailableError(
                "Unable to retrieve Cognito user attributes."
            ) from exc
        except BotoCoreError as exc:
            raise CognitoUserInfoUnavailableError(
                "Unable to retrieve Cognito user attributes."
            ) from exc

        return {
            attribute["Name"]: attribute["Value"]
            for attribute in response.get("UserAttributes", [])
            if attribute.get("Name") and attribute.get("Value") is not None
        }


class CognitoTokenVerifier:
    """Verify JWT access tokens issued by AWS Cognito."""

    def __init__(
        self,
        user_pool_id: str | None = None,
        client_id: str | None = None,
        region: str | None = None,
    ):
        self.user_pool_id = user_pool_id or get_cognito_user_pool_id()
        self.client_id = client_id or get_cognito_client_id()
        self.region = region or get_cognito_region()

        if not self.user_pool_id:
            raise CognitoAuthenticationError(
                "COGNITO_USER_POOL_ID is not configured."
            )

        if not self.client_id:
            raise CognitoAuthenticationError(
                "COGNITO_CLIENT_ID is not configured."
            )

        self.issuer = (
            f"https://cognito-idp.{self.region}.amazonaws.com/"
            f"{self.user_pool_id}"
        )

        self.jwks_url = f"{self.issuer}/.well-known/jwks.json"

    def verify_access_token(self, token: str) -> dict[str, Any]:
        """Verify a Cognito access token and return its trusted claims."""

        if not token:
            raise CognitoAuthenticationError(
                "Authentication token is required."
            )

        try:
            jwks_client = PyJWKClient(self.jwks_url)
            signing_key = jwks_client.get_signing_key_from_jwt(token)

            claims = jwt.decode(
                token,
                signing_key.key,
                algorithms=["RS256"],
                issuer=self.issuer,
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

        except ExpiredSignatureError as exc:
            raise CognitoTokenExpiredError(
                "Cognito access token has expired."
            ) from exc

        except PyJWTError as exc:
            raise CognitoAuthenticationError(
                "Invalid or expired Cognito token."
            ) from exc

        if claims.get("token_use") != "access":
            raise CognitoAuthenticationError(
                "Cognito access token is required."
            )

        if claims.get("client_id") != self.client_id:
            raise CognitoAuthenticationError(
                "Token was not issued for this application."
            )

        return claims
