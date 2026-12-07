# Phase C1.4c — Inventory Lifecycle Management

## 1. Executive summary

Implemented owner-scoped property and rentable-space archive and restore, a space eligibility preview, and property and portfolio summaries. Each successful transition updates the existing inventory row, advances its version and commits a security audit event with it. Property and space identity, the space key, listing links and rental history remain intact. The backend now exposes 17 inventory routes, up from 10 in C1.4b.

**Release status.** The lifecycle mutation gate defaults off. Isolated SQLite regression results are below. Enabling lifecycle writes in PostgreSQL remains subject to the mandatory database rehearsal, race tests and architectural approval. No live database was contacted.

## 2. Files created and modified

| File | C1.4c change |
| --- | --- |
| [Inventory API](backend/app/api/v1/endpoints/inventory.py) and [schemas](backend/app/schemas/inventory.py) | Four mutation routes, eligibility preview, two summary routes, strict confirmation and structured blockers |
| [Inventory service](backend/app/services/inventory_service.py) | Owner-scoped transitions, version checks, audit writes, configuration gate and summary service |
| [Inventory state repository](backend/app/repositories/inventory_state.py) | New reusable eligibility and count queries over existing inventory and rental records |
| [Inventory workflow guard](backend/app/services/inventory_workflow_guard.py) | New shared ordering for property, space and listing locks and relationship rechecks |
| [Listing service](backend/app/services/landlord_listing_service.py) and [moderation](backend/app/services/listing_moderation_service.py) | Guard landlord submission and availability updates, and admin approval and publication restoration |
| [Vacancies](backend/app/services/vacancy_service.py), [enquiries](backend/app/services/contact_request_service.py), [leads](backend/app/services/lead_service.py) and [reports](backend/app/services/report_service.py) | Guard rental writes before workflow row locks and release locks for stale expiry candidates |
| [Settings](backend/app/core/config.py) and [HTTP application](backend/app/main.py) | Default-off setting and CORS support for the existing If-Match/ETag contract |
| [Lifecycle tests](backend/tests/test_inventory_lifecycle.py) | New SQLite fixtures and API, workflow, summary, integrity and rollback coverage |
| [C1.4c report](phase-c1-4c-inventory-lifecycle-report.md) | Implementation evidence and PostgreSQL acceptance criteria |

The branch remains **feature/listing-api** at **3b0fb14**. The offline Alembic graph has one head, **20261207_01**, with parent **20261203_04** and 49 reachable revisions. SHA-256 comparison verified 37 unrelated pre-existing modified or untracked files, including the frontend work, inventory migration, backfill utility and earlier reports.

## 3. Archival and restoration rules

| Space archive blocker | Condition and action |
| --- | --- |
| **active_listing**, **pending_listing** | Canonical listing is active or pending. Resolve moderation or withdraw the listing through the existing workflow. |
| **upcoming_vacancy**, **open_vacancy**, **paused_vacancy** | An active vacancy exists. Resolve it in vacancy management. |
| **ongoing_occupancy**, **future_occupancy** | The move-in date is on/before the service date or after it, respectively, and the move-out date is absent or later than that date. Resolve the occupancy before archiving. Move-out is exclusive for current occupancy. |
| **unresolved_enquiry** | A pending or approved enquiry remains. Resolve it in the rental workflow. |
| **unresolved_lead** | A lead has a stage other than RENTED or UNSUCCESSFUL. Resolve the lead in the existing workflow. |
| **unresolved_dispute** | A lead has an open dispute or an associated lead-target report is open or under review. Resolve the dispute. |
| **reconciliation_required** | Membership is provisional or inconsistent, the ownership or canonical legacy link is inconsistent, a filled vacancy lacks its occupancy, or legacy taken/reserved/occupied state lacks a matching current or future occupancy. Review the records before retrying. |

Space blockers are returned together in a stable order. Property archive requires every child to be archived and fails with **active_child_spaces** when a child is active. It also fails with **property_integrity_issue** for inconsistent child data, including archived children with live blockers or a foreign-owned child under the property. Reconciliation can be required even when no active workflow is apparent.

