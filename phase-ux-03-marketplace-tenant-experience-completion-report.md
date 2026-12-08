# UX-03 — Marketplace and Tenant Experience Redesign

8 December 2026 · Implementation for review

The marketplace now distinguishes a partial search from an exhausted catalogue. Room details lead with rent, deposit, locality, advertised availability and enquiry. Trust, approximate Maps and future-interest lookups fail independently. Tenant routes share compact navigation and retain the existing account, consent, matching, enquiry, reporting and messaging contracts.

## Implemented changes and UX-01 alignment

| Area | Implemented behavior |
| --- | --- |
| Public marketplace | Forest-green and neutral styling, compact account bar, visible locality/budget/type search, collapsible advanced options, compact cards with stable image space, and responsive list/map layout. Signed-in tenants can see and change the actual saved state from the card. Anonymous users retain an enquiry/sign-in path through each listing. Existing listing photo URLs supply imagery; unprovided or failed card photos use a stable labelled placeholder. |
| Search truthfulness | While later pages exist, an empty filtered page says that none of the loaded rooms match and invites the next page. A completed search distinguishes no matching rooms from an empty catalogue. Initial core loading, partial lookup failure, radius failure, next-page failure and success remain visibly distinct. Typing updates the loaded set, and Apply filters records a URL that Back, Forward and saved-search links can restore. Search does not auto-fetch all later pages. |
| Core detail | Photography and rent/deposit/area/advertised availability are grouped near enquiry and save. Existing descriptions, approved address data, amenities and future windows remain accessible. Reports share a Safety and reporting disclosure with both original reporting actions. Room types use one formatter for marketplace cards, details and future-interest cards. No rating or verification claim was added to a listing that does not supply that information. |
| Trust and Maps | Trust has an independent loading, retry and unavailable state. A successful unverified response renders the unverified label. An invalid trust payload cannot bring down the room page. Approximate map detail is fetched only when requested and can be retried. Missing map data is distinct from a provider failure. Radius and map results retain the room list. |
| Tenant shell | Overview, Find a room, My rental activity, Saved, Messages and Settings persist across applicable routes. The shell reuses UX-02 tokens, labelled nav, focus and assistant dialog. Settings links to profile, notifications, communication, verification, support and reporting. Existing Messages retains participant authorization, existing relay settings, consent and redaction. Activity uses real statuses and timestamps. A room title is displayed only when supplied; an enquiry without title keeps a plain link to the room. |
| Ready-to-Move | Overview reads the existing profile rather than creating one. Profile setup remains in the existing workspace. Matches has a direct URL, with existing compatibility reasons, consent state and profile actions. Review context remains in the URL fragment, and the enquiry submits the original exposure/proof pair. The existing stale-proof flow returns the tenant to fresh matches. |
| Future interest | Opportunity catalogue, personal registrations and optional amenities have independent reads and recovery. Valid opportunities survive an amenities outage and tenants can register without optional amenity choices. A personal-registration failure preserves browse cards and suspends registration until prior state can be checked. Existing withdraw, renew and waitlist workflows are under My registrations. Future interest still carries its separate date window and does not reserve accommodation. |

[Marketplace](frontend/src/pages/ListingsPage.tsx) · [Filters](frontend/src/components/SearchFilters.tsx) · [Cards](frontend/src/components/ListingCard.tsx) · [Listing detail](frontend/src/pages/ListingDetailsPage.tsx) · [Tenant workspace](frontend/src/components/TenantWorkspace.tsx) · [Tenant dashboard](frontend/src/pages/DashboardPage.tsx) · [Future availability](frontend/src/components/TenantFutureRentalOpportunitiesPanel.tsx)

### Route and contract compatibility

