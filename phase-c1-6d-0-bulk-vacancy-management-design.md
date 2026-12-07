# Phase C1.6d.0 — Bulk Vacancy Management Architecture and Safety Audit

## 1. Executive summary

Recommend one initial bulk operation: **create upcoming vacancies** for explicitly selected rooms within one owned active property. Use one transaction, preserve a distinct vacancy ID for every listing, and require the landlord to review each proposed date and rent. Keep opening, repricing, cancellation and rental completion as separate actions in the initial release. The existing service creates an upcoming vacancy with history and security audit records, with no matching event or notification outbox entry for creation.

Two findings govern release. First, the existing vacancy service does not check occupancy overlap, publication or unresolved rentals before creating an upcoming vacancy. A bulk path needs an explicit, narrower eligibility policy and fresh checks under lock. Second, adding a first upcoming vacancy can hide a previously public legacy listing under the existing visibility rules, even though the listing status stays active. Preview that effect and block those cases by default until the product decision in section 15 is approved.

This was a static, read-only audit on **feature/listing-api** at **3b0fb14**. The baseline is 1,016 passing backend tests and 19 subtests in the last complete run, 187 frontend tests, 185 focused backend tests, 19 inventory endpoints and local migration head **20261207_02**. These results come from prior phase reports. No tests, database operations or notifications were executed during this audit. Inventory lifecycle mutation remains disabled in the baseline, and PostgreSQL rehearsal is outstanding. The worktree verification covered 133 pre-existing modified and untracked files. [Bulk advertisement backend evidence](phase-c1-6c-2-bulk-advertisement-backend-report.md) · [Frontend and focused evidence](phase-c1-6c-3-multi-room-advertisement-interface-report.md) · [Deferred rehearsal](phase-c1-3a-postgresql-validation-report.md)

## 2. Existing vacancy architecture

