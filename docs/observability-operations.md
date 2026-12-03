# Observability and operational response

## Current implementation

The API writes newline-delimited JSON to standard output using Python's
standard logging library. The formatter emits a safe allowlist of fields and
does not serialize log messages, SQL text or parameters, exception text,
request bodies, notification contents, or arbitrary `extra` values. It includes
an exception class name where available. Application hosting should collect
standard output and make the resulting logs available to the on-call team.

Every HTTP request records its method, matched route template, response status,
duration, and validated request ID. Query strings and unmatched raw paths are
not recorded. A `correlation_id` is shared across the request and its database
and provider operations; background job batches receive their own correlation
ID alongside the worker ID. Database failures and statements taking at least
500 ms emit operation, duration (for slow statements), and a normalized
SHA-256 query fingerprint; SQL text and bound values are never logged. Google
Places and WhatsApp provider failures, authentication failures, notification
worker batches, and scheduled maintenance jobs emit safe event names and
outcome fields.

`GET /health` is a liveness check and does not depend on PostgreSQL.
`GET /health/ready` and the existing `/health/database` execute `SELECT 1` and
return 503 when PostgreSQL is unavailable. The existing
`GET /api/v1/health/worker` is a separate readiness check for the notification
worker and returns 503 when its heartbeat is absent or stale. Admin operational
counts remain protected by `operations.read`; notification metrics and
notification administration remain protected by `notifications.read`.
Dashboards expose aggregate counts only, not recipient contact information or
notification bodies.

The repository does not configure a metrics exporter, hosted alert manager, or
external error-reporting product. No new monitoring dependency has been added.
Use the deployment's existing log collector to query the JSON events and
configure notifications. Until a collector is configured, these events are
available only in the application and worker process logs (standard output or
standard error, depending on the host's logging configuration).

## Alert thresholds

These are initial operational thresholds; review them against production
traffic and service-level objectives after the first two weeks.

| Signal | Trigger | Response |
| --- | --- | --- |
| API server errors | `http_request_completed` has status 500-599 for at least 5% of 20 or more requests in 5 minutes | Page the API on-call; correlate by `request_id`, route, and database/provider events. |
| API latency | p95 `duration_ms` exceeds 1,000 ms for 5 minutes with at least 20 requests | Warn the API on-call; inspect slow-query fingerprints and external-provider failures. |
| Database availability | Two consecutive `/health/ready` failures within 1 minute, or any database query failure sustained for 1 minute | Page the platform on-call; check PostgreSQL reachability and connection saturation. |
| Slow SQL | At least 5 `database_slow_query` events in 5 minutes, or one repeatedly slow fingerprint | Warn the database owner; inspect the fingerprint with database query plans, never by logging application parameters. |
| Authentication failures | 30 or more `authentication_failure` events in 5 minutes | Security on-call investigates aggregate rate and existing abuse indicators. Do not retain or alert with submitted email addresses. The existing per-recognized-account abuse threshold remains 5 failures per 15 minutes. |
| Provider failures | At least 5 `external_provider_failure` events in 5 minutes for one provider, or provider-related API errors breach the API server-error threshold | Page the integration owner if user-facing delivery is affected; check provider status and retry/backlog behavior. |
| Notification worker | `/api/v1/health/worker` is not healthy for 2 minutes, or heartbeat age exceeds the configured 60-second default | Page the notification on-call; inspect worker heartbeat and batch error events. |
| Notification processing latency | `oldest_due_age_seconds` exceeds 300 seconds for 5 minutes | Warn the notification on-call; page if the age exceeds 900 seconds or the due queue continues to grow. |
| Stuck notifications | Any `stuck_processing_notifications` count above 0; processing timeout defaults to 1,800 seconds | Warn the notification on-call and inspect worker health and retries. |
| Notification delivery | 10 or more failed attempts in 15 minutes, or `failed_delivery_attempts_15m / delivery_attempts_15m` exceeds 20% with at least 10 attempts | Page the notification on-call when delivery is materially impaired; distinguish provider-confirmed delivery from generated or processed notifications. |
| Vacancy lifecycle | Any open vacancy past its expiry or upcoming vacancy past its availability date for 5 minutes | Create an operations incident; verify the scheduled vacancy maintenance job and record state before intervention. |
| Review queues | Pending verification, unresolved report/dispute, or support queue exceeds its documented service target | Operations lead assigns and escalates the oldest work item; queue counts do not include evidence or message content. |

The admin overview exposes overdue vacancy and review-queue counts. Notification
metrics expose stuck processing and failed attempts in the last 15 minutes.
Queue-age thresholds for verification, reports, disputes, and support are not
configured as automated alerts yet; the operations lead should review those
queues daily until an authoritative service target and alert source are
configured.

Payment reconciliation cannot be monitored because the platform has no
authoritative payment or transaction records. The operations overview marks
that module unavailable; do not treat the absence of exceptions as a healthy
payment status.

## Escalation and safe handling

The on-call responder acknowledges a page within 15 minutes, records the
request ID or query fingerprint and impact in the incident record, and updates
the affected service owner. Escalate to the engineering lead after 30 minutes
without mitigation, or immediately for suspected credential exposure, tenant
privacy impact, or loss of verification evidence. Security incidents follow the
existing restricted-access incident process.

Do not copy raw request or provider payloads, SQL parameters, authentication
credentials, identity evidence, tenant contact details, private messages, or
notification contents into alerts or incident notes. Use aggregate counts,
safe event fields, and correlation IDs. Keep access to operational dashboards
limited to the existing permission checks and audit administrative access.

## Verification

Before deploying alert rules, confirm the collector preserves JSON fields and
request IDs from both API and worker stdout, then exercise the readiness and
worker checks. Review alert volume after two weeks and adjust only with
documented evidence; do not suppress a failure by weakening health checks.
