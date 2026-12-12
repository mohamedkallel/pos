"""Growth routes remain available to Pro, while Free keeps table service."""

from datetime import datetime, timedelta, timezone
from unittest.mock import Mock, patch

from pg_client_mixin import PgClientTestCase

from app import loyalty_service, models, newsletter_worker, promo_service, security


def _headers(user: models.User) -> dict[str, str]:
    token = security.create_access_token(
        {
            "sub": user.email,
            "tenant_id": user.tenant_id,
            "provider_id": None,
            "token_version": user.token_version,
        },
        expires_delta=timedelta(minutes=30),
    )
    return {"Authorization": f"Bearer {token}"}


class TestProGrowthGates(PgClientTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.tenant = models.Tenant(name="Growth gates", saas_subscription_status="none")
        self.session.add(self.tenant)
        self.session.commit()
        self.session.refresh(self.tenant)
        self.owner = models.User(
            email="growth-owner@amvara.de",
            hashed_password=security.get_password_hash("test"),
            full_name="Growth Owner",
            role=models.UserRole.owner,
            tenant_id=self.tenant.id,
        )
        self.session.add(self.owner)
        self.session.commit()
        self.session.refresh(self.owner)

    def test_free_denied_and_grandfathered_pro_allowed(self) -> None:
        routes = [
            ("get", f"/public/tenants/{self.tenant.id}/loyalty", None, "loyalty"),
            ("get", f"/loyalty/program", _headers(self.owner), "loyalty"),
            ("get", "/promos", _headers(self.owner), "promotions"),
            ("get", "/tenant/newsletter/audience", _headers(self.owner), "newsletter"),
            ("post", f"/public/tenants/{self.tenant.id}/guest-feedback", None, "guest_feedback"),
            ("get", "/tenant/guest-feedback", _headers(self.owner), "guest_feedback"),
        ]
        with patch("app.plan_entitlements.feature_enforcement_enabled", return_value=True):
            for method, path, headers, capability in routes:
                response = self.client.request(method, path, headers=headers, json={"rating": 5} if method == "post" else None)
                self.assertEqual(response.status_code, 402, (path, response.text))
                self.assertEqual(response.json()["detail"]["capability"], capability)

            exported = self.client.get(
                "/tenant/guest-feedback/export", headers=_headers(self.owner)
            )
            self.assertEqual(exported.status_code, 200, exported.text)

            self.tenant.saas_subscription_status = "grandfathered"
            self.session.add(self.tenant)
            self.session.commit()
            for method, path, headers, _capability in routes:
                response = self.client.request(method, path, headers=headers, json={"rating": 5} if method == "post" else None)
                self.assertNotEqual(response.status_code, 402, (path, response.text))

    def test_rollout_off_keeps_existing_routes(self) -> None:
        with patch("app.plan_entitlements.feature_enforcement_enabled", return_value=False):
            response = self.client.get("/promos", headers=_headers(self.owner))
        self.assertEqual(response.status_code, 200, response.text)


def test_promotions_stop_discounting_after_downgrade() -> None:
    tenant = models.Tenant(name="Free", saas_subscription_status="none")
    session = Mock()
    session.get.return_value = tenant
    promo = models.PricePromotion(
        tenant_id=1, name="Old offer", percent_off=20, category="Drinks", enabled=True
    )
    with patch("app.promo_service.feature_enforcement_enabled", return_value=True):
        assert promo_service.eligible_promos(session, tenant_id=1) == []
        result = promo_service.resolve_line_price(
            session, tenant_id=1, list_price_cents=1000,
            product_category="Drinks", eligible=[promo],
        )
    assert result["price_cents"] == 1000
    assert result["promo_id"] is None


def test_loyalty_earn_stops_after_downgrade() -> None:
    tenant = models.Tenant(name="Free", saas_subscription_status="none")
    session = Mock()
    session.get.return_value = tenant
    order = models.Order(
        id=4, tenant_id=1, loyalty_membership_id=2,
        paid_at=datetime.now(timezone.utc),
    )
    with patch("app.loyalty_service.feature_enforcement_enabled", return_value=True):
        assert loyalty_service.award_on_order_paid(session, order) is None
    session.exec.assert_not_called()


def test_newsletter_worker_pauses_queued_campaign_for_free_tenant() -> None:
    campaign = models.NewsletterCampaign(tenant_id=1, status="queued")
    session = Mock()
    session.exec.return_value.all.return_value = [campaign]
    with patch("app.newsletter_worker.feature_enforcement_enabled", return_value=True), patch(
        "app.newsletter_worker.tenant_has_entitlement", return_value=False
    ):
        assert newsletter_worker._pick_next_recipient(session) is None
    assert session.exec.call_count == 1
