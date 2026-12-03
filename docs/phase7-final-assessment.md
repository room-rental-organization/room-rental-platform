# Phase 7 final technical assessment

**Assessment date:** December 3, 2026  
**Scope:** Analytics definitions and access, measured backend performance,
scalability evidence, operational reliability, security/privacy checks, and
repository regression tests.

## Executive conclusion

The repository has substantial analytics, observability, retry, and
authorization coverage, and the full automated regression run passed apart from
one stale migration-head assertion. That is not equivalent to production
validation. No isolated deployment load test, real provider outage exercise,
or backup restore was performed. The deployment report is dated November 17,
2026 and describes a development/staging state; the current deployment
configuration and its resource limits have not been independently confirmed.

**Production readiness is not demonstrated.** The current evidence supports
continued staging validation, not a production-scalability or recovery claim.

## 1. Completed features

- Landlord performance reports use aggregate vacancy, enquiry, viewing, and
  occupancy data with owner/property scoping and date filters.
- Tenant-journey, marketplace, matching, and notification analytics use
  existing persisted events and explicitly describe missing historical events
  rather than reconstructing them from unrelated timestamps.
- The admin dashboard uses the existing `operations.read`-protected admin
  endpoints. It separates selected-period activity from current inventory and
  current operational queues, reports fill-rate numerator/denominator, and
  exports only aggregate data.
- Notifications distinguish generated records, delivery attempts, processing
  success, provider-confirmed outcomes, and user engagement. In-app success is
  not reported as a read; provider read receipts are not treated as vacancy
  views.
- Structured logs include request/correlation IDs and safe event fields.
  Query logs use normalized fingerprints rather than SQL parameters. Liveness,
  database readiness, and worker health endpoints exist.
- Stale notification outbox claims are bounded by the retry ceiling. Listing
  photo and verification uploads run their synchronous provider/database work
  in FastAPI's thread pool. Public listings support opt-in page requests while
  preserving the array response for legacy callers.

Related operational documentation: [observability and response](./observability-operations.md)
and [scalability/reliability assessment](./scalability-reliability.md).

## 2. KPI definitions and validation

Reporting date ranges use a start-inclusive, end-exclusive timestamp interval:
midnight on `start_date` through midnight after `end_date`, using the
platform's UTC timestamp convention. Daily buckets follow calendar dates,
weekly buckets start Monday, and monthly buckets start on day one. Range sizes
are bounded by grain. Tests exercise inclusive/exclusive boundaries and
weekly/monthly bucket starts.

| KPI | Definition used by the backend | Validation/limitation |
| --- | --- | --- |
| Registered tenants / landlords | Current distinct users with the corresponding current role; independent of reporting period. | Role assignment history is unavailable, so these are current counts, not historical role cohorts. |
| Rooms / properties | Room count is listing records. | A physical property count is unavailable because there is no canonical property identifier. |
| Active / upcoming vacancies | Current stored status counts; active excludes expired open vacancies. | Current inventory only; displayed separately from selected-period activity. |
| Vacancies opened / filled | Distinct vacancies by their first persisted `opened` / `filled` lifecycle event in the period. | Fills without a prior valid open event are counted in data-quality exceptions, not valid time-to-fill observations. |
| Vacancy fill rate | First-open cohort opened in the selected period and first-filled before period end, divided by first-open cohort vacancies. | Null if the denominator is zero. Numerator and denominator are returned and displayed. |
| Average time to fill | Mean elapsed days between first valid open and first fill, for fills occurring in the selected period. | Incomplete, reversed, or missing lifecycle histories are excluded; sample size is data-dependent. |
| Enquiry volume | Persisted contact requests whose creation timestamp is in the selected period. | Does not imply conversion or successful rental. |
| Vacancy enquiry-to-rented conversion | Period vacancy-linked enquiries with a recorded `RENTED` lead-stage transition by period end, divided by period vacancy-linked enquiries. | Legacy current lead stages are not substituted for historical transitions. |
| Completed viewings | Distinct leads with a first persisted `VIEWING_COMPLETED` transition in the period. | This differs from a viewing being arranged/scheduled. |
| Match-to-enquiry / viewing / successful rental | Period match exposures followed by a same-tenant, same-vacancy explicitly linked enquiry; scheduled viewing; or occupancy, respectively, divided by period exposures. | Occupancy is required for successful rental. Exposure is deduplicated per tenant-vacancy-day; conversion is temporal attribution, not proof of causation. |
| Matching volume and score | Returned matches and compatibility-score ranges recorded for instrumented matching executions. | Candidate counts are summed per run, not unique people/vacancies. Historical execution timing and score data only exist after instrumentation. Stale exposures are current-state checks, not dated invalidation events. |
| Notification processing/delivery | Generated notifications use creation time; processed means a notification had a delivery attempt in the period. Channel processing outcome rates use attempts as denominator; retry rate uses distinct attempted notifications. WhatsApp provider confirmation is reported separately. | Provider-confirmed delivery is not proof of user reading. Read/click-to-vacancy views are not available. Duplicate prevention exists, but suppressed-duplicate counts are not retained. |
| Tenant profile completion | Current profile-complete snapshots among profiles created in the period. | Not a historical completion event. |
| Ready-to-Move activation | Period-created profiles with recorded consent by period end, divided by period-created profiles. | Consent renewals are not separately historized. |
| Enquiry-to-viewing | Period enquiries with a scheduled-viewing transition by period end, divided by period enquiries with lead-stage history. | Enquiries without history are excluded from the denominator and counted separately. |
| Viewing-to-successful rental | Distinct linked tenant-vacancy pairs with a period viewing and occupancy by period end, divided by distinct eligible linked pairs with a scheduled viewing. | Unlinked viewing events are excluded and reported. Enquiry submission alone is not success. |
| Time to find accommodation | Not measured. | There is no persisted search-start event; registration, profile creation, and first enquiry are not reliable substitutes. |

