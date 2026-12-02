# Phase 0 Architecture Audit & Alignment

**Audit date:** 2026-12-01
**Scope:** Read-only investigation of the existing Room Rental Platform
**Implementation status:** No application code, database schema, migration, configuration, dependency, or environment change was made.

## Executive Summary

The platform is a functioning FastAPI/React marketplace prototype with a substantial listing, enquiry, lead, verification, reporting, messaging, future-interest, and moderation implementation. It is not yet a vacancy marketplace. The dominant current data concept is `Listing`: it represents room/living-unit content, publication/moderation state, and a single availability flag, but it has no separate vacancy period or occupancy record.

The most important findings are:

1. **No separate vacancy entity exists.** `RentalInterestOpportunity` is future availability for a listing, not a reusable vacancy lifecycle with Open, Enquiries, Viewing, Offer, and Filled states.
2. **The room/listing distinction is not modelled.** `Listing` combines advertising content, a room-like record, availability, and moderation.
3. **Marking a lead as rented does not fill the listing or close other enquiries/leads.** Lead transitions and listing availability are independent.
4. **There is no comprehensive tenant rental profile or pool consent model.** Tenant preferences exist only on individual `RentalInterest` registrations and saved searches.
5. **Notification infrastructure is partial.** In-platform and WhatsApp rental-interest notifications exist, WhatsApp conversation delivery exists, and an expiration/WhatsApp maintenance script exists; email/SMS, a scheduled worker, retry policies for all notifications, and tenant-wide notification preferences are not verified.
6. **Privacy controls for a future tenant pool are not yet defined.** Registration interest is voluntary and access is landlord-scoped, but a reusable tenant profile with opt-in, visibility, consent, pause, and expiry states does not exist.

## 1. Current Architecture Overview

### 1.1 Backend

- Framework: FastAPI, exposed with a single application in `backend/app/main.py`.
- API version: `/api/v1`, assembled by `backend/app/api/v1/router.py`.
- Structure:
  - routers/endpoints: `backend/app/api/v1/endpoints/`
  - services: `backend/app/services/`
  - repositories: `backend/app/repositories/`
  - SQLAlchemy models: `backend/app/models/`
  - Pydantic schemas: `backend/app/schemas/`
  - background maintenance: `backend/app/jobs/expire_rental_interests.py`
- Persistence: SQLAlchemy with PostgreSQL production intent and SQLite-aware migration/model variants.
- Authentication: bearer JWT via `backend/app/core/security.py` and `backend/app/api/dependencies.py`.
- Roles: `tenant`, `landlord`, and `admin` are represented by `roles` and `user_roles`.
- API errors: endpoint-specific custom exceptions are translated to HTTP responses; request validation has a custom 422 handler in `backend/app/main.py`.
- Database health: `/health` and `/health/database` are implemented.

Business logic is mixed across endpoints and services, but most stateful workflows are in services and repositories. The architecture is generally modular enough to extend rather than replace.

### 1.2 Frontend

- Framework: React 19, TypeScript, and Vite.
- Routing: custom `window.location.pathname` routing in `frontend/src/App.tsx`; no router dependency is used.
- API integration: direct `fetch` wrapper in `frontend/src/api.ts`.
- Auth: JWT is held in `sessionStorage` and bearer authorization is manually attached to API calls.
- Portals:
  - tenant dashboard: `frontend/src/pages/DashboardPage.tsx`
  - landlord dashboard: `frontend/src/pages/LandlordDashboardPage.tsx`
  - admin dashboards: `frontend/src/pages/Admin*Page.tsx`
- Listing/public pages: `frontend/src/pages/ListingsPage.tsx` and `ListingDetailsPage.tsx`.
- Shared components: listing cards/grids/maps, leads panels, rental-interest panels, and the assistant widget.
- Role navigation: primary role selection is based on `profile.roles` in `frontend/src/App.tsx`.
- No frontend test framework or test script is declared in `frontend/package.json`.

The frontend is predominantly page/component based rather than feature-based. It contains several role-specific panels but also large dashboard pages and direct API calls spread across `api.ts`.

### 1.3 Verified Architecture Diagram

