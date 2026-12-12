"""Free table-service acceptance checks with Pro enforcement turned on."""

from datetime import timedelta
from unittest.mock import patch

from pg_client_mixin import PgClientTestCase
from sqlmodel import select

from app import models, security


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


class TestFreeOfferAcceptance(PgClientTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.enforcement = patch(
            "app.plan_entitlements.feature_enforcement_enabled", return_value=True
        )
        self.enforcement.start()
        self.tenant = models.Tenant(
            name="Free TND Cafe", currency_code="TND", currency="DT", saas_subscription_status="none"
        )
        self.session.add(self.tenant)
        self.session.commit()
        self.session.refresh(self.tenant)
        self.owner = models.User(
            email="free-offer-owner@amvara.de",
            hashed_password=security.get_password_hash("test-password"),
            full_name="Owner",
            role=models.UserRole.owner,
            tenant_id=self.tenant.id,
        )
        self.session.add(self.owner)
        self.session.commit()
        self.session.refresh(self.owner)
        self.owner_headers = _bearer_headers(self.owner)

    def tearDown(self) -> None:
        self.enforcement.stop()
        super().tearDown()

    def _create_menu_and_table(self) -> tuple[int, int, str]:
        product = self.client.post(
            "/products",
            headers=self.owner_headers,
            json={"name": "Coffee", "price_cents": 1250, "category": "Beverages"},
        )
        self.assertEqual(product.status_code, 200, product.text)
        floor = self.client.post(
            "/floors", headers=self.owner_headers, json={"name": "Main"}
        )
        self.assertEqual(floor.status_code, 200, floor.text)
        table = self.client.post(
            "/tables",
            headers=self.owner_headers,
            json={"name": "TND-01", "floor_id": floor.json()["id"]},
        )
        self.assertEqual(table.status_code, 201, table.text)
        return product.json()["id"], table.json()["id"], table.json()["token"]

    def _create_staff(self, role: str) -> dict[str, str]:
        created = self.client.post(
            "/users",
            headers=self.owner_headers,
            json={
                "email": f"free-offer-{role}@amvara.de",
                "password": "test-password",
                "full_name": role.title(),
                "role": role,
            },
        )
        self.assertEqual(created.status_code, 200, created.text)
        self.assertEqual(created.json()["role"], role)
        user = self.session.exec(
            select(models.User).where(models.User.id == created.json()["id"])
        ).one()
        return _bearer_headers(user)

    def test_tnd_menu_editor_and_arabic_french_english_names(self) -> None:
        product_id, table_id, token = self._create_menu_and_table()
        activated = self.client.post(
            f"/tables/{table_id}/activate", headers=self.owner_headers
        )
        self.assertEqual(activated.status_code, 200, activated.text)
        translated = self.client.put(
            f"/i18n/product/{product_id}",
            headers=self.owner_headers,
            json={"name": {"ar": "قهوة", "fr": "Café", "en": "Coffee"}},
        )
        self.assertEqual(translated.status_code, 200, translated.text)
        for lang, expected in (("ar", "قهوة"), ("fr", "Café"), ("en", "Coffee")):
            menu = self.client.get(f"/menu/{token}", params={"lang": lang})
            self.assertEqual(menu.status_code, 200, menu.text)
            self.assertEqual(menu.json()["tenant_currency_code"], "TND")
            item = next(p for p in menu.json()["products"] if p["id"] == product_id)
            self.assertEqual(item.get("display_name") or item["name"], expected)
            self.assertEqual(item["price_cents"], 1250)

    def test_table_qr_order_notes_service_and_basic_receipt(self) -> None:
        product_id, table_id, token = self._create_menu_and_table()
        activated = self.client.post(
            f"/tables/{table_id}/activate", headers=self.owner_headers
        )
        self.assertEqual(activated.status_code, 200, activated.text)
        menu = self.client.get(f"/menu/{token}")
        self.assertEqual(menu.status_code, 200, menu.text)
        self.assertEqual(menu.json()["table_id"], table_id)
        self.assertEqual(menu.json()["tenant_id"], self.tenant.id)

        ordered = self.client.post(
            f"/menu/{token}/order",
            json={
                "items": [{"product_id": product_id, "quantity": 1}],
                "pin": activated.json()["pin"],
                "notes": "No sugar",
            },
        )
        self.assertEqual(ordered.status_code, 200, ordered.text)
        order_id = ordered.json()["order_id"]
        orders = self.client.get("/orders", headers=self.owner_headers)
        self.assertEqual(orders.status_code, 200, orders.text)
        self.assertTrue(any(o["id"] == order_id and "No sugar" in (o["notes"] or "") for o in orders.json()))
        tables = self.client.get("/tables/with-status", headers=self.owner_headers)
        self.assertEqual(tables.status_code, 200, tables.text)
        self.assertTrue(any(t["id"] == table_id for t in tables.json()))

        paid = self.client.put(
            f"/orders/{order_id}/mark-paid",
            headers=self.owner_headers,
            json={"payment_method": "cash"},
        )
        self.assertEqual(paid.status_code, 200, paid.text)
        receipt = self.client.post(
            "/print-jobs",
            headers=self.owner_headers,
            json={"job_type": "receipt", "order_id": order_id},
        )
        self.assertEqual(receipt.status_code, 200, receipt.text)
        self.assertIn("1.250", receipt.json()["job"]["payload"]["plain_text"])
        closed = self.client.post(f"/tables/{table_id}/close", headers=self.owner_headers)
        self.assertEqual(closed.status_code, 200, closed.text)

    def test_free_staff_roles_can_access_service_with_role_limits(self) -> None:
        self._create_menu_and_table()
        for role in ("waiter", "kitchen", "bartender"):
            headers = self._create_staff(role)
            orders = self.client.get("/orders", headers=headers)
            self.assertEqual(orders.status_code, 200, orders.text)
            if role == "waiter":
                floor = self.client.get("/tables/with-status", headers=headers)
                self.assertEqual(floor.status_code, 200, floor.text)
            else:
                forbidden = self.client.post(
                    "/products",
                    headers=headers,
                    json={"name": "Forbidden", "price_cents": 1000},
                )
                self.assertEqual(forbidden.status_code, 403, forbidden.text)

    def test_takeaway_without_pin_reaches_waiter_kitchen_and_bar(self) -> None:
        product_id, table_id, token = self._create_menu_and_table()
        renamed = self.client.put(
            f"/tables/{table_id}",
            headers=self.owner_headers,
            json={"name": "Take Away"},
        )
        self.assertEqual(renamed.status_code, 200, renamed.text)
        ordered = self.client.post(
            f"/menu/{token}/order",
            json={
                "items": [{"product_id": product_id, "quantity": 1, "notes": "Extra hot"}],
                "notes": "Counter pickup",
            },
        )
        self.assertEqual(ordered.status_code, 200, ordered.text)
        order_id = ordered.json()["order_id"]
        for role in ("waiter", "kitchen", "bartender"):
            headers = self._create_staff(role)
            orders = self.client.get("/orders", headers=headers)
            self.assertEqual(orders.status_code, 200, orders.text)
            order = next(o for o in orders.json() if o["id"] == order_id)
            self.assertIn("Counter pickup", order["notes"] or "")
            self.assertTrue(any("Extra hot" in (i["notes"] or "") for i in order["items"]))
        terminal_paid = self.client.put(
            f"/orders/{order_id}/mark-paid",
            headers=self.owner_headers,
            json={"payment_method": "terminal"},
        )
        self.assertEqual(terminal_paid.status_code, 200, terminal_paid.text)
