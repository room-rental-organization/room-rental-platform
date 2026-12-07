# Phase C1.6c.2 — Atomic Bulk Advertisement Creation Backend

## 1. Executive summary

The landlord inventory API now accepts one atomic request to create 1–10 independent advertisement drafts for explicitly selected rooms in a single owned property. A successful batch commits the drafts, canonical room links, room versions, amenities, existing audit and abuse-monitoring effects, and one receipt. A failed new batch rolls them all back. Retrying an identical normalized request under the same owner and request UUID returns the original room-to-listing mapping.

The batch reuses the existing listing draft service. It creates no physical inventory and has no publication, media, matching or rental workflow side effects. The inventory router now has 19 endpoints. The only new migration is the approved receipt successor. Its PostgreSQL rehearsal remains required before deployment. [Approved architecture](phase-c1-6c-0-advertisement-duplication-design.md) · [Single-room implementation](phase-c1-6c-1-single-room-duplication-report.md)

## 2. Files created and modified

| File | Change |
| --- | --- |
| [inventory.py endpoint](backend/app/api/v1/endpoints/inventory.py) | Added the authenticated bulk draft POST, structured status handling, and private responses including authentication and validation errors. |
| [listing_draft_batch.py schema](backend/app/schemas/listing_draft_batch.py) | Added strict request, bounded target list, issue and response schemas. |
| [listing_draft_batch_service.py](backend/app/services/listing_draft_batch_service.py) | Added effective-value resolution, owner-scoped locks, atomic staging, deterministic hashing and exact replay. |
| [landlord_listing_service.py](backend/app/services/landlord_listing_service.py) | Extracted one internal draft writer shared with the existing manual and assistant paths. The batch-specific entry stages a draft for an already locked room and leaves transaction ownership with the batch. |
| [listing_draft_batch.py model](backend/app/models/listing_draft_batch.py) | Added the receipt mapping, keys, dialect-specific bounds and index. |
| [20261207_02 receipt migration](backend/migrations/versions/20261207_02_listing_draft_batch_receipts.py) | Added the receipt table, immutable-update triggers and guarded downgrade. |
| [Batch tests](backend/tests/test_listing_draft_batch.py) and [receipt migration tests](backend/tests/test_listing_draft_batch_migration.py) | Added focused API, data preservation, rollback, query-count and offline PostgreSQL tests. |
| [Migration bridge test](backend/tests/test_migration_revision_bridge.py) and [architecture baseline](docs/architecture.md) | Updated the head reference and verified the new parent while retaining historical lineage assertions. |

Work ran on **feature/listing-api** at **3b0fb14**. Hash checks confirmed that all 105 pre-existing modified or untracked files outside the four intentionally edited paths were preserved. No frontend files changed.

## 3. Receipt schema and migration

**listing_draft_batch_receipts** has a primary key on **(landlord_id, client_request_id)**. The user FK is restricted on delete. The composite **(property_id, landlord_id)** FK references the same-owner property key and is indexed for property-scoped FK checks. PostgreSQL uses native **UUID**, **BYTEA**, **TIMESTAMPTZ** and **JSONB**. SQLite uses the SQLAlchemy UUID and JSON equivalents in isolated tests.

All receipt columns are required. A check enforces the 32-byte digest length and the digest version is positive. The database bounds the result to a JSON array with 1–10 elements. The application only stores ordered integer ID pairs and validates their shape, room order and distinct listing IDs on replay. PostgreSQL and SQLite migration triggers reject receipt updates. Receipts store owner, property, UUID, digest, digest version, creation time and mapping IDs. They contain no raw advertisement text, address, map position, approval evidence or complete request body.

The migration graph has **50 revisions** and a single head **20261207_02**, whose parent is **20261207_01**. Offline inspection found no duplicate IDs or missing nodes. The migration creates only the receipt table and its supporting index and trigger. The PostgreSQL downgrade takes an exclusive table lock before checking emptiness. SQLite guards the same emptiness check in a write transaction. A populated table or offline downgrade is refused. Prior revisions are unchanged.

Receipt retention is indefinite in this implementation. Approve a retention horizon and a replay-safe tombstone or expiry contract before any future cleanup. A rollback after the feature has been used should keep the receipt schema in place or follow a separately authorized recovery plan. Routine rollback must preserve the receipt history.

