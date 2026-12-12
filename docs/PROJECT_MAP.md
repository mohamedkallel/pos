# Project map for future changes

This is a navigation index for this checkout, reviewed on 2026-12-12. Start here, then inspect only the files for the requested feature. Source code and `AGENTS.md` remain authoritative. Refresh an entry when its area changes. The checkout was on `master`; remote freshness could not be verified because SSH host verification blocked `git fetch`.

## Request path and runtime

```text
Browser -> HAProxy -> Angular front (pages) / FastAPI back (API)
                           |                     |
                     front/src/app         back/app/main.py + route modules
                                                 |
                                           SQLModel -> PostgreSQL
                                           Redis -> rate limits / workers / WebSocket bridge
```

| Concern | First files to open |
| --- | --- |
| Stack and ports | `docker-compose.yml`, `docker-compose.dev.yml`, `docker-compose.prod.yml`, `haproxy/haproxy.cfg`, `haproxy/haproxy.prod.cfg`, `run.sh` |
| Backend boot and route registration | `back/app/main.py` (many routes live here; `include_router` near line 859) |
| Backend configuration | `back/app/settings.py`, `config.env.example`, `back/app/db.py` |
| Database models and schema changes | `back/app/models.py`, `back/app/inventory_models.py`, `back/migrations/`, `back/app/migrate.py` |
| Frontend boot and navigation | `front/src/main.ts`, `front/src/app/app.config.ts`, `front/src/app/app.routes.ts`, `front/src/app/inventory/inventory.routes.ts` |
| Frontend API contracts and calls | `front/src/app/services/api.service.ts`, feature services under `front/src/app/`, `front/src/environments/` |
| Authentication and access | `back/app/security.py`, `back/app/permissions.py`, `front/src/app/auth/`, `front/src/app/app.routes.ts` |
| Translation | `front/src/app/services/language.service.ts`, `front/public/i18n/`, `back/app/translation_service.py`, `back/app/language_service.py` |
| Browser/server events | `ws-bridge/`, `back/app/main.py`, `front/src/app/services/` |
| Deployment | `scripts/deploy-amvara9.sh`, `docs/0004-deployment.md`, `docs/0001-ci-cd-amvara9.md` |

The base Compose stack defines `front`, `back`, PostgreSQL `db`, Redis, `ws-bridge`, and `haproxy`. The dev overlay exposes HAProxy on port 4202 by default. The production overlay exposes ports 80/443 and uses the production frontend Dockerfile. Backend API paths are served behind `/api` at the proxy. Check the active Compose overlay before using a port or log command.

## Feature lookup