- Public root `/` remains the catalogue. Existing `location`, `roomType`, rent bounds, repeated `amenity` and `availableBy` parameters remain. Listing details retain `/listings/:id`, match exposure query and review fragment. A same-origin browse return path preserves textual filters. Radius selections and exact search-centre coordinates stay transient.
- `/tenant` remains Overview. `/tenant?view=matches` keeps its existing handoff, and URL-backed activity, saved, profile, notifications, future and interests subviews retain their semantic routes. Enquiry, lead and matching notification links can focus a record with a query ID. Conversations, communication settings, trust, support and both report-target path forms remain available. Landlord routes continue to use UX-02.
- An anonymous listing enquiry or save link carries a validated same-origin return path through sign-in. A signed match proof travels in a fragment throughout the handoff, outside the authentication query. The current server permission and freshness checks continue to govern whether a mutation can proceed.
- The public listings contract supports bounded `limit` and `offset` with `X-Has-More`, plus 5/10 km radius for a supplied centre. It provides no full-catalogue location/type/rent/amenity/date filtering for the usual text search. UX-03 keeps filtering visible loaded rows and requests another bounded page only on demand. The API client's abort signals changed without changing any backend request or response schema. Map provider code and the results-map component load only when the corresponding UI is used.

[Application routes](frontend/src/App.tsx) · [Listings endpoint](backend/app/api/v1/endpoints/listings.py) · [Saved search schema](backend/app/schemas/saved_search.py) · [Enquiry review rules](backend/app/services/match_review.py)

## Availability investigation and proposals

### Consumers and current behavior

| Consumers | Current source |
| --- | --- |
| Public list, list/map result cards, room detail, Move in by filter, assistant search and listing-result cards | The listing projection exposes `Listing.date_available`. The UI labels this as advertised availability. The marketplace filter and assistant compare against that date. Maps markers are location-led navigation to the listings that carry the same advertised date. Saved search supports locality, rent, type and amenities in the current schema; radius and Move in by are outside the existing saved-search payload. The saved-room response carries listing data. |
| Publication and map/trust eligibility | The existing public visibility check requires an active, available, moderated listing and either no vacancy history or an open episode. This is a visibility condition. The listing date remains independently authored and may differ from an episode. Exact coordinates and verification evidence remain outside the public projection. |
| Bidirectional matching, preferences review, notification handoff and enquiry attribution | The matching repository evaluates `Vacancy.availability_date` with tenant move-in and budget, vacancy lifecycle, profile participation, consent and other match rules. Tenant-facing match results show the episode date. `match_review` binds vacancy identity, status, update and availability data. Contact rechecks continue to use the episode; the advertised label is never used to manufacture a signed proof. |
| Notifications and saved-search event copies | Vacancy outbox, vacancy availability/update events, saved-search vacancy alert text and matching notifications use the event's vacancy date when quoting availability. Listing approvals depend on publication. Existing in-app and WhatsApp delivery rules remain. They must retain event provenance if an effective public date is later added. |
| Future-interest register/renew/waitlist and notification context | `available_from` and `available_until` are the opportunity window. User-declared move-in is separate. This window determines registration and waitlist eligibility and is not a public vacancy date or a reservation. |
| Management, history and analytics | Advertisement editors and bulk draft review retain the listing date. Vacancy management, bulk upcoming prep, occupancy completion and admin oversight retain the vacancy date and event history. These records should remain separate even if public projection changes. |

[Listing visibility and projection](backend/app/services/listing_service.py) · [Listing repository](backend/app/repositories/listing_repository.py) · [Assistant search](backend/app/services/assistant_graph.py) · [Vacancy matching](backend/app/repositories/vacancy_matching_repository.py) · [Outbox](backend/app/services/notification_outbox_service.py) · [Rental interests](backend/app/services/rental_interest_service.py)

### Proposed public availability contract for separate approval

Add a read-only, nullable `effective_availability_date` and explicit `availability_source` to a versioned public listing projection. Keep `date_available` for compatibility and audit. Apply the rules at the authoritative public projection, including detail, browse, radius and assistant lookup, and share eligibility between projection and future filter endpoints.

