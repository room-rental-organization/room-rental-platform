# Phase C1.1 — Inventory Architecture

Prepared 7 December 2026 for the Room Rental Platform. The [commercial architecture audit](commercial-architecture-audit.md) and [C1.0 baseline verification](phase-c1-0-baseline-verification.md) are the planning baseline. This specification proposes owner-scoped property and space identities while keeping listings and their existing rental records intact. The design is pending approval. Payments, subscriptions, entitlement enforcement and AI credits are outside the implementation scope.

## C1.0a baseline correction and verification

The working branch is `feature/listing-api`, based on commit `3b0fb144a7365cef562954cefcfef410133c1051`. The migration bridge test now expects the verified single head `20261203_04` and explicitly checks that its parent is `20261203_03`. All existing deployed bridge, merge and lineage checks remain. The deployment note in `docs/architecture.md` names the same head. The existing historical reference to `20261203_03` as the tenant-journey index revision is accurate. No migration was edited or renumbered. [Bridge test](backend/tests/test_migration_revision_bridge.py#L20) · [Architecture note](docs/architecture.md#L150) · [Current head](backend/migrations/versions/20261203_04_matching_execution_analytics.py#L7)

| Backend run | Actual result |
| --- | --- |
| All 21 existing `*migration*.py` test files | **44 passed**, 1 warning, 2.09 seconds, exit 0 |
| Full backend regression suite | **803 passed, 19 subtests passed**, 7 warnings, 46.00 seconds, exit 0 |

Each run independently overrode `DATABASE_URL` with `sqlite:///:memory:`, disabled backend `.env` loading, checked the application settings and verified the target with SQLite `PRAGMA database_list` before pytest collected tests. SQLAlchemy engines were restricted to local in-memory or OS-temporary SQLite, and the launcher blocked non-loopback socket connects. Pytest caching and Python bytecode writes were disabled. The reported warnings are Alembic `path_separator` and Starlette HTTP 422 constant deprecations. These runs verify the isolated regression baseline. A PostgreSQL migration rehearsal remains outstanding. No connection to Neon was made. The existing frontend and untracked work were preserved. [Backend settings](backend/app/core/config.py#L11) · [Database session](backend/app/db/session.py) · [Alembic environment](backend/migrations/env.py)

## 1. Entity model and first-release boundaries

- A **Property** is a private landlord-managed physical grouping. It may have zero or more independently rentable spaces.
- A **RentableSpace** is the identity of one independently rentable physical unit. A provisional legacy space can exist without a property. A confirmed space belongs to exactly one property.
- A **Listing** remains the marketing and workflow record. It may have no space link, or it may be the one canonical listing linked to a space. A space may exist without a listing. During the first release a linked listing cannot be replaced by another listing, so current vacancy and occupancy rules keep their original scope.
- A room in a property can have separate vacancies and occupancy from its neighbours. The property has no inventory-wide vacancy or price of its own.
- No existing primary keys or rental workflow foreign keys move. Verification stays on its existing user or listing subject.

```mermaid
erDiagram
    LANDLORD_USER ||--o{ PROPERTY : owns
    LANDLORD_USER ||--o{ RENTABLE_SPACE : owns
    LANDLORD_USER ||--o{ LISTING : owns
    PROPERTY o|--o{ RENTABLE_SPACE : groups
    RENTABLE_SPACE o|--o| LISTING : identifies
    LISTING ||--o{ VACANCY : advertises
    VACANCY ||--o{ VACANCY_EVENT : records
    VACANCY ||--o| OCCUPANCY : yields
    LISTING ||--o{ OCCUPANCY : references
    LISTING ||--o{ CONTACT_REQUEST : receives
    VACANCY o|--o{ CONTACT_REQUEST : relates_to
    CONTACT_REQUEST ||--o| LEAD : yields
    VACANCY o|--o{ LEAD : relates_to
    LISTING ||--o{ LISTING_MODERATION : retains
    LISTING o|--o{ TRUST_VERIFICATION_REQUEST : scopes
```

The diagram shows selected relationships. User-level trust checks, tenant links, and lead and enquiry histories retain their existing relationships. Occupancy and optional enquiry and lead vacancy references continue to enforce listing identity through their existing composite keys. [Listing model](backend/app/models/listing.py) · [Vacancy and occupancy](backend/app/models/vacancy.py) · [Enquiries](backend/app/models/contact_request.py) · [Leads](backend/app/models/lead.py) · [Moderation](backend/app/models/listing_moderation.py) · [Trust](backend/app/models/trust_verification.py)

## 2. Proposed PostgreSQL schema

Use `BIGINT GENERATED ALWAYS AS IDENTITY` for new inventory IDs to match existing identifiers. All new inventory timestamps use `TIMESTAMPTZ`, written in UTC. Existing timestamp columns keep their current types. Fields are required unless marked optional.

### Properties

| Field | Type | Meaning |
| --- | --- | --- |
| `property_id` | `BIGINT` identity, PK | Stable property ID |
| `landlord_id` | `BIGINT`, FK to `users.user_id` | Authoritative owner for this property |
| `name` | `VARCHAR(150)` | Owner-facing property label |
| `area_id` | Optional `BIGINT`, FK to `areas.area_id` | Owner-managed geographic classification |
| `private_address` | Optional `VARCHAR(255)` | Owner-managed building address, available only through authorised inventory access |
| `archived_at`, `archived_by_user_id` | Optional `TIMESTAMPTZ`, optional `BIGINT` user FK | Current archive state and actor |
| `created_at`, `updated_at`, `row_version` | `TIMESTAMPTZ`, `TIMESTAMPTZ`, `BIGINT` | Version starts at 1 and increments on write |
| `client_request_id`, `create_request_hash` | `UUID`, `BYTEA` | Owner-scoped create retry key and fixed-length digest of validated create input |

Add `UNIQUE (property_id, landlord_id)` for composite references, `UNIQUE (landlord_id, client_request_id)` for retries, and index `(landlord_id, archived_at, property_id)` for owner lists. Check a non-blank name, a positive version, a 32-byte digest and paired archive fields. Keep labels, address and area non-unique. Keep exact coordinates and Google Place IDs on the current listing path in this release.

### Rentable spaces

| Field | Type | Meaning |
| --- | --- | --- |
| `rentable_space_id` | `BIGINT` identity, PK | Stable physical unit ID |
| `landlord_id` | `BIGINT`, FK to `users.user_id` | Owner, including before the space has a property |
| `property_id` | Optional `BIGINT` | Confirmed membership, null for provisional spaces |
| `name` | `VARCHAR(150)` | Owner-facing label, initially copied from the legacy listing title if valid, otherwise a stable listing-ID label |
| `space_key` | Optional `VARCHAR(64)` | Owner-declared physical unit reference within a property, such as `room-2` |
| `kind` | `VARCHAR(32)` with check | Initial value `unit`, covering an existing room or independent dwelling. Existing listing room type remains authoritative for the advert. |
| `origin` | `VARCHAR(24)` with check | `manual` or `legacy_listing` |
| `membership_confirmed_at`, `membership_confirmed_by_user_id` | Optional `TIMESTAMPTZ`, optional `BIGINT` user FK | Evidence of explicit owner confirmation |
| `archived_at`, `archived_by_user_id` | Optional `TIMESTAMPTZ`, optional `BIGINT` user FK | Current archive state and actor |
| `created_at`, `updated_at`, `row_version` | `TIMESTAMPTZ`, `TIMESTAMPTZ`, `BIGINT` | Creation, last change and optimistic concurrency version |
| `client_request_id`, `create_request_hash` | Optional `UUID`, optional `BYTEA` | Required together for manual creation. Legacy backfill uses the locked listing relationship as its retry anchor. |

Add `UNIQUE (rentable_space_id, landlord_id)` and `FOREIGN KEY (property_id, landlord_id) REFERENCES properties (property_id, landlord_id) ON DELETE RESTRICT`. The property FK uses default PostgreSQL `MATCH SIMPLE` so an absent property is valid, with a separate required owner FK. A check pairs property, key, confirmation time and actor. All four fields are present for confirmed membership, and all are null for provisional legacy rows. Manual spaces are created confirmed. Initial confirmation actor equals the owner. Normalize `space_key` with a fixed lowercase ASCII format and validate it in the database. Use a partial unique index on `(property_id, space_key) WHERE property_id IS NOT NULL`, including archived rows. Add a unique `(landlord_id, client_request_id)` for manual create replay, the digest and version checks, archive pair checks, and an owner list index on `(landlord_id, archived_at, rentable_space_id)`. Add an index starting with `property_id` for child queries and FK/delete checks. Consider a bounded partial index for provisional review only if representative plans need it.

### Listings

Add nullable `rentable_space_id BIGINT` and `FOREIGN KEY (rentable_space_id, landlord_id) REFERENCES rentable_spaces (rentable_space_id, landlord_id) ON DELETE RESTRICT`. Use `MATCH SIMPLE` so older listings remain valid. Add `UNIQUE (rentable_space_id)` with normal PostgreSQL null semantics. This covers active and historical listings, prevents a second canonical advert for a linked space, and indexes the lookup. Keep the current listing owner FK and every existing constraint. There is no additional `property_id` on listings, vacancies, occupancies, contact requests, leads or trust. Property membership is reached through the space.

## 3. Ownership, lifecycle and conflict rules

**Owner checks.** All inventory routes require a landlord role and scope reads and writes to the authenticated user. Derive the owner server-side. The composite FKs block cross-owner linking even when application validation is bypassed. The service validates that the target entity is active and that explicit transitions are allowed. The first release provides no transfer, co-ownership, general reparenting or deletion API. An operator correction later would require a dedicated authorised, audited flow. Keep inventory confirmation and archiving events in an append-only audit trail using the existing safe security audit pattern, without private addresses, tenant details or evidence. [Existing security audit model](backend/app/models/security_audit.py) · [Trust gate](backend/app/services/trust_verification_service.py#L1042)

**Property lifecycle.** Create active, edit owner-facing metadata with version checks, archive only after all linked spaces are archived, and restore explicitly. Archiving or restoring a property does not cascade or republish inventory. Retain ownership and historical references.

**Space lifecycle.** Backfill creates provisional spaces. The landlord confirms membership by selecting an active owned property and affirming a unique physical key, or creates a new space directly in a property. Confirmation is one-way through the ordinary first-release API. Archived spaces retain membership, key and listing link. Before archive, require no live or pending public listing, active vacancy, ongoing or future occupancy, or open enquiry/lead work requiring the unit. A listing with unresolved legacy rental state requires review, especially if occupancy has no move-out date. Return a conflict with blocker categories. Use existing operational workflows to resolve blockers. Restoration requires an active property for confirmed spaces and never changes listing publication or trust state. Existing historical reads and management operations remain available.

**Concurrent changes.** Serialize competing membership and archive operations on the property row, then the relevant spaces and listings using a consistent order across inventory operations. Recheck state after taking locks. Before enabling archive, arrange for linked legacy listing, vacancy and enquiry/lead mutations that can introduce blockers to take the same space guard before their existing transactional writes or use another equivalent shared serialization strategy. Keep the existing vacancy, enquiry and lead lock order within those writes. This closes the archive-versus-open/fill/submit race, including cases where a query for blockers sees no rows. Database uniqueness resolves create/link races. Use stable conflict responses, bounded retry for transient deadlocks, and a PostgreSQL concurrency test before releasing archive.

**Duplicate and overlapping inventory.** One listing per space and one declared physical key per property are enforceable. Restoring an archived record is the path for reusing that key. Owner review is still needed for a single physical room entered under different labels, overlapping property records, or legacy duplicate adverts. Show possible duplicates as review hints and require distinctness confirmation. Never merge by address, Google Place ID or AI-generated information. Keep vacancy uniqueness per listing and keep historical occupancy records with their existing dates. Reconciliation should flag apparent duplicate and overlapping legacy occupancies for review, leaving them intact.

**Future beds and whole-property rentals.** The space ID is independent of listing room type, so later kinds can represent beds or a whole property. C1 keeps overlap-based offerings out of the API. Before introducing them, model shared physical resource claims explicitly. A whole-property booking should claim the resources of its child rooms or beds for the same effective interval, while a bed booking claims only its constituent resource. On an isolated PostgreSQL design proof, evaluate transactional locking or exclusion constraints on per-resource date ranges so concurrent reservations and occupancies cannot overlap the same resource. Scope edits to historical resource assignments and define interval boundaries and open-ended claims before adding any exclusion constraint. No bed identities are inferred from a “shared room” label.

## 4. Authoritative fields and compatibility

| Data | Authority and projection |
| --- | --- |
| Property name, property area and private address | Property is authoritative for owner inventory and explicit membership. Property edits do not rewrite legacy listing display fields. |
| Space identity, physical key, membership and archive | RentableSpace. No rent, deposit, vacancy or marketing fields on the space. Space readiness does not publish a listing. |
| Title, description, room type, photos, amenities, advertised address/location and deposit | Listing. Retain current schemas, moderation and public projection. Exact coordinates and Place IDs stay in the existing restricted landlord path. Keep public map approximation and `no-store` behavior. |
| Price | Listing rent remains the advertised base rent. Vacancy rent remains the price for that vacancy as currently used by the vacancy service. Occupancy rent is the recorded outcome copied at fill. Maintain each value and its history. C1 does not normalise old differences or override prices from inventory. |
| Availability | Listing retains its current date, availability and publication fields and existing public eligibility rules. Vacancy owns episode dates, state and resolution. Occupancy owns the recorded tenant tenure. Preserve how existing services update these fields together. |
| Trust, moderation, analytics | Listing and user verification subjects and listing moderation remain authoritative at their existing scopes. Never copy approvals to sibling listings or upgrade property trust from an old listing badge. Keep the existing analytics `property_listing_id` heuristic as a legacy query. Add canonical, owner-scoped filtering separately and make coverage explicit before changing any marketplace metrics. |

Manual listing creation continues to accept the existing request and create a draft. A future owner-only inventory flow may add an explicitly selected space, by creating a linked draft or attaching a listing that has no existing space during rollout. Validate owner and state and refuse competing links. If the legacy listing already has a provisional linked space, confirm that space instead of replacing its ID. Apply the same ownership and link checks through the common landlord listing service so manual and assistant entry points agree.

The assistant continues to validate the existing listing draft request, lock its conversation, call the common service with `commit=False` and commit the listing and `created_listing_id` together. Legacy or in-flight conversations can confirm without new identifiers. An optional explicit selected space would come from an authenticated, owner-controlled selection outside the LLM payload. Never let model-generated address, labels or IDs determine membership, and keep private property data out of AI prompts and public payloads. [Listing writes](backend/app/services/landlord_listing_service.py#L75) · [Vacancy state and prices](backend/app/services/vacancy_service.py) · [Assistant confirmation](backend/app/services/assistant_service.py#L151) · [Listing response schemas](backend/app/schemas/listing.py) · [Public map](backend/app/api/v1/endpoints/listings.py#L111) · [Legacy analytics grouping](backend/app/services/landlord_performance_analytics_service.py#L425)

## 5. Proposed landlord management API

New routes are proposed under `/api/v1/users/me`. Use snake_case JSON, request validation with unknown write fields rejected, bounded cursor pagination using immutable IDs, and owner-scoped representations. All legacy routes and response shapes stay available.

| Method and path | Request and response contract |
| --- | --- |
| `GET /properties`, `GET /properties/{property_id}` | List by archive filter and cursor, or fetch one. Return ID, name, area/private address, archive state, timestamps and version. Counts, if included, are inventory counts with defined filters. |
| `POST /properties` | Body has `name`, optional `area_id`, `private_address` and required `client_request_id`. Return 201 and Location on create, or 200 on exact replay. |
| `PATCH /properties/{property_id}` | Update allowed metadata and return the resulting representation. Requires the current version via `If-Match`. |
| `GET /rentable-spaces`, `GET /rentable-spaces/{rentable_space_id}` | Optional `property_id`, provisional/archive filters and cursor. Return ID, name, kind, owner-safe membership state, key, canonical listing ID if linked, archive state and version. |
| `POST /properties/{property_id}/rentable-spaces` | Owner provides `name`, `space_key`, explicit confirmation and `client_request_id`. Initially `kind=unit`. Create confirmed space, return 201 and Location or 200 on exact replay. |
| `PATCH /rentable-spaces/{rentable_space_id}` | Edit owner-facing name. Membership and claimed physical key cannot be replaced by a metadata update. Requires `If-Match`. |
| `POST /rentable-spaces/{rentable_space_id}/confirm-membership` | Owner provides `property_id`, `space_key` and affirmative confirmation. Requires `If-Match`; return updated state. No bulk address matching or reassignment. |
| `POST /rentable-spaces/{rentable_space_id}/link-listing` | Link one explicit owned, previously unlinked listing to an unused confirmed space during the additive rollout. Body has `listing_id`; require `If-Match`; lock both rows and return updated state. After an existing listing is linked, link replacement or detach is unavailable. |
| `POST /properties/{id}/archive`, `POST /properties/{id}/restore`, `POST /rentable-spaces/{id}/archive`, `POST /rentable-spaces/{id}/restore` | Require `If-Match`. Return the resulting lifecycle state or a conflict with safe blocker categories. No cascade. |

Return 401 for missing authentication, 403 for an authenticated non-landlord, 404 for unavailable or cross-owner entities, 409 for duplicate keys, conflicting links or lifecycle blockers, 412 for stale versions, 428 for missing required preconditions and 422 for validation failures. Return the version in inventory responses via ETag and JSON. Create replays with the same owner/request UUID and validated payload reuse the existing ID and current representation. Different payloads, including a different parent, return 409. Never store raw request payloads in logs. For versioned actions, repeated submission with a stale ETag can fetch the current resource and verify the earlier outcome. A write that updates a link must increment the space version even when the stored FK lives on the listing.

## 6. Additive migration and legacy backfill

1. **Prepare.** Correct and retain the verified baseline. Write the inventory migration after `20261203_04` once approved. Establish PostgreSQL schema and index baselines in a disposable environment. Estimate DDL locking and plan validated constraint checks. For large tables, evaluate a concurrent unique index on the nullable listing link and a separately validated FK, with explicit handling for a failed or invalid index. Each step must work under the intended deployment's transaction model.
2. **Expand.** Create properties and spaces, add the nullable listing link and enforce owner/space constraints. No existing row is rewritten or required to acquire a property at schema expansion. Deploy compatible readers first, then guarded writers. Use no inferred location grouping. Separate the schema revision from long-running data backfill.
3. **Dry-run.** Count listings per owner by state, already linked/unlinked, proposed provisional spaces, and classes of unusual candidates. Inspect missing ownership, broken existing references and ambiguous duplicate/history hints. Use IDs and redacted diagnostics rather than printing addresses, tenancy data or credentials.
4. **Backfill.** Iterate by listing primary key in bounded transactions. Lock the targeted listing, re-read owner and space link, skip already linked rows (whether created by the job or the owner), create one provisional legacy space, and set its listing link in the same transaction. That committed one-to-one link is the retry anchor. Rollback removes both changes on interruption before commit. Resuming after commit sees the existing link. Use conditional writes and constraints to resolve races. Log aggregate counts and safe IDs. Map archived/closed listings for history and leave space archiving to explicit review. A later commercial policy can exclude historical inventory independently. Never cast `available_units` into extra spaces. A bounded catch-up pass covers concurrently created listings and any skipped locked rows. Locking a listing for a backfill row must not subsequently wait on a pre-existing space row that locked inventory paths already hold.
5. **Reconcile and confirm.** Compare complete original ID sets and existing FK pairs on a quiescent sample or consistent snapshots, separating authorised concurrent writes from migration differences. Compare row counts and hashes or exact projections for vacancies/events, occupancies, enquiries, leads/histories, moderation, trust/evidence, photos and reviews. Verify zero cross-owner links, zero links shared by multiple listings, one committed space per eligible legacy listing, no lost mappings and no unintended property assignments. Report provisional counts, exceptions, catch-up backlog and rerun totals. Owner confirmation uses the explicit route. Recheck public map and assistant redaction before enabling owner management and customer-facing filters.

The legacy listing link can stay nullable indefinitely for backwards compatibility. Requiring it globally or changing legacy analytics is a separate decision with dedicated compatibility evidence.

## 7. Future subscription capacity calculation

A later entitlement service should compute capacity from distinct owner-scoped `rentable_space_id` values in an agreed capacity-bearing lifecycle, aggregated by landlord across properties. Do not count properties, vacancy episodes, leads, occupancies or multiple adverts for the same future space. As a proposed observation metric, count confirmed and provisional non-archived spaces once and expose provisional and unmapped listing counts alongside it. During transition an unmapped listing may serve as a temporary one-per-listing estimate, with linked listings excluded from that estimate. Keep estimate and confirmed totals distinguishable. A property with three independently rentable units contributes three space identities. A currently occupied space can remain part of the inventory count if the approved commercial policy counts managed stock independent of vacancy state. Starter, Growth and Professional limits come from the commercial proposal, while charging, archive/downgrade policy, add-ons, counted states and overlapping inventory treatment require separate approval. C1 records no plans, charges or entitlement denials. [Commercial proposal](commercial-architecture-audit.md)

## 8. PostgreSQL rehearsal and recovery

- Use a disposable PostgreSQL database or approved sanitised restoration with distinct credentials. Verify host, database, branch, role, `alembic_version` and actual schema before running DDL. Isolate provider settings and external sends. The first Alembic revision assumes legacy tables already exist, so an empty database alone cannot prove the migration path.
- Rehearse `20261203_03` → `20261203_04` where applicable, the supported legacy deployed bridge path from a representative starting schema, and verified head → proposed inventory revision. Detect marker/schema mismatches before proceeding. Validate partial indexes, FK validation, lock and timeout behaviour, PostgreSQL data types and authorisation invariants. Require representative data volumes and overlapping rental cases. Test both a slow backfill and retries after interruption.
- Establish a restorable backup/snapshot, reconciliation evidence and a known rollback point before any separately approved deployment. Rehearse switching application code back against the expanded nullable schema and disabling new inventory entry points during recovery. Preserve confirmed membership/history on application rollback. Prefer forward repair for durable inventory data. Where recovery requires restore, rehearse on another isolated target and document possible writes since the backup, cutover checks and acceptable recovery objectives. Avoid destructive downgrade after data has been populated. [Legacy base](backend/migrations/versions/20261027_01_phase_3_listing_schema.py) · [Deployed bridge](backend/migrations/versions/20261127_26_deployed_revision_bridge.py) · [Merge revision](backend/migrations/versions/20261202_01_merge_deployed_and_local_heads.py)

## 9. Required tests and phased implementation

| Phase | Implementation and acceptance evidence |
| --- | --- |
| C1.0a and C1.1 | Baseline corrected and tested. Architecture review, including owner-only confirmation, uniqueness and archive rules. |
| Approved schema expansion | PostgreSQL migration tests from real predecessor schema. Direct SQL verifies cross-owner FK rejection and missing property or listing link permitted where intended, same-property key conflicts (including archived rows), one canonical listing and safe old-version application access. Check invariant and FK coverage for existing records. |
| Approved backfill and reconciliation | Same address/Place ID across owners and across rooms, provisional spaces with no property, already linked and historical listings, interrupted batch, repeated run, owner link versus backfill, concurrent workers and catch-up during writes. Compare original IDs, historical FKs, occupancy/enquiry/lead records and moderation/trust data. |
| Approved owner API and integration | API security tests for role, object-ID isolation, attempted owner spoofing, immutable link and membership, ETag and retry semantics. Exercise create/replay races, simultaneous key claims, archive versus confirm/open/fill/submit/enquiry creation, restoration, and safe failure when blockers appear. Independently open and fill two rooms in one property without altering their sibling records. |
| Approved compatibility and launch readiness | Manual and in-flight assistant drafts with and without an explicitly selected owned space, assistant retry, listing details/search/map, array vs paginated response, vacancy matching, enquiries/leads, moderation, trust evidence and legacy analytics. Verify private property data and exact coordinates are absent from public and assistant payloads, approvals remain listing-scoped, and no property update overwrites advert price/availability. Complete PostgreSQL recovery rehearsal. |

**Risks and decisions to resolve before implementation.** Confirm the scope for whole-property versus room offerings, future bed treatment, whether property transfer is needed at launch, and whether there is an operational path to resolve open-ended occupancy blockers. Validate the new shared lock protocol against existing vacancy transaction order before implementing archive. Keep unmatched historic spaces provisional until owner confirmation. Approve a separate change for new canonical analytics and for any future commercial lifecycle policy.

**Approval checkpoint.** The only existing-file changes in this phase are the approved test and documentation corrections. This specification creates no database model, migration, route or frontend feature. Implementation and PostgreSQL rehearsal await approval.
