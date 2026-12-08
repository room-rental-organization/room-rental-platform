# Application architecture

## Listing location and map privacy

Listings continue to reference the shared `areas` table through `area_id`.
Landlords can enter any area or suburb name; the authenticated
`POST /api/v1/areas/resolve` endpoint reuses or creates that area instead of
restricting it to a fixed catalog.

`frontend/src/components/GoogleAddressSearch.tsx` uses the Google Places API
(New) autocomplete widget, restricted to South African results. Selecting a
result updates the landlord map preview and saves its Place ID; the landlord's
own entered address text remains the listing address. Google-returned
coordinates and formatted addresses are not persisted. `RoomMap` is
the reusable, zoomable Google map used for landlord preview and public Room
Details. Exact manually stored coordinates remain landlord-only; public
responses expose only coordinates rounded to two decimal places. For listings
with a Place ID, `GET /api/v1/listings/{listing_id}/map-location` resolves
coordinates on demand and returns an approximate point with `Cache-Control:
no-store`. Do not expose Place IDs or exact coordinates in public listing,
search, assistant, or unauthenticated responses.

## Future rental interest

Future-interest opportunities are attached to a landlord's active, approved
listing. A tenant registration records the expected move-in date, rental
duration, budget, room-type preference, and required amenities. This is free
and is not a reservation or accommodation guarantee; landlords retain tenant
selection control.

Registrations use a capped active queue and a separate waitlist. A database
row lock on the opportunity serializes registration and promotion, while a
partial unique index prevents duplicate active registrations by the same
tenant. Compatibility ordering is deterministic and exposes its reasons to
landlords; registration time is an oldest-first tie-breaker. Status changes
are recorded in an append-only history table.

Waiting-list admission is controlled per opportunity and defaults to disabled.
When active capacity is full, the API creates no registration until the tenant
explicitly confirms joining an enabled waitlist; when waitlisting is disabled,
the request is rejected. Existing, consented waitlist entries remain eligible
for priority promotion when a place opens. The API also returns a derived
availability state (`open`, `full`, or `closed`) based on eligibility,
opportunity dates, and active capacity. Landlords may optionally configure an
expected rental duration; it is not inferred when unspecified.

Registration expiry defaults to 90 days and is configurable with
`RENTAL_INTEREST_EXPIRY_DAYS`. Spam protection defaults to 20 submissions per
tenant per 24 hours and is configurable with
`RENTAL_INTEREST_MAX_SUBMISSIONS_PER_DAY`. Schedule
`python -m app.jobs.expire_rental_interests` from the backend directory (for
example, every 15 minutes) to expire registrations, promote eligible
waitlisted tenants, and close opportunities whose listings are no longer
active and approved. Do not treat either active or waitlisted interest as a
booking.

The repository does not configure a production scheduler. Deployment must
schedule this command externally from the backend working directory at least
every 15 minutes, with the same database and notification-provider
configuration as the application. The job logs a completion summary; an
uncaught failure exits unsuccessfully and writes its traceback to stderr.
Configure the scheduler to retain stdout/stderr, alert on a non-zero exit or
missed run, and monitor the recorded expiry counts. The application does not
retry failed maintenance runs or provide scheduler alerting itself.

Registration, landlord status changes, waitlist promotion, expiry, closure, and
tenant withdrawal create deduplicated notifications in the existing user
notification feed. Listing approval and vacancy lifecycle events enqueue
notification outbox events in the same transaction as their source changes.
The existing worker handles listing approval and vacancy availability, update,
and closure events in bounded pages, rechecks listing, vacancy, profile, and
consent eligibility, and uses recipient/event uniqueness to make reprocessing
safe. `/api/v1/users/me/notifications` is the unified feed; the rental-interest
endpoint remains as a compatibility filter.

The outbox also records tenant Ready-to-Move activation/reactivation,
saved-search matches for materially relevant vacancy openings and updates,
vacancy-filled events, enquiry status changes, and viewing-stage changes. Each
event references its source record and uses a stable idempotency key. Enquiry
and viewing updates currently create in-app notifications only. A vacancy
becoming unavailable cancels pending WhatsApp alerts; no closure message is
sent to past recipients.
The existing notification table remains the user-history record: its `event_key`
is the recipient-scoped idempotency key, while `event_type` records the trigger
and `notification_type` groups the notification. Notification rows store safe
title/body content, scheduled/processing timestamps, and nullable references to
the related vacancy, tenant profile, or saved search. Per-channel delivery
outcomes are recorded in `notification_delivery_attempts`; retry attempt numbers
are unique per notification and channel. Existing preference rows are retained
and can now cover additional event categories.