```mermaid
flowchart TD
    Browser[React/Vite Browser Client]
    API[FastAPI /api/v1]
    Auth[JWT + Role Dependencies]
    Services[Service Layer]
    Repositories[Repository Layer]
    DB[(SQLAlchemy Database)]

    Browser -->|Bearer JWT / fetch| API
    API --> Auth
    API --> Services
    Services --> Repositories
    Repositories --> DB

    Listing[Listings + Photos + Amenities]
    Moderation[Listing Moderation]
    Enquiry[Contact Requests]
    Lead[Leads + Stage History]
    Conversation[Conversations + Messages]
    Future[Rental Interest Opportunities + Registrations]
    Trust[Trust Verification]
    Report[Reports + Disputes]
    WhatsApp[WhatsApp Contacts + Deliveries]
    Saved[Saved Listings/Searches]

    Services --> Listing
    Services --> Moderation
    Services --> Enquiry
    Services --> Lead
    Services --> Conversation
    Services --> Future
    Services --> Trust
    Services --> Report
    Services --> WhatsApp
    Services --> Saved

    Listing --> DB
    Moderation --> DB
    Enquiry --> DB
    Lead --> DB
    Conversation --> DB
    Future --> DB
    Trust --> DB
    Report --> DB
    WhatsApp --> DB
    Saved --> DB
```

## 2. Existing Functionality Inventory

| Feature | Current implementation | Relevant files | Database entities | API area | Test coverage | Assessment |
|---|---|---|---|---|---|---|
| Accounts and roles | Registration, login, profile, tenant/landlord/admin roles | `backend/app/models/user.py`, `role.py`, `user_role.py`, `auth_service.py`, `frontend/src/App.tsx` | `users`, `roles`, `user_roles` | `/api/v1/auth/*`, `/api/v1/users/me` | Auth service/endpoint tests | Implemented |
| Areas and amenities | Area lookup/resolution and listing amenity names | `area.py`, `amenity.py`, `area_service.py`, `amenity_service.py` | `areas`, `amenities`, `listing_amenities` | `/api/v1/areas`, `/api/v1/amenities` | Area and listing tests | Implemented |
| Listings | Create, edit, withdraw, submit, moderate, publish, photo upload | `listing.py`, `landlord_listing_service.py`, `listing_moderation_service.py`, `ListingDetailsPage.tsx` | `listings`, `listing_photos`, `listing_moderation` | `/api/v1/listings`, `/api/v1/landlord/listings` | Endpoint/service/model/moderation tests | Partially Implemented |
| Listing moderation | Approved/rejected/flagged decisions with history | `listing_moderation_service.py`, `listing_moderation.py` | `listing_moderation` | `/api/v1/admin/*moderation*` | Moderation service tests | Implemented |
| Listing availability | Manual `available/reserved/occupied` on listing | `listing.py`, `landlord_listing_service.py` | `listings.availability_status` | Landlord listing availability endpoint | Listing service tests, migration/endpoint tests | Needs Correction |
| Enquiries/contact requests | Tenant creates pending enquiry; landlord approves/rejects; tenant cancels | `contact_request_service.py`, `contact_request.py` | `contact_requests`, leads, conversations | `/api/v1/listings/{id}/contact-requests` | Contact request model/service/endpoint tests | Implemented |
| Lead pipeline | NEW through RENTED/UNSUCCESSFUL, history, disputes | `lead_service.py`, `lead.py` | `leads`, `lead_stage_history` | `/api/v1/users/me/leads*` | Lead service/endpoint/migration tests | Partially Implemented |
| Viewing, offer states | Viewing scheduled/completed and interested states exist; no actual offer entity | `lead.py`, `LeadStage` frontend type | `leads.stage` | Lead stage endpoints | Lead tests | Partially Implemented |
| Conversations/messages | Participants, messages, read state, WhatsApp mirroring | `conversation.py`, `conversation_service.py`, `whatsapp_service.py` | `conversations`, `conversation_participants`, `messages`, `whatsapp_messages` | `/api/v1/conversations*`, `/api/v1/whatsapp*` | Conversation and WhatsApp tests | Implemented |
| Saved listings | Save/remove/list | `saved_listing_service.py`, `saved_listing.py` | `saved_listings` | `/api/v1/users/me/saved-listings` | Saved-listing/migration tests | Implemented |
| Saved searches and alerts | Location/rent/room/amenities and alert opt-in | `saved_search_service.py`, `saved_search_alert_service.py` | `saved_searches`, `saved_search_amenities` | `/api/v1/saved-searches` | Saved-search/alert tests | Implemented |
| Future-rental interest | One opportunity per open listing; tenant registrations, waitlist, expiry | `rental_interest_service.py`, `rental_interest.py` | `rental_interest_opportunities`, `rental_interests`, history, amenities | `/api/v1/rental-interests*` | Substantial service/endpoint/migration tests | Implemented for interest workflow |
| Vacancy lifecycle | Not implemented; opportunities are future availability periods on listings | No vacancy model/service | None | None | None | Missing |
| Tenant rental profile | Missing; individual interests store move date, budget, room type, amenities | `RentalInterest` only | `rental_interests` | Interest registration endpoints | Rental-interest tests | Missing |
| Ready-to-Move pool | Missing reusable profile/pool/visibility/status/consent | No tenant pool model | None | None | None | Missing |
| Matching engine | No vacancy-to-profile matching; filtering/sorting compatibility exists for landlord interest review | `rental_interest_service.py`, landlord interest repository | Interest records only | Received interest filtering endpoints | Interest tests | Missing |
| Notifications | In-platform rental-interest notifications and WhatsApp delivery | `rental_interest_notification_service.py`, `whatsapp_service.py` | `rental_interest_notifications`, `whatsapp_*` | `/api/v1/rental-interest-notifications`, `/api/v1/whatsapp*` | Notification/WhatsApp tests | Partially Implemented |
| Email/SMS | No verified email or SMS service/model | None found | None | None | None | Missing |
| Scheduled background jobs | Expire interests and deliver pending WhatsApp; script is not a verified scheduler | `backend/app/jobs/expire_rental_interests.py` | Existing rows | None | Notification/interest tests | Needs Correction |
| Trust verification | Identity and property-authorization requests, history and expiry | `trust_verification_service.py`, `trust_verification.py` | `trust_verification_requests`, history | `/api/v1/trust-verification*` | Service/endpoint/migration tests | Implemented |
| Reporting/moderation | Listing, user, and lead reports with history and admin actions | `report_service.py`, `report.py` | `report`, `report_history` | `/api/v1/reports*`, `/api/v1/admin/reports*` | Report/service/endpoint tests | Implemented |
| Lead disputes | Separate lead dispute state and active-dispute one-per-lead constraint | `lead_service.py`, migration 25 | `leads.dispute_status`, reports | `/api/v1/admin/lead-disputes` | Dispute/migration tests | Implemented |
| Reviews | One review per contact request, rating 1-5 | `review.py`, `review_service.py` | `reviews` | `/api/v1/reviews*` | Review model/service/endpoint tests | Implemented |
| Payments/registration fees | No verified payment entity/service/endpoint found | None found | None | None | None | Missing/Unknown |
| Occupancy/rental history | No entity for actual tenant occupancy or completed tenancy | None | None | None | None | Missing |

