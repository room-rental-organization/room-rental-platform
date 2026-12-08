# C1.8 — Managed-Space Capacity and Subscription Readiness

## Implementation

The landlord overview now shows **Total managed spaces**, **Archived spaces**, **Rooms needing review**, and **Unmapped legacy listings**. It explains which rooms count and flags incomplete reconciliation. It refreshes with the workspace and shows retry or sign-in feedback if the owner summary is unavailable.

The dashboard uses the existing private GET /api/v1/users/me/inventory/summary endpoint. The endpoint adds unmapped_legacy_listings, invalid_listing_links and reconciliation_incomplete. The property summary keeps its existing response shape because an unmapped listing has no verified property assignment. No new endpoint, database migration, entitlement check or billing change was introduced.

## Counting rules

| Item | Capacity treatment |
| --- | --- |
| Distinct non-archived rentable space | Counts once. |
| Occupied, vacant, upcoming, unadvertised or provisional legacy space | Counts once while non-archived. |
| Archived rentable space | Counts separately in the archived total. |
| Property, listing, vacancy episode, enquiry or occupancy row | Does not contribute an additional space. |
| Owner listing with no space link | Reported separately as unmapped. No estimated space is added. |
| Missing, cross-owner or duplicate listing link | Reported as a link issue for the listing owner. It does not create capacity. |
| Non-archived room under an archived property | Still counts and is flagged for reconciliation. |

Inventory state and reconciliation predicates are reused from the existing repository and summary service. The authoritative count is COUNT(DISTINCT rentable_space_id), filtered on the room's own archive state. Each count uses that same identifier at both property and portfolio scope. An archived parent does not erase a still-active room record. The owner listing aggregate counts missing or cross-owner targets and surplus duplicate claims against a same-owner space. It shares the same SQL statement and database snapshot as the portfolio counts. Review counts can overlap with capacity and are displayed separately.

An isolated backfill fixture verified the transition from an unmapped advertisement to a counted provisional room. Membership review remains visible after mapping. Production inventory and the legacy listing read protections were left intact.

## Verification

| Check | Result |
| --- | --- |
| Focused backend inventory, bulk registration, lifecycle, backfill and capacity regression | **118 passed** during implementation. |
| Complete backend regression on verified isolated SQLite | **1,100 tests and 19 subtests passed** in 101.85 seconds. The run reported eight existing warnings. |
| Focused frontend inventory and API regression | **43 passed**. |
| Complete frontend regression | **192 passed** across 25 files. |
| Production build | Passed with Vite's existing large-chunk warning. |
| Synthetic desktop and mobile Chromium | Passed on the production bundle. Exercised distinct owner counts, separate space and unmapped listing counts, incomplete reconciliation, retry after an unavailable read, refresh and account isolation. |
| PostgreSQL SQL compilation | Passed for the combined summary, distinct count and owner-scoped listing reconciliation. No PostgreSQL connection was opened. |

Backend coverage includes bulk replay, multiple properties, owner and role isolation, actual vacancy lifecycle cycles, occupied rooms, archive and restore, provisional records, inconsistent archived-parent data, missing and duplicate links, and synthetic legacy backfill. The runner verified an in-memory SQLite default and blocked non-SQLite SQLAlchemy driver connections. Archive and restore used only the existing isolated lifecycle test fixture with its temporary test-local setting. Application lifecycle mutations remain disabled.

## Query counts and timing

| Recorded spaces | Summary SQL | Service elapsed | Authenticated HTTP SQL | HTTP elapsed |
| --- | ---: | ---: | ---: | ---: |
| 10 | 1 | 14.28 ms | 3 | 11.07 ms |
| 100 | 1 | 11.03 ms | 3 | 10.80 ms |
| 1,000 | 1 | 12.87 ms | 3 | 12.18 ms |

These are isolated SQLite samples across three properties. Each inventory size included a canonical advertisement, one unmapped listing and three terminal vacancy episodes per ten spaces. The service used one statement at each size. The HTTP count includes two authorization reads. Timings are elapsed wall time in the local test runner. The SQL returns one owner summary row and may still scan qualifying space, listing and related rental records. Runtime query plans and limits remain for PostgreSQL rehearsal.

## Subscription ownership readiness

The current ownership scope is the authenticated landlord's account. The capacity rule is independent of plan, price, payment or headroom. A future entitlement resolver can consume the same physical-space total after resolving an authorized capacity principal.

To support shared capacity, introduce an explicitly verified business principal and auditable memberships with assigned roles, effective periods, revocation and ownership transfer rules. Associate each capacity-bearing room with one effective principal at a time. Multiple authorized users can then manage the same stock while the subscription counts each room ID once. Preserve account-specific authorization and rental history when membership changes. Existing individual landlords can retain a personal capacity principal. Business associations and any stock transfer require a separate approved migration and ownership verification.

Keep proposed package limits, add-ons, grace periods and downgrade policy in versioned commercial configuration outside the counter. Any future enforcement must evaluate the current policy and net capacity change together with the write under an appropriate principal-level lock. This includes bulk registration, restores, legacy mapping, transfers and administrative paths. Decide how to handle incomplete reconciliation and existing over-capacity portfolios before enforcement is enabled.

## Free-tier abuse safeguards for a later phase

Use deliberately established and verified person or business ownership, accountable invitations and audit history for membership and inventory changes. Review suspicious patterns such as repeated ownership transfers, account creation or archive-and-restore cycles through documented, proportionate rules and a human review and appeal path. Keep verification evidence access-controlled, apply retention limits, and separate abuse review from normal inventory access. Automatically associating accounts using addresses, phone numbers, photos, devices or IP addresses is outside the design. No account linking, subscription enforcement or abuse scoring was added.

## Remaining PostgreSQL validation

Rehearse on an approved disposable target with production-like owner skew and enough listing, vacancy and occupancy history to exercise query plans. Measure index use, distinct aggregate costs, I/O and latency for small portfolios and large operators. Exercise invalid associations using synthetic data while preserving schema constraints during normal tests. Race bulk registration, archive, restore and legacy link/backfill transactions against reads. Confirm each read observes a consistent owner snapshot and that retries and ownership isolation preserve correct counts. Future shared-capacity writes need separate tests for membership revocation, transfers, concurrent users and serialized entitlement evaluation.

No live database, live migration, live backfill or deployment was used.

## Files and screenshots

| Area | Files |
| --- | --- |
| Backend summary | [Inventory state and aggregates](backend/app/repositories/inventory_state.py), [inventory service](backend/app/services/inventory_service.py), [portfolio response schema](backend/app/schemas/inventory.py), [inventory API](backend/app/api/v1/endpoints/inventory.py) |
| Dashboard | [Managed-space usage component](frontend/src/pages/LandlordInventoryPage.tsx), [inventory styles](frontend/src/pages/LandlordInventoryPage.css), [landlord overview](frontend/src/pages/LandlordDashboardPage.tsx), [API types](frontend/src/api.ts) |
| Tests | [Capacity and performance](backend/tests/test_managed_space_capacity.py), [inventory lifecycle](backend/tests/test_inventory_lifecycle.py), [legacy backfill](backend/tests/test_legacy_inventory_backfill.py), [dashboard component](frontend/src/pages/LandlordInventoryPage.test.tsx), [Chromium workflow](frontend/tests/managed-space-capacity.chromium.cjs) |

[Desktop capacity and reconciliation](docs/screenshots/c1-8/desktop-managed-space-usage.png) · [Mobile capacity for a second owner](docs/screenshots/c1-8/mobile-managed-space-usage.png)

Migration head **20261208_01** is unchanged. The package is ready for review.
