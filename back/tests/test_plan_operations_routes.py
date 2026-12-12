"""Plan access to inventory, sales reports, and attendance routes."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from unittest.mock import patch

from pg_client_mixin import PgClientTestCase

from app import models, security
from app import restaurant_groups as rg
from app.settings import settings


class TestPlanOperationsRoutes(PgClientTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.tenant = models.Tenant(
            name="Plan Operations Cafe", saas_subscription_status="none"
        )
        self.session.add(self.tenant)
        self.session.commit()
        self.session.refresh(self.tenant)
        self.owner = models.User(
            email="plan-operations@test.local",
            hashed_password=security.get_password_hash("secret"),
            full_name="Plan Owner",
            tenant_id=self.tenant.id,
            role=models.UserRole.owner,
        )
        self.session.add(self.owner)
        self.session.commit()
        self.session.refresh(self.owner)
        token = security.create_access_token(
            {
                "sub": self.owner.email,
                "tenant_id": self.tenant.id,
                "token_version": self.owner.token_version,
            },
            expires_delta=timedelta(minutes=30),
        )
        self.headers = {"Authorization": f"Bearer {token}"}

    def test_free_tenant_cannot_use_paid_operations(self) -> None:
        paths_and_capabilities = (
            ("/inventory/items", "inventory"),
            ("/reports/sales?from_date=2026-12-01&to_date=2026-12-12", "sales_reports"),
            ("/reports/work-sessions?from_date=2026-12-01&to_date=2026-12-12", "shift_planning"),
            ("/reports/attendance-excel?year=2026&month=12", "shift_planning"),
            ("/schedule", "shift_planning"),
            ("/users/me/work-session", "shift_planning"),
            ("/staff-contracts", "staff_contracts"),
            ("/staff-contract-templates", "staff_contracts"),
            ("/restaurant-group", "restaurant_groups"),
            ("/hub-fulfillments", "restaurant_groups"),
            ("/orders/1/payments", "split_bill"),
            ("/billing-customers", "customer_invoices"),
            ("/catalog", "supplier_catalog"),
        )
        with patch.object(settings, "saas_feature_enforcement_enabled", True):
            for path, capability in paths_and_capabilities:
                with self.subTest(path=path):
                    response = self.client.get(path, headers=self.headers)
                    self.assertEqual(response.status_code, 402, response.text)
                    self.assertEqual(response.json()["detail"]["code"], "plan_upgrade_required")
                    self.assertEqual(response.json()["detail"]["capability"], capability)

    def test_grandfathered_tenant_retains_access(self) -> None:
        self.tenant.saas_subscription_status = "grandfathered"
        self.session.add(self.tenant)
        self.session.commit()
        with patch.object(settings, "saas_feature_enforcement_enabled", True):
            inventory = self.client.get("/inventory/items", headers=self.headers)
            reports = self.client.get(
                "/reports/sales?from_date=2026-12-01&to_date=2026-12-12",
                headers=self.headers,
            )
        self.assertEqual(inventory.status_code, 200, inventory.text)
        self.assertEqual(reports.status_code, 200, reports.text)

    def test_free_tenant_cannot_join_tables(self) -> None:
        with patch.object(settings, "saas_feature_enforcement_enabled", True):
            response = self.client.post(
                "/table-groups", json={"table_ids": [1, 2]}, headers=self.headers
            )
        self.assertEqual(response.status_code, 402, response.text)
        self.assertEqual(response.json()["detail"]["capability"], "joined_tables")

    def test_enforcement_off_keeps_existing_access(self) -> None:
        with patch.object(settings, "saas_feature_enforcement_enabled", False):
            response = self.client.get("/inventory/items", headers=self.headers)
        self.assertEqual(response.status_code, 200, response.text)

    def test_core_stays_available_across_plan_lifecycle(self) -> None:
        now = datetime.now(timezone.utc)
        cases = (
            ("none", None, None, 402),
            ("trialing", now + timedelta(days=1), None, 200),
            ("trialing", now - timedelta(days=1), None, 402),
            ("active", None, now + timedelta(days=1), 200),
            ("active", None, now - timedelta(days=1), 402),
            ("grandfathered", None, None, 200),
        )
        with patch.object(settings, "saas_feature_enforcement_enabled", True):
            for status, trial_end, subscription_end, paid_status in cases:
                with self.subTest(status=status, paid_status=paid_status):
                    self.tenant.saas_subscription_status = status
                    self.tenant.saas_trial_ends_at = trial_end
                    self.tenant.saas_subscription_ends_at = subscription_end
                    self.session.add(self.tenant)
                    self.session.commit()
                    core = self.client.get("/tables", headers=self.headers)
                    paid = self.client.get("/inventory/items", headers=self.headers)
                    self.assertEqual(core.status_code, 200, core.text)
                    self.assertEqual(paid.status_code, paid_status, paid.text)

    def test_group_sharing_requires_pro_for_both_restaurants(self) -> None:
        other = models.Tenant(name="Second Cafe", saas_subscription_status="grandfathered")
        self.session.add(other)
        self.session.flush()
        group = models.RestaurantGroup(
            name="Cafe Group", join_code="plangroup123", share_products=True,
            share_customers=True,
        )
        self.session.add(group)
        self.session.flush()
        self.session.add(models.RestaurantGroupMember(group_id=group.id, tenant_id=self.tenant.id))
        self.session.add(models.RestaurantGroupMember(group_id=group.id, tenant_id=other.id))
        self.session.commit()

        with patch.object(settings, "saas_feature_enforcement_enabled", True):
            self.assertEqual(
                rg.accessible_product_tenant_ids(self.session, self.tenant.id),
                [self.tenant.id],
            )
            self.assertEqual(
                rg.accessible_product_tenant_ids(self.session, other.id),
                [other.id],
            )
            self.tenant.saas_subscription_status = "grandfathered"
            self.session.add(self.tenant)
            self.session.commit()
            self.assertCountEqual(
                rg.accessible_product_tenant_ids(self.session, other.id),
                [self.tenant.id, other.id],
            )
