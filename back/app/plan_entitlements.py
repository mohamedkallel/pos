"""Restaurant plan capabilities, independent of staff role and UI preferences."""

from datetime import datetime, timezone
from typing import Annotated, Callable

from fastapi import Depends, HTTPException, status
from sqlmodel import Session

from . import models
from .db import get_session
from .security import get_current_user
from .settings import settings


FREE_CAPABILITIES = frozenset(
    {"menu", "table_service", "core_staff", "basic_settlement"}
)
PAID_CAPABILITIES = frozenset(
    {
        "reservations",
        "waiting_list",
        "delivery",
        "loyalty",
        "promotions",
        "newsletter",
        "inventory",
        "sales_reports",
        "shift_planning",
        "guest_feedback",
        "split_bill",
        "joined_tables",
        "customer_invoices",
        "staff_contracts",
        "restaurant_groups",
        "supplier_catalog",
        "online_payments",
    }
)
CAPABILITIES = FREE_CAPABILITIES | PAID_CAPABILITIES


def feature_enforcement_enabled() -> bool:
    """Remain off until all paid entry points have a capability check."""
    return bool(settings.saas_feature_enforcement_enabled)


def _aware(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value


def effective_plan(
    tenant: models.Tenant | None, *, now: datetime | None = None
) -> str:
    """Resolve Free or Pro from persisted status, even while enforcement is off."""
    if tenant is None:
        return "free"
    current_time = now or datetime.now(timezone.utc)
    subscription_status = (tenant.saas_subscription_status or "none").strip().lower()
    if subscription_status == "grandfathered":
        return "pro"
    if subscription_status == "active":
        ends_at = _aware(tenant.saas_subscription_ends_at)
        return "pro" if ends_at is None or ends_at > current_time else "free"
    if subscription_status == "trialing":
        ends_at = _aware(tenant.saas_trial_ends_at)
        return "pro" if ends_at is not None and ends_at > current_time else "free"
    return "free"


def tenant_has_entitlement(tenant: models.Tenant | None, capability: str) -> bool:
    if capability not in CAPABILITIES:
        raise ValueError(f"Unknown plan capability: {capability}")
    if tenant is None:
        return False
    return capability in FREE_CAPABILITIES or effective_plan(tenant) == "pro"


def entitlement_payload(tenant: models.Tenant) -> dict[str, bool]:
    return {key: tenant_has_entitlement(tenant, key) for key in sorted(CAPABILITIES)}


def require_entitlement(session: Session, tenant_id: int, capability: str) -> None:
    """Enforce a paid capability after a route has resolved the target tenant."""
    if capability not in CAPABILITIES:
        raise ValueError(f"Unknown plan capability: {capability}")
    if not feature_enforcement_enabled():
        return
    tenant = session.get(models.Tenant, tenant_id)
    if tenant is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Tenant not found")
    if tenant_has_entitlement(tenant, capability):
        return
    raise HTTPException(
        status_code=status.HTTP_402_PAYMENT_REQUIRED,
        detail={
            "code": "plan_upgrade_required",
            "capability": capability,
            "message": "This feature requires Pro.",
        },
    )


def require_plan_capability(capability: str) -> Callable[..., None]:
    """FastAPI dependency for authenticated tenant routes; role checks still apply."""
    if capability not in CAPABILITIES:
        raise ValueError(f"Unknown plan capability: {capability}")

    def check(
        current_user: Annotated[models.User, Depends(get_current_user)],
        session: Session = Depends(get_session),
    ) -> None:
        if current_user.tenant_id is None:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Restaurant account required",
            )
        require_entitlement(session, current_user.tenant_id, capability)

    return check
