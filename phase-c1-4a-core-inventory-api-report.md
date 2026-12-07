# Phase C1.4a — Core Inventory API

Implemented on 7 December 2026. The core landlord property and rentable-space service and nine owner-scoped REST routes are available in the checkout. They support creation, retrieval, filtering, pagination, metadata edits and explicit confirmation of a provisional space. Existing listing and rental workflows retain their current contracts. This is a development completion checkpoint. Live PostgreSQL validation remains mandatory before deployment. [C1.1 architecture](phase-c1-1-inventory-architecture.md) · [C1.2 schema foundation](phase-c1-2-inventory-foundation-report.md) · [C1.3a PostgreSQL status](phase-c1-3a-postgresql-validation-report.md) · [C1.3b synthetic backfill](phase-c1-3b-legacy-backfill-report.md)

## Files created and modified

| File | Result |
| --- | --- |
| [Inventory schemas](backend/app/schemas/inventory.py) | Added input, response and page models. Rejects unknown write fields and validates keys, metadata and affirmative consent. |
| [Inventory service](backend/app/services/inventory_service.py) | Added owner-scoped operations, version checks, transactional membership and audit writes, and idempotent create handling. |
| [Inventory endpoints](backend/app/api/v1/endpoints/inventory.py) | Added the nine routes with authentication, version headers, private response caching rules and safe status mapping. |
| [API router](backend/app/api/v1/router.py) | Mounted the inventory router. The existing API routes are otherwise unchanged. |
| [Inventory API and service tests](backend/tests/test_core_inventory_api.py) | Added regression coverage against synthetic isolated SQLite. |
| `phase-c1-4a-core-inventory-api-report.md` | Records implementation, test evidence and outstanding PostgreSQL work. |

The checkout was based on `feature/listing-api` at `3b0fb14`. SHA-256 checks confirmed all 30 pre-existing modified or untracked files were byte-for-byte unchanged. No schema changes were required. Alembic still walks 49 revisions with sole head `20261207_01`. No migration, model, frontend, normal listing/vacancy service or provider integration was edited.

## Service operations

