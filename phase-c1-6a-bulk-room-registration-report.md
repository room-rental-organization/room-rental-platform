# Phase C1.6a — Bulk Room Registration Backend

## 1. Executive summary

Landlords can register 1–30 explicitly declared rooms under an active property in one atomic request. Each new room gets its own permanent ID, confirmed membership, a normalized physical key, version 1 and a security audit event. An exact replay returns current room representations without another write. A batch that mixes already-registered rooms with new declarations returns a conflict before any room is added.

There are now **18 inventory endpoints**. The Alembic head remains **20261207_01**, with parent **20261203_04** and 49 reachable revisions. Inventory lifecycle writes remain disabled. The implementation reuses the existing schema and leaves the frontend outside this increment.

## 2. Files created and modified

| File | Change |
| --- | --- |
| [Inventory schemas](backend/app/schemas/inventory.py) | Reuses the single-room declaration fields and adds the bounded bulk request, issue and response types |
| [Inventory service](backend/app/services/inventory_service.py) | Shares manual room construction and digests with single-room registration and adds bulk preflight, locking, replay and atomic writes |
| [Inventory routes](backend/app/api/v1/endpoints/inventory.py) | Adds the landlord-only bulk route and its private response and error handling |
| [Bulk registration tests](backend/tests/test_bulk_room_registration.py) | Covers behavior, isolation, replay, rollback, security, query counts and offline PostgreSQL compilation |
| [C1.6a report](phase-c1-6a-bulk-room-registration-report.md) | Documents the contract, test evidence and outstanding requirements |

The branch was **feature/listing-api** at **3b0fb14**. SHA-256 checks verified 80 unrelated pre-existing files.

## 3. Bulk registration API contract and examples

**POST /api/v1/users/me/properties/{property_id}/rentable-spaces/bulk** requires landlord authentication. The request includes a boolean confirmation for the batch and an explicit declaration for each room.

~~~json
{
  "confirmed": true,
  "rooms": [
    {
      "name": "Garden room",
      "space_key": " GARDEN-ROOM ",
      "client_request_id": "01778a0c-fa2a-480b-8a51-c50bd8732851"
    },
    {
      "name": "Upstairs room",
      "space_key": "upstairs-room",
      "client_request_id": "fe2d208c-e12f-409d-9031-056126bdafb4"
    }
  ]
}
~~~

A new batch returns **201**. A fully matching replay returns **200**. Both return **property_id**, **requested_count**, **created_count**, **replayed_count** and **rooms** in the request order. Each room uses the existing single-room owner representation with its ID, membership state, key, timestamps, archive state, version and listing association if subsequently linked. The UUID and request digest are excluded from the response.

For example, an accepted new two-room batch returns **requested_count = 2**, **created_count = 2** and **replayed_count = 0**. The same declarations can later return **requested_count = 2**, **created_count = 0** and **replayed_count = 2** with the same room IDs.

An HTTP **409** response for a reserved key can identify the affected entry.

~~~json
{
  "detail": {
    "code": "bulk_registration_conflict",
    "issues": [
      {
        "code": "space_key_conflict",
        "item_indices": [1],
        "message": "These physical keys are already registered under this property."
      }
    ]
  }
}
~~~

Item indices are zero-based. **422** structural validation retains field locations under **detail** and omits input values. Duplicate normalized keys and duplicate request IDs use **422** with **invalid_bulk_registration** and issue positions. Authentication errors retain **401** and **403**, inaccessible properties return the existing safe **404**, and database failures use **503**. The endpoint applies **Cache-Control: private, no-store**, including for authentication and body-validation errors.

## 4. Validation rules

- The target must be an active property owned by the authenticated landlord. This applies to new creation and replay.
- The batch must contain 1–30 rooms and a literal JSON **true** confirmation.
- The name uses the existing trimmed 1–150 character rule. The physical key uses the same ASCII lowercase normalization, 1–64 character limit and single-hyphen rules as individual registration. Every declaration has its own UUID.
- Duplicate normalized keys or UUIDs are rejected in a batch. Keys already used by any room under the target property, including archived rooms, remain reserved.
- The API rejects extra fields at both levels. Room ownership, membership, type, archive state and listing links come from the server. The endpoint expects individual room declarations.

