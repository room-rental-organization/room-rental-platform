# Phase C1.6d.1 — Atomic Bulk Upcoming Vacancy Backend

## 1. Executive summary

Implementation stopped during the required writer-lock review in section 8 of the specification. General admin report actions can change the status of a lead-linked rental dispute without acquiring the listing lock. A bulk transaction holding the proposed property, room and listing locks therefore cannot serialize its dispute read with those actions. This is a source-level finding. PostgreSQL interleavings remain untested.

## 2. Files created and modified

This report is the only new file. The existing vacancy, inventory, listing and report code, prior migrations, and frontend are unchanged. Legacy listing reads still defer the inventory link column where they did before. [Legacy-compatible listing reads](backend/app/repositories/listing_repository.py)

## 3. Eligibility and occupancy rules

The approved V1 policy is pending implementation. Require an owned active property, an active confirmed room, its owned canonical active listing, and latest approved moderation. Block active vacancies including due unswept claims, unresolved workflows or reconciliation, reserved or contradictory advertised state, and public legacy listings whose first upcoming vacancy would hide them.

Use actual occupancy intervals and filled-vacancy evidence. Reject overlaps, contradictions, future occupancy, missing required evidence and current occupancy with no move-out. Allow a confirmed date on or after a recorded exclusive move-out when the remaining checks pass. Missing occupancy records alone establish no physical vacancy. The existing owner-state query provides useful summaries but does not prove interval consistency. [Inventory state query](backend/app/repositories/inventory_state.py#L41) · [Public-listing predicates](backend/app/repositories/listing_repository.py#L50)

## 4. Business timezone and date handling

The current individual vacancy validator defaults to the process-local calendar date and accepts an explicit reference date. The existing owner room projection also uses the process-local date. The planned bulk flow must capture one Africa/Johannesburg business date per operation for preview, validation and fingerprinting. Keep individual date behavior and the existing unflagged owner projection as they are. [Individual date validation](backend/app/services/vacancy_service.py#L834) · [Owner pagination](backend/app/services/inventory_service.py#L406)

## 5. Preview API and query performance

The existing GET /api/v1/users/me/rentable-spaces endpoint pages room IDs and projects rental state for those IDs. The planned opt-in projection must return only owner-safe room and listing facts, eligibility reasons, the publication gate, authorized active vacancy reference, occupancy indicators, earliest supported date, legacy visibility impact and an authenticated token. Preparation eligibility is advisory and proposed dates require their own check. Query counts and timings for 1, 5 and 10 targets remain pending. If page-scoped reads cannot be bounded, return to review with a separate preview for at most ten explicit rooms. [Owner endpoint](backend/app/api/v1/endpoints/inventory.py#L222) · [Page-scoped state projection](backend/app/services/inventory_service.py#L406)

## 6. Rental-state token design and security

The app has validated server-side signing configuration through JWT_SECRET_KEY. The code requires at least 32 bytes. No preview signer was added. Review a domain-separated application key derived from validated server configuration before issue and verification are implemented. The token should authenticate scope, fingerprint version, effective business date, a lifetime of at most 30 minutes, and a digest of relevant state. Keep raw rental records outside the token. Define rotation to invalidate outstanding previews if only the current key is accepted. Committed exact replay must remain independent of preview-key rotation and token expiry. [Existing signing configuration](backend/app/core/security.py#L14)

## 7. Receipt schema and migration

A static scan of all 50 Alembic revisions found one head, 20261207_02, and no duplicate revision IDs or missing parents. The planned successor would add vacancy_creation_batch_receipts with a unique landlord and request UUID, a same-owner property foreign key, a versioned 32-byte digest, a timestamp, and immutable bounded ordered mappings. The existing listing draft batch receipt migration is unchanged. The new migration needs a guarded downgrade that refuses to drop populated history. Retain receipts without automatic deletion, and require owner-only authorization for any future lookup or recovery endpoint. [Existing receipt migration](backend/migrations/versions/20261207_02_listing_draft_batch_receipts.py)

## 8. Bulk API contracts

The planned owner-only POST /api/v1/users/me/properties/{property_id}/vacancies/bulk accepts explicit confirmation, a stable UUID, shared dates and rents, and one to ten unique room and listing targets with reviewed preconditions and optional per-target overrides. New commits return 201 and historical replays return 200 with private, no-store headers and ordered vacancy mappings. The error contract includes 401, 403, generic 404, structured authorized 409 conflicts, 422 and 503. Foreign resources and raw tokens must stay out of error details. No route or schema was added.

## 9. Transaction and locking design

The planned transaction locks the owned property, selected rooms in ascending ID order, and selected listings in ascending ID order. Existing single vacancy mutations use the inventory workflow guard. Enquiry mutation, landlord lead mutation, lead-report submission and dedicated lead dispute resolution also use that guard. It acquires property, room and listing locks before workflow-row locks. [Workflow guard](backend/app/services/inventory_workflow_guard.py#L19) · [Enquiry mutation](backend/app/services/contact_request_service.py#L282) · [Lead dispute mutation](backend/app/services/lead_service.py#L270) · [Lead-report submission](backend/app/services/report_service.py#L76)

The general admin resolve and dismiss routes call ReportService._close_report. It locks only the Report row, then changes its status from under_review to resolved or dismissed and commits. The generic assignment route similarly changes open to under_review with only the report lock. These routes accept lead-linked reports. The inventory query counts a report joined through Lead as an unresolved dispute while its status is open or under_review. Closure changes this independent report predicate. Assignment changes the underlying report status while preserving the boolean predicate. A separate open Lead.dispute_status can still block the room after the report closes. That second predicate does not make the report write participate in listing-level locking. [Admin report routes](backend/app/api/v1/endpoints/reporting.py#L169) · [Report assignment](backend/app/services/report_service.py#L190) · [Report closure](backend/app/services/report_service.py#L304) · [Report row lock](backend/app/repositories/report_repository.py#L75) · [Dispute predicate](backend/app/repositories/inventory_state.py#L62)

Review candidate for the existing report workflow. Resolve the report-to-lead-to-listing association without taking the report write lock, acquire the shared listing workflow guard with the reviewed archive policy, then lock and reread the report before applying the decision. Review preservation of existing admin authorization and remediation for archived inventory. Reuse the existing property → room → listing → workflow order so the generic admin path cannot acquire the report lock first and wait on a listing held by the dedicated lead-dispute path.

Moderation approval and restore use the guard. Rejection, hiding and correction insert a moderation decision and write the listing status in the same transaction. Their listing update coordinates through the listing row itself. Their transaction order and behavior under contention belong in the PostgreSQL rehearsal. [Moderation writer](backend/app/services/listing_moderation_service.py#L224)

## 10. Idempotency and historical replay

The planned digest includes property, target order, room and listing IDs, reviewed preconditions, effective ISO dates and fixed two-decimal rents. Equivalent defaults and overrides yield the same digest if effective terms match. Check exact owner-scoped committed replay before live token expiry or eligibility, including after terminal vacancy transitions and inventory archival. Reuse of the UUID with a changed digest returns 409. No receipt is written in this review.

## 11. Audit and notification side effects

The current single-vacancy create stages an upcoming vacancy and uses its event helper for the created lifecycle event and vacancy.created audit. The helper's notification path applies to other event types. The planned bulk operation would stage only upcoming vacancies, their existing event and audit records, and a single receipt, then commit once. This phase added no writes or side effects. [Individual create](backend/app/services/vacancy_service.py#L81) · [Event and audit helper](backend/app/services/vacancy_service.py#L850)

## 12. Backend and frontend verification

Repository inspection and the static migration graph check were completed. Focused tests, isolated SQLite regression, frontend regression and production build, statement counts and timings, and offline PostgreSQL compilation remain pending implementation. No live database was contacted.

## 13. PostgreSQL rehearsal requirements

Use separate sessions on an approved disposable database at the intended isolation level. Cover identical requests, overlapping and reversed target sets, same-owner UUID collisions across properties, independent owners, single vacancy creation, rental completion and occupancy, moderation and listing edits, enquiries, leads, generic and dedicated dispute changes, and archive and restore.

Verify native partial unique and receipt constraints, all-or-nothing rollback, lock order and duration, transaction performance at sizes 1, 5 and 10, deadlock and timeout recovery, connection loss before and after commit, migration upgrade and guarded downgrade, and backup and restore. Record actual SQLSTATEs and outcomes. Static inspection supplies no PostgreSQL concurrency evidence.

## 14. Architecture deviations and unresolved risks

The section 8 stop condition applies before introducing shared protocol changes or the batch feature. Architectural review should decide how general admin report actions coordinate with the listing, including archived inventory and report association rereads. Preview query bounds, signing rotation, the additive migration and transaction behavior remain implementation and verification work.

## 15. Recommended C1.6d.2 frontend scope

After the backend passes architectural review and verification, support explicit selection within one property, owner-safe preview, effective rent and date review, informed confirmation, and retry of the exact submitted request while commit status is uncertain. Present ordered mappings as creation history and link to the existing controls for later vacancy transitions. [Approved workflow design](phase-c1-6d-0-bulk-vacancy-management-design.md)
