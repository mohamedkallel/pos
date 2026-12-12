"""Tenant data export and purge (owner-only)."""

from __future__ import annotations

import io
import json
import zipfile
from datetime import timedelta

import unittest

from pg_client_mixin import PgClientTestCase
from sqlmodel import Session, select

from app import models, security
from app.db import engine


def _bearer_headers(user: models.User) -> dict[str, str]:
    data = {
        "sub": user.email,
        "tenant_id": user.tenant_id,
        "provider_id": getattr(user, "provider_id", None),
        "token_version": user.token_version,
    }
    token = security.create_access_token(data, expires_delta=timedelta(minutes=30))
    return {"Authorization": f"Bearer {token}"}


class TestTenantLifecycle(PgClientTestCase):
    def setUp(self) -> None:
        super().setUp()
        tenant = models.Tenant(name="Lifecycle Café")
        self.session.add(tenant)
        self.session.commit()
        self.session.refresh(tenant)
        self.tenant_id = tenant.id

        self.owner = models.User(
            email="tl-owner@test.local",
            hashed_password=security.get_password_hash("secret"),
            full_name="Owner O",
            tenant_id=self.tenant_id,
            role=models.UserRole.owner,
        )
        self.admin = models.User(
            email="tl-admin@test.local",
            hashed_password=security.get_password_hash("secret"),
            full_name="Admin A",
            tenant_id=self.tenant_id,
            role=models.UserRole.admin,
        )
        self.session.add(self.owner)
        self.session.add(self.admin)
        self.session.commit()
        self.session.refresh(self.owner)
        self.session.refresh(self.admin)

    def test_export_forbidden_for_admin(self) -> None:
        r = self.client.get("/tenant/data-export", headers=_bearer_headers(self.admin))
        self.assertEqual(r.status_code, 403, r.text)

    def test_export_zip_for_owner_contains_json(self) -> None:
        r = self.client.get("/tenant/data-export", headers=_bearer_headers(self.owner))
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.headers.get("content-type", "").split(";")[0], "application/zip")
        zf = zipfile.ZipFile(io.BytesIO(r.content))
        names = zf.namelist()
        self.assertIn("tenant-export.json", names)
        data = json.loads(zf.read("tenant-export.json").decode("utf-8"))
        self.assertEqual(data.get("export_version"), 1)
        self.assertEqual(data["tenant"]["name"], "Lifecycle Café")
        self.assertTrue(any(u.get("email") == "tl-owner@test.local" for u in data["users"]))

    def test_export_preserves_growth_records_without_bearer_tokens(self) -> None:
        program = models.LoyaltyProgram(tenant_id=self.tenant_id, enabled=True)
        self.session.add(program)
        self.session.flush()
        member = models.LoyaltyMembership(
            tenant_id=self.tenant_id,
            program_id=program.id,
            display_name="Member",
            email="member@amvara.de",
            member_token="owner-card-token",
            referral_code="OWNER-REF",
            apple_auth_token="wallet-auth-token",
        )
        campaign = models.NewsletterCampaign(
            tenant_id=self.tenant_id,
            subject="News",
            body_html="<p>Hello</p>",
        )
        self.session.add(member)
        self.session.add(campaign)
        self.session.add(models.PricePromotion(
            tenant_id=self.tenant_id,
            name="Discount",
            percent_off=10,
            category="Drinks",
        ))
        self.session.flush()
        self.session.add(models.LoyaltyLedgerEntry(
            tenant_id=self.tenant_id,
            membership_id=member.id,
            entry_type="earn",
            units=1,
            balance_after=1,
        ))
        self.session.add(models.NewsletterRecipient(
            campaign_id=campaign.id,
            email="member@amvara.de",
            tracking_token="tracking-001",
        ))
        self.session.commit()

        response = self.client.get("/tenant/data-export", headers=_bearer_headers(self.owner))
        self.assertEqual(response.status_code, 200, response.text)
        archive = zipfile.ZipFile(io.BytesIO(response.content))
        data = json.loads(archive.read("tenant-export.json"))
        self.assertEqual(len(data["loyalty_programs"]), 1)
        self.assertEqual(len(data["loyalty_memberships"]), 1)
        self.assertEqual(len(data["loyalty_ledger_entries"]), 1)
        self.assertEqual(len(data["price_promotions"]), 1)
        self.assertEqual(len(data["newsletter_campaigns"]), 1)
        self.assertEqual(len(data["newsletter_recipients"]), 1)
        self.assertNotIn("member_token", data["loyalty_memberships"][0])
        self.assertNotIn("apple_auth_token", data["loyalty_memberships"][0])
        self.assertNotIn("tracking_token", data["newsletter_recipients"][0])

    def test_purge_wrong_name_rejected(self) -> None:
        r = self.client.post(
            "/tenant/purge",
            headers=_bearer_headers(self.owner),
            json={"confirm_tenant_name": "Wrong Name"},
        )
        self.assertEqual(r.status_code, 400, r.text)

    def test_purge_deletes_tenant(self) -> None:
        r = self.client.post(
            "/tenant/purge",
            headers=_bearer_headers(self.owner),
            json={"confirm_tenant_name": "Lifecycle Café"},
        )
        self.assertEqual(r.status_code, 200, r.text)
        # Use a fresh session so we assert the route committed, not just flushed in-request.
        with Session(engine) as verify_session:
            self.assertIsNone(verify_session.get(models.Tenant, self.tenant_id))
            self.assertIsNone(
                verify_session.exec(
                    select(models.User).where(models.User.id == self.owner.id)
                ).first()
            )


if __name__ == "__main__":
    unittest.main()
