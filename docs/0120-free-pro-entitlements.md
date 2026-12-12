# Free table service and Pro extras

Planning source for [the offer epic](https://github.com/mohamedkallel/pos/issues/1) and [capability contract](https://github.com/mohamedkallel/pos/issues/8). Existing product features remain implemented; this work changes which tenant plans may use them. A tenant's navigation preferences (`ui_modules`) and staff role permissions are separate from plan entitlement.

## Plan contract

| Capability key | Plan | Included behavior |
| --- | --- | --- |
| `menu` | Free | Product/category editor, translations in Arabic/French/English, photos, options, TND prices, public QR menu |
| `table_service` | Free | Restaurant/table QR, guest orders and notes, orders board, kitchen/bar displays, waiter floor, tables and floor plan, counter takeaway |
| `core_staff` | Free | Owner, waiter, kitchen, and bar accounts under their existing role permissions |
| `basic_settlement` | Free | One-order cash or manual card-terminal settlement and a basic receipt |
| `reservations` | Pro | Public/staff reservations, confirmation and reminder email |
| `waiting_list` | Pro | Public join and staff queue, seating, notification |
| `delivery` | Pro | Address, fee, zones, public checkout, staff/courier actions and tracking |
| `loyalty` | Pro | Club membership, earning, redemption, wallet |
| `promotions` | Pro | Promotion setup and application |
| `newsletter` | Pro | Campaigns, audience, scheduled sends and tracking |
| `inventory` | Pro | Items, recipes, stock, warehouses, suppliers, purchase orders and inventory reports |
| `sales_reports` | Pro | Sales analytics, audits and exports |
| `shift_planning` | Pro | Working plan, clock-in/out, attendance and work-session reports |
| `guest_feedback` | Pro | Public collection, staff trends and exports |
| `split_bill` | Pro | Partial, by-line and by-guest payment legs |
| `joined_tables` | Pro | Join/unjoin and table groups; normal tables stay Free |
| `customer_invoices` | Pro | Billing customer tax invoice, generation and email; basic receipt stays Free |
| `staff_contracts` | Pro | Contracts and templates |
| `restaurant_groups` | Pro | Multi-restaurant groups and shared operations |
| `supplier_catalog` | Pro | Restaurant access to supplier catalog; supplier portal access is role-based and separate |
| `online_payments` | Pro | Stripe and Revolut checkout and confirmation when the provider supports the currency |

## Enforcement rules

1. The backend decides entitlements. Frontend badges and hidden controls are guidance, not access control. Keep the full navigation visible to the owner, with Pro labels and upgrade links. Staff role checks continue to restrict actions even on Pro.
2. Gate each paid staff action, public entry point, integration endpoint and background send. Do not block a whole path prefix when it contains both Free and Pro operations. A denied paid action returns a stable `plan_upgrade_required` response that names the capability.
3. Treat `none`, expired trial, canceled and past-due subscription as Free. Treat valid trial, active subscription and grandfathered tenants as Pro. The plan resolver is independent of whether rollout enforcement is enabled.
4. New tenants start Free. Existing tenants retain Pro through grandfathering. Downgrade preserves records and stops new paid writes and scheduled sends. Historical data remains in storage; owner data export remains available. Re-activation restores access to the preserved records.
5. Free table service must work end to end without a paid trial: edit and publish menu, scan table QR, submit an order with notes, prepare it, serve it, settle by cash/manual terminal and close the table.
6. Store monetary amounts as integer minor units. TND has 1000 millimes per dinar. Check provider currency support separately from menu display; do not offer an unsupported online checkout.

## Route ownership and release checks

| Capability family | Backend entry points to inspect | Client/worker paths to inspect |
| --- | --- | --- |
| Free menu and table service | `main.py` product/table/menu/order routes, `public_tenant_menu.py` | `products/`, `menu/`, `tables/`, `orders/`, `kitchen-display/`, `customer-display/` |
| Reservations and waiting list | `main.py` reservation, waiting-list and public booking routes; reminder workers | `book/`, `reservations/`, `waitlist-public/`, reservation email/reminder jobs |
| Delivery | `main.py` delivery/order routes, `delivery_integration_routes.py`, `delivery_order_service.py` | `delivery/`, `courier/`, delivery cleanup/notification jobs |
| Growth | `main.py` loyalty/promotion/feedback routes, `newsletter_routes.py`, newsletter worker | `loyalty-public/`, `feedback-public/`, `guest-feedback/`, Settings growth tabs |
| Operations | `inventory_routes.py`, `reports_routes.py`, `attendance_routes.py`, `staff_contract*_routes.py`, `main.py` table-group and restaurant-group routes | `inventory/`, `reports/`, `working-plan/`, `my-shift/`, `staff-contracts/`, `catalog/` |
| Money | `main.py` payment and invoice routes, `order_payment_service.py`, provider integrations | Order payment dialog, invoice actions, public checkout |

Rollout starts with enforcement disabled while the route matrix and tests are completed. Before enabling it, verify Free, trial Pro, active Pro, expired Pro and grandfathered tenants through backend authorization tests and relevant browser smoke tests. Check the Angular compiler and container logs after each implementation slice.

## Activation

Set `SAAS_FEATURE_ENFORCEMENT_ENABLED=true` in the deployment environment after the route and browser checks pass. This replaces the legacy blanket `SAAS_PAYWALL_ENABLED` gate with capability checks. Keep the legacy flag off for Free table service. Verify `/saas/subscription` reports the expected `effective_plan`, `entitlements`, and `feature_enforcement_enabled` for representative Free and Pro owners. Confirm Free table orders and basic settlement, then verify each paid route returns HTTP 402 with `plan_upgrade_required`. Check frontend and backend logs after enabling the flag. To suspend enforcement without altering subscription or restaurant data, set the flag to `false` and recreate the backend container.
