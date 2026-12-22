from types import SimpleNamespace

import pytest

from app.models.subscription import (
    SubscriptionPlan,
    SubscriptionStatus,
)
from app.services.access_control import (
    UsageLimitExceededError,
    UserAccessService,
)


class FakeQuery:
    def __init__(self, result):
        self.result = result

    def filter(self, *args, **kwargs):
        return self

    def first(self):
        return self.result


class FakeDB:
    def __init__(
        self,
        subscription=None,
        usage=None,
    ):
        self.subscription = subscription
        self.usage = usage
        self.added = []
        self.committed = False

    def query(self, model):
        if model.__name__ == "UserSubscription":
            return FakeQuery(self.subscription)

        if model.__name__ == "UserUsage":
            return FakeQuery(self.usage)

        return FakeQuery(None)

    def add(self, value):
        self.added.append(value)
        self.usage = value

    def flush(self):
        pass

    def commit(self):
        self.committed = True

    def refresh(self, value):
        pass


def test_free_user_has_access_with_remaining_queries():
    usage = SimpleNamespace(
        query_count=2,
        query_allowance=5,
    )

    db = FakeDB(
        subscription=None,
        usage=usage,
    )

    service = UserAccessService()

    result = service.check_access(
        db=db,
        user_id="user-1",
    )

    assert result["allowed"] is True
    assert result["plan"] == "FREE"
    assert result["remaining_queries"] == 3


def test_free_user_limit_exceeded():
    usage = SimpleNamespace(
        query_count=5,
        query_allowance=5,
    )

    db = FakeDB(
        subscription=None,
        usage=usage,
    )

    service = UserAccessService()

    with pytest.raises(
        UsageLimitExceededError
    ):
        service.check_access(
            db=db,
            user_id="user-1",
        )


def test_active_premium_user_has_unlimited_access():
    subscription = SimpleNamespace(
        plan=SubscriptionPlan.PREMIUM.value,
        status=SubscriptionStatus.ACTIVE.value,
    )

    db = FakeDB(
        subscription=subscription,
    )

    service = UserAccessService()

    result = service.check_access(
        db=db,
        user_id="user-1",
    )

    assert result["allowed"] is True
    assert result["plan"] == "PREMIUM"
    assert result["remaining_queries"] is None


def test_successful_free_query_increments_usage():
    usage = SimpleNamespace(
        query_count=1,
        query_allowance=5,
    )

    db = FakeDB(
        subscription=None,
        usage=usage,
    )

    service = UserAccessService()

    result = service.record_successful_query(
        db=db,
        user_id="user-1",
    )

    assert usage.query_count == 2
    assert result["remaining_queries"] == 3
    assert db.committed is True


def test_premium_query_does_not_increment_usage():
    subscription = SimpleNamespace(
        plan=SubscriptionPlan.PREMIUM.value,
        status=SubscriptionStatus.ACTIVE.value,
    )

    db = FakeDB(
        subscription=subscription,
    )

    service = UserAccessService()

    result = service.record_successful_query(
        db=db,
        user_id="user-1",
    )

    assert result["plan"] == "PREMIUM"
    assert result["remaining_queries"] is None
    assert db.committed is False