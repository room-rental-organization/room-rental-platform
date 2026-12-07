# Phase C1.2 — Property and Rentable-Space Database Foundation

Completed on 7 December 2026. Planning baseline [Commercial architecture audit](commercial-architecture-audit.md) · [C1.0 baseline verification](phase-c1-0-baseline-verification.md) · [C1.1 inventory architecture](phase-c1-1-inventory-architecture.md).

## Executive summary

The database foundation adds landlord-owned properties, independently identifiable rentable spaces, and an optional link from an existing listing to one canonical space. Composite foreign keys enforce same-owner relationships, and a unique key reserves each declared physical space within its property even after archiving. The additive migration leaves existing listings unlinked and does not insert inventory rows. Existing listing IDs and rental workflow references remain in place. The full backend suite passed on verified isolated SQLite. PostgreSQL DDL was compiled offline. Live PostgreSQL migration execution and locking remain unverified.

## Repository baseline and files

The inspected checkout was `feature/listing-api` at `3b0fb14`, with existing local changes. Alembic resolved 48 revisions and a single head `20261203_04` before implementation. After implementation it resolves 49 revisions and a single head `20261207_01`, whose direct parent is `20261203_04`. An SHA-256 comparison verified that all 18 pre-existing out-of-scope changed or untracked files stayed byte-for-byte intact. The bridge test and architecture note had approved C1.0a edits already present, and their current-head references were advanced without undoing those corrections.