## 4. API contract and examples

**POST /api/v1/users/me/properties/{property_id}/listing-drafts/bulk** requires landlord authentication, literal **confirmed: true**, a batch UUID and 1–10 explicit targets. It returns **201** for new drafts and **200** for an identical committed replay. All expected response paths use **Cache-Control: private, no-store**.

Example request for property 11. It creates two drafts and overrides the second room's deposit and amenities.


```json
{
  "client_request_id": "cbecfd23-5edc-4358-8c73-36356c0b096e",
  "confirmed": true,
  "defaults": {
    "description": "Furnished room with shared kitchen access.",
    "room_type": "single_room",
    "monthly_rent": "3200.00",
    "deposit_amount": "1600.00",
    "amenities": ["Furnished"]
  },
  "targets": [
    {
      "rentable_space_id": 79,
      "expected_room_version": 1,
      "details": {
        "title": "Upstairs room 03",
        "area_id": 4,
        "address": "12 Example Lane",
        "date_available": "2027-01-15"
      }
    },
    {
      "rentable_space_id": 72,
      "expected_room_version": 3,
      "details": {
        "title": "Upstairs room 02",
        "area_id": 4,
        "address": "12 Example Lane",
        "date_available": "2027-01-10",
        "deposit_amount": "0.00",
        "amenities": []
      }
    }
  ]
}
```


Example **201** response. The mapping is in request order even when locks or IDs follow a different order. On a **200** replay the same mappings have **outcome: "replayed"**, **created_count: 0** and **replayed_count: 2**.


```json
{
  "property_id": 11,
  "client_request_id": "cbecfd23-5edc-4358-8c73-36356c0b096e",
  "outcome": "created",
  "requested_count": 2,
  "created_count": 2,
  "replayed_count": 0,
  "drafts": [
    {"rentable_space_id": 79, "listing_id": 519, "initial_status": "draft"},
    {"rentable_space_id": 72, "listing_id": 518, "initial_status": "draft"}
  ]
}
```


Example **409** for an owned target. Item indices are zero-based in request order.


```json
{
  "detail": {
    "code": "draft_batch_conflict",
    "issues": [{"code": "stale_room_version", "item_indices": [1], "field": "expected_room_version"}]
  }
}
```


| Status | Behavior |
| --- | --- |
| **401 / 403** | Existing authentication or landlord role failure. A bearer challenge is preserved when supplied. |
| **404** | Same generic inventory message for missing and foreign resources, including a mixed owned and foreign target set. |
| **409** | **draft_batch_conflict** for a canonical listing, stale version, provisional or archived inventory, a wrong owned parent or another inventory change. **request_identity_conflict** means the UUID belongs to different normalized input. No previous draft content or mapping is returned. |
| **422** | **invalid_draft_batch** with bounded positions and known field names where available. Invalid schema, duplicate targets, effective fields and unavailable area or amenity values are rejected. |
| **503** | Temporary database failure. A lost or unavailable response can be retried under the original request identity. |

## 5. Shared defaults and override semantics

Shared fields are **description**, **room_type**, **monthly_rent**, **deposit_amount** and **amenities**. Defaults may be omitted if every effective draft supplies the required values. A per-room field supplied in **details** replaces the corresponding default. An explicit zero deposit replaces a nonzero default. An explicit empty amenity array clears defaults. Null is rejected for shared fields. All effective drafts go through the existing creation schema and catalogue checks.

Each target must specify the room ID and current version, title, existing area ID, public-facing advertised address and advertised date. Optional exact latitude and longitude must be supplied together, be finite and within range, and cannot coexist with a Google Place ID. PostgreSQL-incompatible NUL and unpaired surrogate values are rejected before writes. Extra fields, including source IDs, pictures, trust, publication and vacancy inputs, are rejected. No persistent templates are created.

## 6. Ownership and eligibility protections

A landlord can only write under an owned property. Every target ID is resolved through an owner-filtered query before returning any row-specific eligibility information. Missing or foreign targets stop the whole batch with no positions or identifying data. Provisional targets and those at another owned property are rejected before locking room rows under the selected property. A fresh request requires an active property and active confirmed rooms with matching versions and no canonical listing in any status.

