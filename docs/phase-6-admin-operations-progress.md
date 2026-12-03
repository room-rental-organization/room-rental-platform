# Phase 6: Administrator Operations Workspace

The existing `admin` role remains the only administrator role. The workspace
adds capability grants to that role rather than introducing a second role or
replacing the existing moderation portal. Backend endpoints enforce these
grants; frontend checks only control navigation and presentation.

## Workspace capabilities

The central `/admin` page loads operational counts and recent audited activity.
It links to the existing listing moderation, report, lead-dispute, verification,
and notification modules, plus account and vacancy oversight pages. Account
search omits contact information, and recent activity omits decision notes.
Account, listing, vacancy, report, dispute, verification, role-assignment, and
permission histories remain available through their authorized module
workflows. The workspace also provides permission-gated support case handling
and abuse-indicator investigation.

Report search supports status, category, priority, report details, and related
record IDs. Account and vacancy oversight support search and filtering.
High-impact listing, account, verification, report, and dispute decisions
require an explicit confirmation in the administrator interface and are still
authorized and audited by the backend.

## Permission grants

`admin_permission_grants` stores administrator capabilities and
`admin_permission_history` records reasoned grants and revocations. Migrations
`20261202_04` and `20261202_06` seed current administrators with existing and
new administrative access so deployment does not remove their working tools.
Permission changes require `permissions.manage`, target another administrator,
require a reason, and are recorded in history.

## Data availability

The dashboard derives statistics from existing account roles, account
restrictions, vacancy lifecycles, listing moderation, verification requests,
reports, and lead disputes. Subscription, payment/transaction, and support
ticket records do not exist in the current data model or API. Support cases are
now stored separately from safety reports and counted from live records.
Subscription and payment modules remain marked unavailable instead of
displaying invented counts or placeholder actions. Vacancy oversight displays
vacancy lifecycle records; vacancies do not have a separate moderation
lifecycle. See [abuse-monitoring-support.md](./abuse-monitoring-support.md) for
indicator thresholds, workflow, and known monitoring limitations.