| Component | Confirmed behavior and reuse |
| --- | --- |
| Physical inventory and canonical listing | An owner property contains confirmed rentable spaces. Each space can have a single canonical listing, enforced by same-owner composite FK and uniqueness on the listing's nullable room ID. Old unlinked listings coexist. A vacancy references the listing, not the property or room directly. Retain these identifiers and validate the current room-to-listing association before creating a batch. [Listing model](backend/app/models/listing.py#L57) · [Inventory model](backend/app/models/inventory.py#L105) |
| Vacancy records | The six statuses are **upcoming**, **open**, **paused**, **filled**, **cancelled**, and **expired**. A partial unique index on listing ID covers the first three. Terminal rows have a completion timestamp and remain history. A past date or timestamp by itself does not alter the active slot. The expiry service performs the transition for due active rows. [Vacancy model](backend/app/models/vacancy.py#L31) · [Repository](backend/app/repositories/vacancy_repository.py#L17) |
| Schemas and routes | **POST /api/v1/listings/{listing_id}/vacancies** is landlord-only and accepts date, positive decimal rent and optional expiry. Owner and authorized admin actions cover edits, open, pause, resume and cancel. The owner fill endpoint uses a separate completion schema and the owner association route links a lead. The expiry job uses system processing instead of an owner action. Existing schema violations are 422, service state and domain validations generally map to 409, owner failures to 403, missing to 404, and SQLAlchemy failures to 503. [Vacancy schemas](backend/app/schemas/vacancy.py) · [Endpoints and error mapping](backend/app/api/v1/endpoints/vacancies.py#L77) |
| Occupancy and leads | Occupancy carries vacancy, listing and tenant IDs, negotiated monthly rent from the vacancy at fill, and move-in/out dates. A unique vacancy ID and matching composite FK protect attribution. The schema permits a later occupancy under another vacancy for the same listing and supplies no overlap exclusion constraint. The only application occupancy writer found is vacancy completion. No ordinary occupancy-termination or move-out update service was found in the inspected runtime. [Occupancy model](backend/app/models/vacancy.py#L147) · [Completion](backend/app/services/vacancy_service.py#L409) |
| Owner UI | The property quick flow re-reads room, property and owner listing, checks active listing and absence of active vacancy, then uses the existing vacancy form and creates **upcoming** only. The legacy listing/management entry can create then optionally open via a second request, with separate commits. On uncertain outcomes it refreshes and offers the current vacancy, with no request attribution. The focused vacancy panel manages edit/open/pause/resume/cancel, history, matches and fill; reuse its form conventions and owner navigation. [Quick create and recovery](frontend/src/pages/LandlordDashboardPage.tsx#L886) · [Create and optional open](frontend/src/pages/LandlordDashboardPage.tsx#L1023) · [Vacancy management panel](frontend/src/components/LandlordVacancyManagementPanel.tsx#L526) |
| Rental state projection | The bounded owner room view exposes an as-of date, listing status, one active vacancy with ID/status/date/expiry, tri-state current and future occupancy and safe reconciliation reasons. It does not supply vacancy rent, occupancy end dates, tenant details or a rental-state version. A listing-status flag is separate from moderation, trust and occupancy. The richer server inventory query also computes unresolved enquiry, lead and dispute signals. [State query](backend/app/repositories/inventory_state.py#L41) · [Owner projection](backend/app/services/inventory_service.py#L725) · [Quick vacancy eligibility](frontend/src/pages/inventoryVacancyActions.ts) |
| Publication and discovery | Listing submission and admin approval enforce listing-level verification. Ordinary public browsing requires active and advertised available, latest moderation approved or restored, and either no vacancy history or an open vacancy. Ready-to-Move uses a narrower approved, active, available, open, unexpired predicate. Vacancy operations are independent of administrative approval. [Public repository](backend/app/repositories/listing_repository.py#L46) · [Public detail visibility](backend/app/services/listing_service.py#L160) · [Listing approval](backend/app/services/listing_moderation_service.py#L78) · [Ready-to-Move gate](backend/app/services/vacancy_matching_service.py#L78) |
| Transaction precedents | Vacancy mutations usually commit inside the service. The common workflow guard serializes property, room and listing ahead of vacancy/workflow locks, including existing single operations on PostgreSQL. Bulk advertisement creation provides a useful owner-scoped receipt and exact replay pattern, but stages drafts via a separate internal primitive with different validation and effects. [Workflow guard](backend/app/services/inventory_workflow_guard.py#L19) · [Bulk advertisement transaction](backend/app/services/listing_draft_batch_service.py#L146) |

## 3. Complete lifecycle and side-effect matrix

**Common ownership and locking.** Owner mutation routes require the listing landlord. Specific admin routes use administrative vacancy permission. The guard checks linked parent and room archive state before the listing and vacancy write locks. Cancel and expiry allow archived inventory for cleanup. Single create does not require a canonical room or confirmed membership and can still run against a legacy unlinked or provisional listing with no archived link. There is no explicit active-publication check in the service transitions below. Conditions for public visibility, matching and notifications are evaluated by other paths.

**Common event history.** Each effective status change, creation or changed amendment records a **VacancyLifecycleEvent** and **vacancy.{event_type}** security audit in the write transaction. Update history stores changed field names. Audit actor role is looked up and abuse evaluation is enabled for actors with the admin role. An unchanged update creates neither event nor audit. The service mutation itself makes no external provider call. Outbox writes below participate in the vacancy transaction, and worker claims, dispatch and provider sends use later transactions. [Event, audit and outbox wiring](backend/app/services/vacancy_service.py#L850)

| Operation and current state | Actual validation and mutation | Effects beyond vacancy state |
| --- | --- | --- |
| **Create → upcoming** | Owner or service admin role check, guard against archived linked inventory, nonpast availability according to service date, positive precision **10,2** rent, optional expiry date on or after availability, and no active vacancy under the listing. Creates a new ID and timestamps. No publication, occupancy or unresolved-workflow check and no listing fields updated. | Records **created** and **vacancy.created**. No outbox event, match execution, occupancy, enquiry or lead change. First vacancy history can change public visibility immediately. The service flushes and commits, then projects a response. On an integrity failure it rolls back and rereads active vacancy to classify a competing claim. [Create](backend/app/services/vacancy_service.py#L81) |
| **Open upcoming or paused → open** | Owner or authorized admin. Requires nonpast stored date. Sets vacancy state and updated timestamp and listing advertised availability to **available**. Service does not verify listing publication, current/future occupancy, or expiry at the point of transition. Later matching and dispatch have their own gates. | **opened** audit and history. Transactional **vacancy_available** outbox and eligible saved-search outbox fan-out. Public listing and matching may become eligible through existing gates. No direct enquiry, lead or occupancy change. Commits inside the service. A paused vacancy opened via this route records **opened**, whereas Resume records **resumed**. [Open](backend/app/services/vacancy_service.py#L228) |
| **Pause open → paused** | Owner or authorized admin. Changes only state and vacancy timestamp. No date, rent, occupancy or publication revalidation. | **paused** history and audit plus **vacancy_closed** outbox. Current match queries no longer find this vacancy. Worker suppresses eligible pending alerts. No enquiry, lead, occupancy or listing availability rewrite. Commits inside the service. [Pause](backend/app/services/vacancy_service.py#L263) |
| **Resume paused → open** | Owner or authorized admin. Requires nonpast stored date. Sets listing advertised availability to **available** and vacancy status and timestamp. No room-occupancy, moderation or due-expiry guard beyond existing general archive checks. | **resumed** history and audit plus **vacancy_available** and eligible saved-search outbox. Restores potential discoverability, and a distinct event can cause a new alert cycle. No enquiry, lead or occupancy change. Commits inside the service. [Resume](backend/app/services/vacancy_service.py#L292) |
| **Update upcoming, open or paused → same status** | Owner or authorized admin. Changes date, positive precision **10,2** rent and/or expiry. Expiry can be explicitly cleared. Validates the effective availability date against today and effective expiry against availability even on a rent-only edit. Writes only changed fields and the vacancy updated timestamp. No listing rent write, occupancy overlap gate or publication gate. | For an actual change, **updated** history and audit. Open date/rent changes enqueue **vacancy_updated** plus eligible saved-search work. Open expiry-only, upcoming and paused updates enqueue no vacancy notifications. No change to recorded occupancy rent, enquiries or leads. Open terms affect future matching reads. Commits inside the service, including no-op requests. [Update](backend/app/services/vacancy_service.py#L164) |
| **Cancel upcoming, open or paused → cancelled** | Owner or authorized admin. Archived cleanup allowed. Changes state and terminal timestamps. No publication, occupancy, date or rent check. | **cancelled** history and audit and **vacancy_closed** outbox even if an upcoming vacancy was never opened. Stops this vacancy's matching eligibility. Leaves enquiries, leads, occupancy, historical links and listing advertised availability unchanged. Commits inside the service. [Cancel](backend/app/services/vacancy_service.py#L327) |
| **Expire due upcoming, open or paused → expired** | System operation. Requires expiry present and at or before the effective current time; normalizes aware/naive comparison as currently implemented. Allows archived cleanup. False/no-op for not-due or already terminal rows. | **expired** history and system audit plus **vacancy_closed** outbox for a changed row. No occupancy, enquiry, lead or listing availability update. The expiry sweep commits each actual transition separately and rolls back stale candidates to release locks. [Expiry](backend/app/services/vacancy_service.py#L357) |
| **Fill open → filled** | Owner endpoint, service also has admin authorization check. Tenant must exist and have tenant role; move-in must be on or after vacancy availability. Optional selected lead must match listing, owner, tenant and correct vacancy or be unlinked, be **INTERESTED**, and have an active valid enquiry. Open disputes on the selected or associated leads block completion. No cross-vacancy occupancy-overlap check is present. Creates one occupancy at the vacancy rent, sets listing advertised availability to **occupied**, and writes terminal timestamps. | Links the selected legacy lead/enquiry when needed, closes associated active enquiries with history and enquiry notices, moves the selected lead to **RENTED**, other eligible associated leads to **UNSUCCESSFUL**, and clears the others' billing eligibility. Does not activate selected lead billing eligibility. Reports unlinked enquiries for review and preserves attribution. **filled** audit/history and **vacancy_filled** outbox suppress pending alerts. Commits the whole individual outcome and rolls it back on failure. [Completion checks](backend/app/services/vacancy_service.py#L409) · [Completion writes](backend/app/services/vacancy_service.py#L532) |
| **Associate an enquiry and lead to an open vacancy** | Owner-only, status unchanged. Lead and enquiry must match listing, owner and tenant, remain active, avoid open disputes or terminal lead stages, and have no different vacancy association. | Updates both vacancy links and commits inside the service. No vacancy lifecycle event, new occupancy or vacancy alert in this method. This is an individual supporting action. [Association](backend/app/services/vacancy_service.py#L697) |

There is no reopen transition from **filled**, **cancelled** or **expired**, and no automatic vacancy creation when an occupancy ends. An upcoming vacancy is a dated listing offer, including when a tenant still occupies the room. **available**, **reserved** and **occupied** on a listing describe advertised state. A missing active vacancy or a passed move-out date cannot establish whether the physical room is empty.

## 4. Bulk operation safety classification

| Requested operation | Classification | Reason |
| --- | --- | --- |
| Create upcoming vacancies | **Suitable for initial bulk implementation** | Writes an independent episode and audit with no creation outbox, after the additional occupancy, publication and legacy-visibility checks in section 6. |
| Open upcoming vacancies | **Suitable with additional safeguards** | Changes advertised availability and discovery immediately. Requires date/expiry/publication and overlap policy plus bounded fan-out, notification ordering and explicit visibility review. |
| Pause open vacancies | **Suitable with additional safeguards** | Withdraws availability and enqueues cancellation. Preserve tenant and workflow records and prove that stale closure events cannot suppress a later reopening. |
| Resume paused vacancies | **Suitable with additional safeguards** | Sends a new availability cycle and may change discoverability. Apply the same guards as opening, plus pause/resume event ordering and duplicate suppression. |
| Update vacancy rent | **Suitable with additional safeguards** | Existing status and effective-date checks still apply. Open rent changes can fan out and affect matching. Review open enquiries, price visibility and deduplication before offering bulk. Archived and terminal records remain separate. |
| Update availability dates | **Suitable with additional safeguards** | Re-evaluate overlap, expiry and affected tenants. An open-date edit can create matching and saved-search work. A future advertised date does not itself release a room. |
| Cancel vacancies | **Suitable with additional safeguards** | Releases the active vacancy slot and suppresses alerts while leaving associated rental workflow untouched. Require explicit review of active applicants, history and pending alerts. Keep individual cancellation in the initial release. |
| Mark vacancies filled | **Individual operation only** | Requires tenant/lead selection and dispute checks. Creates occupancy and updates enquiries, leads and notifications. A shared bulk confirmation cannot attest to those outcomes. |

Explicit system expiry stays in the current job. Bulk termination of occupancy, bulk tenant selection and bulk dispute resolution are outside the design. Occupancy termination has no current vacancy transition to reuse.

## 5. Proposed initial landlord workflow

1. Open one active owned property. Restrict the candidate list to its selected registered rooms and display the current owner-safe eligibility reasons for excluded rooms.
2. Select 1–10 specific rooms and review the associated canonical advertisements, recorded occupancy indicators and any existing vacancy. An existing upcoming, open or paused vacancy links to the ordinary editor instead of appearing in the selection.
3. Enter one shared future-or-current availability date and monthly rent. Allow a date and/or price override on each selected row. The backend's current nonpast rule allows today; the operation still creates **Upcoming**. Omit optional expiry in this first workflow.
4. Review each room and listing, effective terms, recorded occupancy summary, any known handover date and the fact that the records remain upcoming. Raise or block the legacy first-vacancy visibility case before enabling confirmation.
5. Confirm one request. Show the returned room/listing/vacancy mappings and links to existing individual vacancy management. Update property rental-state summaries. Opening vacancies, making a listing public, registering another room or editing an advertisement all remain separate, explicit actions.

## 6. Eligibility and occupancy protections

**Confirmed behavior.** The current single create service accepts an owned existing listing, validates nonpast date/rent/optional expiry and checks for an existing active vacancy. It does not query occupancy or unresolved enquiries, leads or disputes. A room with current or future occupancy can pass those checks if it has no upcoming, open or paused vacancy. The property quick UI requires an active owned advertisement, confirmed and active room and property, an empty active vacancy slot, a usable rental-state projection and no reconciliation flag. It tests that current and future occupancy are known booleans, with no requirement for either to be false. This is UI eligibility, not a guarantee against overlapping dates. [Single create](backend/app/services/vacancy_service.py#L81) · [Quick UI predicate](frontend/src/pages/inventoryVacancyActions.ts)

**Proposed initial batch policy.** Revalidate these additional conditions for every target under the transaction locks:

- An active owned property, a non-archived confirmed room under that property, and the specified canonical listing owned by the same landlord. Reject absent, foreign, detached, provisional, retired and archived targets with appropriate owner-safe responses.
- Require **active** listing status and a latest public moderation decision of **approved** or **restored**. A listing advertised as occupied can still be suitable if a recorded occupancy supports a known handover. Eligibility does not create or refresh verification, and existing matching may later reject a restored listing. Treat an unresolved **reserved** state, or disagreement between advertised state and structured records, as individual review.
- Reject any existing **upcoming**, **open** or **paused** vacancy, including a due row whose status has not yet been updated by expiry. Do not expire, replace or overwrite it as part of creation.
- Use actual `Occupancy` rows under the listing lock. The projection defines a current occupancy by **move_in_date ≤ as-of date** and a missing move-out or **move_out_date > as-of date**. A future occupancy starts later and is still in effect over its own term. The projection treats the move-out date as the exclusive boundary. A known current occupancy may support an upcoming vacancy dated on or after its verified move-out date, with a separate approved business rule if turnover requires extra time. Reject open-ended current occupancy, contradictory or overlapping history, and any future occupancy in the first release. A future rollout can assess explicitly bounded gaps.
- Missing occupancy after a filled vacancy, an unconfirmed legacy advertised occupancy, inconsistent ownership or property membership, and archived workflow drift require reconciliation. Treat unknown facts as review needed. Ended records are retained. The absence of current or future occupancy is a statement about recorded data and does not authorize an automatic vacancy.
- Block unresolved pending or approved enquiries, nonterminal leads, or open/under-review disputes on the listing in V1 until the operator reviews the records individually. The general inventory query already computes useful signals. A completed or terminal history row alone does not block a new episode. Do not implicitly link legacy records to the new vacancy.
- Detect prior visibility under the same public predicates. An active, available, publicly moderated listing with **no vacancy history** is visible today and would become hidden once its first upcoming vacancy exists. Treat this case as ineligible pending explicit product approval of a review-and-acknowledgement policy. After approval, make the impact clear per room and record the confirmation. Do not alter publication or matching rules to preserve visibility.

No proposal here creates, terminates, shortens or backdates an occupancy. The stricter bulk policy leaves the existing individual vacancy workflow unchanged. [Rental-state intervals and reconciliation](backend/app/repositories/inventory_state.py#L41) · [Public listing query](backend/app/repositories/listing_repository.py#L46) · [Existing inventory archive blockers](backend/app/repositories/inventory_state.py#L15)


## 7. Transaction and locking design

### Existing transaction boundary

**VacancyService.create** owns its commit. It calls the workflow guard, validates the date and active vacancy, flushes the new vacancy, records its event and security audit, then commits. It has no caller-owned flag or staging entry. Its broad integrity error handling rolls back and checks whether an active vacancy now exists. The event helper also rolls the session back if event or outbox work fails. Calling the public service for multiple rooms therefore commits each room independently. The bulk advertisement service cannot be reused unchanged because its draft writer, row updates, audit inputs, receipt results and validation differ. [Creation transaction](backend/app/services/vacancy_service.py#L81) · [Audit rollback](backend/app/services/vacancy_service.py#L872) · [Draft transaction precedent](backend/app/services/listing_draft_batch_service.py#L146)

| Transaction choice | Assessment |
| --- | --- |
| One property-scoped atomic transaction | **Recommended.** The landlord confirms one set. A late eligibility violation, duplicate or audit error rolls back the whole new batch. A receipt describes one committed result. Lock duration grows with batch size and existing workflow checks. |
| Separately committed individual creations | Existing calls are easy to reuse and locks are held for one operation at a time. Partial success is unavoidable after a late failure, and a response timeout cannot reliably identify which calls created records. This would require a distinct partial-results product and recovery contract. |

### Proposed staging and lock protocol

1. Validate strict input and compute effective terms before acquiring write locks. Derive the landlord from authentication. Lock the owned property with **FOR UPDATE OF properties**. Check the owner-scoped receipt for exact replay before applying fresh inventory rules.
2. Resolve supplied targets for the owner and refuse foreign or unknown rooms or listings generically. Never acquire a lock under a different property while holding this property. Under the parent lock, lock all selected **RentableSpace** rows in ascending room ID order. Then lock all canonical **Listing** rows in ascending listing ID order, using explicit lock targets and fresh ORM snapshots. Revalidate property membership, canonical association and owner. Encapsulate this as one property-scoped orchestration. Iterating the single listing guard for a multi-room batch can take an earlier listing lock before a later room lock.
3. After all listing locks, reread active vacancy claims, latest moderation decisions, occupancy and unresolved-workflow summaries in fresh statements under intended PostgreSQL **READ COMMITTED** isolation. For V1, an active vacancy is a rejection and does not need to be updated. If a later operation needs vacancy or workflow locks, acquire them only after listing locks, deterministically within each class. Compare the reviewed rental-state token and enforce live eligibility. Validate every target before staging any writes.
4. Extract a narrow internal upcoming-vacancy writer that takes a locked, validated listing and stages the vacancy, lifecycle event and security audit in the caller's session. The individual wrapper retains current authorization, validation, exception behavior and commit. The batch wrapper owns rollback. Preserve the existing created-event behavior, including an empty vacancy-notification outbox.
5. Flush new rows in deterministic staging order, bind each response item to its submitted room/listing IDs, validate the minimal response and insert the immutable receipt in the same transaction. Commit once. A native partial-unique conflict must roll back the whole attempt before owner-scoped reclassification. Classify only known constraints and return generic temporary errors for unexpected database failures. Do not run another write while resolving an uncertain result.

**Concurrency assessment.** The current workflow guard locks property → space → listing before vacancy operations. Single create, open, update, expiry, fill and association follow that prefix. Archive/restore acquires property then the space and rechecks blockers. Moderation approval and restore use the listing guard. Ordinary listing edits and withdrawal, and moderation rejection, hiding and requests for correction, do not uniformly call the inventory guard before their listing writes. They acquire a listing row lock through the write and must be tested against the batch's locked reread of publication facts. No reverse property lock was identified in those edit bodies. The fill path can take selected lead then enquiry locks before the remaining enquiries/leads, and association also locks lead then enquiry. Contact request mutation takes the listing workflow lock before changing the request. Admin dispute resolution locks its listing, lead and report. These paths are not evidence of one global workflow-row order. Bulk upcoming creation should read blocker facts after locking rather than take workflow row locks or modify applicants. Before release, verify that every writer able to change a blocker coordinates on the listing lock, or add an expressly reviewed shared protocol. Do not assume a lock protects arbitrary manual occupancy writes. [Workflow guard](backend/app/services/inventory_workflow_guard.py#L19) · [Inventory lifecycle](backend/app/services/inventory_service.py#L618) · [Listing edit and withdrawal](backend/app/services/landlord_listing_service.py#L150) · [Moderation locking](backend/app/services/listing_moderation_service.py#L205) · [Enquiry mutation](backend/app/services/contact_request_service.py#L282) · [Lead locks](backend/app/services/lead_service.py#L426)

## 8. Idempotency and recovery design

The active-vacancy unique index implements duplicate prevention while an episode is upcoming, open or paused. It does not say which request produced a vacancy or what input was reviewed. A competing user session may have created the vacancy, and a terminal transition releases the active slot so a repeat request can create another episode. Current UI recovery rereads owner rental state or listing vacancy history and can route to an existing vacancy. It has no durable request identity and cannot prove attribution. [Unique index](backend/app/models/vacancy.py#L74) · [Current recovery](frontend/src/pages/LandlordDashboardPage.tsx#L957)

Use one stable UUID per confirmed batch and an owner-scoped persistent receipt dedicated to **create upcoming vacancies**. Calculate a versioned digest over the property, ordered target room/listing pairs, reviewed version and rental-state preconditions, and normalized effective dates and decimal rent. Keep the review order significant. Normalize dates to ISO calendar dates and prices to canonical fixed two-decimal strings. Normalize effective input before comparing equivalent retries, and advise the client to preserve the exact submitted payload. Source defaults and overrides are inputs to effective terms. There is no persistent shared template.

- **Fresh success:** write all upcoming vacancies, audits and one receipt in the same transaction. Return **201** and an immutable historical mapping for each selected room/listing. Avoid post-commit projection of live state in the acknowledgement.
- **Identical retry:** validate owner and scope and return **200** with the original IDs and **initial_status: upcoming**. Replay remains historical even if the current vacancy has opened, filled, expired or been cancelled, or inventory has since been archived and remains accessible to that owner. Do not run fresh vacancy eligibility on an authorized replay, update terms or enqueue alerts.
- **Conflicting retry:** a changed effective payload, target order, reviewed precondition or property under the same owner and UUID returns **409 request_identity_conflict**. A different landlord has an independent UUID scope. By definition a new attempt follows a deliberate fresh review and new UUID.
- **Connection loss:** either no commit occurred and exact retry can attempt a fresh batch after current checks, or the commit occurred and the receipt provides the result. Keep the first request locked in the UI while uncertain. A later 401/422 does not establish what the original attempt did. Refreshing inventory alone can help the landlord inspect what exists, with no guarantee of request attribution.
- **Concurrent attempts:** same-property locks serialize the normal case. Different UUIDs with overlapping target sets fail atomically when any target is no longer eligible. Same owner/UUID across properties requires a unique receipt constraint and a rollback before a fresh owner check. The draft batch pattern inserts the completed receipt at the end, so a cross-property loser may stage work before rolling it back. Approve a different receipt claim arrangement only if PostgreSQL contention evidence justifies it.

Preserve enough history to support replay after terminal transitions. Keep the exact request in session memory while the page remains mounted. A future owner-only receipt lookup by UUID could support cross-reload recovery without durable storage of full payloads. For an initial design that only supports POST replay, direct a reloaded user to their property vacancy history and explain that matching records do not prove batch attribution. [Existing draft receipt behavior](backend/app/services/listing_draft_batch_service.py#L257)

## 9. Matching and notification assessment

| Operation | In the vacancy transaction | After commit |
| --- | --- | --- |
| Create upcoming | Vacancy, lifecycle event and audit only. The created event is not mapped to an outbox notification. | No Ready-to-Move match execution or alert is initiated by create. Public legacy visibility can nevertheless change. |
| Open or resume | Vacancy state and listing availability update, history and audit, **vacancy_available** event. For approved, active, available listings, saved-search selection runs synchronously and enqueues eligible saved-search events and schedules in the same DB transaction. | The outbox worker rechecks state before dispatch and evaluates Ready-to-Move recipients. Separate pull matching becomes possible. Notification scheduling and provider sends happen later. |
| Pause, cancel or expire | **vacancy_closed** pending outbox alongside the state/history/audit transaction. | Worker skips queued pending WhatsApp and supersedes pending vacancy-available or vacancy-updated events. Saved-search dispatch separately checks current open/unexpired status. Previously delivered messages are historical. |
| Update rent or availability | For an **open** vacancy with a changed date or price, **vacancy_updated** plus synchronous saved-search outbox selection. Other updates, including open expiry-only edits, write no vacancy outbox. | Matching reads use current terms. Later alert processing can generate a new notification cycle for a changed event. Current candidate gates and preferences are reevaluated by relevant workers. |
| Fill | **vacancy_filled** outbox and per-enquiry updates, in addition to rental completion records. | Suppression of pending vacancy alerts and separate processing of enqueue events. No bulk fill is proposed. |

**Discovery and attribution.** Landlord and tenant Ready-to-Move reads are independent paths. They require compatible profiles, current consent and an eligible vacancy and listing, including approved moderation and open/unexpired status. Tenant discovery records match exposures. Exposure uniqueness is tenant/vacancy/date; accepted enquiry attribution has its own unique constraint. Closing or changing terms does not delete historical exposures. Enquiry creation separately requires a public listing and validates attribution ownership, listing correspondence, time and one-time use. It obtains the current open vacancy separately; the exposure check alone does not prove the exposure is for that current open vacancy. Preserve prior attribution, and treat any change in the lifetime or invalidation policy as a separate approved decision. [Matching service](backend/app/services/vacancy_matching_service.py#L78) · [Matching predicates](backend/app/repositories/vacancy_matching_repository.py#L270) · [Exposure schema](backend/app/models/vacancy_match_exposure.py#L21) · [Enquiry attribution](backend/app/services/contact_request_service.py#L83)

**Consent and delivery.** Lifecycle events use event-derived keys. Recipient notifications and saved-search digest sources have deduplication keys. These protect a retried event, while opening/resuming again or updating terms deliberately creates a new event. Saved-search matching applies alert opt-in, listing filters and vacancy rent on enqueue. Dispatch checks open/unexpired vacancy, current listing gates, opt-in and channel preferences. Vacancy-match channels default to off and require recorded prior consent. Saved-search WhatsApp has its existing default preference behavior plus saved-search opt-in and a verified, opted-in, non-opted-out WhatsApp contact. Dispatch schedules quiet hours and digests and materializes delivery records through worker processing. WhatsApp delivery later rechecks channel permission and contact consent. Ready-to-Move WhatsApp also rechecks profile and vacancy eligibility. Saved-search WhatsApp uses the existing listing and search recheck, which is different from the Ready-to-Move vacancy recheck. Provider sends occur through the notification delivery worker after separate claim and attempt commits. DB deduplication does not guarantee provider-level exactly-once delivery if a provider accepts a message before acknowledgement is persisted. [Outbox routing](backend/app/services/notification_outbox_service.py#L73) · [Saved-search selector](backend/app/services/saved_search_alert_service.py#L74) · [Worker claims](backend/app/services/notification_outbox_service.py#L234) · [Preferences and approvals](backend/app/services/notification_outbox_service.py#L1135) · [Provider send](backend/app/services/rental_interest_notification_service.py#L363) · [Delivery rechecks](backend/app/services/rental_interest_notification_service.py#L634)

**Burst and ordering risks.** Opening or updating multiple rooms can multiply saved-search events synchronously and delivery events later. The closure worker targets pending alerts by vacancy ID and does not limit suppression to publication events older than the closure. A pause followed by resume can therefore expose an ordering race if an older closure processes after later availability work. Saved-search dispatch and final delivery use differing recheck predicates. Test stale queued and already-claimed events under real worker concurrency before bulk open, resume, update or cancel. Do not add matching calculations or external calls to initial bulk creation. [Dispatch](backend/app/services/notification_outbox_service.py#L302) · [Suppression](backend/app/services/notification_outbox_service.py#L1065) · [Saved-search dispatch check](backend/app/services/notification_outbox_service.py#L521)


## 10. Proposed API contracts

### Read eligibility

Reuse **GET /api/v1/users/me/rentable-spaces** with property scope and cursor paging. Recommend an opt-in owner-only preparation projection, for example **vacancy_preparation=true**, on that existing route. Add bounded facts for each returned room: eligibility and safe reason codes, listing ID and publication gate result, occupancy summary and an earliest supported availability date where determinable, an existing active vacancy link, and a reviewed-state token. Keep the current response shape for existing callers. If the additional queries cannot stay bounded on that route, propose a separate owner-only preview for up to ten explicitly supplied room IDs. Do not send tenant IDs, private addresses or underlying blocker record IDs.

**Room versions alone are insufficient.** A vacancy create/cancel cycle, moderation change, occupancy write or workflow change need not advance the room row version. Require **expected_room_version**, explicit **listing_id**, and a stable **expected_rental_state** token. Generate the token from a versioned authenticated fingerprint of the owner/property/room/listing association, room version and archive state, publication and latest moderation marker, active and recent vacancy state or latest event marker, occupancy windows and unresolved blocker facts. Include the relevant business date or enforce appropriate expiry at validation. Do not put raw tenant data into the returned token. Recompute and compare under the same locking scope immediately before writes. Approve any key rotation and token lifetime design with the receipt. Replay recognizes the same committed request before reapplying live-state and token age checks.

### Write upcoming vacancies

Proposed **POST /api/v1/users/me/properties/{property_id}/vacancies/bulk**. Require landlord role, literal **confirmed: true**, a batch UUID, allowed shared defaults, and 1–10 targets with unique room and listing IDs. Ten is a provisional upper bound based on one-property locking and one staged vacancy/audit pair per target, with additional occupancy and workflow reads. Measure the complete query count and lock duration and reduce the limit if needed. It is independent of any plan. Reject extra fields, including tenant IDs, expiry, requested status, lead IDs and moderation values.

Example request for property 11:


```json
{
  "client_request_id": "3f2c0795-bc01-4ecc-a778-3f7597cd86ff",
  "confirmed": true,
  "defaults": {"availability_date": "2027-01-15", "monthly_rent": "3200.00"},
  "targets": [
    {
      "rentable_space_id": 72,
      "listing_id": 518,
      "expected_room_version": 3,
      "expected_rental_state": "v1-opaque-preview-token-72"
    },
    {
      "rentable_space_id": 79,
      "listing_id": 519,
      "expected_room_version": 2,
      "expected_rental_state": "v1-opaque-preview-token-79",
      "overrides": {"availability_date": "2027-02-01", "monthly_rent": "3500.00"}
    }
  ]
}
```


Example **201** persisted result. An identical **200** replay preserves the same historical mappings and changes the outcome to **replayed**, with **created_count: 0** and **replayed_count: 2**.


```json
{
  "property_id": 11,
  "client_request_id": "3f2c0795-bc01-4ecc-a778-3f7597cd86ff",
  "outcome": "created",
  "requested_count": 2,
  "created_count": 2,
  "replayed_count": 0,
  "vacancies": [
    {"rentable_space_id": 72, "listing_id": 518, "vacancy_id": 901, "initial_status": "upcoming"},
    {"rentable_space_id": 79, "listing_id": 519, "vacancy_id": 902, "initial_status": "upcoming"}
  ]
}
```


Example **409** for owned inventory conflicts. Positions are zero-based in submitted order. For an unknown or foreign property, room or listing, return a generic 404 without positions or any indication that another owner's resource exists.


```json
{
  "detail": {
    "code": "vacancy_batch_conflict",
    "issues": [
      {"code": "active_vacancy_exists", "item_indices": [0]},
      {"code": "stale_rental_state", "item_indices": [1]}
    ]
  }
}
```


Example **422** for an invalid effective value:


```json
{
  "detail": {
    "code": "invalid_vacancy_batch",
    "issues": [{"code": "invalid_monthly_rent", "item_indices": [1], "field": "monthly_rent"}]
  }
}
```


Use **401** for failed authentication, **403** for wrong role and **503** for temporary database errors. Additional 409 codes should cover archived inventory, mismatched canonical listing, overlap or unknown occupancy, unresolved workflow, legacy visibility impact and a conflicting request identity. A request-identity conflict must not reveal another payload. Use private no-store headers for results and failures. Sanitize issue details so invalid values, arbitrary field names and precise private facts are not echoed. Leave existing endpoint contracts intact.

## 11. Frontend design

- Add **Prepare upcoming vacancies** to the selected property in the existing landlord workspace. Present owner-confirmed rooms in a paginated, accessible checklist with a persistent list of selected rooms across pages. Show ineligible rooms with specific, understandable reasons and links to individual records.
- Show separate rows for **Recorded occupancy** and **Vacancy record**. Use **Currently occupied through [date]** only when the end date is known from authorized facts. When occupancy is unknown, say so. Use **No active vacancy recorded** without extrapolating physical availability.
- Reuse the date and monthly rent fields, existing property navigation, and focused management route for a returned vacancy ID. Use mobile cards and progressive disclosure for override fields, with visible inherited or overridden values and an accessible reset.
- Review the full set, dates, rents and visibility implications before one explicit confirmation. Opening or filling is a later action in the existing editor. Show blocked rooms and the exact changed rows. After a stale conflict, reload owner facts, require explicit acceptance of the current state and reconfirm the new attempt. Do not remove affected rows or silently resubmit the remainder.
- Freeze request order and values during uncertainty. Offer same-request retry and owner inventory verification. Clear preparation state on account or property change and cancel stale reads. On confirmed save/replay, show the historical created mappings and refresh property summaries and room/vacancy data. A replay may link to a record that is no longer upcoming.

## 12. Commercial compatibility

- **Managed-space capacity** belongs to the rentable-space inventory. Creating another episode for an existing listing changes neither managed space count nor advertisement limits.
- A future premium automation entitlement may gate the bulk operation through a separately approved server policy. The proposed ten-target workload bound is operational and should not become a pricing rule.
- AI may later suggest dates or rates from explicitly authorized inputs. Keep deliberate owner review, live eligibility and per-room dates and prices. Do not infer vacancy or occupancy from property address, labels or model output. Any AI invocation needs its own metering and review.
- WhatsApp can later offer an authorized entry point into the same workflow. Keep opt-in, expiry, sensitive-field privacy and human confirmation under existing channel controls. The initial batch sends no WhatsApp messages.
- Bidirectional Ready-to-Move matching currently depends on open eligible vacancies and active consenting profiles. An upcoming batch creates no matching executions or exposures. Future automation must use the existing predicates and dispatch rules.
- Successful placement billing belongs to the approved rental completion and dispute workflow, if introduced. Preparing, opening or matching a vacancy does not prove a placement. Reuse recorded independent identifiers without setting **billing_eligible** or charging in bulk preparation. [Commercial audit](commercial-architecture-audit.md) · [Completion and billing flags](backend/app/services/vacancy_service.py#L600)

## 13. Testing strategy

The following are proposed implementation tests. This increment made no runtime changes and ran no live or synthetic service tests.

| Area | Proposed evidence |
| --- | --- |
| Request and independent histories | Single and maximum batches, empty and oversized requests, duplicate room/listing IDs, shared dates and prices, explicit independent overrides, effective date/rent limits, timezone/date rollover and correct ordered mappings. Assert distinct vacancy IDs under original listings with no new rooms or advertisements. |
| Eligibility and dates | Reject each active vacancy state, a due unswept record, wrong property and mismatched listing, unknown or provisional room, archive, unpublished listing, rejected/pending moderation, unresolved enquiry or lead/dispute and every legacy reconciliation case. Exercise the first-public-legacy-vacancy visibility rule and public browse preservation on a rejected batch. |
| Occupancy | Admit a known occupied room after or exactly at the approved exclusive handover boundary. Reject a prior date, open-ended occupancy, overlapping records, any future occupancy in V1 and conflicting reservation. Ended historical occupancy alone must never lead to any implicit transition. Verify occupancies, dates, tenants and past rents remain byte-for-byte unchanged on creation, rejection and replay. |
| Privacy and freshness | Test role/owner isolation, mixed owned/foreign rows, same owner wrong property, safe error payloads, stale room version, unchanged room version with changed canonical or moderation state, active vacancy created and cancelled between preview and submit, occupancy change and unresolved workflow change. Evaluate current preview/commit date consistency. |
| Audit and transaction | Fail a later insert, event/audit write, receipt write and commit. Check no partial vacancies, audit duplication or outbox rows. Verify individual create, update, open, pause, resume, expiry, cancellation and fill remain compatible and preserve their distinct event semantics. |
| Idempotency and recovery | Retry after lost response before and after commit, exact replay after opening/expiry/fill/archive, changed UUID payload/target order, same owner across properties, different owner same UUID, overlapping attempts and unknown commit result. Verify no side effects on replay and that a previous uncertain attempt remains unresolved after a 401 or 422. |
| Matching and notifications | Assert no upcoming-create outbox, matching executions, exposure, saved-search send or provider call. Regress outbox/delivery and preference behavior against synthetic open/update/pause/resume/cancel histories, recipient and alert deduplication, old closure versus new availability, saved-search rechecks and retry without duplicate activation. Verify history and recorded exposure attribution are retained. |
| Browser and accessibility | Exercise owner-scoped paging, recorded occupancy labels and safe reasons, exact effective terms, rejection row mapping, keyboard focus, touch targets, account switching with stale reads and same-payload recovery. Verify no accidental publish, open, fill or occupancy change. |

Reuse existing [vacancy service tests](backend/tests/test_vacancy_service.py), [vacancy completion tests](backend/tests/test_vacancy_completion.py), [vacancy endpoint tests](backend/tests/test_vacancy_endpoints.py), [vacancy matching tests](backend/tests/test_vacancy_matching_service.py), [room state tests](backend/tests/test_room_rental_state.py), [inventory lifecycle tests](backend/tests/test_inventory_lifecycle.py) and [vacancy UI tests](frontend/src/components/LandlordVacancyManagementPanel.test.tsx) for regression coverage.

**Mandatory PostgreSQL rehearsal.** Begin from the verified approved disposable predecessor, prove the current inventory migration and receipt upgrade with representative synthetic data, rehearse any separately approved vacancy receipt migration and recovery snapshot, then use separate PostgreSQL sessions at the intended isolation and pool configuration. Race identical attempts, conflicting UUIDs, reversed and overlapping room sets, same-owner cross-property receipts, independent owners, simultaneous single create and native partial-index collisions, single completion and new occupancy versus batch checks, archive/restore, moderation, listing edits, and enquiry/lead/dispute writes. Capture actual SQLSTATE and constraint names, property/room/listing lock scopes, deterministic lock order, deadlock and timeout recovery, connection loss before and after commit, missing response recovery and all-or-nothing rollback of late vacancy/event/audit/receipt failures. Measure statements, lock duration, transaction duration and pool pressure for sizes 1, 5 and 10. Rehearse worker closure and notification ordering with synthetic delivery only. No SQLite or static result substitutes for PostgreSQL concurrency evidence. [Deferred environment gate](phase-c1-3a-postgresql-validation-report.md)

## 14. Required schema changes, if any

**Current audit:** no schema changes or migration files.

**Future initial write:** propose a narrow table such as **vacancy_creation_batch_receipts**. Use a landlord/UUID composite primary key, same-owner property FK, versioned digest, server timestamp and immutable bounded historical result containing ordered room, listing and vacancy ID mappings. Use no tenant IDs, contact data or raw form content. Validate cardinality and immutable write behavior with tests and use a guarded downgrade and approved retention/replay policy. Leave **listing_draft_batch_receipts** unchanged. A generic operation-receipt framework is unnecessary for the first vacancy operation and would need separate design for result types, uniqueness and security. No new field is proposed on existing occupancy or vacancy rows for the initial scope if the locked computed eligibility fingerprint proves sufficient. A persisted state epoch or overlap constraint requires separate approval if the rehearsal shows that current locking and predicates are inadequate.

## 15. Risks and unresolved architectural decisions

| Decision or risk | Release position |
| --- | --- |
| First upcoming vacancy can hide a public legacy listing | Approve explicit per-room visibility acknowledgement before including this case. Until then, block it in the proposed batch eligibility. Keep current public filtering intact. |
| Overlap and turnover | Confirm the business timezone, authoritative move-out data and whether same-day turnover is allowed. The current single service and occupancy FK/unique constraints do not enforce overlap. Do not infer a move-out date or shorten occupancy. |
| Owner-safe eligibility projection | Approve what the landlord can see about handover dates and unresolved records, token versioning and lifetime, and the fallback bounded preview if the existing property room page becomes too expensive. |
| Publication distinctions | Confirm whether to include restored publicly visible listings or require latest **approved** for V1. Public browse and Ready-to-Move/notification gates currently differ. |
| Receipt scope and retention | Approve the dedicated receipt schema, immutable history, retention, replay after archive and optional lookup for reload. An expiry cannot silently turn a replay into a new create. |
| Later bulk transitions | Require separate architecture approval for opening, pausing, resuming, repricing, date changes and cancellation. Review alerts, pending applicants, staged visibility and ordering races with real PostgreSQL concurrency first. |
| Deployment and migration readiness | The last local incident diagnosis found the configured service database was behind the inventory schema and listings browsing was restored through a read-only projection compatibility fix. This audit did not recheck that database. It does not authorize migration, stamping or deployment. Resolve the deferred rehearsal and the approved migration path before releasing inventory-dependent bulk vacancy functionality. |

## 16. Recommended C1.6d.1 implementation scope

1. Approve the V1 eligibility policy, exclusive handover rule, first-vacancy public visibility handling and safe preview data. Keep archive mutations disabled for rollout.
2. Implement only property-scoped atomic upcoming creation, with a narrow caller-owned staging primitive, existing per-vacancy audits, owner-safe conflicts and a versioned durable receipt after separate migration approval.
3. Add isolated backend coverage for eligibility, historical replay, privacy, rollback, query counts and legacy compatibility. Run the required native PostgreSQL migration and concurrency rehearsal on the approved disposable environment before deployment.
4. Review the backend contract and findings before building the bulk interface. Leave bulk opening, active repricing, notifications, tenant selection, occupancy termination, publication and commercial features for separately approved work.

C1.6d.0 ends with this report. No application code, migrations, tests or business rules were changed.