Restoring a property affects only the property. Restoring a space requires its confirmed parent to be active, otherwise it returns **archived_parent** or **reconciliation_required**. Archive actor and timestamp are paired and cleared on restore. The audit events preserve both transitions. Restoration leaves listing publication, vacancies, occupancies, matching notifications and billing eligibility in their existing states.

## 4. Mutation and locking protocol

Before this phase, vacancy actions locked the vacancy first and completion later changed the listing, enquiries and leads and inserted an occupancy. Lead and dispute actions began with the lead lock and then, for dispute resolution, a report lock. Enquiry creation checked listing availability before inserting an enquiry, lead and outbox entries. Listing submission, moderation and availability updates started with listing reads. The C1.4b inventory creation and explicit link paths already established property-first ordering.

For linked rental writes, the new guard observes the committed link, then locks **Property → RentableSpace → Listing → existing workflow rows**. A provisional space has no property to lock. Legacy unlinked writes lock the listing and continue through the existing rules. Once locked, the guard rereads the owner, link and parent. A changed relationship causes rollback and a retryable domain error rather than trying to acquire a new root after the listing lock. The guard also checks archive state before starting new rental work. Property archive takes the property lock before checking children. Space archive takes the parent and space locks before running the blocker query. This separates the blocker read from lock acquisition so PostgreSQL READ COMMITTED sees writers that committed while the archive request waited.

| Mutation path | Current ordering and scope |
| --- | --- |
| Manual listing creation and explicit link | A selected space or explicit association uses the existing property and space locks before a listing insert or conditional link update. Legacy and assistant draft creation still create unlinked listings. |
| Publication and availability | Landlord submit and availability changes and moderator approval and restore enter the guard before state checks. Remaining listing edits, photo changes, withdrawal and moderation removal preserve or reduce blockers and acquire no inventory lock after a listing write. |
| Vacancy and occupancy | Create enters the guard before validating or inserting a vacancy. Update, open, pause, resume, cancellation, expiry, completion and lead association enter before the vacancy lock. Completion retains its existing workflow order and owns the occupancy insert. No independent production occupancy edit path was found. |
| Enquiries and leads | Enquiry creation enters the guard before checking public eligibility or adding an enquiry, lead or notification. Status actions retain existing actor checks and reread the pending state after the guard. No enquiry reopening operation exists. Landlord lead changes enter before locking the lead. |
| Disputes | Lead-target report submission enters before locking the tenant's lead. Admin lead dispute resolution and dismissal lock inventory before the lead and report. Report-only transitions that reduce the blocker acquire no inventory lock after a report lock. A new lead dispute against archived inventory returns a workflow state conflict. |
| Workers and backfill | Vacancy expiry can clear existing blockers and releases locks on a stale candidate before continuing to another property. Matching and notification workers do not create the rental blocker records. The dormant legacy backfill takes the listing lock and inserts a fresh provisional space. It never waits on an existing space after locking a listing. |

SQLite reserves a write transaction with BEGIN IMMEDIATE for the participating operations when lifecycle is enabled. PostgreSQL requires READ COMMITTED for lifecycle writes and uses row locks. Workflow archive protections remain active even if lifecycle mutations are later disabled.

## 5. API contracts

All paths below are relative to **/api/v1/users/me** and use landlord authentication.

| Method | Path | Successful response |
| --- | --- | --- |
| POST | /properties/{property_id}/archive | 200, existing property projection |
| POST | /properties/{property_id}/restore | 200, existing property projection |
| POST | /rentable-spaces/{rentable_space_id}/archive | 200, existing rentable-space projection |
| POST | /rentable-spaces/{rentable_space_id}/restore | 200, existing rentable-space projection |
| GET | /rentable-spaces/{rentable_space_id}/archive-eligibility | 200, **eligible** and an ordered **blockers** array |
| GET | /inventory/summary | 200, owner portfolio counts |
| GET | /properties/{property_id}/summary | 200, owned property and its space counts |

A mutation request sends **If-Match: "3"** and **{"confirmed":true}**. A successful response includes **ETag: "4"**, **row_version: 4** and **archived_at** with the resulting timestamp or null. Reads and successful lifecycle responses use **Cache-Control: private, no-store**. Preview is advisory. The mutation repeats eligibility checks after acquiring locks.