Additional missing historical events include vacancy detail views, vacancy
saves with complete unsave history, profile completion transitions,
Ready-to-Move re-consent history, notification clicks, match invalidations, and
public browse impressions. These are identified in the analytics event-coverage
responses. Tests cover period boundaries, first lifecycle events, resumed
vacancies, cohort conversions, score/channel aggregations, and incomplete
history. The marketplace fixture includes a resumed vacancy and verifies that
resuming does not add another first-open cohort member.

## 3. Performance measurements

### Measurements available

| Measurement | Before | After | Evidence and limits |
| --- | ---: | ---: | --- |
| Public listing-search SQL statements | 12 | 3 | Measured N+1 fix; seven runs on the available small dataset. |
| Public listing-search median elapsed time | 3,657.8 ms | 799.2 ms | Same seven-run comparison. This is the only measured before/after application-query optimization; not a production load benchmark. |
| Remote `SELECT 1`, initial sample | — | 516.9 ms | Includes remote connection/wake-up behavior; not an API response-time measurement. |
| Remote `SELECT 1`, ten warm samples | — | 261.1 ms median; 519.3 ms p95/max | Round-trip samples only; no concurrency, throughput, or saturation data. |
| Production frontend bundle | — | 632.58 kB JS (157.67 kB gzip); 139.01 kB CSS (25.39 kB gzip) | Current Vite build; it warns that the minified JS chunk exceeds 500 kB. Build time was 642 ms, not page-load time. |

At the database observation, the available data comprised 13 listings, 2
vacancies, 9 contact requests, and 1 outbox event. This is inadequate for
representative query plans, matching capacity, or workload estimates. The
engine uses SQLAlchemy's default PostgreSQL `QueuePool` (5 pooled plus up to
10 overflow connections per process); no pool change was made without a
confirmed provider connection budget and deployment process count.

### Requested benchmarks not completed

No controlled, concurrent benchmark was run for tenant search, landlord
management, matching at realistic scale, notification throughput, analytics
dashboard response times, or uploads. No API p50/p95/p99, requests/jobs per
second, SQL `EXPLAIN ANALYZE` on representative production-sized data, pool
saturation, CPU/memory, queue backlog under load, or browser LCP/interaction
timings are available. The remote database was not load-tested because an
isolated approved target and workload limits were not established.

The listing query result above is a valid local before/after measurement but
does not fill these gaps. The upload thread-pool change, pagination, dashboard
aggregation, and outbox recovery changes have not been load-benchmarked.

## 4. Load-test results

**No load test was executed.** There are no measured throughput, latency
percentiles, error-rate, resource, connection-usage, or worker-backlog results
for the requested scenarios.

The staged plan in [scalability-reliability.md](./scalability-reliability.md)
covers concurrent tenant searches, landlord vacancy management, matching,
notification processing, analytics requests, and uploads. It requires
synthetic isolated data, mocked/provider-sandbox integrations, agreed stop
thresholds, and repeated baseline runs. Do not treat the small remote read
sample or unit tests as load-test evidence.

## 5. Reliability and security findings

### Verified by automated tests

- Outbox stale-claim recovery requeues claims below the retry ceiling and
  marks exhausted claims failed. Notification retry delay, terminal failures,
  interrupted delivery, idempotency, due-time scheduling, and concurrent
  claim behavior have test coverage.
- Health/readiness tests verify liveness without a database and readiness
  returning 503 when database access fails. Analytics endpoints return
  controlled service errors for database failures.
- Admin marketplace, tenant-journey, and matching/notification analytics
  endpoints require `operations.read`; tests verify unauthorized requests are
  rejected. Export is generated in the browser from those protected aggregate
  responses; there is no separate unprotected export endpoint.