Ready-to-Move vacancy alerts go only to Active tenant profiles with current
Ready-to-Move consent and an eligible match. Vacancy-match in-app and WhatsApp
preferences are separate from Ready-to-Move participation and default off.
Changing a notification preference never changes participation status.
WhatsApp additionally requires a verified, currently opted-in contact.
Saved-search WhatsApp alerts also require the per-search opt-in; the global
saved-search preference can disable that channel. Enquiry and viewing updates
are in-app only and remain enabled by default for existing users. A vacancy
pause, fill, cancellation, or expiry cancels pending WhatsApp alerts; no
closure message is sent to past recipients. Message text redacts phone
numbers, and alerts never include tenant contact details.
Future rental-interest updates remain available on in-app and WhatsApp channels
under their own category preference; existing WhatsApp contact consent is still
required.

The in-app feed supports paginated history, unread counts, individual read
state, and mark-all-as-read. Enquiry and viewing notifications link to their
related platform records and are delivered independently from WhatsApp. For
WhatsApp, the existing Meta integration sends only through configured approved
templates and rechecks channel preference and contact consent. Meta delivery
status webhooks update the corresponding attempt idempotently and ignore
out-of-order status regressions. Provider failure details are stored in a
safely redacted form. `GET /api/v1/users/me/notification-preferences` and
`PUT /api/v1/users/me/notification-preferences/{category}/{channel}` expose
the current account's optional category preferences. Each grant or withdrawal
is retained in `notification_preference_changes`. Account/security messages
are outside these optional preferences. Email delivery is not configured and
requires an approved provider and sending policy.

Saved-search alerts support immediate delivery or a daily digest at 09:00 in
the user's selected IANA timezone. Optional quiet hours defer notifications,
including immediate vacancy, enquiry, and viewing updates. The database
outbox stores each event's `available_at` time, so schedules survive worker
restarts without a separate scheduler. Digest items are keyed to prevent a
vacancy matching multiple saved searches from appearing more than once in the
same digest.

Run `python -m app.jobs.process_notifications` from the backend directory as
a separate, continuously running worker process. Use the deployment host's
process supervisor or service manager to restart it after unexpected exits;
configure it with the same database and WhatsApp environment as the API. The
worker polls every `NOTIFICATION_WORKER_POLL_INTERVAL_SECONDS` (default 5)
seconds and supports graceful SIGINT/SIGTERM shutdown. `--once` is available
for a bounded manual processing pass, not as the production delivery schedule.
No queue broker or scheduler is configured in this repository.

The worker claims due notifications atomically in PostgreSQL with
`FOR UPDATE SKIP LOCKED`, commits the claim before calling the external
provider, and records each attempt. HTTP 429 and 5xx provider responses are
retried up to `NOTIFICATION_MAX_ATTEMPTS` with capped exponential backoff
(`NOTIFICATION_RETRY_BASE_DELAY_SECONDS` and
`NOTIFICATION_RETRY_MAX_DELAY_SECONDS`). Other provider errors and ambiguous
network outcomes are terminal because the provider may have accepted the send.
Claims older than `NOTIFICATION_PROCESSING_TIMEOUT_SECONDS` are recovered:
claims without a recorded provider attempt are requeued; an unresolved attempt
is marked failed rather than retried, to avoid duplicate messages. A periodic
database heartbeat records aggregate worker metrics without contact details.

Before deployment, reconcile the target database revision with the Alembic
lineage and apply all migrations through local head `20261208_02`. The
`20261112_21` bridge represents an already-applied deployed marker; it is a
no-op and does not recreate that revision's unavailable schema changes. Do not
start the worker against a database missing the outbox,
delivery, preference, or scheduling schema. Configure the API and worker with
the same database settings. WhatsApp delivery additionally requires Meta
credentials, encryption keys, and approved templates, including
`WHATSAPP_ROOM_ALERT_TEMPLATE_NAME`; the worker must remain a separately
supervised process.

