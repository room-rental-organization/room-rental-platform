# Phase C1.4b — Listing and Vacancy Integration

Implemented on 7 December 2026. Landlords can explicitly link an existing owned listing to an unused confirmed rentable space or select an eligible space when creating a draft listing. The existing listing remains the workflow identity. Vacancy, occupancy, matching, enquiry, lead, notification and trust services continue to use their existing identifiers and rules. No schema change or live database execution was needed. PostgreSQL validation remains mandatory before deployment. [C1.1 inventory design](phase-c1-1-inventory-architecture.md) · [C1.2 database foundation](phase-c1-2-inventory-foundation-report.md) · [C1.3a PostgreSQL status](phase-c1-3a-postgresql-validation-report.md) · [C1.3b backfill utility](phase-c1-3b-legacy-backfill-report.md) · [C1.4a owner APIs](phase-c1-4a-core-inventory-api-report.md)

## Files created and modified

| File | Phase-specific change |
| --- | --- |
| [Inventory service](backend/app/services/inventory_service.py#L278) | Added shared eligibility and locking for listing association, conditional linking, version advancement and safe audit. |
| [Inventory request schemas](backend/app/schemas/inventory.py) and [inventory endpoints](backend/app/api/v1/endpoints/inventory.py#L205) | Added the explicit link request and endpoint to the existing inventory router. |
| [Listing request schemas](backend/app/schemas/landlord_listing.py#L87) and [listing endpoint](backend/app/api/v1/endpoints/landlord_listings.py#L191) | Added optional space selection to the manual POST while retaining the common listing draft input. |
| [Landlord listing service](backend/app/services/landlord_listing_service.py#L82) | Reuses the inventory eligibility guard for atomic linked draft creation. |
| [Integration tests](backend/tests/test_inventory_listing_integration.py) | Added synthetic API, transaction, assistant, matching and vacancy integration cases. |
| `phase-c1-4b-listing-vacancy-integration-report.md` | Records the contract, tests and deferred validation. |

The checkout was on `feature/listing-api` at `3b0fb14`. SHA-256 verified 33 pre-existing out-of-scope modified or untracked files stayed byte-for-byte unchanged. The three pre-existing untracked inventory implementation files in the table gained the requested in-scope functionality. The migration graph still contains 49 revisions with sole head `20261207_01`. The C1.4a owner inventory router now exposes ten routes.

## Explicit listing association

`POST /api/v1/users/me/rentable-spaces/{rentable_space_id}/link-listing` requires a valid bearer token for a landlord, a single strong version header such as `If-Match: "1"`, and an explicit listing ID with boolean confirmation.

```json
{"listing_id": 100, "confirmed": true}
```

On success, the response is 200 with the existing owner-only space representation, the canonical `listing_id`, and the incremented version in the body and `ETag`. The private response uses `Cache-Control: private, no-store`. The target space and its property must be active and owned by the caller. The space must already have confirmed membership. The listing must belong to the caller and have no space link, and the space must have no canonical listing. No replacement or detachment is supported.

| Outcome | Response |
| --- | --- |
| No valid credentials or non-landlord account | 401 or 403 through the existing role checks |
| Unknown or cross-owner space, property or listing | 404 with a generic inventory message |
| Archived property/space, provisional space, or conflicting canonical link | 409 |
| Missing version | 428 |
| Stale version | 412 |
| Malformed version, unconfirmed or invalid request | 422 |

An identical retry after success has no additional side effects. It returns 412 with the old ETag or 409 with the current ETag. This is a versioned mutation, so callers should fetch the space to confirm the prior outcome. An archived property or space is different from an existing listing's historical publication state. A closed historical listing can be linked explicitly and remains closed. [Link endpoint](backend/app/api/v1/endpoints/inventory.py#L205) · [Link transaction](backend/app/services/inventory_service.py#L326)

## New listing creation

The existing `POST /api/v1/listings` accepts an optional positive `rentable_space_id` in the manual request. Omitting it or sending null follows the legacy unlinked creation path. A supplied ID is the manual client's explicit selection. The common listing service applies the same owner, active membership and unused-space checks, creates the draft, links it, advances the space version, and records the existing listing audit plus the inventory link audit in the same transaction. Missing or foreign inventory returns 404, and invalid state or a duplicate claim returns 409. The existing area and amenity validation remains in place. The response keeps the existing listing shape and publication still requires the existing moderation path.

The selection field is on a manual-only request schema. Assistant confirmation still parses the base draft schema and calls the common listing service without an inventory choice. It keeps its existing conversation transaction and does not read a space ID from generated or persisted draft content. [Manual create](backend/app/api/v1/endpoints/landlord_listings.py#L191) · [Common listing creation](backend/app/services/landlord_listing_service.py#L82) · [Assistant confirmation](backend/app/services/assistant_service.py#L151)

## Vacancy lifecycle and legacy compatibility

Two rooms in one property retained independent listing and vacancy IDs. Integration tests opened separately created upcoming vacancy episodes, ran the existing tenant discovery service and captured distinct match exposures, and verified that a listing-level property authorisation stayed on the authorised listing. Filling one room used the existing vacancy service, recorded occupancy at the vacancy rent, retained its enquiry match attribution, transitioned its enquiry and lead, and enqueued the existing vacancy and enquiry outbox events. An open dispute blocked completion before the test resolved it, and successful completion did not activate billing eligibility. The sibling vacancy and enquiry remained active.

An expired occupancy date in the test did not create or open a vacancy. A later explicit create started a new upcoming episode on the same listing and rentable space, and a separate explicit open changed its status. The filled episode and occupancy retained their history. The linked listing kept its old listing ID and canonical association. Public and landlord listing responses expose no new inventory fields, property address or internal key. Existing listing metadata, timestamps and workflow fields are unchanged by linking an existing listing. [Vacancy lifecycle](backend/app/services/vacancy_service.py) · [Matching service](backend/app/services/vacancy_matching_service.py) · [Sibling and reopen test](backend/tests/test_inventory_listing_integration.py#L287)

## Transaction and locking strategy

- Inventory association resolves the intended owned property without locking the space first. It then locks the property and space in that order with explicit PostgreSQL `FOR UPDATE OF` targets, rereads membership/version and uses a separate query for the canonical listing after the space lock. That second query is prepared to see a winner committed while the transaction waited under the expected read-committed isolation.
- Once validated, existing-listing association conditionally updates the owner-scoped row only if its link is null. The write itself acquires the listing lock. The listing timestamp is kept at its previous value. Listing uniqueness is the final guard against parallel claims. Loss of the listing predicate or a uniqueness failure rolls back the association, version and audit together.
- Manual selected-space creation uses the same parent and space locks, then inserts a new listing. The listing, link, space version and audits roll back together. The existing `commit=False` path still leaves commit ownership with the caller.
- The existing vacancy workflow locks the vacancy and may then acquire enquiry, lead or listing locks. The new association paths do not acquire those workflow locks. The legacy backfill locks listings first and creates fresh provisional space rows in its transaction. It does not acquire a pre-existing target property or space row, so the inspected paths add no reverse dependency under the current feature boundaries. A competing backfill that links a listing first must cause the explicit conditional link to fail cleanly. This is a static lock-order assessment, not live PostgreSQL evidence. Archive or restore would add coordination requirements and is deferred. [Inventory locking](backend/app/services/inventory_service.py#L278) · [Backfill locking](backend/app/jobs/backfill_legacy_inventory.py#L187) · [Vacancy completion](backend/app/services/vacancy_service.py#L392)

Every selection is derived from the caller's authenticated landlord identity and filtered by owner at each resource boundary. The migration's same-owner FK and unique listing-space constraint remain unchanged. The audit uses the existing safe helper, recording the actor and space resource ID under `inventory.listing_linked` without addresses, keys or arbitrary request fields. Listing creation also keeps its existing `listing.created` audit and abuse-monitoring path. [Security audit helper](backend/app/services/security_audit_service.py#L33)

## Verification

| Suite | Actual result |
| --- | --- |
| Focused listing and vacancy integration | **12 passed**, 3.86 seconds, exit 0 |
| Complete backend regression | **899 passed, 19 subtests passed**, 7 existing warnings, 82.05 seconds, exit 0 |

Both runs verified an isolated in-memory SQLite default with `PRAGMA database_list`, disabled backend `.env` loading, restricted engines to in-memory or OS-temporary SQLite and blocked non-loopback connections. No Neon or PostgreSQL connection, migration against real data, live backfill or deployment was performed. SQLite fixtures supplied IDs for legacy tables whose PostgreSQL bigint identity has no SQLite auto-generation equivalent. The tests exercised bearer/role checks, cross-owner access, archived and provisional states, ETags, safe uniqueness conflicts, rollback of both link/creation transactions, audit consistency, public response privacy and the real vacancy and matching service paths. [Test source](backend/tests/test_inventory_listing_integration.py)

## Outstanding PostgreSQL validation and known risks

1. Complete the C1.3a upgrade, locking and recovery rehearsal on the verified disposable predecessor database. Rehearse with the production-intended isolation level and representative inventory/lifecycle data. Validate stable error handling using native constraints and SQLSTATEs. SQLite cannot prove PostgreSQL concurrency or lock ordering.
2. Run separate PostgreSQL transactions for two spaces racing to link the same listing, one space racing for two listings, selected create versus explicit link, and stale link versus metadata update. Include rollback-winner cases. Confirm the loser observes the committed state, the version advances exactly once for a successful link, and no listing or audit is orphaned.
3. Rehearse the backfill holding the listing row while a link holds parent and space locks. Also rehearse link while a vacancy fill, enquiry or lead transition is active. Inspect PostgreSQL lock scopes, timeouts, FK locks and deadlocks. Confirm original workflow IDs, prices, timestamps, match exposures and listing-scoped trust remain intact.
4. Validate interrupted transactions and application rollback against the expanded schema. No deployment or backfill approval follows from these SQLite results. Current owner-scoped keys prevent duplicate declared spaces, while distinct declarations may still refer to the same physical room. Review of duplicate physical inventory remains an owner/operational workflow.

## Recommended C1.4c scope

After architectural review, specify archive/restore eligibility and an explicit shared lock protocol covering linking, listing publication, vacancies, occupancy, enquiries and leads. Design owner-friendly conflict reasons and preserve linked history during archival. Rehearse that protocol on PostgreSQL before enabling lifecycle mutations. Keep bulk registration, new matching, subscription and billing behavior, and provider workflows outside that increment. C1.4c has not started.