- Landlord analytics use the authenticated landlord and owner/property scope.
  Tenant and landlord profile, enquiry, lead, matching, saved-search, and
  verification tests exercise identity/ownership constraints.
- Analytics serialization tests exclude tenant identifiers, email, recipient
  IDs, and notification body content. Structured-log tests exclude message
  bodies, passwords, private payloads, and SQL values; provider tests verify
  phone numbers are not included in provider errors.
- Unit/integration tests cover WhatsApp/provider error classification and
  retry behavior, Google Places failures, vacancy completion transaction
  consistency, and worker shutdown signaling.

### Not verified operationally

- The stale-claim recovery logic is tested, but killing and restarting the
  deployed worker process was not exercised.
- Database failure behavior was tested with dependency/DB failures, not a
  controlled network partition or connection-pool exhaustion.
- Provider failures were simulated in tests; no live provider outage or
  sandbox quota/timeout exercise was run.
- Health endpoints are covered by tests, but deployment probes and monitoring
  alert delivery are not verified in the hosting environment.
- Backup schedule, retention, PITR, restore permissions, RPO, and RTO have not
  been confirmed. No restore was performed.
- CSV generation is client-side from authorized aggregate data; it does not
  introduce a separate server-side export permission. No end-to-end browser
  authorization/export flow was exercised.
- The security evidence is automated regression coverage, not a penetration
  test or independent security review.

## 6. Regression results

| Suite | Result |
| --- | --- |
| Backend full suite | 802 passed; 1 failed; 19 subtests passed. The sole failure is `test_migration_revision_bridge`, which expects `20261203_03` while Alembic reports current head `20261203_04`. |
| Backend excluding the stale migration-head test file | 801 passed; 19 subtests passed. |
| Frontend | 49 tests passed across 17 files. |
| Frontend production build/type-check | Passed; Vite reports the >500 kB JavaScript chunk warning noted above. |
| `git diff --check` | Passed. |

Covered backend areas include authentication/roles, rooms/listings, vacancy
lifecycle/history, tenant rental profiles, Ready-to-Move, matching,
notifications/WhatsApp, enquiries/leads, verification/moderation, and admin
operations/analytics. The repository has no payment/subscription transaction
model or corresponding payment reconciliation tests; those capabilities are
reported as unavailable, not healthy/zero.

## 7. Outstanding technical debt

- No durable, queryable aggregate for generic background-job failures or
  system request error rates. Structured logs exist, but no configured
  collector/metrics backend or alert-delivery integration is verified.
- No payment/subscription records; physical properties cannot be deduplicated
  without a canonical property key.
- Historical analytics gaps listed above; additional event instrumentation is
  needed before view/save, search-time, invalidation, or read-engagement rates
  can be calculated.
- Matching execution history is only available after instrumentation. Two
  vacancies are not enough to validate matching query plans or realistic
  throughput.
- Public radius search still scans candidate locations in application code;
  legacy clients that omit pagination parameters retain unbounded list
  behavior. Other landlord/admin collections require a separate pagination
  review.
- Offset pagination may shift under concurrent inserts. Evaluate keyset
  pagination if catalogue size and observed skip/duplicate behavior justify
  the API change.
- Deployment worker count, scheduler, supervisor/restart policy, graceful
  shutdown window, database connection budget, and hosting resource limits
  are not documented in the repository.
- Vite's production JavaScript chunk is above its 500 kB warning threshold;
  no browser loading profile has established whether code splitting is needed.
- The stale migration bridge assertion must be reconciled with the actual
  migration head before treating all CI checks as green.

## 8. Infrastructure recommendations

Recommendations are conditional; do not add infrastructure before staging
measurements show a need.

1. Confirm the active deployment, API and worker process counts, scheduler,
   health probes, restart policy, and shutdown grace period.
2. Obtain the database provider's connection limits and measure per-process
   checkout/overflow under representative staging load before tuning pools or
   introducing a pooler.
3. Configure the existing host's log collector to retain the safe structured
   events and deliver the documented alerts. Add a metrics exporter only if
   the host cannot derive required rates/percentiles from those events.
4. Verify provider backup/PITR settings and run an isolated restore drill.
   Record agreed RPO/RTO and measured restore times.
5. Execute the staged load plan before considering additional API replicas,
   worker replicas, queues, geospatial infrastructure, direct-to-storage
   uploads, or materialized analytics.
6. Measure frontend route load in a real browser before splitting the current
   bundle; build size alone does not establish user-perceived latency.

## Production-readiness assessment

**Status: not demonstrated / pre-production pending deployment validation.**
Automated correctness and privacy tests are strong, and one listing-query
optimization has measured before/after improvement. There is no representative
load evidence, deployment-level provider/worker recovery test, verified backup
restore, or production alert validation. Production readiness should be
reassessed only after these gaps are closed and the current deployment
configuration—not only the older readiness report—is confirmed.
