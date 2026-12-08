# Phase C1.3a — PostgreSQL Migration Rehearsal and Database Integrity Validation

Checked on 7 December 2026. **Decision: NO-GO for C1.3b backfill or deployment.** The repository baseline matches the C1.2 report. A verified disposable PostgreSQL target was unavailable, so the environment gate stopped this phase before database access. This is an environment blocker. There is no new PostgreSQL evidence for accepting or rejecting the migration design.

## Environment recovery attempt

The recovery run checked whether `INVENTORY_TEST_DATABASE_URL` was configured in the Windows process, user or machine environment. It was absent or empty in all three scopes. The check returned presence flags only. The target identity, actual revision and schema could therefore not be verified. The run stopped at that gate.

No database connection, predecessor fixture, snapshot, migration, rollback or regression test was attempted during this recovery run. No fallback to the application database configuration was attempted. Only this report was updated. Earlier test results below remain historical evidence.

**Recovery decision: NO-GO.** Before resuming, make `INVENTORY_TEST_DATABASE_URL` available to the execution environment through the approved secret channel. Supply the expected disposable host or branch identifier, database and role separately as non-secret verification details. Predecessor schema verification at `20261203_04` and the PostgreSQL rehearsal remain pending.

## 1. Repository baseline

The working branch is `feature/listing-api` at `3b0fb144a7365cef562954cefcfef410133c1051`, 0 ahead and 0 behind its local tracking ref. The checkout contains the previously approved baseline corrections, C1.2 code/tests and reports, and pre-existing frontend work. Nothing was staged or fetched for this phase. `git diff --check` passed. Alembic's file-only walk traversed **49 revisions**, with base `20261027_01` and sole head `20261207_01`. The head's direct parent is `20261203_04`. The graph walk reported no warnings.

The inventory model and migration agree on the relationships under review. The migration creates two inventory tables and adds a nullable listing link with same-owner FK and one-listing uniqueness. The PostgreSQL path uses ordinary listing DDL and has an explicit populated-downgrade guard. The source does not backfill inventory or infer property membership. This is source evidence only. [Commercial audit](commercial-architecture-audit.md) · [C1.0 baseline](phase-c1-0-baseline-verification.md) · [C1.1 design](phase-c1-1-inventory-architecture.md) · [C1.2 implementation](phase-c1-2-inventory-foundation-report.md) · [Inventory model](backend/app/models/inventory.py) · [Listing model](backend/app/models/listing.py) · [Migration](backend/migrations/versions/20261207_01_inventory_foundation.py)

## 2. PostgreSQL environment and isolation evidence

| Candidate | Observed result |
| --- | --- |
| Local PostgreSQL | No PostgreSQL server/client tools resolved on PATH. The checked Windows install locations and Windows services showed no PostgreSQL installation or service. No listeners were observed on the local candidate ports 5432, 5433 or 55432. These checks do not establish whether another host or unexamined port has PostgreSQL. |
| Containers | Docker, Podman, nerdctl and ctr were unavailable on PATH. No Docker or Podman Windows service was found. |
| WSL | The Windows launcher is present. Its distribution query did not return usable results during the check. No distributions were registered for the current Windows user. |
| Hosted database | The request supplied no explicitly approved disposable connection or isolated Neon development branch. Presence of the repository's `backend/.env` does not establish an authorised target. It was not used. |

No database session was opened. Host, database, role, environment/branch identity, actual revision/schema and target-specific restore procedure therefore remain unverified. No credentials were read from the application environment file, no provider calls were made, and no system software or cloud resources were installed or provisioned.

## 3. Predecessor schema and proposed fixture

Prepare a synthetic or explicitly approved sanitised PostgreSQL predecessor at `20261203_04`. The first repository revision renames existing `listing` and `listing_photo` tables and transforms legacy suburb data. Establish a known-good predecessor schema or restore an approved predecessor artifact with matching physical objects and Alembic marker. An empty database plus an Alembic stamp does not establish that state.

