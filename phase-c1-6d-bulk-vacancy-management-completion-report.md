# C1.6d — Bulk Vacancy Management Completion

The property workspace now supports preparing up to ten upcoming vacancies in one confirmed batch. Each room keeps its own listing, vacancy and rental history. The batch commits all upcoming vacancies, their creation events and security audits, and one immutable receipt together. A repeat of the same confirmed request returns the receipt's historical mappings. Deployment readiness remains subject to the separate-session PostgreSQL rehearsal.

## Owner API and eligibility

- **GET /api/v1/users/me/rentable-spaces?vacancy_preparation=true** adds owner-scoped preparation facts to the existing cursor page. Requests without the flag retain the existing item representation and date semantics. The opt-in view uses one Africa/Johannesburg business date for both projections. It returns the canonical listing, room version, eligibility, safe reasons, publication gate, active vacancy reference, recorded occupancy indicators, earliest supported date and a reviewed-state token. The preview is advisory.
- **POST /api/v1/users/me/properties/{property_id}/vacancies/bulk** accepts a stable request UUID, literal confirmation, shared availability and rent under defaults, and one to ten ordered targets with optional overrides. Targets require explicit room and listing IDs, the reviewed room version and the token. Unknown fields and duplicate rooms or listings are rejected. Rent uses the existing positive decimal 10,2 rules. Responses are private and no-store. A new transaction returns 201. An exact replay returns 200 with zero newly created vacancies.
- **Conflict responses** use safe codes and zero-based item indices after ownership has been established. Unknown and foreign resources share a generic 404. Wrong role returns 403 and missing authentication returns 401. Invalid input returns 422, recognized stale or ineligible state returns 409, and database failures return a private 503. The error responses omit raw input, token content and private blocker IDs.

V1 requires an active owner property, a confirmed active room, the room's canonical active listing and latest approved moderation. Restored moderation is outside V1. Active vacancy claims, including due but unswept claims, block preparation. So do pending or approved enquiries, nonterminal leads, open or under-review rental disputes, unresolved reconciliation, reserved or contradictory listing state, and a first upcoming vacancy that would hide a public legacy listing. Public listing rules and individual vacancy behavior stay as before.

Occupancy comes from the actual recorded intervals and filled-vacancy evidence. Move-out is exclusive. A consistent current occupancy with a known move-out supports dates on or after that boundary, including same-day turnover. Current open-ended, future or overlapping occupancy, missing fill evidence and unconfirmed legacy occupancy block the batch. An absent interval history is presented as unconfirmed, and landlords explicitly confirm the proposed availability. The workflow preserves all occupancy records.

## Token, transaction and recovery

The HS256 preview token uses two purpose-separated HMAC-derived keys from the server-side JWT_SECRET_KEY configuration, which must already provide at least 32 bytes. Its claims contain a version, purpose, issuance and expiry, and the keyed state fingerprint. Raw tenant data and private workflow identifiers are never returned. The fingerprint covers owner, property, room, listing association, version, archive state, listing and moderation, vacancy state and history, occupancy evidence, unresolved workflows, reconciliation, visibility impact and the business date. Tokens expire after at most 30 minutes. A business-date rollover or a changed fingerprint requires a fresh review. Rotation of the underlying server signing key invalidates outstanding previews. A reauthenticated owner can still replay a committed request with its original payload.

A fresh operation locks the owned property, then the selected rooms and listings in ascending ID order. PostgreSQL statements specify explicit lock targets. Fresh facts are read after the locks and every target is validated before staging. C1.6d.1a now brings lead-linked report status changes through the same inventory lock order. The token includes dispute history from status-changing actions, so report-only notes and priority changes do not affect that fingerprint. The bulk path owns the rollback and commit. The existing single-vacancy wrapper keeps its authorization, transaction and exception behavior.

The request digest covers the property, submitted order, room and listing pairs, room versions, exact submitted tokens and effective ISO dates and two-decimal rents. Equivalent defaults and overrides give the same digest if the effective values are identical. A changed request with the same owner UUID returns an identity conflict. Different landlords can independently use the same UUID. Replay precedes live eligibility and token checks and works after later vacancy transitions or inventory archival. It returns the original ordering and initial upcoming status, independent of the vacancies' current status. Recognized receipt and active-vacancy uniqueness failures roll back before fresh owner-scoped reads.

