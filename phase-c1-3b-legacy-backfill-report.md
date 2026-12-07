# Phase C1.3b — Legacy Inventory Backfill Utility

Implemented on 7 December 2026 under the approved development sequencing change. The standalone utility creates one provisional rentable space per eligible unlinked listing while preserving existing listing IDs, landlord ownership and workflow state. It was exercised only on isolated synthetic SQLite. **Live execution remains NO-GO.** Live PostgreSQL validation from C1.3a remains a mandatory pre-deployment gate. [Inventory architecture](phase-c1-1-inventory-architecture.md) · [Inventory foundation report](phase-c1-2-inventory-foundation-report.md) · [C1.3a validation report](phase-c1-3a-postgresql-validation-report.md)

## Implementation and files

| File | Purpose |
| --- | --- |
| [Backfill utility](backend/app/jobs/backfill_legacy_inventory.py) | Reusable engine-injected runner, standalone CLI, target checks, transactional mapping and JSON reconciliation. |
| [Backfill tests](backend/tests/test_legacy_inventory_backfill.py) | Synthetic fixture coverage for mapping, preservation, recovery, safety controls and offline PostgreSQL SQL generation. |
| `phase-c1-3b-legacy-backfill-report.md` | Evidence and the pre-deployment validation gate. |

All three files are new. No application startup, migration, model, API, frontend or deployment file was changed. The 27 previously modified or untracked files were checked by SHA-256 and preserved.

## Backfill algorithm

