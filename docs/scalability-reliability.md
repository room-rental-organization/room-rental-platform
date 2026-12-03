# Scalability and reliability assessment

## Environment and evidence

The checked-in production-readiness assessment (November 17, 2026) describes a
development/staging deployment using Neon PostgreSQL and Cloudinary. It also
reports that production deployment and a scheduler are not configured. No
container, process-manager, or deployment manifests were found in the
repository. Confirm the current hosting configuration before rollout; the
assessment may be stale.

The database URL was inspected without exposing credentials. The active engine
uses SQLAlchemy's default PostgreSQL `QueuePool` configuration: five pooled
connections and up to ten overflow connections per process. No application
pool override was justified without the hosting connection budget and process
count.

Point-in-time data and latency observations from the audit:

| Observation | Result | Interpretation |
| --- | ---: | --- |
| Listings / vacancies / contact requests / outbox events | 13 / 2 / 9 / 1 | Too small to establish production query plans or workload capacity. |
| Initial remote `SELECT 1` | 516.9 ms | Includes remote connection/wake-up effects; not an API benchmark. |
| Ten warm remote `SELECT 1` samples | median 261.1 ms; p95/max 519.3 ms | Round-trip latency is material. This is not a concurrency or throughput test. |
| Public-listing query statements, before → after the measured N+1 fix | 12 → 3 | Seven-run test measurement on the available data. |
| Public-listing elapsed time, before → after that fix | median 3,657.8 → 799.2 ms | Same test run; a local measured improvement, not a production capacity claim. |

The query-count and elapsed-time comparison is from the earlier measured
listing-search optimization. It is not a benchmark of the reliability changes
below. Continue to capture route latency and normalized slow-query fingerprints
using the existing observability events before selecting further query or
pooling changes.

## Changes implemented in the current architecture

- **Bounded notification recovery:** expired `PROCESSING` outbox claims are
  requeued only below the existing five-attempt ceiling. Claims already at the
  ceiling become `FAILED` and emit a safe operational error event instead of
  being retried forever after repeated worker crashes. The recovery timeout
  uses `NOTIFICATION_PROCESSING_TIMEOUT_SECONDS` (default 1,800 seconds).
  Unique event keys and `FOR UPDATE SKIP LOCKED` claims remain in place.
- **Upload thread-pool execution:** photo and verification-evidence endpoints
  now use synchronous FastAPI handlers for their synchronous storage and
  database operations. FastAPI runs these handlers in its worker thread pool,
  avoiding event-loop blocking without changing response shapes, upload limits,
  storage provider, or cleanup behavior. Throughput improvement has not yet
  been load-measured.
- **Opt-in public listing pagination:** `GET /api/v1/listings` accepts
  `limit=1..50` and `offset=0..10000`, retains its existing array response, and
  indicates continuation with `X-Has-More` (exposed through CORS). Omitting
  these query parameters preserves the prior unpaginated API behavior for
  existing clients. The marketplace requests 50 listings at a time and offers
  a load-more action. Offset pagination has a finite bound and stable
  `created_at, listing_id` ordering; concurrent insertions can still move
  offset boundaries.
- **Pool settings unchanged:** increasing per-process connections could
  multiply Neon connection usage across API and worker processes. First measure
  concurrent checked-out connections and obtain the provider's connection
  budget.

Radius searches still evaluate candidate listing locations in application
code, and the marketplace currently requests the full radius result set.
Paginating that path's response is supported by the endpoint, but it does not
avoid candidate scanning or external place lookups. A database-backed
geospatial filter or persisted coordinates should be considered only after
measuring radius-search latency and provider-call volume.

## Deferred work and measurement gaps

- Vacancy, landlord, admin, and analytics collections still need an endpoint by
  endpoint pagination review. Do not silently cap existing responses; preserve
  their API contracts or coordinate a client migration.
- No request-wide concurrency limit, deployment worker count, worker replica
  count, database connection budget, or hosting resource limit is recorded in
  the repository.
- Matching uses SQL filtering/ranking and paginated endpoints, but two
  vacancies are not enough to validate query plans or matching throughput.
- Cloudinary operations now leave the event loop, but still consume a worker
  thread and hold the upload in memory up to the existing 10 MB limit. Measure
  thread-pool saturation and upload latency before adopting direct-to-storage
  uploads or another storage architecture.