1. Resolve only after existing publication, moderation, listing availability and appropriate inventory visibility checks. When a currently eligible open vacancy exists, use that episode's date and a vacancy provenance value. Verify expiry independently of scheduled maintenance. Use an explicit deterministic rule for inconsistent legacy rows, preferring reconciliation and guarded output over choosing between contradictory records.
2. Do not use upcoming or paused episodes as current public inventory. Treat filled, cancelled and expired episodes as historical. Preserve present visibility safeguards for a listing with vacancy history and no currently eligible open vacancy. Occupied, archived and non-public inventory must stay protected by the applicable visibility and occupancy rules. A future-interest window must never stand in for present availability.
3. An otherwise visible legacy listing with no vacancy history may use the declared listing date and legacy provenance. Preserve unknown values as unknown. Evaluate date comparisons in the Africa/Johannesburg business date and timestamp expiry as timezone-aware instants. Verify open-in-the-future edge cases and same-day turnover against the existing lifecycle rules.
4. Keep stored listing dates, vacancy dates and historical notifications unchanged. Avoid a backfill that copies dates between models. Begin with an additive projection, compile and measure the query against disposable PostgreSQL, and seek separate approval if query evidence requires an index, constraint or data repair. Migrate browse, detail, maps/radius rows and assistant together. Preserve authoritative vacancy IDs, match proofs and event dates for matching and notifications.
5. Regression cases cover owner/public and moderated visibility, legacy/no history, eligible and expired-open candidates, upcoming-only, paused, filled, cancelled and expired history, occupancy, same-day turnover, local midnight, duplicate or malformed historical rows, and correct lookups across list/detail and client/server search. Verify in-app and WhatsApp fixtures do not expose alternate record dates or send messages during tests.

### Proposed bounded catalogue search

Introduce an opt-in filtered collection with validated locality or radius, inclusive min/max ZAR rent, room type, all requested amenities and effective available-by. Filter against the same visibility predicate and source date at the database layer before paging. Use a stable sort with a unique listing-ID tie breaker and cursor tied to the normalized filter and sort. Return one bounded page, a next cursor and `has_more`. Only add an exact total if its query cost and snapshot semantics are acceptable; otherwise label visible counts as page-scoped. Preserve compatibility with the existing root, offsets, saved-search URLs and current radius/privacy behavior. Validate bounded queries, role/privacy scope, cursor/filter mismatch, concurrent publication changes, ties, no-match pages and PostgreSQL indexes/plans separately. No backend contract was changed in UX-03.

## Verification and release status

| Check | Result |
| --- | --- |
| Complete isolated backend | 1,104 passed, 24 subtests passed, 7 warnings in 120.22 seconds. In-memory SQLite only. Network database driver calls were blocked and inventory lifecycle mutations stayed disabled. |
| Complete frontend | 195 passed across 26 files, including the existing tenant/landlord regressions and focused accommodation presentation tests. |
| Production frontend | TypeScript and Vite build passed with a relative API base. |
| Focused UX-03 Chromium | Passed at 320, 390, 430, 768 and 1,440 CSS px with no horizontal overflow in the tested views. Verified a match on row 51, incomplete and exhausted empty states, history and filter URLs, trust failure followed by unverified, map missing/lookup outage/provider failure, advertised date differing from the matching episode date, return through sign-in with fragment proof, saved rooms/searches, tenant activity and reporting access, amenities outage with a usable registration form, profile and notification access, mobile Messages, and account transition without stale saved state. |
| Existing Chromium suites | All six passed sequentially on the final build: bulk registration, bulk advertisements, advertisement duplication, bulk vacancies, bidirectional matching and managed-space capacity. |
| Accessibility spot checks | Apply filters moves focus to the results heading. The tenant skip link is keyboard reachable and focuses the workspace. The primary search action measured 8.59:1 foreground/background contrast. Results announce changes via a polite live region. These are targeted checks. |
| Working tree | Whitespace check passed. The report captures the UX-03 scope and preserves prior unrelated work. |

Headless browser runs used a production build served by a loopback fixture, synthetic users and records, blocked provider requests and no real notifications. The focused suite can be rerun with local Chromium by setting `CHROMIUM_EXECUTABLE` and invoking `node frontend/tests/marketplace-tenant-experience.chromium.cjs` after building. Set `INVENTORY_SMOKE_SCREENSHOT_DIR` to capture screenshots. The two existing keyboard-driven landlord suites now explicitly emulate document focus in Chromium after a background Windows run intermittently dropped input. [Focused browser fixture](frontend/tests/marketplace-tenant-experience.chromium.cjs)

### Bundle and request measurements