1. Verify the disposable target and produce an aggregate baseline. Eligible listings have an unset `rentable_space_id` and a resolvable landlord user. Include inactive and historical listings. Count missing-owner listings separately and leave them untouched. Existing missing-space links, cross-owner links, duplicate links or orphan legacy spaces block execution pending review.
2. Capture the current largest listing ID. Process eligible IDs in ascending keyset batches bounded by that ID. The default is 100 rows and up to 100 batch attempts per pass. SQLite writers begin an immediate transaction before selecting. The PostgreSQL candidate statement uses `FOR UPDATE OF listings SKIP LOCKED` with the same bounds.
3. Copy the listing owner into a new `legacy_listing` space. Use the trimmed listing title as the space label when usable, with `Legacy listing <id>` as the fallback. Leave property, physical key and membership confirmation fields unset. Address, Place ID, AI data, future-interest unit hints and prior verification never determine identity or membership.
4. Link the new space with a conditional update matching the listing ID and its owner and requiring the existing link to still be null. Insert and link run in the same transaction for the entire batch. A missed update raises an error and rolls back the batch. The explicit link-only update avoids the existing ORM `updated_at` on-update default. Prior committed batches remain intact.
5. After the initial pass, perform the configured number of catch-up passes, one by default. Each pass captures a fresh high-water ID and starts from the beginning, revisiting lower IDs that may have been skipped and including newly created listings. The maximum is 10 catch-up passes. The number of batch attempts is capped per pass. A new invocation finds remaining work from the database. Existing links are the durable retry checkpoint.
6. Reconcile aggregate counts again. The report separates mapped provisional and other spaces, eligible backlog, missing owners and mapping anomalies. Completion describes the observed final snapshot. It does not guarantee that further inserts or temporarily locked rows cannot appear later. [Runner](backend/app/jobs/backfill_legacy_inventory.py#L86) · [Reconciliation](backend/app/jobs/backfill_legacy_inventory.py#L150) · [Batch selection and transaction](backend/app/jobs/backfill_legacy_inventory.py#L187)

## Execution and safety controls

The runner defaults to dry-run. The CLI opens the specified existing local SQLite file in read-only mode unless `--execute` is supplied. It requires the main database to contain a single-row `inventory_backfill_fixture` marker with `purpose = 'c1-inventory-disposable-synthetic'`, deliberately placed during synthetic fixture setup. Attached SQLite databases are refused. Writes require foreign key enforcement on the active connection. A missing fixture is never created by the utility. Fixture selection and output do not use the normal `DATABASE_URL`.

Both the CLI and public runner keep PostgreSQL disabled in C1.3b. The PostgreSQL SQL strategy is available for offline inspection and future rehearsal after a separately approved, verified target adapter is introduced. A command-line execution flag alone grants no live access. No database connection to Neon or real-data backfill was made.

The JSON report contains counts, pass high-water IDs and status, with no titles, locations, names, evidence, credentials or owner IDs. The CLI exits 0 for a successful dry-run or a completed execution, 2 for a successful execution with reported outstanding work or reconciliation issues, 1 for a rejected or failed attempt, and 130 for an interrupted run. Dry-run is the first step before resuming a partial execution. [Target validation](backend/app/jobs/backfill_legacy_inventory.py#L135) · [CLI](backend/app/jobs/backfill_legacy_inventory.py#L253)

## Dry-run and reconciliation examples

From `backend`, substitute an existing marked **synthetic** SQLite fixture file. These commands are for isolated fixture work.

```powershell
.\.venv\Scripts\python.exe -m app.jobs.backfill_legacy_inventory --sqlite-fixture C:/Temp/synthetic-inventory.db
.\.venv\Scripts\python.exe -m app.jobs.backfill_legacy_inventory --sqlite-fixture C:/Temp/synthetic-inventory.db --execute --batch-size 1 --max-batches-per-pass 1 --catch-up-passes 0
```

In the four-listing synthetic CLI test, the dry-run sees four eligible unlinked listings and writes nothing. The bounded write run maps one and returns exit 2 with three remaining. Selected fields from that example follow.

```json
{
  "mode": "execute",
  "before": {"eligible_unmapped": 4},
  "after": {"eligible_unmapped": 3, "mapped_provisional": 1, "orphan_legacy_spaces": 0},
  "passes": [{"high_water_listing_id": 75, "committed_batches": 1, "mapped_listings": 1}],
  "complete": false
}
```

A repeated run after all four are mapped leaves the inventory count unchanged and reports zero new mappings. [Dry-run and repeat coverage](backend/tests/test_legacy_inventory_backfill.py)

## Test results and preservation evidence

| Run | Actual result |
| --- | --- |
| Focused backfill suite | **17 passed**, 3.52 seconds, exit 0 |
| Complete backend regression suite | **850 passed, 19 subtests passed**, 7 warnings, 62.17 seconds, exit 0 |

Before each run the process verified its default SQLite in-memory target using `PRAGMA database_list`, ignored the backend environment file, restricted test database engines to local memory or OS-temporary SQLite, and blocked non-loopback connections. Each CLI fixture opened by the tests was a synthetic temporary file. The full suite reported the existing Starlette HTTP 422 and Alembic path separator deprecation warnings. The PostgreSQL-specific test compiled candidate SQL offline and verified the listing-only `SKIP LOCKED` clause. It did not execute PostgreSQL statements.

Tests covered no-write previews, explicit CLI execution and target rejection, closed and occupied listing mapping, skipping pre-mapped rows, owner consistency, bounded batches, catch-up above and below the original high-water mark, repeat execution, two concurrent SQLite workers, missing owners, broken links and orphan reconciliation. A simulated interruption during the second batch left the first committed and rolled back the second. A forced conditional-link miss also rolled back all new spaces in its batch.

The snapshot test compared all original listing fields other than the permitted link, including listing IDs, owner, price, deposit, location, lifecycle, availability and timestamps. It also compared exact existing rows for listing photographs, vacancies, vacancy events, occupancies, enquiries and their history, matching exposures, leads, lead stage and dispute history, reports, moderation, and trust requests, history and evidence. An existing confirmed mapping and property row count were preserved. SQLite foreign-key reconciliation returned no violations on that clean fixture. [Preservation fixture and tests](backend/tests/test_legacy_inventory_backfill.py)

## Outstanding PostgreSQL validation and risks

Before enabling any live target, obtain separate approval, verify the disposable host/branch, database, role, revision, schema and snapshot/restore procedure, and isolate the process from production credentials and providers. Complete the C1.3a upgrade rehearsal from `20261203_04` to `20261207_01`. Then exercise the utility's PostgreSQL strategy on that environment under an approved target guard.

- Use two independent PostgreSQL transactions to verify listing-only row locks, skips while rows are locked, worker competition, owner mapping versus backfill, the conditional write guard and catch-up after lock release. Confirm one link per listing, no orphan spaces and no acquisition of a pre-existing space lock by the backfill candidate selection.
- Inject transaction errors, lock/statement timeouts, deadlock contention and connection loss before and after commit. Verify rollback of in-flight batches, stable committed progress after restart and clean reconciliation after retries. Rehearse restoration on a disposable copy.
- Capture query plans, aggregate reconciliation cost, lock modes and durations, batch latency, throughput and effects on concurrent application reads and writes with representative data volumes. Scan limits bound batch writes. The aggregate reconciliation scans and concurrent activity still require operational measurement.
- Compare listing ID sets, all preserved columns and child FK edges against a consistent predecessor snapshot. Record cross-owner, orphan, duplicate and backlog totals before and after. Handle mismatches through review. Do not infer properties or merge potentially duplicate ads.

SQLite's writer serialization and offline SQL compilation do not validate PostgreSQL locking, concurrency, visibility, DDL or failure recovery. A fixture marker is an explicit synthetic opt-in, not proof that an arbitrary file has synthetic content. Never mark a copy of real application data to bypass the gate. Provisional-space counts are inventory preparation output and must not be treated as billing entitlements.

## Recommended C1.4 scope

After architectural review, implement owner-scoped property and space retrieval and explicit membership confirmation against synthetic inventory, with cross-owner rejection and stable legacy listing contracts. Keep listing verification tied to its current subjects. Add no automatic grouping or commercial enforcement. A live runner, backfill or deployment remains gated on the consolidated PostgreSQL rehearsal and separate approval. C1.4 implementation has not started.