- Worker signal handling and database-backed queue claims already support
  graceful stop and multi-worker claim distribution. Verify actual supervisor
  restart policy and shutdown grace period in the deployment configuration.
- No load test was run against the remote database: there is no confirmed
  isolated target, traffic profile, or connection budget. No production
  scalability claim is made.

## Staging load-test design

Run only against an isolated staging deployment and a staging database with
synthetic, privacy-safe data. Set an approved target rate, duration, and
abort threshold with the deployment owner before generating load. Keep
WhatsApp, Google Maps, AI, and Cloudinary calls mocked or on provider sandboxes
with explicit quotas. Do not replay real tenant data or send real notifications.

Use a baseline run, then ramp concurrent virtual users in measured steps until
the agreed target or an abort threshold is reached. Repeat each scenario at
least three times after warm-up; report the environment, seed size, worker
counts, and test revision with every result.

| Scenario | Representative operations | Include |
| --- | --- | --- |
| Tenant search | Public listing pages, filters, and detail views | First and later pages, empty and dense filters, radius search, concurrent reads. |
| Landlord management | Create/update listings and vacancies; inspect enquiries | Authorized and validation-failure paths; no writes to real accounts. |
| Matching | Execute matching for seeded tenant/vacancy cohorts | Small, median, and high candidate counts; include database query duration and result count. |
| Notifications | Enqueue and process synthetic outbox events | Provider sandbox/mock, retries, worker restart during a claimed event, and concurrent workers. |
| Analytics dashboards | Landlord and admin aggregate requests | Several reporting windows and property scopes; verify privacy and query latency. |
| Uploads | Listing photos and verification evidence | Small and near-limit files; isolated test storage, cleanup, provider latency/failure. |

Capture for each scenario:

- Completed requests/jobs per second and total throughput.
- API and job latency p50, p95, and p99; separate database, provider, and
  serialization time where instrumentation permits.
- HTTP/job error rate, timeout rate, retries, and duplicate side effects.
- SQL statement count, slow-query fingerprints, transaction duration, pool
  checked-out/overflow connections, and database CPU/connection utilization
  where available.
- Notification backlog size and oldest due-event age, matching queue depth,
  and worker recovery time.
- API/worker CPU, memory, thread count, and upload temporary-storage use.

Define service objectives and stop thresholds before the run. Stop immediately
on unexpected real provider traffic, data contamination, sustained database
errors, connection exhaustion, or resource saturation. Compare each result to
the same-seed baseline; do not infer capacity from the small audit dataset or
from `SELECT 1` timings.

## Backup and recovery verification

The production-readiness assessment says Neon provides backups but marks
verification and point-in-time recovery testing as outstanding. This repository
does not prove a backup schedule, retention window, or successful restore.

1. In the Neon project console, confirm the active branch, backup/PITR
   availability, retention, and restore permissions. Record the verified
   recovery window; do not include credentials in the runbook.
2. Agree on recovery-point and recovery-time objectives with the data owner.
   Verify that the configured retention and operational access can meet them.
3. Restore a recent point into a separate recovery branch; never overwrite
   staging or production to test the procedure.
4. Apply the documented application migration procedure to the restored branch
   only if required by the chosen recovery point. Verify schema revision and
   representative row counts/invariants without exporting personal data.
5. Start an isolated application against the recovery branch and validate
   readiness, authentication with test accounts, listing visibility, and
   outbox consistency. Do not contact external providers.
6. Record restore start/end, recovery point, measured RPO/RTO, discrepancies,
   owner, and corrective actions. Repeat after material changes to the backup
   plan or at the interval agreed with the data owner.

## Infrastructure recommendations (separate from implemented changes)

No new infrastructure or dependency is required for the code changes above.
Before production deployment:

- Confirm the hosting platform, deployment command, graceful-shutdown window,
  health/readiness integration, and restart policy. The repository's readiness
  endpoints can be connected to the existing host's checks.
- Obtain database connection limits and decide the API/worker process count
  before configuring a pool or transaction pooler. Account for each process's
  pool independently.
- Keep notification workers as separately supervised processes only if the
  deployment can run and monitor them; use the existing idempotent outbox
  instead of adding a second queue without evidence.
- Verify Neon backup/PITR policy and Cloudinary quotas/retention in their
  provider consoles. These settings cannot be established from application
  code alone.
- Add infrastructure only when staged load evidence identifies a bottleneck
  that the current PostgreSQL, API, worker, or storage setup cannot meet.
