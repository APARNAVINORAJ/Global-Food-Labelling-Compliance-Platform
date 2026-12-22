from sqlalchemy.orm import Session

from app.models.subscription import (
    SubscriptionPlan,
    SubscriptionStatus,
    UserSubscription,
)
from app.models.usage import UserUsage


class AccessControlError(Exception):
    """Base exception for subscription and usage access checks."""


class UsageLimitExceededError(AccessControlError):
    """Raised when a free user has exhausted the query allowance."""


class UserAccessService:
    """Handles subscription access and query usage."""

    def get_subscription(
        self,
        db: Session,
        user_id: str,
    ) -> UserSubscription | None:
        return (
            db.query(UserSubscription)
            .filter(UserSubscription.user_id == user_id)
            .first()
        )

    def get_usage(
        self,
        db: Session,
        user_id: str,
    ) -> UserUsage | None:
        return (
            db.query(UserUsage)
            .filter(UserUsage.user_id == user_id)
            .first()
        )

    def ensure_usage_record(
        self,
        db: Session,
        user_id: str,
    ) -> UserUsage:
        usage = self.get_usage(
            db=db,
            user_id=user_id,
        )

        if usage:
            return usage

        usage = UserUsage(
            user_id=user_id,
        )

        db.add(usage)
        db.flush()

        return usage

    def has_unlimited_access(
        self,
        subscription: UserSubscription | None,
    ) -> bool:
        if subscription is None:
            return False

        return (
            subscription.plan == SubscriptionPlan.PREMIUM.value
            and subscription.status == SubscriptionStatus.ACTIVE.value
        )

    def check_access(
        self,
        db: Session,
        user_id: str,
    ) -> dict:
        subscription = self.get_subscription(
            db=db,
            user_id=user_id,
        )

        if self.has_unlimited_access(subscription):
            return {
                "allowed": True,
                "plan": SubscriptionPlan.PREMIUM.value,
                "remaining_queries": None,
            }

        usage = self.ensure_usage_record(
            db=db,
            user_id=user_id,
        )

        remaining = max(
            usage.query_allowance - usage.query_count,
            0,
        )

        if remaining <= 0:
            raise UsageLimitExceededError(
                "Free query allowance has been exhausted."
            )

        return {
            "allowed": True,
            "plan": SubscriptionPlan.FREE.value,
            "remaining_queries": remaining,
        }

    def record_successful_query(
        self,
        db: Session,
        user_id: str,
    ) -> dict:
        subscription = self.get_subscription(
            db=db,
            user_id=user_id,
        )

        if self.has_unlimited_access(subscription):
            return {
                "plan": SubscriptionPlan.PREMIUM.value,
                "remaining_queries": None,
            }

        usage = self.ensure_usage_record(
            db=db,
            user_id=user_id,
        )

        usage.query_count += 1

        db.commit()
        db.refresh(usage)

        remaining = max(
            usage.query_allowance - usage.query_count,
            0,
        )

        return {
            "plan": SubscriptionPlan.FREE.value,
            "remaining_queries": remaining,
        }