The public `GET /api/v1/health/worker` endpoint reports whether a recent worker
heartbeat exists. Admin-only `GET /api/v1/admin/notifications/metrics` reports
due, processing, and failed totals plus worker heartbeats; paginated
`GET /api/v1/admin/notifications/failed` exposes safe delivery status and
attempt diagnostics. Admin-only `GET /api/v1/admin/notifications/events`
reports pending, processing, and failed outbox events with schedule and retry
metadata, but omits recipient/search identifiers and raw event error text.
These operations endpoints do not expose notification message content or
tenant contact details. Alert when worker health is unavailable/stale or due
notifications remain queued. Heartbeat freshness is controlled by
`NOTIFICATION_WORKER_HEARTBEAT_TIMEOUT_SECONDS`.

Continue scheduling `python -m app.jobs.expire_rental_interests` at least
every 15 minutes for interest expiration; it remains a separate maintenance
job and is not handled by the notification worker.

Verification decisions expire after `VERIFICATION_VALIDITY_DAYS` (365 days by
default). Unreviewed and information-requested submissions expire after
`VERIFICATION_PENDING_EXPIRY_DAYS` (90 days by default); their evidence is
purged after `VERIFICATION_EVIDENCE_RETENTION_DAYS` (30 days by default)
following expiry. Schedule
`python -m app.jobs.expire_verifications` at least hourly; it expires
verification requests and purges evidence after
`VERIFICATION_EVIDENCE_RETENTION_DAYS` (30 days after a decision by default).
The job is a bounded maintenance command and this repository does not configure
its scheduler. Monitor the deployment scheduler for failed runs.

Verification evidence is encrypted with AES-256-GCM before it is stored in
PostgreSQL. Configure `VERIFICATION_EVIDENCE_ENCRYPTION_KEY` as an independent,
URL-safe base64 encoding of 32 random bytes in the API and maintenance-job
environment. Keep it in the deployment secret manager, back it up separately
from the database, and do not rotate it without a migration/re-encryption plan
for retained evidence. Only authorized administrators can list or download
evidence; downloads are audited and are not cached. Ordinary user and listing
responses never include document contents or URLs. A verification decision
records a check at a point in time and is not a guarantee that a person or
property is risk-free.

Configure `VITE_GOOGLE_MAPS_API_KEY` and, for production,
`VITE_GOOGLE_MAP_ID` in the frontend build environment. The browser key is
public; restrict it by application referrer and enabled Maps JavaScript API and
Places API (New). Configure `GOOGLE_MAPS_SERVER_API_KEY` on the backend,
restricted to Places API (New) and server egress. Enable billing, quotas, and
budget alerts. Development uses Google's `DEMO_MAP_ID` when no map ID is set.
Address searches are sent to Google Maps Platform; the UI links to Google's
privacy policy. Review Google Maps Platform terms and data policies for the
deployment and retention of returned address data.

## Tenant journey funnel analytics

Admin operations readers can request date-filtered aggregate funnel data from
`GET /api/v1/admin/analytics/tenant-journey`. The API uses the existing
`operations.read` permission, returns counts and conversion numerators and
denominators, and includes event coverage and historical-data limitations.
The response contains no tenant identifiers.

The profile-completion rate is a current completeness snapshot among profiles
created in the selected period, not a historically dated completion event.
Ready-to-Move activation uses the profile's recorded consent timestamp.
Vacancy discovery counts unique tenant-vacancy match exposures, not public
browse impressions. Enquiry-to-viewing uses lead-stage history and excludes
period enquiries without that history from its eligible denominator.
Viewing-to-outcome counts distinct linked tenant-vacancy pairs with an
occupancy recorded after a scheduled viewing. An enquiry alone is never a
successful rental outcome.

Vacancy detail views are not recorded. Saved listing records have no vacancy
association and are deleted on unsave, so saved-vacancy conversion and complete
saved-item history are unavailable. Profile-completion transitions and
Ready-to-Move consent renewals are not historized. Tenant time to find
accommodation is unavailable because no reliable search-start event is stored;
registration and enquiry timestamps are not used as substitutes.

Migration `20261203_03` adds period-query indexes to tenant enquiries, rental
profiles, saved listings, and occupancy records. Apply migrations through the
current Alembic head before deploying the endpoint.