| Change area | Frontend | Backend and data | Focused checks |
| --- | --- | --- | --- |
| Marketing, landing, news | `landing/`, `features/`, `news/`, `seo/`, `pricing/` | `platform_routes.py`, `feature_digest*`, `saas_routes.py` | `front/scripts/test-landing-version.mjs`, relevant `test-*` script |
| Login, users, roles | `auth/`, `users/`, `account/` | `main.py`, `security.py`, `permissions.py`, `webauthn_routes.py` | auth or role script in `front/scripts/`; matching `back/tests/` |
| Tenant settings and platform | `settings/`, `platform/` | `main.py`, `platform_routes.py`, `tenant_lifecycle_routes.py`, `tenant_ui_modules.py` | settings/platform scripts; matching backend tests |
| Products, catalog, pricing | `products/`, `catalog/`, `catalog-inventory-hub/` | `main.py`, `pricing_routes.py`, `pricing_service.py`, `product_bulk_import_routes.py`, `product_customization.py` | catalog/product scripts; matching backend tests |
| Tables, public menu, orders | `tables/`, `menu/`, `public-menu/`, `orders/`, `kitchen-display/`, `customer-display/` | `main.py`, `table_cart.py`, `public_tenant_menu.py`, `order_payment_service.py`, `offline_order_service.py`, `kitchen_stations_util.py` | menu/order/kitchen scripts; matching backend tests |
| Reservations, waitlist | `book/`, `reservations/`, `reservation-view/`, `waitlist-public/` | `main.py`, `reservation_email_template.py`, `reservation_reminder_heartbeat.py`, `livekit_reservation.py` | reservation and waiting-list scripts; matching backend tests |
| Delivery and courier | `delivery/`, `courier/` | `main.py`, `delivery_order_service.py`, `delivery_integration_routes.py`, `delivery_adapters/` | `test-delivery-checkout.mjs`, `test-delivery-track.mjs`, `test-courier-actions.mjs` |
| Inventory and suppliers | `inventory/` | `inventory_routes.py`, `inventory_service.py`, `inventory_models.py` | inventory scripts and `back/tests/test_inventory*` |
| Billing, payment, fiscal | `orders/`, `reports/`, `settings/` | `order_payment_service.py`, `fiscal_invoice_service.py`, `tse_service.py`, `saas_billing.py`, `invoice_email.py` | payment/report scripts; matching backend tests |
| Staff schedules, attendance, contracts | `working-plan/`, `my-shift/`, `staff-contracts/` | `attendance_routes.py`, `staff_contract_routes.py`, `staff_contract_template_routes.py`, `work_session_serialization.py` | working-plan/my-shift scripts; matching backend tests |
| Reports | `reports/` | `reports_routes.py`, `attendance_routes.py`, `report_export_i18n.py` | report scripts; matching backend tests |
| Provider portal | `provider/`, `catalog/` | provider endpoints in `main.py`, `provider_images.py` | provider/catalog scripts; matching backend tests |
| Customer portal, loyalty, feedback | `customer/`, `loyalty-public/`, `feedback-public/`, `guest-feedback/` | `customer_routes.py`, `loyalty_service.py`, `loyalty_wallet.py`, feedback endpoints in `main.py` | customer/loyalty/feedback scripts |
| Printing and external integrations | `settings/`, `services/print-bridge.service.ts` | `print_routes.py`, `print_service.py`, `social_routes.py`, `newsletter_routes.py`, `mcp_routes.py` | integration-specific scripts and backend tests |

Paths in the frontend column are relative to `front/src/app/`; backend filenames are relative to `back/app/`. A feature can still have endpoints in `main.py` even when it has a dedicated service or route module.

## Where behavior is defined

- `front/src/app/app.routes.ts` is the source for public, staff, provider, courier, customer, and platform URLs and their guards. Marketing routes include language-prefixed paths; inventory has child routes in `inventory/inventory.routes.ts`.
- `front/src/app/app.config.ts` installs the router, HTTP interceptors, translations, and error reporter. `services/api.service.ts` holds many shared request methods and TypeScript interfaces; check both that file and the feature component before changing an API contract.
- `back/app/main.py` is a large FastAPI entry point with many inline endpoints. It registers smaller routers for inventory, pricing, reports, platform, SaaS billing, attendance, tenant lifecycle, contracts, delivery integrations, social, newsletter, careers, printing, MCP, customer accounts, WebAuthn, and service runs.
- `back/app/models.py` contains most SQLModel tables. Inventory has `inventory_models.py`. `back/migrations/` contains numbered SQL migrations run by `python -m app.migrate`; changing a model alone does not update an existing database.
- `back/app/settings.py` reads configuration from the environment and existing `config.env` / `.env` paths. Do not copy live values into this map or tests.
- `back/app/seeds/` contains demo bootstrap, data checks, imports, and reset scripts. Inspect a script before running it because some scripts mutate or clear data.

## Fast navigation

Use narrow searches after selecting an area from the table:

```bash
rg -n 'path:.*reports|ReportsComponent' front/src/app/app.routes.ts front/src/app/reports
rg -n 'include_router|@app\.(get|post|put|patch|delete)' back/app/main.py
rg -n 'your_endpoint_or_symbol' back/app front/src/app
rg --files back/tests front/scripts | rg 'reservation|order|inventory'
rg --files docs | rg 'testing|deployment|your_feature'
```

For a new change, read `AGENTS.md`, applicable `.cursor/rules/*.mdc`, and relevant existing docs first. Use `docs/testing.md` to choose a browser smoke test. Frontend changes require a successful Angular compile in `pos-front` logs and a relevant smoke test; app-affecting backend/config changes require a relevant smoke test and container log review. Keep unrelated dirty files untouched.