| File | Change |
| --- | --- |
| [Inventory models](backend/app/models/inventory.py) | Added `Property` and `RentableSpace`, including optimistic ORM versioning. |
| [Listing model](backend/app/models/listing.py) | Added optional space link, same-owner FK and one-listing uniqueness. |
| [Inventory migration](backend/migrations/versions/20261207_01_inventory_foundation.py) | Added the two tables and nullable listing column with constraints and indexes. |
| [Inventory model tests](backend/tests/test_inventory_model.py) | Exercises database constraints, ORM versioning and listing response compatibility. |
| [Inventory migration tests](backend/tests/test_inventory_foundation_migration.py) | Exercises SQLite migration and data preservation and compiles PostgreSQL DDL offline. |
| [Migration bridge test](backend/tests/test_migration_revision_bridge.py) | Advances the head assertion and verifies the new parent edge. Keeps every historic lineage check. |
| [Architecture note](docs/architecture.md#L150) | Updates the documented current head. |
| `phase-c1-2-inventory-foundation-report.md` | Records implementation and verification evidence. |

## Implemented schema and relationships

| Table | Implemented fields |
| --- | --- |
| `properties` | Generated `BIGINT` identity PK, required `landlord_id` and `name` (150 characters), optional `area_id` and `private_address` (255 characters), optional paired `archived_at` and `archived_by_user_id`, creation and update timestamps, positive `BIGINT` row version, required owner-scoped `UUID` request ID and 32-byte `BYTEA` digest. |
| `rentable_spaces` | Generated `BIGINT` identity PK, required `landlord_id` and `name`, optional `property_id`, 64-character physical `space_key`, membership confirmation timestamp and actor, `kind` initially restricted to `unit`, `origin` restricted to `manual` or `legacy_listing`, optional paired archive fields, creation and update timestamps, positive row version, and create request UUID and digest. Request ID and digest are required for manual creation and may both be absent on legacy spaces. |
| `listings` | Adds nullable `rentable_space_id BIGINT`. The existing ID, landlord, prices, deposit, display, location, publication and availability fields are retained. |

All new inventory timestamps are timezone-aware on PostgreSQL. Database defaults provide timestamps on insert and row version 1. The ORM refreshes `updated_at` on its updates and increments/checks `row_version` for both inventory models. Future direct SQL writers must implement an equivalent conditional version update where optimistic concurrency is required.

An owner can have multiple properties and independently rentable spaces. A property can contain several spaces with distinct physical keys. A legacy space can remain provisional with no membership metadata. A confirmed space has a property, physical key, confirmation timestamp and confirmation actor equal to its owner. A manual space is always confirmed. A listing can link to at most one space and a space to at most one listing. Many listings can remain unlinked.

### Database constraints and indexes

- `properties_id_landlord_key` and `rentable_spaces_id_landlord_key` provide composite unique targets. `rentable_spaces_property_landlord_fkey` and `listings_rentable_space_landlord_fkey` use those targets and restrict deletion while referenced. Ordinary user, area and actor FKs on inventory also restrict deletion. Default nullable FK semantics permit an absent property or space link.
- `listings_rentable_space_key` enforces one canonical listing. `rentable_spaces_property_space_key_idx` is unique on `(property_id, space_key)` where the property is present. It includes archived spaces. Physical keys are lower-case ASCII alphanumeric segments separated by single hyphens. The PostgreSQL check uses a C-collated regex. SQLite uses native GLOB and string checks, including rejection of embedded NUL.
- Each inventory table has a separate unique `(landlord_id, client_request_id)` key. Checks enforce nonblank names, positive versions, paired archive metadata, and digest length and request pairing. Space checks enforce the initial kind/origin rules and the complete membership state. Idempotency replay policy will belong to future service code.
- Owner/archive list indexes end in the inventory primary key. The space table also has `(property_id, rentable_space_id)` for child lookup and FK-related access. No identity or uniqueness rule relies on address, area or Google Place ID. [Model constraints](backend/app/models/inventory.py) · [Listing constraints](backend/app/models/listing.py) · [Migration constraints](backend/migrations/versions/20261207_01_inventory_foundation.py)

## Architecture decisions and implementation details

The PostgreSQL model follows the approved C1.1 schema. The first release uses one inventory module for both tables. To align with the existing test patterns, the new identity types use SQLite integer primary keys, UUIDs are emulated on SQLite, and dialect-native checks express the same physical-key rule without relying on an application UDF. SQLite does not reproduce PostgreSQL's native UUID, binary or time-zone semantics. Database-level check and relationship behaviour on SQLite was exercised with foreign key enforcement enabled.

The migration creates the inventory tables and alters listings. SQLite requires a batch rebuild of listings. The migration refuses to start a SQLite batch with incoming foreign-key enforcement active because dropping the old table could cascade to existing child rows. The disposable rehearsal fixture disables enforcement before the batch, re-enables it after commit and checks `PRAGMA foreign_key_check`. PostgreSQL uses ordinary ALTER statements with unique index build and FK validation. There is no PostgreSQL table rebuild branch. The migration refuses downgrade if inventory rows or links exist and takes PostgreSQL exclusive table locks before that guard. After any inventory writes, application rollback on the additive schema or a reviewed forward repair is the expected recovery path.

The ORM relationships set the relationship ID without rewriting `landlord_id`. The FK prevents an accidental cross-owner association. Role authorisation and immutable workflow transitions will be service responsibilities. The schema can support future bulk creation, templates, vacancy/price tools and authenticated quick actions without putting listing content or occupancy state on a space. Stable space and existing vacancy/lead IDs also preserve a route for AI/WhatsApp management, Ready-to-Move matching, placement attribution and capacity modelling. These capabilities were not implemented.

## Verification results

Before each pytest run, the launcher set `DATABASE_URL=sqlite:///:memory:`, disabled backend `.env` loading and verified the resulting local target with `PRAGMA database_list`. SQLAlchemy connections were restricted to in-memory or OS-temporary SQLite. The launcher blocked non-loopback socket connections, and bytecode writes and the pytest cache provider were disabled. No connection to Neon was made.

| Suite | Final result |
| --- | --- |
| Inventory model and migration tests | **30 passed**, 0.73 s, exit 0 |
| All migration test files (22) | **48 passed**, 1 warning, 3.95 s, exit 0 |
| Complete backend regression suite | **833 passed, 19 subtests passed**, 7 warnings, 61.46 s, exit 0 |

The warnings are the existing Alembic `path_separator` and Starlette HTTP 422 deprecations. The focused run checks confirmed/provisional membership, cross-owner references, key formats and uniqueness through archiving, canonical and nullable links, idempotency, archive pair validation, positive and stale row versions, and listing response filtering. Its SQLite fixture checks preserved listing IDs, dependants, and predecessor listing constraints and indexes across the new upgrade and empty downgrade. These fixtures model incoming rental relationships. They do not replace a representative PostgreSQL predecessor database or a full data-preservation rehearsal. The PostgreSQL test generated SQL offline and checked identity, timezone, native UUID/BYTEA, owner FKs and the partial unique index. It did not execute the SQL. [Model tests](backend/tests/test_inventory_model.py) · [Migration tests](backend/tests/test_inventory_foundation_migration.py)

## Security, compatibility and remaining risks

- The existing listing response schemas and privacy behaviour were preserved. The response test checks the new link, property ID and private address are absent from public and landlord listing responses while existing listing values survive. No property-level verification scope or trust inheritance was introduced. Vacancy history, occupancies, enquiries, lead billing and dispute rules, moderation and trust models were left unchanged. [Listing schemas](backend/app/schemas/listing.py) · [Lead model](backend/app/models/lead.py) · [Trust verification](backend/app/models/trust_verification.py)
- **Schema first.** New ORM listing queries select the added column, so advance the database schema before deploying the new application. Old application versions can continue to use existing fields on the expanded schema. Regular PostgreSQL uniqueness/FK creation can scan listings and hold a strong lock. Measure the lock duration before choosing a maintenance window or revising the unpublished migration strategy.
- **Physical identity still requires review.** The database prevents duplicate declared keys within one property. It cannot identify the same physical space under different keys or properties. No legacy grouping, backfill, bed inventory or overlap policy runs in this revision. An FK proves ownership consistency but does not prove the owner's role, current authorisation or rights over a physical building.
- **No verified disposable PostgreSQL target.** A usable local PostgreSQL executable, container runtime or confirmed disposable connection was not available in the checked environment. SQLite cannot validate PostgreSQL regex/collation behavior on live data, stored type behavior, table locks and validation duration, concurrent write races, or recovery from a dropped connection or partially attempted release.

## Recommended C1.3 procedure

1. Obtain a verified disposable PostgreSQL environment with distinct test credentials and external integrations disabled. Confirm host, database, role, schema, starting Alembic marker and backup/restore procedure before any DDL. Use a representative sanitised predecessor at `20261203_04`. Rehearse older supported lineage separately if the deployment starting point requires it.
2. Snapshot listing IDs, current FK pairs, constraint/index state and history counts. Run the new migration on the disposable target. Confirm both new tables are empty, existing links are null and identifier/history comparisons match. Inspect the lock mode, hold time, index build/load and FK validation. Exercise direct SQL rejection of mixed owners, conflicting space keys, canonical links and invalid state, including concurrent transactions. Test the native regex and UUID/BYTEA/timezone types. Confirm the application rollback path and the populated downgrade guard on that target.
3. If results exceed the maintenance window, review a split migration strategy such as a concurrent unique index and staged FK validation while this revision is still unpublished. If the migration has been applied to a shared lineage, use reviewed forward migrations for later changes. Keep production work behind a separate deployment approval.
4. Once reviewed, design and test the separate idempotent legacy backfill with explicit owner confirmation. Preserve legacy listing IDs and memberships until resolved. Treat address and Place ID only as review hints. Leave API implementation and rollout to their approved phases.

C1.2 ends with the schema foundation, tests and report. Backfill, APIs and deployment await architectural review.