## 3. Database Relationship Analysis

### 3.1 Existing Relationships

- `users` 1:N `listings` through `listings.landlord_id`.
- `areas` 1:N `listings`.
- `listings` N:M `amenities` through `listing_amenities`.
- `listings` 1:N `listing_photos`.
- `listings` 1:N `listing_moderation` decisions.
- `tenants`/`users` 1:N `contact_requests` and `contact_requests` N:1 `listings`.
- `contact_requests` 1:1 `conversations`.
- `conversations` 1:N `conversation_participants` and `messages`.
- `contact_requests` 1:1 `leads`; `leads` 1:N `lead_stage_history`.
- `leads` 1:N lead-targeted reports.
- `users` 1:N trust-verification requests; property authorization can point to a listing.
- `listings` 1:N future-rental opportunities.
- `rental_interest_opportunities` 1:N `rental_interests`.
- `rental_interests` N:M amenities; 1:N status history.
- `rental_interest_notifications` refer to recipient, interest, and listing.
- `saved_searches` N:M amenities and belong to a tenant.
- `reviews` 1:1 `contact_requests`.
- `whatsapp_contacts` 1:1 `users`; WhatsApp delivery rows link conversations, messages, sender and recipient.

### 3.2 Status Fields

| Concept | Location | Values |
|---|---|---|
| Listing publication/moderation state | `listings.status` | `pending`, `active`, `taken`, `expired`, `removed`, `draft`, `closed` |
| Listing availability | `listings.availability_status` | `available`, `reserved`, `occupied` |
| Moderation decision | `listing_moderation.decision` | `approved`, `rejected`, `flagged` |
| Contact request | `contact_requests.status` | `pending`, `approved`, `rejected`, `cancelled` |
| Lead pipeline stage | `leads.stage` | `NEW`, `CONTACTED`, `VIEWING_SCHEDULED`, `VIEWING_COMPLETED`, `INTERESTED`, `RENTED`, `UNSUCCESSFUL` |
| Lead dispute | `leads.dispute_status` | `none`, `open`, `resolved`, `dismissed` |
| Future opportunity | `rental_interest_opportunities.status` | `open`, `closed` |
| Rental interest registration | `rental_interests.status` | `active`, `waitlisted`, `contacted`, `invited_to_apply`, `converted`, `withdrawn`, `expired`, `closed` |
| Trust verification | `trust_verification_requests.status` | `pending`, `needs_information`, `approved`, `rejected` |
| Report | `report.status` | `open`, `under_review`, `resolved`, `dismissed` |
| WhatsApp delivery | `whatsapp_messages.delivery_status` | `received`, `sent`, `failed` |
| Rental-interest WhatsApp delivery | `rental_interest_notifications.whatsapp_delivery_status` | `pending`, `sending`, `sent`, `failed`, `skipped` |