## 5. Atomic transaction design

1. Validate and normalize the body and detect duplicates before writes. Compute the same SHA-256 digest used by individual registration, including the target property and affirmative confirmation.
2. Start the inventory write transaction and lock the owned property row using the existing property-first helper. Verify that the property is active under that lock.
3. Read owner-scoped request UUID matches together and classify the batch. If every declaration is new, read reserved physical keys for the property in one set query.
4. Add all new room rows in deterministic UUID order to reduce shared-index contention between batches under different properties. Response ordering remains the submitted order.
5. Flush room inserts to obtain generated IDs and append a safe audit event for each new room. The enclosing transaction commits room and audit writes together.

Any late insert, flush, audit or commit failure rolls back the complete new batch. After a native unique conflict on a recognized room creation constraint, the service releases the failed transaction, reacquires the parent lock and performs fresh, owner-scoped checks. That read classifies a committed winner or returns a safe conflict. It does not attempt another insert in the error path.

## 6. Idempotency and replay semantics

| UUID and digest state | Result |
| --- | --- |
| All declarations are new and all keys are available | One atomic creation and **201**. |
| All UUIDs exist for the owner and target property with the same original normalized digest | A read-only replay and **200**. The response uses current room representations, including permitted later edits and links. |
| Any existing UUID refers to a different original payload or property | **409 client_request_id_conflict** with affected positions. |
| Some declarations are identical replays and some are new | **409 mixed_replay** with the already-registered positions. Submit the new declarations as a separate batch. |
| Another room already holds the requested physical key | **409 space_key_conflict**, including keys held by archived rooms. |
| The target property has since been archived | Existing archived-target **409**. The new endpoint requires an active target even for replay. |

Per-room request IDs retain their existing owner scope. Exact single-room and bulk requests can replay each other. A homogeneous replay is evaluated by its supplied per-room declarations. The existing schema carries no separate batch identity, so order does not determine replay eligibility and a set of matching declarations can have been registered in different transactions. This preserves reliable retry semantics while rejecting an ambiguous partial replay. The original digest remains authoritative after metadata changes.

## 7. Ownership and audit protections

The landlord ID comes from the existing role dependency. The property lookup, UUID lookup, key lookup and replay listing join are owner scoped. Database foreign keys and uniqueness still enforce property ownership, owner UUID uniqueness and physical key reservation. Foreign resources receive the same unavailable response as unknown resources.

Each new room records an append-only **inventory.space_created** event with the landlord actor, room resource ID and existing request context. It carries no private address, tenant details, room declaration text or arbitrary request metadata. No event is written for a replay. Isolated tests checked absence of unintended listings, vacancies, occupancies, enquiries, leads, matching exposures, notifications and trust verification.

## 8. Query-count and performance evidence

The proposed 30-room maximum is below the existing 100-record inventory page cap and tightly limits per-request room and audit work. Each declaration has the existing bounded name and key fields. The item limit controls logical database work and does not set a separate raw HTTP byte limit.

Statement counts were measured with SQLAlchemy instrumentation before HTTP role lookup overhead.

| Room declarations | Fresh owner/validation SELECTs | SQLite room INSERTs | SQLite audit INSERTs | Replay SELECTs / INSERTs |
| --- | ---: | ---: | ---: | ---: |
| 1 | 3 | 1 | 1 | 2 / 0 |
| 10 | 3 | 10 | 10 | 2 / 0 |
| 30 | 3 | 30 | 30 | 2 / 0 |

The fresh reads are the parent lock, UUID lookup and reserved-key lookup. Replay stops after the parent lock and UUID lookup. The service stages writes with the ORM and does no per-item reads or commits. The measured SQLite inserts retrieve generated identities. PostgreSQL may emit a different insert shape under its driver and batching options.

