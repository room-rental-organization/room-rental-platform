# Trust, verification, and reputation

## Reused functionality

- Phone verification reuses the existing WhatsApp one-time-code workflow,
  including its resend delay, expiry, attempt limit, encrypted phone storage,
  and explicit consent. The account phone is marked verified only when the
  confirmed WhatsApp number matches the phone number already on the account.
  South African local numbers and common spacing/punctuation are normalized
  to E.164 for verification, including legacy account phone values.
- Listing approval and takedown continue to use the existing listing
  moderation service and audit table. Property authorization is a separate
  landlord verification request and must not be inferred from listing approval.
- Reports continue to use the existing report queue and `report_history`.
- Existing reviews remain private to their author. Approved contact requests
  do not prove a completed viewing or tenancy, so public reputation scores are
  not activated.

## Verification workflow

Landlords may submit identity-verification requests and property-authorization
requests for listings they own. Administrators can approve, reject, request
more information, and inspect append-only decision history. A rejected or
information-requested request can be resubmitted. Property authorization
expires after one year; an expired authorization is not shown as verified.

Verification documents are encrypted in PostgreSQL and available only to
authorized administrators; evidence access is recorded in verification
history. Evidence is purged according to the configured retention period.
Submissions remain pending until an administrator records a decision; uploaded
evidence never results in automatic approval.

## Trust indicators

The public listing-trust response distinguishes landlord phone and identity
verification, property authorization, listing moderation, and listing freshness.
The former `listing_verification_status` alias is not returned because it
conflated property authorization with listing moderation. Pending, rejected,
and expired verifications are never presented as verified. Public responses
omit evidence, identity numbers, phone numbers, and reviewer-only notes.

Tenant phone and identity indicators are included only in landlord vacancy
matches for profiles with current Ready-to-Move consent. Rental preferences
shown in those matches are limited to the consented profile fields. Trust
indicators describe recorded checks and do not guarantee that a person or
property is risk-free.

## Reporting

The existing report categories now also cover misleading prices, incorrect
availability, unauthorized advertising, harassment, and fake accounts.
Tenant and landlord accounts can report listings or users. Reports remain
investigations, not automatic findings or suspensions. Administrators can add
internal notes to the existing audited report history; reporter endpoints do
not return those notes. Per-account duplicate and daily submission limits
reduce repeated abuse.

## API routes

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/api/v1/users/me/phone-verification` | Read the signed-in account's phone-verification state. |
| `POST` | `/api/v1/users/me/phone-verification` | Start verification through the existing WhatsApp flow with consent. |
| `GET` | `/api/v1/users/me/trust-verifications` | List the signed-in user's requests, excluding evidence statements. |
| `POST` | `/api/v1/users/me/trust-verifications` | Submit identity or owned-listing authorization for review. |
| `POST` | `/api/v1/users/me/trust-verifications/{request_id}/resubmit` | Resubmit a rejected or information-requested request. |
| `GET` | `/api/v1/admin/trust-verifications` | List admin review items, optionally filtered by status. |
| `POST` | `/api/v1/admin/trust-verifications/{request_id}/decision` | Approve, reject, or request information with an audited note. |
| `GET` | `/api/v1/admin/trust-verifications/{request_id}/history` | Read the admin-only verification audit history. |
| `GET` | `/api/v1/listings/{listing_id}/trust` | Read safe public trust indicators for an available listing. |
| `POST` | `/api/v1/admin/reports/{report_id}/notes` | Add an admin-only note to an existing report. |

All verification review and submission routes enforce their roles on the
backend. Listing authorization requests additionally verify listing ownership.
Public trust data is returned only for publicly available, approved listings.

## Database and limitations

Migration `20261124_22` introduced account-phone verification time and trust
verification request/history tables. Migration `20261202_02` extends that
workflow with encrypted evidence and tenant identity verification. Check the
target database revision and backup before applying pending migrations.

Malware scanning, formal POPIA retention/deletion controls, response-rate
metrics, physical property inspection claims, and public reviews remain out of
scope. Property authorization reflects the recorded review and is not an
inspection, guarantee, or proof of the landlord's ownership.
