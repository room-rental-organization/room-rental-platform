# C1.7 — Bidirectional Tenant Matching and Discovery

## Implementation summary

Tenants can review compatible open vacancies from their Ready-to-Move overview and submit an enquiry through the existing contact-request flow. Landlords can select an open vacancy, review anonymous candidate matches, and move to the existing registered-interest workspace for interactions that the tenant has authorized. Matching-assisted enquiries continue through the existing enquiry, conversation and lead pipeline. Core matching uses deterministic rules and SQL scoring.

## Eligibility and scoring

Both discovery directions and the worker queries reuse one tenant-vacancy eligibility predicate. It requires current Ready-to-Move consent, an active profile, a nonsuspended account with the tenant role, complete usable preferences, budget fit, the existing 30-day move-in window, and required amenities. The vacancy must be open and unexpired and its listing active, approved and available. Linked inventory cannot be archived. Unlinked legacy listings still use the applicable publication and vacancy checks. A tenant cannot match their own listing.

SQL supplies the same location, budget, room-type and move-in points used for ranking, minimum-score filtering and score explanations. Eligibility requirements remain separate from those points. Preferred areas are the persisted location signal. Campus-specific or travel-distance data and comparable minimum rental terms are unavailable in the matching models. Rental duration remains a profile preference without scoring points.

## Enquiry attribution and privacy

Tenant results retain the existing per-tenant, per-vacancy, per-day exposure ID. They also include a purpose-separated, authenticated 30-minute review of the current vacancy and preference state. It binds the exact exposure and tenant and covers the vacancy lifecycle revision, listing and profile state. The review travels in the browser fragment and then in the X-Match-Review header. It contains a keyed fingerprint rather than raw rental preference or identity data. It uses the existing server signing configuration, and rotating that key invalidates outstanding reviews.

The enquiry path takes the shared listing workflow lock, checks the exact open vacancy and owner scope of the exposure, locks the tenant profile and rereads eligibility. It rejects stale, foreign, used and mismatched exposures. A legacy ID-only link must still refer to a same-day, unchanged and eligible exposure. A refreshed match can reuse its daily exposure after a same-day pause and reopening without changing the recorded original exposure time. Organic enquiries remain independent of matching. No historical exposure, enquiry or lead was backfilled.

Landlord discovery returns consented rental preferences and existing public trust indicators. It keeps tenant names, identifiers, contacts, documents and verification evidence out of match responses. A compatibility result provides no permission to contact a tenant. The registered-interest action opens the existing workspace, where authorized landlords can handle tenant-initiated interest. Account-scoped rendering and the existing no-store match responses reduce cross-account or stale display.

## Notifications and event ordering

The outbox uses existing vacancy lifecycle provenance. A delayed closure suppresses older work and leaves newer availability work intact. Match dispatch skips superseded availability events, and delivery rechecks the exact vacancy, approved listing, recipient, consent epoch and live compatibility. In-app match alerts pass through that recheck even when immediately due. The WhatsApp worker rereads eligibility after it records the delivery attempt and before handing the message to the provider. Matching has no notification path for a vacancy that's merely upcoming.

Existing per-recipient event keys, outbox claim handling and notification preferences remain in place. Quiet-hours deferral and saved-search schedules, digest grouping and consent remain on their existing paths. Already delivered notifications and historical attribution are preserved. Provider submission and the database cannot share an atomic transaction, so ambiguous delivery or a state change during handoff remains possible. The implementation makes no exactly-once external delivery claim.

## Files changed and reused

| Area | Files |
| --- | --- |
| Matching rules and discovery | [Matching repository](backend/app/repositories/vacancy_matching_repository.py), [matching service](backend/app/services/vacancy_matching_service.py), [response schema](backend/app/schemas/vacancy_matching.py) |
| Reviewed enquiries | [Review facts](backend/app/services/match_review.py), [purpose-separated signer](backend/app/services/rental_state_token.py), [enquiry service](backend/app/services/contact_request_service.py), [enquiry endpoint](backend/app/api/v1/endpoints/contact_requests.py), [profile repository](backend/app/repositories/tenant_rental_profile_repository.py), [CORS header configuration](backend/app/main.py) |
| Alert safety | [Alert provenance](backend/app/services/matching_alert_state.py), [notification outbox](backend/app/services/notification_outbox_service.py), [notification activation and delivery](backend/app/services/rental_interest_notification_service.py) |
| Workspaces | [API client](frontend/src/api.ts), [app navigation](frontend/src/App.tsx), [tenant dashboard](frontend/src/pages/DashboardPage.tsx), [tenant match results](frontend/src/components/TenantRentalProfilePage.tsx), [listing enquiry](frontend/src/pages/ListingDetailsPage.tsx), [landlord vacancy matches](frontend/src/components/LandlordVacancyManagementPanel.tsx), [landlord workspace](frontend/src/pages/LandlordDashboardPage.tsx) |
| Verification | [Matching integration tests](backend/tests/test_bidirectional_matching_integrity.py), [outbox tests](backend/tests/test_notification_outbox_service.py), [delivery tests](backend/tests/test_rental_interest_notification_service.py), [tenant match view test](frontend/src/components/TenantRentalProfilePage.test.tsx), [synthetic Chromium workflow](frontend/tests/bidirectional-matching.chromium.cjs) |