Seed independent landlords and several listings, including matching-looking addresses and Place IDs, with active and inactive states. Include upcoming, open and historical vacancy episodes, current and historic occupancies, enquiries, leads with valid billing eligibility and separate disputed leads, moderation history, trust requests and photos. Include relevant lead/enquiry histories and other dependants. Before any upgrade, record table row counts, primary keys, FK pairs and definitions, constraints, index definitions/state, and deterministic fingerprints of existing rows. Record fixture volume and relation sizes so lock observations can be interpreted. No predecessor fixture was created in this run. [Base migration and legacy prerequisites](backend/migrations/versions/20261027_01_phase_3_listing_schema.py#L13) · [Lead and dispute constraints](backend/app/models/lead.py)

## 4. Migration execution and data reconciliation

The `20261203_04` → `20261207_01` upgrade was **not run**. On the approved target, verify the successor Alembic marker, the two initially empty inventory tables and the nullable link on every pre-existing listing. Compare the listing ID set and the predecessor snapshots before introducing inventory test mutations. Verify all old FK pairs, row contents, listing checks and indexes, including the records used by leads, trust and moderation. Check that the new FK is validated and its associated uniqueness is valid. No data-preservation claim for live PostgreSQL can be made from this run.

## 5. PostgreSQL constraint tests

No PostgreSQL constraint tests were executed. On the disposable target, exercise native identity-generated IDs, UUID and BYTEA round trips, timezone-aware timestamps, the C-collated physical key check, owner-mismatch rejection on both composite FKs, duplicate per-property keys including archived rows, the canonical listing limit, and multiple unlinked listings. Validate provisional and confirmed membership, malformed membership/archive pairs, owner-scoped request ID uniqueness, positive versions and stale ORM writes. Use known synthetic values and check specific constraint or SQLSTATE outcomes so an unrelated failure cannot stand in for the intended guard. [Model constraints](backend/app/models/inventory.py) · [Existing model tests](backend/tests/test_inventory_model.py)

## 6. Concurrency tests

No concurrent PostgreSQL transactions were executed. Exercise key creation, listing link and duplicate request-ID races using separate connections. Arrange for one transaction to acquire the conflicting state before releasing the other, and boundedly observe blocking and resolution. Verify exactly one successful conflicting mutation, correct loser outcomes and final persisted rows. Test both commits and competing rollbacks, stale row versions and recovery after a failed statement. Archive-versus-vacancy service coordination belongs to a later phase.

The deferred validation matrix also includes lead-linked admin report actions against bulk eligibility checks, dedicated dispute resolution and room archival. It covers same-report and independent-listing races, archived remediation, association changes, deadlock and timeout recovery, and rollback with lock release. [C1.6d.1a concurrency matrix](phase-c1-6d-1a-rental-dispute-locking-report.md#13-mandatory-postgresql-concurrency-tests)

## 7. Locking and performance observations

No migration duration, lock modes or durations, index build observations, foreign-key validation, or concurrent workload effects were measured. On the disposable target, time the upgrade and sample PostgreSQL lock/wait state with a separate observer while representative reads and writes run. Rehearse with bounded lock and statement timeouts and an intentional blocker. After failure, check the old revision, unchanged data and absence of partial inventory artifacts before retrying. Record relation sizes and workload. A small synthetic data set can show the lock pattern and recovery, while a maintenance-window decision also needs representative table volumes and workload. A redesign requires review before any migration changes. [Current DDL and locking notes](backend/migrations/versions/20261207_01_inventory_foundation.py)

## 8. Recovery and compatibility

Old-application compatibility, PostgreSQL downgrade, transaction failure recovery and backup restoration were not exercised. On separate disposable copies, exercise old application reads and ordinary listing writes after expansion, an empty-inventory downgrade, and a populated downgrade refusal followed by unchanged inventory. Restore an approved pre-upgrade snapshot into another disposable database and verify the marker and baseline fingerprints. For populated inventory, keep the additive schema when rolling back application code and preserve durable records for forward recovery.

## 9. Regression evidence

| Evidence | Status |
| --- | --- |
| Git diff check and Alembic file graph | Executed for C1.3a. The working diff passed and the graph matched the published baseline. |
| SQLite focused inventory tests | 30 passed in C1.2. No new run after the C1.3a environment gate stopped the phase. |
| SQLite migration and full backend suites | 48 migration tests passed, and 833 backend tests plus 19 subtests passed in C1.2. No new run in this phase. |
| Offline PostgreSQL DDL compilation | Verified by C1.2's tests. No new compilation executed in this phase. |
| PostgreSQL runtime tests | None executed. No PostgreSQL target was selected or contacted. |

The historical figures are from the [C1.2 verification record](phase-c1-2-inventory-foundation-report.md#L51). SQLite and compilation evidence do not establish PostgreSQL integrity or operational safety.

## 10. Files changed

This report is the sole new deliverable. The migration, application, tests and existing working-tree changes were preserved.

## 11. Setup needed to resume

1. Provide or separately approve a **dedicated disposable PostgreSQL target**. Suitable options are a loopback-only local instance or container with its own data directory, a disposable managed database, or an explicitly approved isolated Neon development branch containing synthetic or approved sanitised data. Use a rehearsal-only database, role and credentials.
2. Supply the safe connection through a designated secret location or process-local setting, and identify the expected host/port, database, role and environment or branch separately from the credential. Use an isolated process that does not load the repository's normal backend `.env`. Disable outbound integrations and workers. Confirm a verified snapshot/restore path and that disposable copies are available for rollback and contention probes.
3. After approval, verify the target identity with provider metadata or local instance configuration and a read-only database identity/schema probe. Confirm the role and database name, actual starting Alembic marker, matching objects and an isolated restore artifact before running migrations. Use the fixture, measurements and recovery checks above. Stop on mismatch or a proposed schema redesign.

## 12. C1.3b backfill recommendation

After C1.3a is rerun successfully and approved, design an idempotent backfill that creates one provisional space per unmapped listing and assigns the link in the same transaction. Use bounded batches, row locking, a catch-up pass and a dry-run reconciliation keyed by existing listing IDs. Leave property membership unset until an explicit owner confirmation. Similar addresses and Place IDs may be review hints. Existing rental references, trust scopes and history should compare unchanged before enabling any new functionality.

**NO-GO remains in effect** until a verified disposable rehearsal produces PostgreSQL migration, integrity, concurrency, lock and recovery evidence and receives architectural approval.