No status value outside these verified definitions is assumed.

### 3.3 Proposed Future Conceptual Model

The following is a recommendation, not existing implementation:

```mermaid
erDiagram
    USER ||--o{ PROPERTY : owns
    PROPERTY ||--o{ ROOM : contains
    ROOM ||--o{ VACANCY : has
    VACANCY ||--o{ ENQUIRY : receives
    ENQUIRY ||--o{ VIEWING : schedules
    ENQUIRY ||--o| OFFER : creates
    VACANCY ||--o| OCCUPANCY : fills
    OCCUPANCY }o--|| USER : tenant
    USER ||--o| TENANT_PROFILE : has
    TENANT_PROFILE }o--o{ NOTIFICATION_CHANNEL : prefers
    TENANT_PROFILE ||--o{ POOL_CONSENT : grants
    VACANCY }o--o{ TENANT_PROFILE : matches
```

The permanent `Listing` can potentially remain the room-listing presentation entity, but a vacancy-specific entity is required for repeated periods. It should reference the permanent room/listing and carry availability dates, units, status, and lifecycle.

### 3.4 Relationship and Integrity Risks

- No property entity exists; `area_id` and address are stored directly on `Listing`.
- `Listing` is not sufficiently separate from a room or vacancy.
- Lead creation copies tenant, landlord, and listing IDs from an approved contact request, but there is no vacancy or period reference.
- Marking a lead as rented does not enforce changes to listing availability or other leads.
- `contact_requests` are unique only for pending requests per tenant/listing.
- Rental-interest opportunity only permits one open row per listing; repeated future periods require closure/reopening rather than a vacancy history model.
- Trust property authorization references a listing, not a property or room.
- Lead uniqueness is one lead per contact request, while rental interests can be repeated/renewed by status history.
- There is no occupancy table linking a filled vacancy to tenant, move-in, lease period, or rent amount.
- Payment and lease entities are absent or unknown.

## 4. Status and Lifecycle Analysis

### 4.1 Listing Publication vs Availability

`listings.status` is a moderation/publication lifecycle: draft, pending, active, closed, taken, expired, removed. `listings.availability_status` is a separate manual commercial state: available, reserved, occupied. Public publication currently requires `status = active`, moderation decision `approved`, and `availability_status = available` (`listing_service.py`).

This is a partial separation, but availability is set manually and has no enforced transitions. There is no state transition service that changes availability when a lead is rented or a vacancy is filled.

### 4.2 Lead Lifecycle

Verified landlord transitions in `LeadService.LANDLORD_TRANSITIONS`:

- NEW -> CONTACTED or UNSUCCESSFUL
- CONTACTED -> VIEWING_SCHEDULED, INTERESTED, or UNSUCCESSFUL
- VIEWING_SCHEDULED -> VIEWING_COMPLETED or UNSUCCESSFUL
- VIEWING_COMPLETED -> INTERESTED or UNSUCCESSFUL
- INTERESTED -> RENTED or UNSUCCESSFUL

Every transition creates `lead_stage_history`; rented/unsuccessful outcomes set outcome timestamps/reasons. Open disputes pause landlord updates and billing eligibility.

### 4.3 Rental-Interest Lifecycle

Verified transitions:

- active -> contacted or invited_to_apply
- waitlisted -> active, via promotion; no direct tenant application transition
- active can be withdrawn
- active can expire
- invitation can become converted
- opportunity closure closes active/waitlisted/contacted/invited registrations
- tenant renewal transitions expired -> active or waitlisted

The rental-interest converted state means landlord processing, not confirmed occupancy or a vacancy-filled event.

### 4.4 Required Vacancy Lifecycle

Recommended target: Open -> Enquiries -> Viewing -> Offer -> Filled.

Existing support:
- Open: opportunity `open` plus listing availability `available`
- Enquiries: contact requests/leads
- Viewing: lead viewing stages
- Offer: lead `INTERESTED` is the nearest existing state, but no offer entity or terms
- Filled: lead `RENTED` exists, but no vacancy or occupancy effect

### 4.5 Status Transition Matrix

