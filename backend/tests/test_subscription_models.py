from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.core.config import get_free_query_allowance
from app.models.database import Base
from app.models.subscription import (
    SubscriptionPlan,
    SubscriptionStatus,
    UserSubscription,
)
from app.models.usage import UserUsage
from app.models.user import User


def create_test_database():
    engine = create_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(engine)
    return engine


def test_subscription_defaults():
    engine = create_test_database()

    with Session(engine) as session:
        user = User(
            email="test@example.com",
            password_hash="hashed-password",
            first_name="Test",
            last_name="User",
        )

        session.add(user)
        session.flush()

        subscription = UserSubscription(
            user_id=user.id,
        )

        session.add(subscription)
        session.commit()

        assert subscription.plan == SubscriptionPlan.FREE.value
        assert subscription.status == SubscriptionStatus.FREE.value
        assert subscription.user_id == user.id


def test_usage_defaults():
    engine = create_test_database()

    with Session(engine) as session:
        user = User(
            email="usage@example.com",
            password_hash="hashed-password",
            first_name="Usage",
            last_name="User",
        )

        session.add(user)
        session.flush()

        usage = UserUsage(
            user_id=user.id,
        )

        session.add(usage)
        session.commit()

        assert usage.query_count == 0
        assert usage.query_allowance == get_free_query_allowance()
        assert usage.user_id == user.id


def test_default_free_query_allowance_is_100(monkeypatch):
    monkeypatch.delenv("FREE_QUERY_ALLOWANCE", raising=False)

    assert get_free_query_allowance() == 100


def test_free_query_allowance_configuration(monkeypatch):
    monkeypatch.setenv("FREE_QUERY_ALLOWANCE", "10")

    assert get_free_query_allowance() == 10


def test_usage_and_subscription_link_to_user():
    engine = create_test_database()

    with Session(engine) as session:
        user = User(
            email="linked@example.com",
            password_hash="hashed-password",
            first_name="Linked",
            last_name="User",
        )

        session.add(user)
        session.flush()

        subscription = UserSubscription(
            user_id=user.id,
        )

        usage = UserUsage(
            user_id=user.id,
        )

        session.add_all(
            [
                subscription,
                usage,
            ]
        )

        session.commit()

        assert subscription.user_id == user.id
        assert usage.user_id == user.id

def test_cognito_user_without_local_password():
    engine = create_test_database()

    with Session(engine) as session:
        user = User(
            email="cognito@example.com",
            cognito_sub="cognito-user-123",
            password_hash=None,
            first_name="Cognito",
            last_name="User",
        )

        session.add(user)
        session.commit()
        session.refresh(user)

        assert user.cognito_sub == "cognito-user-123"
        assert user.password_hash is None
        assert user.email == "cognito@example.com"
