from unittest.mock import patch

import pytest

from app.core.config import (
    build_database_url,
    get_database_secret_name,
    get_database_url,
)


def test_build_database_url():
    url = build_database_url(
        host="database.example.com",
        port=5432,
        database="gfl_db",
        username="gfl_user",
        password="secret-password",
    )

    assert url.drivername == "postgresql+psycopg"
    assert url.host == "database.example.com"
    assert url.port == 5432
    assert url.database == "gfl_db"
    assert url.username == "gfl_user"
    assert url.password == "secret-password"


def test_database_url_uses_local_configuration_without_secret():
    with patch(
        "app.core.config.get_database_secret_name",
        return_value="",
    ):
        url = get_database_url()

    assert url == __import__(
        "app.core.config",
        fromlist=["settings"],
    ).settings.database_url


def test_database_url_uses_secrets_manager():
    secret = {
        "host": "rds.example.com",
        "port": 5432,
        "dbname": "production_db",
        "username": "production_user",
        "password": "production-password",
    }

    with patch(
        "app.core.config.get_database_secret_name",
        return_value="database-secret",
    ), patch(
        "app.services.secrets_manager.get_secret",
        return_value=secret,
    ):
        url = get_database_url()

    assert url.host == "rds.example.com"
    assert url.port == 5432
    assert url.database == "production_db"
    assert url.username == "production_user"
    assert url.password == "production-password"


def test_database_secret_requires_all_fields():
    incomplete_secret = {
        "host": "rds.example.com",
        "port": 5432,
        "dbname": "production_db",
        "username": "production_user",
    }

    with patch(
        "app.core.config.get_database_secret_name",
        return_value="database-secret",
    ), patch(
        "app.services.secrets_manager.get_secret",
        return_value=incomplete_secret,
    ):
        with pytest.raises(
            ValueError,
            match="password",
        ):
            get_database_url()


def test_database_secret_name_supports_ecs_secret_arn(monkeypatch):
    monkeypatch.delenv(
        "DATABASE_SECRET_NAME",
        raising=False,
    )

    monkeypatch.setenv(
        "DB_SECRET_ARN",
        "arn:aws:secretsmanager:ap-southeast-2:123456789012:"
        "secret:fsanz-db",
    )

    assert get_database_secret_name().endswith(
        "secret:fsanz-db"
    )