An example blocked response is HTTP 409.

~~~json
{
  "detail": {
    "code": "inventory_lifecycle_conflict",
    "blockers": [
      {
        "code": "open_vacancy",
        "message": "Resolve the open vacancy before archiving."
      }
    ]
  }
}
~~~

| Status | Meaning |
| --- | --- |
| 401 / 403 | Missing or invalid credentials, or a user without landlord access |
| 404 | Unknown resource or resource owned by another landlord |
| 409 | Blockers or impossible transition, including **already_archived** and **already_active** with a current version |
| 412 | Stale If-Match, including a repeated request using the old version |
| 422 / 428 | Invalid confirmation or version syntax, or missing If-Match, respectively |
| 503 | Lifecycle writes are disabled or the database is unavailable for the operation |

## 6. Inventory summary definitions

| Fields | Counting rule |
| --- | --- |
| **active_properties**, **archived_properties** | Owner-scoped property rows by archive timestamp. In the per-property response these counts describe only the selected property. |
| **total_spaces**, **active_managed_spaces**, **archived_spaces** | Unique owner-scoped space rows across their lifecycle. Active managed includes nonarchived provisional spaces. |
| **provisional_spaces** | A space has no confirmed property. It appears in the portfolio until explicitly assigned. |
| **linked_spaces**, **unlinked_spaces** | Presence or absence of a canonical listing association. Unmapped legacy adverts before backfill are outside the space counts. |
| **spaces_with_open_vacancies**, **spaces_with_upcoming_vacancies**, **spaces_with_paused_vacancies** | At least one corresponding canonical-listing vacancy. Historical cancelled, expired and filled vacancies do not count as active. |
| **spaces_with_current_occupancies** | At least one in-effect occupancy by its dates. |
| **spaces_without_active_vacancy** | No upcoming, open or paused vacancy, including spaces without a canonical listing. Occupancy is determined independently. |
| **spaces_requiring_reconciliation** | At least one legacy consistency flag or an archived space with a substantive workflow blocker. |

Counts use correlated existence checks and aggregate once per unique space, with no per-space application queries or tenant data in the response. Vacancy, occupancy, archive, link and reconciliation categories can overlap. Sum only intentionally partitioned categories, such as active plus archived or linked plus unlinked. A property response sets **property_id** to the selected property. The portfolio uses null.

## 7. Security and transaction protections

The API derives the landlord from authenticated credentials. Inventory and aggregates scope their queries to that landlord. Existing composite ownership constraints and one-to-one listing association remain the database integrity baseline. The request needs a boolean true confirmation and a single quoted positive version. An ORM version check also protects the persisted transition. The same transaction writes archive metadata and an append-only security audit event, with no private property address, evidence, tenant details or free-text reason in the event or blocker response. Public listing projections remain unchanged.

The **INVENTORY_LIFECYCLE_ENABLED** setting defaults to false. Read access and blockers remain available with the flag off. Enabling it should follow approval after PostgreSQL rehearsal. Additional write paths must participate in the same lock protocol. Older application or worker code must be drained before enabling the feature.

## 8. Test results

| Check | Result |
| --- | --- |
| Isolated database verification | SQLite in memory with no hostname or database file, verified with PRAGMA database_list. Test-created database engines were limited to local SQLite in memory or under the OS temporary directory. The runner skipped repository dotenv files and blocked non-loopback socket connections. |
| Focused lifecycle, core inventory and listing/vacancy integration suites | **73 passed**, 18.42 seconds, exit 0 |
| Complete backend regression suite | **923 passed, 19 subtests passed**, 7 existing deprecation warnings, 83.74 seconds, exit 0 |
| Offline PostgreSQL SQL compilation | Compiled the guard’s actual property, space and listing lock statements in order and the correlated summary query using the PostgreSQL dialect without a database connection. |
| Offline repository checks | One Alembic head, expected predecessor, 49 revisions, unrelated file hashes preserved, and git diff --check passed. |

## 9. Historical data preservation evidence