The only new side effects are upcoming vacancies, vacancy lifecycle creation records, normal vacancy.created security audits, and the receipt. The batch audits the authenticated landlord role. The workflow performs no listing, enquiry, lead, dispute or occupancy mutations, publication, matching, notification enqueue or provider calls. Isolated failure injection verified that vacancy, lifecycle event, audit and receipt failures rolled back all new records.

## Receipt migration and deployment constraints

Revision **20261208_01** follows **20261207_02**. Alembic reported a single head with 51 revisions. The migration adds only vacancy_creation_batch_receipts, its constraints, index and immutable-update trigger. It uses an owner-scoped composite primary key, the user ownership foreign key, the same-owner property foreign key, a versioned 32-byte request digest and bounded ordered mapping JSON. PostgreSQL uses native UUID, BYTEA, JSONB and timestamptz. SQLite supports isolated verification. The guarded downgrade refuses populated receipt history and refuses offline downgrade. The existing listing draft receipt migration is unchanged. [Receipt migration](backend/migrations/versions/20261208_01_vacancy_creation_batch_receipts.py)

Receipts carry no full requests and have no automatic expiry or application deletion path. A future lookup or retention workflow requires owner-only recovery authorization and a separate policy. The browser retains the exact retry payload only while the workflow is mounted. Reloading or changing accounts clears it.

## Property workspace

**Prepare Upcoming Vacancies** opens from the active property workspace. The selectable room list is cursor-paginated and explains blocked rooms, recorded occupancy and existing vacancies. Shared dates and rents can be overridden per room. Effective terms appear in order before the landlord explicitly confirms them. A stale response identifies affected rooms, reloads each selected room for renewed review, and requires reconfirmation. An uncertain response keeps the original UUID and request body available for exact retry.

Creation and replay display historical results with links to individual vacancy management. Existing vacancies in the room list also link to that workflow. Success refreshes property inventory, summary and vacancy-management data. The wizard uses the existing workspace layout and pagination, focusable headings, labelled inputs, accessible feedback and an account-scoped lifetime for its requests.

## Verification

| Check | Result |
| --- | --- |
| Focused backend during implementation | 92 passed, covering bulk vacancies and existing vacancy and inventory behavior. |
| Complete backend, final isolated SQLite run | **1,082 passed, 19 subtests passed** in 97.71 seconds. |
| Complete frontend | **189 passed** across 25 files. |
| Production frontend build | Passed. Vite reported its bundle-size warning. |
| Synthetic desktop and mobile Chromium | Passed on the final production build. |
| PostgreSQL offline compilation | Passed for the receipt revision, native active-vacancy partial unique index, and property, room and listing lock statements. |

The backend run reported eight warnings from existing framework deprecations, Alembic configuration and a duplicate notification OpenAPI operation ID.

The backend runner verified the in-memory SQLite database with PRAGMA database_list and blocked non-SQLite SQLAlchemy driver connections. Focused coverage included date rollover and token expiry, independent room inventory and ownership, effective terms, the exclusive move-out boundary, atomic rollback at every write stage, historical replay after later changes, absence of notification records, and guarded SQLite revision downgrade. The complete suite also exercised the existing vacancy, rental-completion, matching, visibility and reporting behavior.

The synthetic browser ran the production bundle against a loopback-only fixture API. It exercised desktop keyboard selection, pagination, ineligible and occupied rooms, effective overrides, stale refresh and reconfirmation, simulated response loss, byte-identical retry and historical replay, property refresh, result links, mobile layout at 390 CSS pixels and account isolation. Browser output contained no unhandled exceptions. No live database was contacted.

## Performance

| Targets | Owner preview page SQL | Additional preparation SQL | Preparation read | Bulk transaction SQL | Bulk transaction |
| --- | ---: | ---: | ---: | ---: | ---: |
| 1 | 6 | 2 | 6.04 ms | 14 | 14.54 ms |
| 5 | 6 | 2 | 7.37 ms | 26 | 19.10 ms |
| 10 | 6 | 2 | 8.12 ms | 41 | 25.37 ms |

These single-sample isolated SQLite measurements instrument SQL cursor executions. The owner preview page includes authentication and property scope. Preparation time is the incremental preparation read and token creation. Transaction time starts at the service boundary and includes commit. SQL counts exclude driver-level commit and rollback. Preview evidence returned to the service is bounded by the page and 257 occupancy rows per listing, including the overflow sentinel. A room with over 256 historical intervals is deferred for record review. The database may still scan more history for selected listings. SQLite measures application work and supplies no PostgreSQL lock-duration or query-plan evidence.

