import os

from typing import Any

from dotenv import load_dotenv
from sqlalchemy.engine import URL


load_dotenv()


class Settings:
    """Central application configuration."""

    # Application
    APP_NAME = os.getenv(
        "APP_NAME",
        "Global Food Labelling Compliance API",
    )
    APP_ENV = os.getenv("APP_ENV", "local")
    DEBUG = os.getenv("DEBUG", "false").lower() == "true"

    CORS_ALLOWED_ORIGINS = os.getenv(
        "CORS_ALLOWED_ORIGINS",
        "http://localhost:5173,http://127.0.0.1:5173",
    )

    # PostgreSQL
    POSTGRES_HOST = os.getenv(
        "POSTGRES_HOST",
        os.getenv("DB_HOST", "localhost"),
    )

    POSTGRES_PORT = int(
        os.getenv(
            "POSTGRES_PORT",
            os.getenv("DB_PORT", "5432"),
        )
    )

    POSTGRES_DB = os.getenv(
        "POSTGRES_DB",
        os.getenv("DB_NAME"),
    )

    POSTGRES_USER = os.getenv("POSTGRES_USER")
    POSTGRES_PASSWORD = os.getenv("POSTGRES_PASSWORD")

    # AWS
    AWS_REGION = os.getenv(
        "AWS_REGION",
        "ap-southeast-2",
    )

    DATABASE_SECRET_NAME = os.getenv(
        "DATABASE_SECRET_NAME",
        os.getenv("DB_SECRET_ARN", ""),
    ).strip()

    # Amazon Bedrock
    BEDROCK_MODEL_ID = os.getenv(
        "BEDROCK_MODEL_ID",
        "",
    ).strip()

    BEDROCK_MAX_TOKENS = int(
        os.getenv("BEDROCK_MAX_TOKENS", "2048")
    )

    BEDROCK_TEMPERATURE = float(
        os.getenv("BEDROCK_TEMPERATURE", "0.2")
    )

    # Amazon Bedrock Embeddings
    BEDROCK_EMBEDDING_MODEL_ID = os.getenv(
        "BEDROCK_EMBEDDING_MODEL_ID",
        "",
    ).strip()

    BEDROCK_EMBEDDING_DIMENSIONS = int(
        os.getenv("BEDROCK_EMBEDDING_DIMENSIONS", "1024")
    )

    BEDROCK_EMBEDDING_NORMALIZE = os.getenv(
        "BEDROCK_EMBEDDING_NORMALIZE",
        "true",
    ).lower() == "true"

    BEDROCK_VISION_MODEL_ID = os.getenv(
        "BEDROCK_VISION_MODEL_ID",
        "",
    ).strip()

    # Pinecone
    PINECONE_API_KEY = os.getenv(
        "PINECONE_API_KEY",
        "",
    ).strip()

    PINECONE_INDEX_NAME = os.getenv(
        "PINECONE_INDEX_NAME",
        "",
    ).strip()

    PINECONE_NAMESPACE = os.getenv(
        "PINECONE_NAMESPACE",
        "regulations",
    ).strip()

    # Amazon S3
    S3_BUCKET_NAME = os.getenv(
        "S3_BUCKET_NAME"
    )

    # Usage / Subscription
    FREE_QUERY_ALLOWANCE = int(
        os.getenv("FREE_QUERY_ALLOWANCE", "100")
    )

    # AWS Cognito
    COGNITO_USER_POOL_ID = os.getenv(
        "COGNITO_USER_POOL_ID",
        "",
    ).strip()

    COGNITO_CLIENT_ID = os.getenv(
        "COGNITO_CLIENT_ID",
        "",
    ).strip()

    COGNITO_REGION = os.getenv(
        "COGNITO_REGION",
        os.getenv("AWS_REGION", "ap-southeast-2"),
    ).strip()
    COGNITO_USER_GROUP = os.getenv(
        "COGNITO_USER_GROUP",
        "User",
    ).strip()

    COGNITO_ADMIN_GROUP = os.getenv(
        "COGNITO_ADMIN_GROUP",
        "Admin",
    ).strip()

    @property
    def database_url(self) -> URL:
        return URL.create(
            drivername="postgresql+psycopg",
            username=self.POSTGRES_USER,
            password=self.POSTGRES_PASSWORD,
            host=self.POSTGRES_HOST,
            port=self.POSTGRES_PORT,
            database=self.POSTGRES_DB,
        )