The round-trip test captures full rows before and after archive and restore for the listing, photo, filled vacancy, vacancy event, ended occupancy, enquiry, enquiry history, lead, lead history, resolved dispute report, matching exposure, moderation and trust verification. The snapshots include original identifiers, rent, status, links and lead billing eligibility. The notification outbox is included in the equality check. The inventory response verifies preservation of the property, space, physical key and canonical listing IDs. A forced failure after flush verifies that archive metadata and the security audit roll back together for archive and restore.

## 10. Outstanding PostgreSQL validation

Use the disposable environment and recovery protocol in the [C1.3a PostgreSQL validation report](phase-c1-3a-postgresql-validation-report.md). Run each competing order with separate database sessions, barriers and bounded lock timeouts. Inspect held locks, commit order, outcomes, invariant queries and the audit count.

| Mandatory race | Required outcome |
| --- | --- |
| Space archive vs landlord submission, moderator approval and moderator restore | A winning writer creates the expected blocker. A winning archive prevents publication work. |
| Space archive vs vacancy creation, opening, resume, pause and expiry | Archive sees committed active state after waiting, and later blocker-producing actions reject archived inventory. An expiry worker releases a stale candidate's locks before processing another property. |
| Space archive vs vacancy fill and occupancy creation | Occupancy insert, vacancy/history/enquiry/lead updates and outbox commit or roll back together. Archive sees active vacancy or occupancy and cannot leave both archived inventory and an ongoing/future occupancy. |
| Space archive vs enquiry creation, approval and cancellation | New enquiries and leads serialize with archive. Rechecks use committed status and avoid recovering a cancelled enquiry with an approval. Public conflicts disclose no archive state. |
| Space archive vs landlord and admin lead transitions, dispute creation, resolution and dismissal | Archived inventory cannot gain a new lead/dispute blocker. A committed blocker is visible to a waiting archive. Report-only closure and lead/report updates have no lock cycle. |
| Property archive vs child creation, provisional confirmation and space restore | A committed live child blocks property archive. A winning archive rejects later attempts to create, confirm or restore into it. |
| Space archive vs explicit listing link, selected-space listing creation and approved isolated backfill | Links cannot land on archived targets. Verify the linked/unlinked snapshot recheck and retry path, legacy backfill atomicity and independence of two rooms on the same property. |
| Duplicate requests, stale versions, lock timeout/deadlock, worker interruption and recovery | One transition and one audit per winning version. Assert rollback, connection reuse, a bounded operator/client retry after refresh and no partial side effects. Confirm the gate rejects unsupported transaction isolation. |

Rehearse the predecessor upgrade and native FK, uniqueness and relevant constraints, then record representative PostgreSQL summary and blocker query plans. The SQLite evidence here establishes functional behavior only. The release gate stays off pending PostgreSQL results and review.

## 11. Known risks and architecture decisions

- The property-wide lock serializes linked writes across sibling spaces. Measure lock duration and contention using representative room counts and concurrent rental traffic.
- Conservative rules can require operator review for an old occupied or reserved advert, an open-ended occupancy, a missing occupancy record or a legacy approved enquiry with no applicable completion flow. C1.4c does not create a reconciliation mutation.
- A tenant can receive a workflow conflict when attempting a new dispute on an archived space. Review the operator escalation path before release so landlords cannot use archiving to strand legitimate post-rental disputes.
- The eligibility preview is an additional owner-scoped GET to support a confirmation screen. Eligibility can change before submission. The mutation response is authoritative.
- The locking invariant relies on participating application versions and workers. Raw writers must follow the protocol too. Database locking, recovery and application cutover are still pre-deployment acceptance items.

## 12. Recommended C1.5 frontend scope

Add property and portfolio inventory views, room-level state badges and a provisional review queue. Reuse the existing listing and vacancy management views to link to blocker resolution. Offer space eligibility previews and confirmation dialogs that submit the latest ETag, display structured 409 blockers, and reload on 412. Show archive and restore as explicit actions, including the parent-first restore requirement. Use summary fields as inventory counts and show current occupancy independently of vacancy state. Keep lifecycle actions unavailable until the approved gate is enabled. C1.5 work awaits architectural review.