## Screenshots

**Desktop effective terms**

![Desktop vacancy review showing two rooms, an override and the confirmation control](docs/screenshots/c1-6d/desktop-effective-terms.png)

**Mobile confirmation**

![Mobile vacancy review showing effective terms and the confirmation control](docs/screenshots/c1-6d/mobile-confirmation.png)

[Desktop replay receipt](docs/screenshots/c1-6d/desktop-replayed-receipt.png) · [Mobile room selection](docs/screenshots/c1-6d/mobile-room-selection.png) · [Mobile creation results](docs/screenshots/c1-6d/mobile-creation-results.png)

## Files changed in this increment

| Area | Files |
| --- | --- |
| API and schemas | [inventory.py](backend/app/api/v1/endpoints/inventory.py), [inventory schemas](backend/app/schemas/inventory.py), [vacancy batch schemas](backend/app/schemas/vacancy_batch.py) |
| Eligibility, signing and writes | [vacancy_preparation.py](backend/app/repositories/vacancy_preparation.py), [rental_state_token.py](backend/app/services/rental_state_token.py), [vacancy_batch_service.py](backend/app/services/vacancy_batch_service.py), [vacancy_service.py](backend/app/services/vacancy_service.py), [inventory_service.py](backend/app/services/inventory_service.py), [inventory_workflow_guard.py](backend/app/services/inventory_workflow_guard.py), [timezone dependency](backend/requirements.txt) |
| Receipt | [vacancy_creation_batch.py](backend/app/models/vacancy_creation_batch.py), [20261208_01 migration](backend/migrations/versions/20261208_01_vacancy_creation_batch_receipts.py) |
| Property workspace | [InventoryBulkVacancies.tsx](frontend/src/pages/InventoryBulkVacancies.tsx), [LandlordInventoryPage.tsx](frontend/src/pages/LandlordInventoryPage.tsx), [LandlordDashboardPage.tsx](frontend/src/pages/LandlordDashboardPage.tsx), [inventoryRoutes.ts](frontend/src/pages/inventoryRoutes.ts), [api.ts](frontend/src/api.ts) |
| Verification | [test_bulk_vacancies.py](backend/tests/test_bulk_vacancies.py), [test_migration_revision_bridge.py](backend/tests/test_migration_revision_bridge.py), [api.inventory.test.ts](frontend/src/api.inventory.test.ts), [LandlordInventoryPage.test.tsx](frontend/src/pages/LandlordInventoryPage.test.tsx), [Chromium smoke test](frontend/tests/bulk-vacancies.chromium.cjs), screenshots above |

The approved design shape was implemented. The same opt-in endpoint also refreshes a selected room using a one-item cursor read, which avoids a separate preview endpoint. The per-listing occupancy evidence cap is a fail-closed implementation decision for bounded preview reads. The earlier C1.6d.1 and C1.6d.1a reports and approved locking changes were preserved.

## Required PostgreSQL rehearsal before deployment

Use an approved disposable PostgreSQL target, separate sessions and the intended READ COMMITTED and pool configuration.

- Verify identical concurrent retries, intersecting and reversed target sets, same UUID across properties, independent owners, and active-vacancy and receipt uniqueness races. Observe exact loser responses, SQLSTATE and constraint names, native partial indexes, deterministic lock order and committed row counts.
- Race the batch against single vacancy creation, completion and occupancy changes, listing edits, moderation, enquiries, leads, generic and dedicated dispute changes, and inventory archive and restore. Confirm state is reread after locks, including late moderation and report markers. Run the [C1.6d.1a dispute concurrency matrix](phase-c1-6d-1a-rental-dispute-locking-report.md#13-mandatory-postgresql-concurrency-tests).
- Exercise lock and statement timeouts, deadlock recovery, late write and audit failures, and connection loss before and after commit. Verify transaction rollback and lock release, safe exact replay after a lost response, and absence of partial receipt, vacancy, event or audit writes.
- Measure query plans, duration, pool pressure and actual lock waits for 1, 5 and 10 targets. Rehearse migration upgrade, immutable receipt enforcement, guarded downgrade and backup and restore on synthetic data.

Lifecycle mutations remain disabled. This increment includes no live migration, backfill or deployment.
