# Phase 10 Lead Conversion Management

## Scope

Leads are created from the existing contact-request workflow. A lead points to
one contact request, tenant, listing, and listing landlord; it does not replace
contact requests, conversations, messages, rental interests, or the waitlist.
Lead creation and initial history are committed with the existing
contact-request/conversation transaction.

Migration `20261124_23` follows `20261124_22`. It creates `leads` and
`lead_stage_history`, adds lead as a report target, and backfills one `NEW` lead
with its initial history entry for each existing contact request.

Migration `20261124_25` follows `20261124_24`. It restores `DISPUTED` leads to
their last conversion stage, adds a separate dispute status, synchronizes that
status from existing reports, and adds a partial unique index limiting each
lead to one active dispute report. It stops safely if duplicate active reports
or legacy disputed leads without recoverable history are found.

## API routes

All routes are under `/api/v1`.

| Method | Path | Access | Purpose |
|---|---|---|---|
| `GET` | `/users/me/leads` | Landlord | List leads for the landlord's listings. |
| `GET` | `/users/me/leads/summary` | Landlord | Return stage totals and closed-lead conversion rate. |
| `GET` | `/users/me/leads/{lead_id}` | Landlord | Retrieve an owned lead and complete stage history. |
| `PATCH` | `/users/me/leads/{lead_id}/stage` | Landlord | Advance an active lead through ordinary stages. |
| `POST` | `/users/me/leads/{lead_id}/rental` | Landlord | Record the successful rental outcome. |
| `POST` | `/users/me/leads/{lead_id}/unsuccessful` | Landlord | Record an unsuccessful outcome and required reason. |
| `GET` | `/users/me/lead-enquiries` | Tenant | List leads derived from the tenant's enquiries. |
| `GET` | `/users/me/lead-enquiries/{lead_id}` | Tenant | Read a tenant-safe lead record and history. |
| `GET` | `/admin/leads` | Admin | List or filter leads for investigation. |
| `GET` | `/admin/leads/{lead_id}` | Admin | Retrieve a lead and complete stage history. |
| `GET` | `/admin/lead-disputes` | Admin | List active disputes with parties, listing, report details, and both histories. |
| `PATCH` | `/admin/leads/{lead_id}/stage` | Admin | Resolve a disputed lead to a non-disputed conversion stage. |
| `POST` | `/admin/leads/{lead_id}/dismiss-dispute` | Admin | Dismiss a dispute while preserving the conversion stage. |
| `POST` | `/reports` | Tenant or landlord | Report an inaccurate lead using `target: "lead"` and its `lead_id`. |

The existing report queue/history routes remain the workflow for investigating
reports. Closing a lead report synchronizes the lead's dispute status.
Resolution and dismissal require a reason and preserve report investigation
history; a lead conversion-stage history entry is written only if its stage
actually changes.

## Stage and history rules

Conversion stages are `NEW`, `CONTACTED`, `VIEWING_SCHEDULED`,
`VIEWING_COMPLETED`, `INTERESTED`, `RENTED`, and `UNSUCCESSFUL`. Dispute status
is separate: `none`, `open`, `resolved`, or `dismissed`. Opening a dispute does
not overwrite the conversion stage or append a conversion-stage history row.

- `NEW` can advance to `CONTACTED`; either active stage can be marked
  `UNSUCCESSFUL`.
- `CONTACTED` can advance to `VIEWING_SCHEDULED` or `INTERESTED`.
- `VIEWING_SCHEDULED` can advance to `VIEWING_COMPLETED`.
- `VIEWING_COMPLETED` can advance to `INTERESTED`.
- `INTERESTED` can advance to `RENTED`.
- A tenant may dispute a lead at any stage by submitting an
  `inaccurate_info` report. A lead can have only one open dispute at a time.
- Landlord stage updates are paused while a dispute is open. Admins may resolve
  an open dispute to any valid conversion stage or dismiss it without
  changing the conversion stage.