| Production asset | UX-02 bytes / gzip bytes | UX-03 bytes / gzip bytes |
| --- | ---: | ---: |
| Entry JavaScript | 271,946 / 79,934 | 273,205 / 80,264 |
| Entry CSS | 27,626 / 6,450 | 27,626 / 6,450 |
| Marketplace route JS | 25.45 / 7.69 kB (Vite summary) | 24,166 / 7,390 |
| Room detail route JS | 16.35 / 4.80 kB (Vite summary) | 17,309 / 4,964 |
| Tenant shell JS | — | 4,161 / 1,471 |
| Tenant dashboard JS | — | 63,947 / 14,672 |
| Shared marketplace CSS | — | 6,543 / 1,742 |
| Deferred results map JS | — | 3,092 / 1,409 |

The entry gained 1,259 raw bytes and 330 gzip bytes. The measurements use the local production build and gzip output, with the UX-02 baseline taken from its report or build log. Route asset sizes above are individual chunks, so they do not represent all transitive downloads. The anonymous marketplace made two initial API reads (one 50-room page and areas). The room detail fixture made three initial API reads (listing, trust and future-interest catalogue) before any map lookup. Map UI assets can arrive in route dependencies, but the results-map chunk and external provider initialization are deferred. API counts come from intercepted requests in the synthetic browser. They do not predict production latency. [UX-02 report](phase-ux-02-landlord-workspace-completion-report.md)

### Open release items

- Full-catalogue filtered pagination and a unified authoritative public availability projection require separate backend approval. The marketplace explains loaded-page scope, and room detail labels the listing's advertised date.
- The earlier deployment logs showed `UndefinedTable` on property registration, and the earlier migration investigation reported a database revision/target mismatch. UX-03 did not connect to that database. Release owners still need to establish the deployed schema baseline and validate the existing migration reconciliation on disposable PostgreSQL, then verify inventory, trust and future-interest routes with the intended schema. Keep inventory lifecycle mutations disabled until separately approved. [UX-01 audit](phase-ux-01-comprehensive-frontend-audit.md)
- Google Maps rendering, WhatsApp delivery and production data performance remain external release verification. The synthetic browser exercised provider outage and retained usable enquiry and consent paths.
- The tenant shell can accommodate optional premium capabilities later. Search, enquiries, reporting, safety and existing matching remain available under their current permissions. Pricing, commercial enforcement and full rental management were outside UX-03.

## Before and after

| View | Before | After |
| --- | --- | --- |
| Marketplace desktop | [UX-01 desktop](docs/screenshots/ux-01/desktop-marketplace.png) | [UX-03 desktop](docs/screenshots/ux-03/desktop-marketplace.png) |
| Marketplace mobile | [UX-01 mobile](docs/screenshots/ux-01/mobile-marketplace.png) | [UX-03 mobile](docs/screenshots/ux-03/mobile-marketplace.png) |
| Listing detail | [UX-01 desktop](docs/screenshots/ux-01/desktop-listing-detail.png) | [UX-03 desktop](docs/screenshots/ux-03/desktop-listing-detail.png) · [UX-03 mobile](docs/screenshots/ux-03/mobile-listing-detail.png) |
| Ready-to-Move | [C1.9 mobile matches](docs/screenshots/c1-9/bidirectional-matching/mobile-tenant-matches.png) | [UX-03 mobile matches](docs/screenshots/ux-03/mobile-ready-to-move.png) |
| Future availability | [UX-01 mobile failure](docs/screenshots/ux-01/mobile-future-availability-error.png) | [UX-03 mobile amenities outage](docs/screenshots/ux-03/mobile-future-availability.png) |
| Rental activity | — | [UX-03 desktop](docs/screenshots/ux-03/desktop-tenant-activity.png) · [UX-03 mobile](docs/screenshots/ux-03/mobile-tenant-activity.png) |
| Messages | [UX-01 mobile](docs/screenshots/ux-01/mobile-messages.png) | [UX-03 mobile](docs/screenshots/ux-03/mobile-tenant-messages.png) |

The UX-03 screenshots use populated synthetic accommodations, enquiries, a lead with viewing progress and a conversation. The catalogue fixture leaves photos empty so the captures show the documented fallback. Live listing photos still use the existing media URLs.
