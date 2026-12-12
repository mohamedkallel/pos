"""Free/Pro capability contract and rollout behavior."""

from datetime import datetime, timedelta, timezone
from unittest.mock import Mock, patch

import pytest
from fastapi import HTTPException

from app import models
from app.plan_entitlements import (
    CAPABILITIES,
    FREE_CAPABILITIES,
    PAID_CAPABILITIES,
    effective_plan,
    entitlement_payload,
    require_entitlement,
    require_plan_capability,
    tenant_has_entitlement,
)
from app.saas_billing import subscription_payload


def _tenant(status: str, **kwargs) -> models.Tenant:
    return models.Tenant(name="Plan test", saas_subscription_status=status, **kwargs)


def test_effective_plan_uses_persisted_status_not_legacy_paywall_flag():
    now = datetime.now(timezone.utc)
    cases = (
        (_tenant("none"), "free"),
        (_tenant("canceled"), "free"),
        (_tenant("past_due"), "free"),
        (_tenant("grandfathered"), "pro"),
        (_tenant("active"), "pro"),
        (_tenant("active", saas_subscription_ends_at=now - timedelta(seconds=1)), "free"),
        (_tenant("trialing", saas_trial_ends_at=now + timedelta(days=1)), "pro"),
        (_tenant("trialing", saas_trial_ends_at=now - timedelta(seconds=1)), "free"),
        (_tenant("trialing"), "free"),
    )
    for tenant, expected in cases:
        assert effective_plan(tenant, now=now) == expected


def test_capability_map_keeps_core_service_free():
    assert not FREE_CAPABILITIES & PAID_CAPABILITIES
    assert CAPABILITIES == FREE_CAPABILITIES | PAID_CAPABILITIES
    free = _tenant("none")
    pro = _tenant("grandfathered")
    assert all(tenant_has_entitlement(free, cap) for cap in FREE_CAPABILITIES)
    assert all(not tenant_has_entitlement(free, cap) for cap in PAID_CAPABILITIES)
    assert all(tenant_has_entitlement(pro, cap) for cap in CAPABILITIES)
    assert entitlement_payload(free)["table_service"] is True
    assert entitlement_payload(free)["reservations"] is False
    with pytest.raises(ValueError, match="Unknown plan capability"):
        tenant_has_entitlement(free, "typo")


def test_require_entitlement_is_off_until_rollout_then_returns_stable_402():
    free = _tenant("none")
    session = Mock()
    session.get.return_value = free
    with patch("app.plan_entitlements.feature_enforcement_enabled", return_value=False):
        require_entitlement(session, 7, "reservations")
    session.get.assert_not_called()

    with patch("app.plan_entitlements.feature_enforcement_enabled", return_value=True):
        require_entitlement(session, 7, "table_service")
        with pytest.raises(HTTPException) as error:
            require_entitlement(session, 7, "reservations")
    assert error.value.status_code == 402
    assert error.value.detail["code"] == "plan_upgrade_required"
    assert error.value.detail["capability"] == "reservations"

    session.get.return_value = None
    with patch("app.plan_entitlements.feature_enforcement_enabled", return_value=True):
        with pytest.raises(HTTPException) as missing:
            require_entitlement(session, 7, "reservations")
    assert missing.value.status_code == 404


def test_subscription_response_adds_plan_without_removing_legacy_fields():
    free = _tenant("none")
    with patch("app.saas_billing.paywall_enabled", return_value=False), patch(
        "app.saas_billing.feature_enforcement_enabled", return_value=False
    ):
        payload = subscription_payload(free)
    assert payload["has_access"] is True
    assert payload["effective_plan"] == "free"
    assert payload["entitlements"]["table_service"] is True
    assert payload["entitlements"]["inventory"] is False
    assert payload["feature_enforcement_enabled"] is False


def test_staff_dependency_uses_the_same_plan_check():
    check = require_plan_capability("inventory")
    with patch("app.plan_entitlements.require_entitlement") as require:
        check(current_user=Mock(tenant_id=7), session=Mock())
    require.assert_called_once()
    assert require.call_args.args[1:] == (7, "inventory")
    with pytest.raises(HTTPException) as error:
        check(current_user=Mock(tenant_id=None), session=Mock())
    assert error.value.status_code == 403
