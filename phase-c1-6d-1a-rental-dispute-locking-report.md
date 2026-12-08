# Phase C1.6d.1a — Rental Dispute Locking Hardening

## 1. Executive summary

General admin assignment, resolution and dismissal now use the existing inventory workflow guard for lead-linked rental reports. They lock and reread the report only after acquiring the listing lock. Each transition rechecks the association and current administrative authorization before writing. Historical reports remain actionable on archived inventory.

## 2. Confirmed root cause

The general admin routes previously began with a report row lock. The inventory eligibility query reads open and under-review lead-linked reports as an independent dispute signal. The listing lock therefore did not serialize those reads with general admin changes to report status. The dedicated lead-dispute path already acquired the inventory locks before its workflow rows. [C1.6d.1 finding](phase-c1-6d-1-bulk-upcoming-vacancy-backend-report.md#9-transaction-and-locking-design) · [Dispute predicate](backend/app/repositories/inventory_state.py#L62)

## 3. Files created and modified

| File | Change |
| --- | --- |
| [report_service.py](backend/app/services/report_service.py) | Coordinate assignment and closure with inventory locks and roll back failed transitions. |
| [report_repository.py](backend/app/repositories/report_repository.py) | Read the report-to-lead-to-listing association and refresh the report under an explicit row lock. |
| [reporting.py](backend/app/api/v1/endpoints/reporting.py) | Recheck the admin account, role and original permission before a rental-report status change. |
| [test_rental_report_locking.py](backend/tests/test_rental_report_locking.py) | Isolated HTTP and transaction regressions, including application lock-order instrumentation and offline PostgreSQL SQL compilation. |
| [test_report_service.py](backend/tests/test_report_service.py) and [test_reporting_endpoints.py](backend/tests/test_reporting_endpoints.py) | Adapt existing unit tests to the transition callback contract. |
| [C1.3a PostgreSQL validation report](phase-c1-3a-postgresql-validation-report.md) | Link the deferred validation matrix in section 13. |
| This report | Record implementation, verification and the release gate. |

The pre-existing C1.6d.1 report was preserved. The migration graph and frontend are unchanged.

## 4. Administrative report writer inventory

| Operation | Coordination |
| --- | --- |
| General assignment | Now takes the shared inventory guard for lead-linked reports, then the report lock. The existing move from open to under review and assignment rules apply. |
| General resolve and dismiss | Now take the same locks and require the existing under-review state and nonblank reason. |
| Lead-linked report submission | Already takes the guard, then locks the lead before inserting the report and opening the lead dispute. |
| Dedicated lead dispute resolution and dismissal | Already take the guard, then lock the lead and latest report. |
| Priority changes, escalation and internal notes | Retain their report-row locking. They leave report status and association untouched. |

[General report service](backend/app/services/report_service.py) · [Dedicated lead dispute service](backend/app/services/lead_service.py#L270)

## 5. Corrected locking protocol

The route checks administrator authorization before entering the service. The service reads the report-to-lead-to-listing association, then calls the shared guard with the discovered listing. The guard takes property, rentable space and listing locks where the inventory links exist. The service then takes the report row lock. General actions write only the report and its existing administrative records, so they require no additional lead lock. Dedicated resolution may proceed from the same inventory lock prefix to its lead and report locks. [Workflow guard](backend/app/services/inventory_workflow_guard.py#L19) · [Transition orchestration](backend/app/services/report_service.py#L353)

## 6. Association discovery and reread behavior

Discovery selects the report's lead ID and the lead's listing ID with an outer join, without a write lock or autoflush. After the guard, the explicit FOR UPDATE OF report read refreshes ORM state. A fresh association query compares the locked report's lead and the current lead-to-listing link against discovery. A changed association returns the existing report conflict response and rolls back. The transition never follows the change to another property's lock. A missing report retains the existing not-found response. The status and assignment rules use the locked reread. [Report repository](backend/app/repositories/report_repository.py#L75) · [Transition orchestration](backend/app/services/report_service.py#L353)

## 7. Archived inventory remediation

General admin actions use the guard's allow_archived option for historical lead-linked reports. Both an archived room and archived parent property were exercised. The action performs the existing report transition and leaves publication, vacancy and occupancy state unchanged. Dedicated dispute actions retain their previous archive policy.

## 8. Legacy compatibility

The guard takes only applicable locks for unlinked listings and rooms with provisional membership. A listing-targeted or user-targeted report continues with the report row lock alone. Existing listing read protections for the legacy schema remain in place. [Existing legacy read projection](backend/app/repositories/listing_repository.py#L15)

## 9. Authorization and audit preservation

Assignment requires the existing reports.manage grant and closure requires reports.resolve. The rental path refreshes the admin account and checks suspension, admin role and the same grant again after locking and rereading. The recheck observes committed authorization state at that point under the intended PostgreSQL READ COMMITTED isolation. It takes no locks on authorization records. Unauthorized requests fail before mutation.

Assignment still writes assigned history and report.assigned security audit. Closure still writes its existing history with the trimmed reason. Generic closure leaves Lead.dispute_status and billing eligibility unchanged. Existing response schemas and API error mappings are preserved. [Admin report routes](backend/app/api/v1/endpoints/reporting.py) · [Transition and audit behavior](backend/app/services/report_service.py#L323)

## 10. Transaction and rollback behavior

Assignment and closure commit once through the service after the existing writes succeed. Association conflicts, stale transition state, failed authorization, and write or audit errors roll back before propagating. The tests inspect the session after failure and verify that report state and history were preserved. Successful-path snapshots cover property, room, listing, lead, vacancy and occupancy rows.

## 11. Focused and complete regression results

| Run | Result |
| --- | --- |
| Focused report service and repository, reporting endpoints, lead disputes, inventory lifecycle and listing integration, and vacancy service, completion, history and endpoint regression | **168 passed, 5 subtests passed** in 45.88 seconds. |
| Complete backend suite on the final working tree | **1,033 passed, 19 subtests passed** in 110.16 seconds. |

The focused run reported one Starlette deprecation warning. The complete run reported eight warnings covering framework deprecations, Alembic configuration and an existing duplicate notification OpenAPI operation ID.

Both runs verified an in-memory SQLite application database with PRAGMA database_list, blocked non-SQLite SQLAlchemy driver connections in the test process, and kept lifecycle mutations disabled by default. Existing lifecycle tests use their isolated fixture to enable the flag locally. Service instrumentation compiled the actual discovery and lock statements with PostgreSQL's SQLAlchemy dialect. It verified lock targets and sequence, the lock-free association read and the post-lock reread. SQLite and offline compilation establish application behavior and statement construction. PostgreSQL row-lock behavior remains deferred.

## 12. Remaining uncoordinated writers

The status-write audit found no additional uncoordinated lead-linked report status writer in application code. General priority, escalation and note operations leave status and association unchanged. Direct database writes remain outside the application locking protocol. This increment did not expand into publication, inventory, occupancy, notification or billing writers.

## 13. Mandatory PostgreSQL concurrency tests

Run these cases with separate sessions against an approved disposable PostgreSQL database at the intended isolation level. Use bounded lock and statement timeouts, capture lock waits and SQLSTATEs, and check the persisted report, lead and inventory state after each commit and rollback.

| Rehearsal case | Expected serialization |
| --- | --- |
| Generic assignment versus bulk eligibility | Both contend on the same inventory lock scope. A fresh bulk read sees open or under review, each of which blocks the report predicate. |
| Generic resolution versus bulk eligibility | If resolution commits first, the fresh bulk read observes the terminal report and checks the independent lead signal. If the bulk read wins, it sees the under-review blocker before closure can proceed. |
| Generic dismissal versus bulk eligibility | The same ordering applies to dismissal. An independently open lead dispute continues to block even after the report leaves review. |
| Generic closure versus dedicated lead dispute resolution | Both use the listing lock before workflow locks. If dedicated resolution closes the report first, generic closure rejects the terminal state. If generic closure wins, dedicated resolution can still decide the open lead dispute and preserves the earlier report closure. |
| Report status change versus room archival | Both contend on the property and room. The archival check rereads dispute facts after the wait and still honors independent lead blockers. If the room is archived, historical general report processing uses the approved remediation path. |
| Concurrent actions on the same report | The second actor rereads the committed status. Duplicate attempts cannot both apply the same transition. Compatible consecutive transitions can still each succeed. |
| Concurrent actions on different listings | Listings under one property serialize at the shared parent. Distinct properties and listings have no shared inventory lock target. Inspect other database contention separately. |
| Archived inventory remediation | An authorized general action succeeds under the same lock order. Archive flags, advertisements, vacancies and occupancy remain as recorded. |
| Association changes during lock acquisition | A controlled association change produces conflict and rollback. The action takes no lock on the replacement property and writes no transition records. |
| Deadlock and timeout recovery | Force a bounded database failure, verify the route's temporary failure response, and retry with fresh authorization and report status. |
| Transaction rollback and lock release | Inject failure after staging report changes. A waiting session proceeds after rollback and sees the original persisted report and history. |

## 14. Readiness to resume C1.6d.1

The identified application writer gap has been addressed and has isolated regression coverage. Native PostgreSQL concurrency, timeout recovery and lock release remain unverified. C1.6d.1 bulk vacancy work remains paused at the requested architectural review. No migration, backfill, deployment or live database connection was performed.