| Transition | Current behaviour | Inconsistency/risk |
|---|---|---|
| Listing draft -> pending | Explicit submit | Valid in landlord service |
| Listing edit while pending/active | Status resets to draft | Moderation re-review behavior is enforced in service |
| Listing pending -> active/rejected/flagged/removed | Admin moderation service | Publication and trust statuses remain separate |
| Listing available -> reserved/occupied | Manual landlord endpoint | No validation tied to lead/offer/vacancy |
| Enquiry pending -> approved/rejected/cancelled | Tenant/landlord service rules | Lead remains NEW regardless of approval/rejection |
| Lead NEW -> later stages | Validated transitions with history | Disputes pause updates |
| Lead -> RENTED | Validated only from INTERESTED | Does not change listing availability or close other leads |
| Lead -> UNSUCCESSFUL | Validated for all nonterminal stages | Does not change vacancy or contact-request status |
| Report lead dispute -> resolved/dismissed | Lead dispute state changed with report status | Correctly separated from pipeline stage |
| Opportunity open -> closed | Landlord/job closes it and closes interests | Listing remains independent |
| Interest active -> converted | No vacancy fill or occupancy | Risk of false/ambiguous match completion |

## 5. Tenant Management and Matching Readiness

### 5.1 Existing Reusable Tenant Information

- Account and contact details: `User`
- Phone verification: `phone_verified_at`/WhatsApp verification
- Identity verification: trust-verification requests
- Saved search: location text, rent range, room type, amenities
- Rental-interest registration: move-in date, duration, budget, room type, amenities
- Notification channel: verified/opted-in WhatsApp contact
- Lead history and reviews

### 5.2 Missing Tenant Profile/Pool Features

No tenant entity exists for:

- profile completion score
- preferred locations as structured geo/area data
- persistent budget range
- persistent room-type preferences
- persistent move-in range
- active/paused/inactive pool state
- Ready-to-Move opt-in
- consent timestamp/version
- profile visibility
- notification preferences
- confirmation/expiry
- consent audit history
- landlord discovery authorization

`RentalInterest` is an application-like registration for one opportunity, not a reusable tenant pool profile.

### 5.3 Matching Readiness

Available data:

- location: listing `area_id`, address and coordinates; tenant saved search location is text only
- budget: rental interest monthly budget; listing rent
- room type: listing and interest
- availability date: listing date and opportunity availability window
- amenities: listing and interest
- vacancy status: opportunity open/closed
- verification: trust-verification and phone verification
- consent/visibility: only interest waitlist explicit consent; no pool consent/visibility

Minimum data for an initial rule-based matcher:

1. Persistent tenant profile and consent/visibility.
2. Vacancy with location, rent, room type, available date range, amenities, units and status.
3. Tenant budget range and move-in range.
4. Tenant active/paused/inactive state and confirmation/expiry.
5. Hard filter: status open, date overlap, rent budget, room type if required, location/area/radius, consent/visibility, optional verification.
6. Soft preference: amenity overlap, price distance, location proximity, move-in closeness.

This is a recommendation. Existing `RentalInterest` filtering and compatibility sorting are interest-registration functionality, not automatic vacancy matching.

## 6. Notifications and Messaging

### Implemented

- In-platform rental-interest notifications with event keys and read timestamps.
- Rental-interest notification de-duplication by recipient plus `event_key`.
- WhatsApp opt-in/verification, encrypted phone storage and lookup hash.
- WhatsApp outbound conversation messages, status tracking and retry.
- Rental-interest WhatsApp delivery statuses and stale `sending` recovery.
- Expired-interest maintenance and pending WhatsApp delivery in `expire_rental_interests.py`.

### Gaps

- No email or SMS provider is verified.
- No generic notification-preference model is verified.
- No scheduler/cron service is defined in the repository.
- The maintenance script must be externally invoked or scheduled.
- Rental-interest notifications require WhatsApp contact verification and opt-in.
- Notification delivery does not revalidate vacancy status immediately before sending in the delivery loop; event creation is tied to the service workflow.
- No generic delivery/outbox model spans future and existing notification types.
- Failed WhatsApp notifications are recorded, but no bounded automatic retry loop is implemented; stale sending transitions to failed.
- Private phone numbers are intended to be redacted by `core/whatsapp_privacy.py`, and tenant/landlord contact details are not broadly exposed by public listing responses.

Future vacancy matching should integrate through an existing notification row/outbox or a dedicated event queue, not bypass existing WhatsApp consent checks.

## 7. Privacy, Security and Permissions

### Existing Controls

- JWT bearer authentication and role dependencies.
- Tenant/landlord ownership checks in listing, enquiry, lead and interest services.
- Admin-role checks for moderation, reports and trust administration.
- Tenant and landlord conversations are participant based.
- Phone numbers are encrypted and hashed for WhatsApp lookups.
- Public listing/location endpoints hide exact map data unless appropriate coordinates are present.
- Trust evidence statements are not exposed by public trust summaries.

