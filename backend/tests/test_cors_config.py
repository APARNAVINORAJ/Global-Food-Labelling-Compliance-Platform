from app.core.config import get_cors_allowed_origins


def test_cors_origins_are_loaded_from_comma_separated_environment(monkeypatch):
    monkeypatch.setenv(
        "CORS_ALLOWED_ORIGINS",
        "https://app.example.com, https://admin.example.com",
    )

    assert get_cors_allowed_origins() == [
        "https://app.example.com",
        "https://admin.example.com",
    ]