No schema change was needed. The migration head remains 20261208_01. The package reuses existing profile consent, vacancy publication, match exposure, enquiry, lead, interest, and notification models and preserves the C1.6d inventory work.

## Verification

| Check | Result |
| --- | --- |
| Focused matching, vacancy integration, enquiry and notification regression | 139 tests and 3 subtests passed during implementation. |
| Complete backend regression | **1,093 tests and 19 subtests passed** on verified isolated SQLite in 105.83 seconds. |
| Complete frontend regression | **189 tests passed** across 25 files. |
| Production frontend build | Passed, with the Vite bundle-size warning. |
| PostgreSQL SQL compilation | Passed for the scored vacancy query, lifecycle revision and ordered closure updates. No PostgreSQL session was opened. |
| Synthetic desktop and mobile Chromium | Passed on the production bundle. Verified anonymous landlord results, registered-interest navigation, tenant explanations, stale-link recovery, renewed enquiry attribution, and paused-state suppression at a 390 CSS pixel viewport. |

The backend runner verified the in-memory database and blocked non-SQLite SQLAlchemy connections. Tests covered score parity, exposure ownership and staleness, same-day reopening and refreshed attribution, an exposure bound to a replaced vacancy, paused or withdrawn consent, suspended tenants, older closures and fresh notifications, in-app activation, and suppression after claim before a mocked provider call. The completed enquiry preserved its vacancy and exposure association and kept the lead's billing flag false. Full regressions covered existing occupancy, enquiries, reporting, saved search and lead flows. No live databases, real providers, migrations or deployments were used.

## Performance

| Synthetic open vacancies | Tenant discovery statements | Tenant discovery | Landlord discovery statements | Landlord discovery |
| --- | ---: | ---: | ---: | ---: |
| 1 | 12 | 19.08 ms | 12 | 15.50 ms |
| 10 | 12 | 21.94 ms | 12 | 14.80 ms |
| 25 | 12 | 27.14 ms | 12 | 15.02 ms |

These isolated SQLite samples include matching service work, trust projection, exposure recording and anonymous execution analytics. One eligible tenant participated in each fixture. Tenant discovery returned the indicated number of vacancies. Each landlord read requested one vacancy and returned the one anonymous candidate. Existing pagination regressions also verify that query count stays bounded across larger candidate pages. These measurements supply no PostgreSQL plan, lock or throughput evidence.

## Screenshots

[Desktop landlord candidate explanations](docs/screenshots/c1-7/desktop-landlord-matches.png) · [Mobile tenant vacancy matches](docs/screenshots/c1-7/mobile-tenant-matches.png)

![Landlord sees anonymous compatibility explanations for the selected vacancy](docs/screenshots/c1-7/desktop-landlord-matches.png)

![Tenant sees an eligible vacancy and its match explanation on mobile](docs/screenshots/c1-7/mobile-tenant-matches.png)

## Commercial readiness and deferred PostgreSQL validation

The existing split between organic and matching-assisted enquiries remains available through exposure attribution. Authorized landlord activity stays within registered tenant interest. A direct invitation from anonymous discovery would need separate approval for a tenant-facing consent model, an opaque candidate authorization and revocation model, invitation expiry and deduplication, and attributable conversion into the existing enquiry and lead pipeline. Future subscription entitlements need a versioned capability policy and reliable account and plan scope. Durable per-episode and channel attribution for placement decisions would need a separately reviewed persisted contract. This package introduced no entitlement enforcement or billing changes.

Run separate sessions on an approved disposable PostgreSQL database. Cover concurrent vacancy edits, pause and reopening, replacement and terminal transitions against discovery and enquiry writes. Race profile updates, consent withdrawal and reactivation against exposure submission, outbox claim, in-app activation and the pre-provider recheck. Verify listing-before-profile lock order, conditional suppression of older closure work, stable uniqueness on concurrent retries, deadlock and lock-timeout handling, and preservation of existing saved-search and history rows. Measure realistic plans and worker latency at representative vacancy and profile volumes. Test provider disconnects before and after acknowledgment with a synthetic transport to document ambiguous outcomes.

Lifecycle mutations remain disabled, and this package is ready for review.