The service locks eligible rooms with the property and owner predicates and checks their live state. It re-queries canonical claims after locking. The existing **listings_rentable_space_key** and same-owner listing FK remain the final database protections. The operation never detaches, replaces or edits an existing listing.

## 7. Transaction and locking design

1. Resolve and validate the effective request and digest without writing any rows.
2. Lock the owned property using **FOR UPDATE OF properties**. Check for a committed owner receipt. A matching receipt returns its historical creation result before fresh inventory eligibility is considered.
3. Confirm ownership of the full target set. Lock room rows in ascending ID order using **FOR UPDATE OF rentable_spaces** with owner and parent predicates. Read canonical associations in a separate statement after the locks and check every room's status and version before staging drafts.
4. Stage drafts using the shared listing creation primitive. Each draft and its amenities, link audit, listing audit, room version and existing abuse evaluation remain in the same session and transaction. There is no per-room commit, provider request or independent publication action.
5. Assemble the response and insert the completed receipt. Commit once. New and replay responses are built from validated values without after-commit lazy loading. Failures during a later draft, audit, abuse evaluation or receipt write roll back the entire new batch.

The existing single-room path still validates and acquires its usual lock. The assistant retains caller-owned commit and unlinked draft creation. Batch staging avoids reacquiring parent locks or projecting full listing objects per room. The PostgreSQL dialect produced the expected owner-filtered property and sorted room lock statements offline. Runtime lock behavior remains to be tested on PostgreSQL.

## 8. Idempotency and replay behavior

Digest version **1** hashes UTF-8 canonical JSON with SHA-256. The digest includes the target property and ordered room IDs, their expected versions and each effective listing payload. Text comes from existing validators, money uses fixed two-decimal strings, dates use ISO format, amenities are sorted and deduplicated, and absent optional map values canonicalize to null. A signed zero uses the same representation as zero. Equivalent normalized input can replay. Reordering targets, changing a reviewed value or changing a room version changes the digest.

A matching UUID and digest returns the original mapping without changing room versions, listing records, audits, abuse indicators or workflow state. The authenticated owner can replay after later archive or listing status changes. **initial_status: "draft"** describes creation history. A fresh request against the same archived inventory still fails eligibility checks.

Same-property requests serialize under the parent lock. Across different properties, one owner-scoped UUID can only win once. The receipt primary key is used as the final claim. The losing transaction rolls back its staged work before rereading the owner receipt and returning a conflict or an authorized replay. A different landlord can use the same UUID independently. Preserve the version 1 digest semantics for the duration of its receipt retention.

## 9. Audit and privacy protections

The service preserves **listing.created** and **inventory.listing_linked** and the normal per-listing abuse checks. Replays add no events. Validation responses expose only recognized field names and the caller's positions where appropriate. They exclude raw request values, arbitrary input keys, exact locations and private addresses. The receipt and response omit source identities and personal rental history.

Staged listings start as independent drafts with the existing initial availability default. No photographs, vacancies, occupancies, enquiries, leads, disputes, matching exposures, notifications, verification, moderation, billing or promotion records are copied or created by this flow. The existing listing-specific trust and moderation checks still govern publication.

## 10. Query-count and performance evidence

The focused isolated SQLite HTTP tests instrumented SQLAlchemy cursor executions for creation and replay. Measurements include authentication and owner checks. They exclude fixture setup and do not count driver commit or rollback operations as cursor statements. The timings are single local samples.

| Drafts | New SQL statements | Replay SQL statements | New elapsed | Replay elapsed |
| ---: | ---: | ---: | ---: | ---: |
| 1 | 14 | 4 | 15.47 ms | 6.68 ms |
| 5 | 38 | 4 | 30.70 ms | 8.75 ms |
| 10 | 71 | 4 | 47.07 ms | 7.35 ms |

Replay executed only SELECTs in all three runs. New writes retain catalogue checks, per-listing audit and abuse evaluation. The larger batch crosses the default listing-activity threshold and can perform additional abuse indicator work. These counts and timings do not establish PostgreSQL throughput or lock duration.

## 11. Complete backend and frontend test results

