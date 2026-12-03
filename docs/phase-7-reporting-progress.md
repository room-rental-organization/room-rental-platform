# Phase 7: Reporting progress

## Scope

This document tracks the reporting portion of Phase 7, separately from listing
moderation. Tenants can report a public listing, a landlord through a public
listing, or a user account. A tenant can view their own reports and current
statuses. Administrators can review the report queue, assign an open report to
themselves, read its history, change priority, escalate, and resolve or dismiss
it after it is under review. Closure requires a reason.

Reports are submitted with a category and details. Categories include
suspicious payment requests and other policy violations. Reporting a user account
requires that account's user ID. Reporting a landlord requires a public
listing ID so the reported landlord is resolved from the listing.

## Workflow

| Current status | Action | New status |
|---|---|---|
| `open`, unassigned | An administrator assigns the report to themself. | `under_review` |
| `under_review` | An administrator resolves the report. | `resolved` |
| `under_review` | An administrator dismisses the report. | `dismissed` |

Submission, assignment, resolution, and dismissal are recorded in the
append-only `report_history` table. Priority changes and escalation are also
audited. Assignment, escalation, and closure timestamps and the report closure
reason are stored on the report. An administrator may resolve or dismiss any
report that is under review; the assigned administrator is not required to
perform the final action.

The report categories also include misleading prices, incorrect availability,
unauthorized property advertising, harassment, and fake accounts. Tenant and
landlord accounts may submit reports. A per-account daily limit and duplicate
target/category check reduce abuse. Administrators can add internal notes to
the audited history while a report is under review; report history is
admin-only.

Reports currently accept text details; there is no report-specific file
evidence upload or retention workflow. Verification document storage remains
separate and is not exposed as report evidence.

## Lead disputes

Report and lead-dispute statuses are independent. Resolving or dismissing a
report records its closure and reason but leaves the associated lead's dispute
open. The admin lead-dispute queue is keyed by the lead's dispute state, not by
an active report status, so an administrator can still explicitly resolve or
dismiss a lead after its report has been closed. Lead decisions have their own
append-only `lead_dispute_history` records containing the administrator,
reason, action, and timestamp. Conversion-stage changes remain in
`lead_stage_history`.

The explicit lead decision closes a related report only if that report is
still open or under review. It does not silently reopen or rewrite a report
that was already closed. Rental completion must continue through the vacancy
completion workflow so occupancy, enquiry closure, vacancy status, and rented
lead state are updated together.

## Moderation and account restrictions

Administrators can request corrections on pending or active listings, hide
active listings, and restore removed listings. Each decision appends a
`listing_moderation` record with administrator, reason, and timestamp. A
restored listing requires current landlord/property authorization verification.
Account restrictions and restorations use explicit admin-only endpoints,
require a reason, prevent self-restriction and admin-account restriction, and
write `account_moderation_history`. Restricted accounts are denied
authentication-dependent requests until restored.

## API routes

| Method | Path | Purpose |
|---|---|---|
| `POST` | `/api/v1/reports` | Submit a report as a tenant. |
| `GET` | `/api/v1/users/me/reports` | List reports submitted by the signed-in tenant. |
| `GET` | `/api/v1/admin/reports` | List the admin queue; optional `status` filter. |
| `GET` | `/api/v1/admin/reports/{report_id}/history` | Read a report's audit history. |
| `POST` | `/api/v1/admin/reports/{report_id}/assign` | Assign an open report to the signed-in admin. |
| `PATCH` | `/api/v1/admin/reports/{report_id}/priority` | Change priority with an audit reason. |
| `POST` | `/api/v1/admin/reports/{report_id}/escalate` | Escalate an active report to urgent priority. |
| `POST` | `/api/v1/admin/reports/{report_id}/resolve` | Resolve a report under review with a closure reason. |
| `POST` | `/api/v1/admin/reports/{report_id}/dismiss` | Dismiss a report under review with a closure reason. |
| `POST` | `/api/v1/admin/reports/{report_id}/notes` | Add an internal note while a report is under review. |
| `GET` | `/api/v1/admin/lead-disputes` | List open lead disputes, including those with closed reports. |
| `PATCH` | `/api/v1/admin/leads/{lead_id}/stage` | Explicitly resolve an open lead dispute and record the selected stage. |
| `POST` | `/api/v1/admin/leads/{lead_id}/dismiss-dispute` | Explicitly dismiss an open lead dispute. |
| `POST` | `/api/v1/admin/listings/{listing_id}/request-corrections` | Return pending or active listings for correction. |
| `POST` | `/api/v1/admin/listings/{listing_id}/hide` | Hide an active listing. |
| `POST` | `/api/v1/admin/listings/{listing_id}/restore` | Restore a removed listing after verification. |
| `POST` | `/api/v1/admin/users/{user_id}/restrict` | Restrict a non-admin account with an audited reason. |
| `POST` | `/api/v1/admin/users/{user_id}/restore` | Restore a restricted account with an audited reason. |

## Frontend

- Tenant dashboard links to report submission and status.
- A signed-in tenant can start a listing report from a listing's detail page;
  the form is prefilled with that listing ID.
- The tenant report page also accepts landlord and user-account reports.
- The admin listing-moderation page links to the report queue.
- The report queue supports status filtering, self-assignment, history viewing,
  internal notes, prioritization, escalation, and reason-required resolution or
  dismissal. It clarifies that report closure does not resolve a lead dispute.
- The lead-dispute queue shows report and dispute histories separately and
  remains actionable when the associated report is already closed.
- The listing moderation workspace supports removed-listing restoration and
  correction requests.

## Database migration

Migration `20261202_03` adds report priority and lifecycle timestamps, closure
reasons, new report categories and audit actions, the lead dispute audit table,
and account moderation state/history. It expands the target constraint so a
landlord report can reference both a listing and its derived landlord account.
It preserves existing report rows and backfills assignment/closure timestamps
from report history. Report-evidence uploads are not introduced because there
is no report-specific evidence storage workflow.

After approval, migration `20261030_05` was applied to the configured
database. The database is at revision `20261030_05`; the expected report and
history columns and target check constraint were verified. No report or
history records were inserted during migration.

## Verification

- Targeted backend tests pass for reporting, lead disputes, listing
  moderation, account moderation, and their admin endpoints.
- The frontend TypeScript check and production build pass.
- The frontend test suite passes.
- `python -m alembic heads` reports `20261202_03` as the sole head. Offline SQL
  for the new migration rendered successfully from parent `20261202_02`.
- The applied schema was inspected, and both `report` and `report_history`
  contain one and three rows, respectively. Migration `20261030_06` did not
  modify either reporting table.

The interactive workflow has not yet been exercised in a browser using
authenticated tenant and admin accounts.