settings = Settings()


def build_database_url(
    host: str,
    port: int | str,
    database: str,
    username: str,
    password: str,
) -> URL:
    """Build a PostgreSQL SQLAlchemy URL."""

    return URL.create(
        drivername="postgresql+psycopg",
        username=username,
        password=password,
        host=host,
        port=int(port),
        database=database,
    )


def get_database_url() -> URL:
    """
    Resolve the database URL.

    Local development uses POSTGRES_* environment variables.

    AWS runtime uses:
    - DB_HOST, DB_PORT and DB_NAME from ECS environment variables
    - username and password from AWS Secrets Manager

    Secret values for host, port and dbname are kept as fallbacks
    for compatibility with other environments.
    """

    secret_name = get_database_secret_name()

    if not secret_name:
        return settings.database_url

    from app.services.secrets_manager import get_secret

    secret: dict[str, Any] = get_secret(secret_name)

    # Database connection details are supplied by ECS.
    # Secret values are kept as fallbacks if available.
    host = os.getenv("DB_HOST") or secret.get("host")
    port = os.getenv("DB_PORT") or secret.get("port")
    database = os.getenv("DB_NAME") or secret.get("dbname")

    # Credentials remain securely stored in Secrets Manager.
    username = secret.get("username")
    password = secret.get("password")

    database_values = {
        "host": host,
        "port": port,
        "dbname": database,
        "username": username,
        "password": password,
    }

    missing_fields = [
        field
        for field, value in database_values.items()
        if value in (None, "")
    ]

    if missing_fields:
        raise ValueError(
            "Database configuration is missing required fields: "
            + ", ".join(missing_fields)
        )

    return build_database_url(
        host=host,
        port=port,
        database=database,
        username=username,
        password=password,
    )


def get_aws_region() -> str:
    return settings.AWS_REGION


def get_cors_allowed_origins() -> list[str]:
    return [
        origin.strip()
        for origin in os.getenv(
            "CORS_ALLOWED_ORIGINS",
            settings.CORS_ALLOWED_ORIGINS,
        ).split(",")
        if origin.strip()
    ]


def get_database_secret_name() -> str:
    return os.getenv(
        "DATABASE_SECRET_NAME",
        os.getenv(
            "DB_SECRET_ARN",
            settings.DATABASE_SECRET_NAME,
        ),
    ).strip()


def get_regulatory_s3_bucket() -> str:
    return os.getenv(
        "REGULATORY_S3_BUCKET",
        "",
    )


def get_regulatory_s3_prefix() -> str:
    return os.getenv(
        "REGULATORY_S3_PREFIX",
        "regulations",
    )


def get_bedrock_model_id() -> str:
    return settings.BEDROCK_MODEL_ID


def get_bedrock_max_tokens() -> int:
    return settings.BEDROCK_MAX_TOKENS


def get_bedrock_temperature() -> float:
    return settings.BEDROCK_TEMPERATURE


def get_bedrock_embedding_model_id() -> str:
    return settings.BEDROCK_EMBEDDING_MODEL_ID


def get_bedrock_embedding_dimensions() -> int:
    return settings.BEDROCK_EMBEDDING_DIMENSIONS


def get_bedrock_embedding_normalize() -> bool:
    return settings.BEDROCK_EMBEDDING_NORMALIZE


def get_bedrock_vision_model_id() -> str:
    return settings.BEDROCK_VISION_MODEL_ID


def get_pinecone_api_key() -> str:
    return settings.PINECONE_API_KEY


def get_pinecone_index_name() -> str:
    return settings.PINECONE_INDEX_NAME


def get_pinecone_namespace() -> str:
    return settings.PINECONE_NAMESPACE


def get_free_query_allowance() -> int:
    return int(os.getenv("FREE_QUERY_ALLOWANCE", "100"))


def get_cognito_user_pool_id() -> str:
    return settings.COGNITO_USER_POOL_ID


def get_cognito_client_id() -> str:
    return settings.COGNITO_CLIENT_ID


def get_cognito_region() -> str:
    return settings.COGNITO_REGION


def get_cognito_user_group() -> str:
    return settings.COGNITO_USER_GROUP


def get_cognito_admin_group() -> str:
    return settings.COGNITO_ADMIN_GROUP
