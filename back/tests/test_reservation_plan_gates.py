"""Reservation and waiting-list API gates during the Free/Pro rollout."""

from datetime import date, datetime, time, timedelta
from unittest.mock import patch

from fastapi import HTTPException
from pg_client_mixin import PgClientTestCase

from app import models, security
from app.reservation_reminder_heartbeat import _collect_due_reminders


def _bearer_headers(user: models.User) -> dict[str, str]:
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


class TestReservationPlanGates(PgClientTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.tenant = models.Tenant(
            name="Free Plan Cafe", timezone="UTC", saas_subscription_status="none"
        )
        self.session.add(self.tenant)
        self.session.commit()
        self.session.refresh(self.tenant)
        self.admin = models.User(
            email="plan-reservations-admin@amvara.de",
            hashed_password=security.get_password_hash("x"),
            full_name="Owner",
            role=models.UserRole.admin,
            tenant_id=self.tenant.id,
        )
        self.session.add(self.admin)
        self.session.commit()
        self.session.refresh(self.admin)
        self.headers = _bearer_headers(self.admin)

    def _assert_upgrade(self, response, capability: str) -> None:
        self.assertEqual(response.status_code, 402, response.text)
        self.assertEqual(response.json()["detail"]["code"], "plan_upgrade_required")
        self.assertEqual(response.json()["detail"]["capability"], capability)

    @patch("app.plan_entitlements.feature_enforcement_enabled", return_value=True)
    def test_free_blocks_public_and_staff_reservations(self, _enforcement) -> None:
        self._assert_upgrade(
            self.client.get(
                "/reservations/book-calendar",
                params={"tenant_id": self.tenant.id, "year": 2027, "month": 1},
            ),
            "reservations",
        )
        self._assert_upgrade(
            self.client.get("/reservations", headers=self.headers), "reservations"
        )
        self._assert_upgrade(
            self.client.get(f"/public/tenants/{self.tenant.id}/reservation-agent"),
            "reservations",
        )
        self._assert_upgrade(
            self.client.post(
                "/reservations",
                json={
                    "tenant_id": self.tenant.id,
                    "customer_name": "Guest",
                    "customer_phone": "+34600111222",
                    "reservation_date": (date.today() + timedelta(days=7)).isoformat(),
                    "reservation_time": "19:00",
                    "party_size": 2,
                },
            ),
            "reservations",
        )
        self._assert_upgrade(
            self.client.post("/reservations/1/send-reminder", headers=self.headers),
            "reservations",
        )
        self._assert_upgrade(
            self.client.post(
                "/tenant/settings/test-reservation-confirmation-email",
                headers=self.headers,
                json={},
            ),
            "reservations",
        )

    @patch("app.plan_entitlements.feature_enforcement_enabled", return_value=True)
    def test_free_blocks_existing_public_reservation_by_token(self, _enforcement) -> None:
        reservation = models.Reservation(
            tenant_id=self.tenant.id,
            customer_name="Existing Guest",
            customer_phone="+34600111222",
            reservation_date=date.today() + timedelta(days=7),
            reservation_time=time(19, 0),
            party_size=2,
            token="existing-free-reservation-token",
        )
        self.session.add(reservation)
        self.session.commit()
        self.session.refresh(reservation)
        self._assert_upgrade(
            self.client.get("/reservations/by-token", params={"token": reservation.token}),
            "reservations",
        )
        self._assert_upgrade(
            self.client.put(
                f"/reservations/{reservation.id}/cancel", params={"token": reservation.token}
            ),
            "reservations",
        )

    @patch("app.plan_entitlements.feature_enforcement_enabled", return_value=True)
    def test_free_blocks_public_and_staff_waiting_list(self, _enforcement) -> None:
        body = {"customer_name": "Guest", "party_size": 2, "customer_phone": "+34600111222"}
        self._assert_upgrade(
            self.client.post(f"/public/tenants/{self.tenant.id}/waiting-list", json=body),
            "waiting_list",
        )
        self._assert_upgrade(
            self.client.post("/waiting-list", headers=self.headers, json=body),
            "waiting_list",
        )
        self._assert_upgrade(
            self.client.get("/waiting-list", headers=self.headers), "waiting_list"
        )

    @patch("app.plan_entitlements.feature_enforcement_enabled", return_value=True)
    def test_grandfathered_tenant_can_use_both_features(self, _enforcement) -> None:
        self.tenant.saas_subscription_status = "grandfathered"
        self.session.add(self.tenant)
        self.session.commit()
        calendar = self.client.get(
            "/reservations/book-calendar",
            params={"tenant_id": self.tenant.id, "year": 2027, "month": 1},
        )
        self.assertEqual(calendar.status_code, 200, calendar.text)
        waiting = self.client.get("/waiting-list", headers=self.headers)
        self.assertEqual(waiting.status_code, 200, waiting.text)

    @patch("app.plan_entitlements.feature_enforcement_enabled", return_value=False)
    def test_rollout_off_preserves_existing_routes(self, _enforcement) -> None:
        calendar = self.client.get(
            "/reservations/book-calendar",
            params={"tenant_id": self.tenant.id, "year": 2027, "month": 1},
        )
        self.assertEqual(calendar.status_code, 200, calendar.text)
        waiting = self.client.get("/waiting-list", headers=self.headers)
        self.assertEqual(waiting.status_code, 200, waiting.text)

    def test_background_reminders_skip_free_tenants(self) -> None:
        self.tenant.reservation_reminder_24h_enabled = True
        self.session.add(self.tenant)
        reservation = models.Reservation(
            tenant_id=self.tenant.id,
            customer_name="Reminder Guest",
            customer_phone="+34600111222",
            customer_email="reminder-guest@amvara.de",
            reservation_date=date(2027, 1, 2),
            reservation_time=time(12, 0),
            party_size=2,
        )
        self.session.add(reservation)
        self.session.commit()
        with patch(
            "app.reservation_reminder_heartbeat._tenant_now",
            return_value=datetime(2027, 1, 1, 12, 0),
        ):
            with patch("app.reservation_reminder_heartbeat.require_entitlement"):
                self.assertEqual(len(_collect_due_reminders(self.session)), 1)
            with patch(
                "app.reservation_reminder_heartbeat.require_entitlement",
                side_effect=HTTPException(status_code=402),
            ):
                self.assertEqual(_collect_due_reminders(self.session), [])