Tests intercepted the property, UUID and key reads and the room and audit insert statements and compiled them using the PostgreSQL dialect without opening a PostgreSQL connection. They verify **FOR UPDATE OF properties**, owner predicates, bounded membership lookups, and inclusion of archived keys in the reservation check.

## 9. Focused and complete backend test results

| Check | Result |
| --- | --- |
| Focused bulk and inventory regression | **99 passed** in 17.60 seconds, exit 0. This included 34 new bulk registration tests. |
| Complete backend regression | **961 passed and 19 subtests passed** in 70.50 seconds, exit 0. |
| Static repository checks | **git diff --check passed** and the Alembic graph was inspected offline. |

The full run reported seven existing deprecation warnings and one OpenAPI warning exposed by the new schema test. The latter concerns an existing duplicate notification preference operation ID. C1.6a leaves that route outside scope.

Before each suite, **PRAGMA database_list** verified an in-memory SQLite target with no hostname or file. Temporary fixture databases were restricted to local SQLite in the OS temporary directory. Dotenv loading was disabled in the runner and non-loopback socket connections were blocked.

Coverage includes one-room and maximum room batches, malformed and duplicate declarations, active and archived key collisions, exact and mixed replay, cross-owner and role checks, archived properties, native unique-error reclassification, rollback after an audit INSERT, independent identities, summary accuracy, and single-room compatibility.

## 10. PostgreSQL validation requirements

Run on the verified disposable target and capture lock order, results, plans, timings and separate-session evidence before deployment.

| Concurrent case | Required result |
| --- | --- |
| Identical bulk requests under the same property | One creation, one full replay, stable room IDs and one audit event per room. |
| Overlapping but different bulk requests under the same property | Serialize on the property lock. Reject a mixed replay or reserved-key collision atomically. |
| Bulk versus single-room creation on the same property | A winning claim is visible on recheck. An identical single-item claim can replay. A losing mixed bulk adds no rooms. |
| Same owner UUIDs contested across two properties, including opposite request ordering | Database uniqueness and deterministic UUID claim order protect the winning property. Verify conflict classification and rollback on any deadlock, serialization error or timeout. |
| Property archive or room membership confirmation versus bulk creation | Preserve property-first locking. No new rooms appear under a parent archived by another transaction. Existing keys remain reserved. |
| Unexpected connection loss or failure during room or audit writes | The committed result is either complete or absent. Verify same-request replay, transactional recovery and absence of duplicate audit writes. |
| 30-room batch in the production pool/driver configuration | Capture actual statement counts and lock duration and verify the column/index targets in representative PostgreSQL execution plans. |

The SQLite checks establish functional behavior and rollback on the isolated test engine. Native PostgreSQL locking, error diagnostics, concurrent replay and query performance remain unverified.

## 11. Known limitations and architecture deviations

- Batch provenance is per room. The service cannot prove which earlier batch originally contained all matching declarations, and it does not reuse any pre-existing room as part of a mixed write.
- Replay returns the current resource representation. The stored original digest, rather than mutable names or listing state, determines whether an input can replay.
- The archived-target requirement for bulk replay is stricter than the existing single-room replay contract. Neither operation releases an archived room's physical key.
- Responses preserve submitted order. Permanent IDs are assigned independently, so a room-ID-sorted inventory list can display a different order.
- The batch limit bounds logical write work. Native PostgreSQL concurrency and performance remain release gates.

## 12. Recommended C1.6b frontend scope

Offer a reviewable list of explicit room names, editable physical keys and stable per-row UUIDs before submission. Preserve the same declarations and IDs when retrying an uncertain response. Map issue indices onto the corresponding rows and let the landlord resolve duplicates deliberately. Explain the all-or-nothing result and reload the property room list and summaries after confirmed creation. Keep advertisement and vacancy editing in their established workflows after registration.