| Verification | Actual result |
| --- | --- |
| Complete backend regression | **1,016 passed, 19 subtests passed, 8 existing warnings**, in 78.98 seconds. |
| Focused batch, receipt and migration lineage tests | **56 passed, 1 existing Alembic deprecation warning** in 10.16 seconds. |
| Complete frontend regression | **167 passed across 24 files**. |
| Frontend production build | **Passed**. Vite reported its existing bundle-size advisory for the main chunk, approximately 707 kB minified and 177 kB gzipped. |
| Offline PostgreSQL checks | **Passed** for receipt DDL, indexes and trigger emission, targeted property and ordered room locking SQL, and migration graph integrity. SQL was compiled without a PostgreSQL connection. |

Before backend tests, **PRAGMA database_list** verified that the application default was SQLite memory without a hostname or file. The runner disabled dotenv loading, limited fixture engines to SQLite memory or OS-temporary SQLite, and blocked non-loopback connections. The suite covered existing manual and AI creation, inventory link and vacancy behavior, moderation, photos and trust, plus the new atomic batch cases. Focused tests exercised a synthetic lost post-commit response, rollback of later failures and receipt collisions, no repeat audits, historical replay and a guarded local downgrade.

## 12. PostgreSQL validation requirements

Complete the predecessor schema and migration rehearsal on the approved disposable PostgreSQL target before deployment. Verify **20261207_01 → 20261207_02** with the intended pool and isolation settings. Confirm native UUID, BYTEA, JSONB, digest and result constraints, trigger behavior, FK validation, empty downgrade and populated downgrade refusal. Take a recovery snapshot and verify restore before exercising failures.

Use separate PostgreSQL sessions for all concurrency tests.

- Submit identical requests and changed payloads with the same UUID on one property. Verify full replay, no repeated audits and no misleading conflict after a committed winner.
- Contest one owner's UUID across two properties. Also reuse one UUID with different owners. Verify native primary-key diagnostics and complete rollback of the losing cross-property transaction.
- Race partial target overlap, reversed input order and disjoint batches on the same property. Verify deterministic lock order and a fresh canonical read after a waiting transaction wakes.
- Race selected-room single creation and explicit listing association against a batch. Race archive, membership confirmation and room metadata changes with inventory lifecycle flags enabled only in the approved disposable rehearsal.
- Exercise same-owner abuse-monitoring contention across properties, native canonical constraint diagnostics, deadlocks, transaction timeouts and connection interruption before and after commit. Verify room/version/audit/receipt consistency in both winner and loser paths.
- Measure per-size SQL counts, property and room lock durations, commit time, pool use and query plans for canonical claims and owner-scoped receipts with representative data.

No live PostgreSQL operations, live migrations or backfill were executed. Lifecycle mutations remain disabled. [Deferred PostgreSQL gate](phase-c1-3a-postgresql-validation-report.md)

## 13. Known limitations and architecture deviations

- The receipt primary key is claimed by inserting the completed mapping after draft staging. This avoids an incomplete receipt representation. A different-property request racing for the same UUID can do work that is later rolled back. The approved design's earlier claim is deferred pending measured contention. Same-property requests already serialize before staging.
- The database enforces receipt cardinality and write-once updates. The service validates the ordered mapping and its ID shape. There is no public or owner receipt lookup endpoint in this phase. Replaying the original POST is the supported lookup.
- There is no receipt expiry or deletion workflow. Downgrade is intentionally blocked after any committed receipt exists. Wider workloads and multi-property batches are outside the approved bound.
- SQLite tests establish isolated functional and failure behavior. PostgreSQL lock ordering, trigger execution, timeout behavior and performance remain release gates.

## 14. Recommended C1.6c.3 frontend scope

Add a mobile-first one-property picker and review using the eligible-room and owner-source patterns from C1.6c.1. Let landlords declare shared values, enter required independent fields and override reviewed values per room. Submit one batch with a stable UUID, preserve the exact submitted order and values for ambiguous retries, and map structured issues to the reviewed rows. Display only confirmed draft mappings with links to the existing draft editor, and refresh property and advertisement views after success. Keep media upload, vacancy operations, moderation and commercial functionality separate.

C1.6c.2 ends after implementation and isolated validation. Await architectural review before the frontend increment or deployment.