### Risks

- A future tenant pool must not auto-discover tenants merely through registration.
- There is no pool opt-in/visibility/consent model.
- Rental-interest records let a listing landlord receive tenant interest; this is intended and limited to the opportunity, but no general tenant profile consent is modelled.
- The frontend stores bearer JWT in `sessionStorage`, where it is available to same-origin scripts.
- CORS is configurable and credentials are disabled.
- Admin invitations and two-step admin verification are acknowledged as not implemented in `DashboardPage.tsx`.
- Identity document storage is not inferred by the current evidence; trust verification appears to store a statement and status, not a document model.

## 8. Tests and Technical Risks

The backend has a broad pytest suite covering auth, listings, repositories, moderation, leads, contact requests, conversations, rental interests and notifications, WhatsApp, saved searches, trust verification, reports and migrations.

Major gaps/unknowns:

- No frontend test framework or test script is declared.
- No verified payment test suite or payment implementation was found.
- No vacancy lifecycle tests exist because the entity does not exist.
- Lead tests should explicitly assert listing availability and outstanding lead/enquiry effects if filling behavior is introduced.
- No tenant-profile/pool consent tests exist.
- No end-to-end matcher tests exist.
- No generic notification preference test suite exists.
- No evidence was found for email/SMS implementations.
- Migration coverage exists for several phases, but a complete upgrade/rollback matrix should be verified in deployed environments.

## 9. Gap Analysis

| Proposed feature | Classification | Reason |
|---|---|---|
| Property/room model | Introduce new functionality | Listings lack permanent property/room separation |
| Vacancy entity and lifecycle | Introduce new functionality | Existing opportunity is linked one-to-one to listing and lacks vacancy stages |
| Offer entity | Introduce new functionality | No offer/terms/acceptance state exists |
| Occupancy/rental history | Introduce new functionality | No tenant move-in/filled-period record exists |
| Tenant rental profile | Introduce new functionality | Interests are isolated registrations, not reusable profiles |
| Ready-to-Move pool | Introduce new functionality | Requires opt-in, consent, visibility and profile state |
| Hard/soft vacancy matching | Introduce new functionality | No profile/vacancy matcher; existing interest filtering is not matching |
| Listing status correction | Correct existing functionality | Publication and availability are currently conflated in public visibility |
| Lead rented behavior | Extend existing functionality | Lead pipeline exists, but fill side effects are missing |
| Repeated vacancies | Introduce new functionality | Opportunity is reused as one open listing period; no vacancy history |
| Existing enquiries | Reuse existing functionality | Contact requests/conversations/leads are strong foundations |
| Viewing pipeline | Reuse and extend existing functionality | Lead stages already include viewing states |
| Trust verification | Reuse existing functionality | Verification can be reused for identity/property checks |
| Saved searches | Reuse existing functionality | Existing location/rent/type/amenity filters are reusable inputs |
| Future-interest registration | Reuse and extend existing functionality | Useful for waitlist/interest data but should not become the tenant profile |
| WhatsApp notifications | Reuse and extend existing functionality | Consent, encryption and delivery status infrastructure can carry vacancy events |
| In-platform notifications | Reuse existing functionality | Add vacancy/matching event types and links |
| Email/SMS | Introduce new functionality | No verified implementation found |
| Scheduled maintenance | Correct existing functionality | Job exists, but scheduler and operational monitoring need definition |
| Reports/disputes | Reuse existing functionality | Lead dispute workflow can pause vacancy processing once integrated |
| Payments | Unknown/introduce if required | No implementation evidence was found |

## 10. Technical Risk Register