- `RENTED` and `UNSUCCESSFUL` are terminal outside of the dispute flow.
- Each conversion transition appends a history row with the prior/new stage,
  actor, timestamp, and optional note; conversion updates and history are
  committed together. Existing legacy `DISPUTED` history entries are retained.

The conversion rate is rented leads divided by closed leads (`RENTED` plus
`UNSUCCESSFUL`); open and disputed leads are not included in its denominator.

## Ownership and privacy safeguards

- Database reads are scoped by the authenticated landlord or tenant ID. A lead
  outside the caller's ownership scope is returned as not found.
- - Admin-only investigation and dispute routes use the existing role
  dependency.
- Tenant lead responses omit landlord IDs, tenant IDs, internal notes, actor
  IDs, and unsuccessful reasons. Landlord-only notes remain in history and are
  visible to landlords and admins.
- Lead responses do not expose phone numbers. Messaging continues through the
  existing platform conversation APIs; the lead API does not provide direct
  contact details.
- A lead is not a rental-interest/waitlist record, and lead stage changes do
  not alter the existing rental-interest priority or payment flows.

## Duplicate and billing safeguards

`leads.contact_request_id` has a unique database constraint. The repository's
`ensure_for_contact_request` operation returns the existing lead on retries;
the database constraint and savepoint handle concurrent duplicate deliveries.
Repeated deliveries for the same contact request cannot create extra leads;
separate contact requests remain separate leads.

The contact-request workflow now allows only one `pending` request per tenant
and listing. A repeated submission while that request is pending returns
`409 Conflict`; a later enquiry after approval, rejection, or cancellation is
kept as a separate contact request and lead. A partial unique index enforces
this rule under concurrent submissions. Migration `20261124_24` stops before
creating the index if existing pending duplicates need manual resolution; it
does not silently alter or discard those requests.

`lead_id` is the stable lead identifier. `billing_eligible` is a distinct,
false-by-default field and is never inferred from the stage. This phase creates
no billing events, payment transactions, or charges.
An open dispute clears `billing_eligible`, and a database check constraint
prevents an open dispute from being marked eligible. No billing is activated.

The migration downgrade refuses to proceed while lead-targeted reports still
exist, rather than silently discarding their target relationship.

## Verification

Focused tests cover contact-request integration, migration backfill and
downgrade, idempotent lead creation, stage transitions/history, outcomes,
ownership/privacy, dispute submission and duplicate prevention, report closure,
resolution/dismissal, billing eligibility, and API role enforcement.

## Frontend integration

The landlord workspace includes a **Leads & rentals** view backed by the
landlord-scoped list, summary, detail, stage-update, and outcome APIs. The
tenant dashboard lists only their enquiry leads, exposes tenant-safe stage and
listing information, and links inaccurate records to the existing report
workflow. The admin dispute queue shows lead/report information and both
histories, and supports reasoned resolve/dismiss actions. Conversations
continue through the existing platform messaging route.

The frontend production build (`npm run build`) passes. The full backend suite
currently reports 459 passed and one failure in the WhatsApp inbound webhook
test: it expects two `send_text` calls but observes one. All lead, report, and
migration tests pass. No database migration has been applied to a configured
database. Viewing dates, follow-up scheduling, and independent rental
verification remain out of scope.

## Vacancy completion integration

`POST /users/me/vacancies/{vacancy_id}/fill` records the selected tenant's
occupancy and marks the vacancy filled in one database transaction. It closes
the vacancy's pending and approved enquiries with closure reasons and history,
marks the selected lead `RENTED`, and resolves other linked active leads as
`UNSUCCESSFUL`. The landlord leads view requests the move-in date and explicit
open-vacancy selection before submitting this workflow.

New enquiries submitted while a vacancy is open are linked to that vacancy.
Existing leads and enquiries are not backfilled to a vacancy by inference. A
landlord can explicitly select a lead during completion; otherwise unlinked
active enquiries remain unchanged and the response reports their count for
individual review. The legacy lead rental endpoint refuses to mark a lead
`RENTED` while it is vacancy-linked or while its listing has an active
vacancy, so it cannot leave an associated open vacancy behind.