- **Properties.** Create and fetch owned properties, list by active or archived state, and patch name, optional area and private address. Explicit `null` clears area or private address. The name cannot be cleared.
- **Spaces.** Create an independent confirmed unit in an active owned property, fetch an owned space, list by property, archive state or provisional state, and edit only its display name. Managed inventory may expose the existing same-owner canonical listing ID as a read-only field.
- **Membership.** Confirm an existing provisional space using an explicit owned active property, normalized physical key and affirmative consent. This preserves its stable space ID, legacy origin and any existing listing link. Successful confirmation appends one safe audit event in the same transaction. Repeated or conflicting confirmation is rejected.
- The service takes the authenticated landlord ID, a database session and validated inputs. It has no HTTP request dependency. Archive, restore, listing-link mutation, automatic grouping, bulk actions, commercial enforcement, and assistant or WhatsApp administration are outside this implementation. [Service operations](backend/app/services/inventory_service.py#L73)

## REST contract and examples

All paths below are under `/api/v1/users/me`. Authentication uses the existing bearer token and landlord role. Single-resource responses have an `ETag` and `row_version` field, and successful inventory responses use `Cache-Control: private, no-store`.

| Method and path | Request and success response |
| --- | --- |
| `GET /properties` | Optional `archived`, `cursor`, `limit`. Returns `{items, next_cursor}`. |
| `POST /properties` | `name`, optional `area_id` and `private_address`, and UUID `client_request_id`. Returns 201 with `Location`, or 200 on an identical replay. |
| `GET /properties/{property_id}` | Returns the owned property with metadata, private address and timestamps. |
| `PATCH /properties/{property_id}` | Requires `If-Match`. Partial update of name, area or private address. Returns the updated property. |
| `GET /rentable-spaces` | Optional `property_id`, `provisional`, `archived`, `cursor`, `limit`. A property filter must identify an owned property. Returns `{items, next_cursor}`. |
| `GET /rentable-spaces/{rentable_space_id}` | Returns the owned space, membership state, key, listing ID if linked, timestamps and version. |
| `POST /properties/{property_id}/rentable-spaces` | Requires `name`, `space_key`, `confirmed: true` and UUID `client_request_id`. Creates a confirmed `unit`. Returns 201 with `Location`, or 200 on an identical replay. |
| `PATCH /rentable-spaces/{rentable_space_id}` | Requires `If-Match`. Accepts `name` only. Returns the updated space. |
| `POST /rentable-spaces/{rentable_space_id}/confirm-membership` | Requires `If-Match`, `property_id`, `space_key` and `confirmed: true`. Returns the original space with confirmed membership. |

Pages are ordered by immutable ID ascending. The cursor is the last ID of the returned page and is exclusive on the next request. The default page size is 50 and the maximum is 100. Archive and provisional filters include both states if omitted. A null `archived_at` denotes an active resource. Space keys are trimmed and ASCII letters lowered before validation. The stored key is made of lowercase ASCII alphanumeric segments separated by single hyphens. The affirmative `confirmed` input must be the JSON boolean `true`.

**Property creation request**

```json
{
  "name": "Garden House",
  "area_id": 1,
  "private_address": "Private owner-facing address",
  "client_request_id": "2eb288fd-e975-41ba-807c-2ffdf2f59dbc"
}
```

A new property can return `201 Created`, `Location: /api/v1/users/me/properties/41` and `ETag: "1"`. The response includes `property_id: 41`, the editable metadata, `archived_at: null`, timestamps and `row_version: 1`.

**Confirm an existing provisional space**

Send `POST /api/v1/users/me/rentable-spaces/73/confirm-membership` with `If-Match: "1"` and `{"property_id": 41, "space_key": "Room-2", "confirmed": true}`. The response is 200 with `ETag: "2"`. Relevant fields are shown below.

```json
{
  "rentable_space_id": 73,
  "property_id": 41,
  "space_key": "room-2",
  "kind": "unit",
  "membership_state": "confirmed",
  "listing_id": 100,
  "row_version": 2
}
```

Missing authentication returns 401 and a non-landlord returns 403. Missing and cross-owner resources share the same 404 response. Domain conflicts return 409, stale versions 412, invalid input or malformed version headers 422, and missing required `If-Match` 428. A version header must contain one quoted positive integer such as `"2"`. Unexpected database errors return a generic 503. [API routes and header handling](backend/app/api/v1/endpoints/inventory.py)

## Authorisation, privacy and legacy compatibility

Every route uses the existing landlord-role dependency and derives ownership from the session's authenticated user. Reads and writes are scoped by owner and resource ID. Request models reject landlord/owner IDs and changes to membership, physical identity or listing links through metadata patches. The database's composite ownership FKs remain a second integrity boundary. The canonical listing lookup is scoped to the same owner.

Private address only appears in owned property management responses. It is not added to public listing serialization, the AI listing payload or audit fields. The membership audit uses the existing append-only security audit helper and records the actor, action, safe space ID and request correlation context. It omits addresses, physical keys, private evidence, request bodies and idempotency digests. Existing listing/user moderation and trust subjects are unchanged. The compatibility test compared the public and landlord listing endpoints and the listing row across a membership change, checked the assistant's public serializer and confirmed that no verification record was created. [Existing role dependency](backend/app/api/dependencies.py#L61) · [Audit helper](backend/app/services/security_audit_service.py#L33) · [Confirmation](backend/app/services/inventory_service.py#L234) · [Compatibility tests](backend/tests/test_core_inventory_api.py)

## Idempotency, optimistic versions and transactions

- Creation hashes normalized, validated inputs with SHA-256 and stores the digest under the existing owner-scoped UUID key. The space digest includes its parent property ID. When a replay matches, it returns the current representation without mutating it. A different payload or different owned parent returns 409. The same UUID may be used independently by a different landlord. A database unique violation triggers a rollback and owner-scoped lookup of any committed winner. An existing archived parent still permits an identical replay of a successful create. It cannot accept a new space.
- Mutations use the request-scoped SQLAlchemy session with a commit on success and rollback on error. Space creation locks the owned parent first. Confirmation locks the property first and then the space, using `FOR UPDATE OF` to avoid locking listing rows joined for read-only projection. It checks version and active state before writing the membership and the audit event. A physical-key conflict leaves the provisional state and audit history intact.
- Metadata writes advance the version even when the submitted value matches the stored value. Row-version predicates in the ORM protect writes after the initial read, and a stale flush maps to 412. Membership confirmation uses the same version rules. A client that repeats confirmation with an old tag receives 412. Repetition with the current tag receives a membership conflict.
- List filters default to both active and archived, and both provisional and confirmed where applicable. Archived resources are readable and filterable. Metadata PATCH is blocked for archived resources. New confirmation and creation require an active parent. Dedicated lifecycle transitions are deferred. [Transaction handling](backend/app/services/inventory_service.py#L327)

## Test results

| Suite | Actual result |
| --- | --- |
| Focused inventory API and service tests | **37 passed**, 5.76 seconds, exit 0 |
| Complete backend regression | **887 passed, 19 subtests passed**, 7 warnings, 75.06 seconds, exit 0 |

The runner verified `sqlite:///:memory:` with `PRAGMA database_list` before collection, disabled backend `.env` loading, restricted database engines to in-memory or OS-temporary SQLite, and blocked non-loopback connections. Focused cases used synthetic data and enabled SQLite FK enforcement. Tests used bearer credentials through the existing role dependency. They covered private and foreign access, invalid input, normalized replays, database unique-violation recovery, version preconditions, pagination, filters, archived targets, repeated confirmations, unchanged legacy responses, and forced commit failure after membership and audit writes. The seven full-suite warnings were existing Starlette HTTP 422 and Alembic path separator deprecations. No Neon or PostgreSQL connection, live backfill, migration or deployment was attempted.

## Outstanding PostgreSQL validation and risks

Complete the previously required C1.3a migration and recovery rehearsal on a verified disposable PostgreSQL database. Add API-specific two-transaction scenarios for same-key and same-request-ID creation across properties, concurrent membership confirmation of a single provisional space, stale writes during commits, property-first lock acquisition and release, and lock contention with any future archive workflow. Verify native constraint/error mapping and rollback of the membership and audit pair after unique violations, statement/lock timeouts and deadlocks. Exercise synthetic predecessor data and public listing and trust invariants. SQLite and simulated concurrent outcomes do not validate PostgreSQL's lock behaviour or isolation semantics.

Private address remains an owner-entered field and is not proof of a property or physical room identity. Uniqueness prevents repeated normalized keys within a property. It cannot detect duplicate real rooms given distinct keys. Review remains necessary for disputed membership. Application changes here rely on an already-expanded database. Deployment must remain gated until the verified PostgreSQL rehearsal and separate approval have been completed.

## Recommended C1.4b scope

After architectural approval, review owner-only linking of an explicitly selected unused space to a currently unlinked owned listing. Preserve the provisional link as the stable identity and include version advancement, conditional updates and listing workflow regression. Finalise archive/restore blockers and the shared listing/vacancy/enquiry locking protocol before enabling lifecycle mutations. Keep automatic grouping, verification inheritance, provider integrations and commercial enforcement outside that increment. C1.4b has not started.