| Risk | Severity | Evidence | Recommended mitigation |
|---|---|---|---|
| Filling a lead leaves listing and other enquiries active | Critical | `LeadService.record_rented()` changes only lead state | Introduce vacancy/occupancy service and atomic fill transaction that closes outstanding enquiries |
| Listing doubles as room and vacancy | Critical | `Listing` owns advertising, room attributes, availability and moderation | Add permanent room/vacancy separation before repeated vacancy work |
| No tenant pool consent/visibility model | Critical | Only individual interest registrations and waitlist consent exist | Add explicit opt-in, consent version, profile visibility, confirmation and expiry |
| Tenant contact discovery can be expanded accidentally | High | Future matching would create landlord-to-tenant access | Default private; expose only matched, opted-in, revalidated tenant fields |
| Listing availability can change independently of moderation/occupancy | High | Manual availability endpoint; public listing requires both states | Centralize listing/vacancy transitions and enforce invariants |
| No offer or lease entity | High | Lead interested/rented states lack terms or occupancy | Introduce offer and occupancy entities with transactional fill logic |
| No property entity | High | Listing stores address/area directly | Add property and room ownership relationships where required |
| Notification delivery lacks a scheduler | High | Maintenance script exists without scheduler evidence | Add explicitly configured worker/scheduler and health monitoring |
| Notifications can expose stale opportunity state | Medium | Event body not revalidated before delivery loop | Revalidate vacancy/status/consent at event creation and delivery |
| Failed WhatsApp delivery only records status | Medium | Stale sending and failed status are stored | Define retry limits/backoff and alerting |
| Migration downgrade risk around enum types and partial rollback | Medium | PostgreSQL enum migrations and batch migrations exist | Test upgrade/downgrade and deploy snapshots in PostgreSQL |
| Frontend lacks automated tests | Medium | No test script/framework in `frontend/package.json` | Add focused component/API workflow tests |
| JWT sessionStorage exposure | Medium | Frontend stores access token in session storage | Consider short-lived tokens and secure refresh/cookie design after threat review |
| Payment capabilities unknown | Medium | No implementation found | Do not assume registration fees are implemented until an external dependency/code audit is completed |

## 11. Recommended Implementation Dependencies

### Phase 0: Audit and architecture alignment

- Dependencies: none.
- Outcome: approved vocabulary, status model and database design.
- Before development: choose property/room/vacancy concepts and final privacy rules.

### Phase 1: Room and vacancy lifecycle

- Dependencies: Phase 0.
- Introduces/reuses:
  - optional permanent property/room model
  - vacancy entity
  - vacancy status and fill transaction
  - lead-vacancy link
  - atomic closing of outstanding enquiries
- Must precede automatic matching and vacancy completion analytics.

### Phase 2: Tenant rental profiles and Ready-to-Move pool

- Dependencies: Phase 0; can begin before Phase 1 for account/profile foundations but pool matching waits for vacancies.
- Introduces:
  - reusable tenant profile/preferences
  - consent and visibility
  - Active/Paused/Inactive/expired states
  - profile confirmation

### Phase 3: Automatic vacancy matching

- Dependencies: Phases 1 and 2.
- Introduces:
  - hard-filter and soft-preference engine
  - match history and tenant/landlord review states
- Must not expose private profiles by default.

### Phase 4: Automatic notifications

- Dependencies: Phase 3 and confirmed notification preferences.
- Reuses: WhatsApp contact/opt-in and in-platform notification infrastructure.
- Requires: event outbox or reliable queue, scheduler, retries and stale-state revalidation.

### Phase 5: Portal improvements

- Dependencies: Phases 1-4.
- Improves:
  - vacancy management
  - match review
  - enquiry/viewing/offer/fill workflow
  - tenant pool consent controls

### Phase 6: Trust, support and administration

- Dependencies: Phases 1-5.
- Reuses:
  - verification
  - reports
  - disputes
  - role controls
- Requires final rules for admin actions affecting profiles and vacancies.

### Phase 7: Analytics and optimisation

- Dependencies: stable vacancy, offer, occupancy and status history.
- Can optimize conversion and match quality only after lifecycle data is reliable.

## 12. Prioritized Implementation Backlog

### A. Architecture and Data Foundation

#### Task A1: Approve the permanent room/vacancy model

- Objective: separate listing presentation, room inventory, vacancy periods and occupancy.
- Existing files/modules: `listing.py`, `landlord_listing_service.py`, `rental_interest.py`, lead/contact-request models.
- Expected changes: data design only; introduce future migrations only after approval.
- Dependencies: Phase 0 approval.
- Acceptance criteria: one room can have repeated vacancies; an enquiry references a vacancy; listing and vacancy statuses are distinct.
- Required tests: entity/relation/migration tests.
- Migration implications: new property/room/vacancy/occupancy tables and foreign-key updates.

#### Task A2: Centralize vacancy status transitions

- Objective: implement enforceable Open/Enquiries/Viewing/Offer/Filled transitions.
- Existing files/modules: `LeadService`, `LandlordListingService`, lead/contact-request repositories.
- Expected changes: vacancy service and atomic side effects.
- Dependencies: A1.
- Acceptance criteria: filling one vacancy closes it and handles outstanding enquiries according to product rules.
- Required tests: every legal/illegal transition and concurrent fill test.
- Migration implications: vacancy status/history and vacancy references.

#### Task A3: Add tenant rental profile and pool consent

