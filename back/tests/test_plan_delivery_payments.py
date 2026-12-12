"""Free/Pro checks at delivery and guest checkout entry points."""

from unittest.mock import Mock, patch

import pytest
from fastapi import HTTPException
from starlette.requests import Request
from starlette.responses import Response

from app import models
from app.main import (
    _public_menu_payment_options,
    _resolve_guest_payment_order,
    get_public_satisfecho_delivery_config,
    update_tenant_settings,
)


def _free_tenant() -> models.Tenant:
    return models.Tenant(id=7, name="Free restaurant", saas_subscription_status="none")


def test_public_delivery_config_requires_pro_when_enforced():
    session = Mock()
    session.get.return_value = _free_tenant()
    with patch("app.plan_entitlements.feature_enforcement_enabled", return_value=True):
        with pytest.raises(HTTPException) as error:
            get_public_satisfecho_delivery_config(
                request=Request(
                    {"type": "http", "method": "GET", "path": "/", "headers": [], "client": ("127.0.0.1", 1)}
                ),
                response=Response(),
                tenant_id=7,
                session=session,
            )
    assert error.value.status_code == 402
    assert error.value.detail["capability"] == "delivery"


def test_guest_checkout_checks_plan_after_valid_table_token():
    table = models.Table(id=3, tenant_id=7, name="T01", token="valid-token")
    order = models.Order(id=9, tenant_id=7, table_id=3)
    session = Mock()
    session.exec.return_value.first.side_effect = [table, order]
    session.get.return_value = _free_tenant()
    with patch("app.plan_entitlements.feature_enforcement_enabled", return_value=True):
        with pytest.raises(HTTPException) as error:
            _resolve_guest_payment_order(
                session, 9, table_token="valid-token", public_order_token=None
            )
    assert error.value.status_code == 402
    assert error.value.detail["capability"] == "online_payments"


def test_guest_payment_labels_keep_cash_and_terminal_for_free_plan():
    tenant = _free_tenant()
    tenant.currency_code = "EUR"
    tenant.stripe_publishable_key = "configured"
    tenant.revolut_merchant_secret = "configured"
    with patch("app.main.feature_enforcement_enabled", return_value=True):
        options = _public_menu_payment_options(tenant)
    assert options == {
        "cash": True,
        "card_terminal": True,
        "stripe": False,
        "revolut": False,
    }


def test_tnd_online_checkout_remains_unavailable_for_pro_plan():
    tenant = models.Tenant(
        id=8,
        name="Pro restaurant",
        saas_subscription_status="grandfathered",
        currency_code="TND",
        stripe_publishable_key="configured",
        revolut_merchant_secret="configured",
    )
    with patch("app.main.feature_enforcement_enabled", return_value=True):
        options = _public_menu_payment_options(tenant)
    assert options["stripe"] is False
    assert options["revolut"] is False


@pytest.mark.parametrize(
    ("settings_change", "capability"),
    [
        ({"delivery_fee_cents": 500}, "delivery"),
        ({"stripe_publishable_key": "configured"}, "online_payments"),
    ],
)
def test_shared_settings_endpoint_checks_only_paid_settings(settings_change, capability):
    session = Mock()
    session.exec.return_value.first.return_value = _free_tenant()
    session.get.return_value = _free_tenant()
    request = Request(
        {"type": "http", "method": "PUT", "path": "/tenant/settings", "headers": [], "client": ("127.0.0.1", 1)}
    )
    with patch("app.plan_entitlements.feature_enforcement_enabled", return_value=True):
        with pytest.raises(HTTPException) as error:
            update_tenant_settings(
                request=request,
                response=Response(),
                tenant_update=models.TenantUpdate(**settings_change),
                current_user=models.User(id=2, tenant_id=7, role=models.UserRole.owner),
                session=session,
            )
    assert error.value.status_code == 402
    assert error.value.detail["capability"] == capability