- Objective: create a reusable profile separate from rental-interest registration.
- Existing files/modules: `User`, `RentalInterest`, saved-search models and tenant dashboard.
- Expected changes: profile/preferences plus opt-in, state, consent version, visibility and expiry.
- Dependencies: Phase 0 privacy decisions.
- Acceptance criteria: registration alone does not opt a tenant into discovery.
- Required tests: profile authorization, consent, pause/expire and visibility tests.
- Migration implications: tenant-profile, consent and preference tables.

### B. Matching and Notifications

#### Task B1: Implement hard-filter matching

- Objective: match consented tenants to open vacancies.
- Existing files/modules: rental-interest repository/filtering and future vacancy repository.
- Dependencies: A1, A3.
- Acceptance criteria: no match if consent missing, vacancy closed, date/budget/location hard filters fail, or profile inactive.
- Required tests: filter boundary tests and privacy tests.
- Migration implications: match records and match history.

#### Task B2: Add soft-preference ranking

- Objective: rank valid matches by amenity overlap and preferences.
- Dependencies: B1.
- Acceptance criteria: no hard-filter violation can be overridden by ranking.
- Required tests: deterministic ranking fixture tests.
- Migration implications: optional match score reasons.

#### Task B3: Add reliable notification events

- Objective: notify matched tenants and landlord pipeline participants.
- Existing files/modules: `rental_interest_notification_service.py`, `whatsapp_service.py`, maintenance job.
- Dependencies: B1 and notification policy decisions.
- Acceptance criteria: de-duplicated, consent-aware, retryable and revalidated events.
- Required tests: opt-in, dedupe, retry, stale status and delivery tests.
- Migration implications: extend or introduce notification outbox.

### C. Portal and Operations

#### Task C1: Rework landlord vacancy UI

- Objective: manage vacancies, applications, viewings and offers.
- Existing files/modules: `LandlordDashboardPage.tsx`, landlord leads/interests panels.
- Dependencies: A1/A2.
- Acceptance criteria: vacancy status and lead status are displayed consistently.
- Required tests: component/API workflow tests.
- Migration implications: none after backend schema exists.

#### Task C2: Add tenant pool controls

- Objective: edit profile, opt in, pause, resume and revoke consent.
- Existing files/modules: `DashboardPage.tsx`, tenant future-opportunity panels.
- Dependencies: A3.
- Acceptance criteria: consent and profile visibility update immediately and are auditable.
- Required tests: profile/consent UI and API tests.
- Migration implications: profile/consent tables.

#### Task C3: Scheduler and operational monitoring

- Objective: run interest expiry and notification delivery reliably.
- Existing files/modules: `backend/app/jobs/expire_rental_interests.py`.
- Dependencies: B3.
- Acceptance criteria: configured schedule, heartbeat/logging, failure alerts and bounded retries.
- Required tests: maintenance and provider-failure tests.
- Migration implications: none unless durable outbox is introduced.

#### Task C4: Add frontend test infrastructure

- Objective: cover auth, role navigation and state workflows.
- Existing files/modules: `frontend/src/App.tsx`, dashboard pages, `api.ts`.
- Dependencies: frontend build baseline.
- Acceptance criteria: at least targeted role/auth/listing/enquiry workflow tests pass.
- Required tests: Vitest/React Testing Library or approved equivalent.
- Migration implications: none.

## 13. Final Findings

### Five Critical Issues

1. No vacancy entity or vacancy lifecycle exists.
2. Marking a lead rented does not fill the listing or close outstanding enquiries.
3. No reusable tenant profile or Ready-to-Move consent/visibility model exists.
4. Listing combines room, listing, moderation and availability concepts.
5. Scheduled notification processing and complete privacy/policy controls require approval and implementation.

### Recommended First Implementation Task

**Create the approved data model and migration design for Property/Room/Vacancy/Enquiry/Occupancy, then add only the minimum vacancy status and foreign-key implementation required to link existing leads to vacancies.** Do not implement matching or notifications in the first task.

### Architectural Decisions Requiring Human Approval

- Whether a property entity is required or whether the existing listing should become the permanent room record.
- Vacancy lifecycle and exact offer semantics.
- Rules for filling a vacancy: whether it closes all other leads, rejects/cancels requests, or merely marks the vacancy unavailable.
- Tenant profile fields and confirmation/expiry policy.
- Ready-to-Move consent text and visibility model.
- Whether landlords see only anonymous matches until tenant consent, or full profile details after a match.
- Notification channels and scheduling provider.
- Whether repeated registrations by one tenant are allowed across vacancy periods.
- Payment/registration fee scope, if any.
- Retention periods for tenant preferences, match history and verification evidence.

## Audit Confirmation

This audit was read-only. No application code or database migrations were created or changed.
