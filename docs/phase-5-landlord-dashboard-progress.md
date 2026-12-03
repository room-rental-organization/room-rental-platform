# Phase 5 Landlord Dashboard Progress

## Scope and status

The landlord dashboard supports creating, viewing, editing, submitting, and
closing listings. Landlord-only API operations derive the owner ID from the
authenticated account and only retrieve or update listings owned by that
landlord.

The listing status workflow is:

```text
draft -> pending -> active
   |         |         |
   +---------+---------+-> closed
```

New listings start as drafts. Submitting a draft moves it to `pending`.
Editing a pending or active listing returns it to `draft` so it must be
submitted again. Withdrawing any non-closed listing moves it to `closed`.
Closed listings cannot be edited or receive more photos.

The administrator moderation workflow approves pending listings and moves
them to `active`. The public listing service requires `active` status, a
latest approved moderation decision, and `available` availability.

Availability is separate from the moderation lifecycle. An active listing can
be marked `available`, `reserved`, or `occupied`; reserved and occupied
listings are hidden from public search without losing their approval status.
Returning a listing to `available` makes it public again if it remains active
and approved. The dashboard counts each listing as one room because the
listing schema does not record a room quantity.

The business dashboard summarizes landlord-owned listings, contact requests,
and conversations. New enquiries are pending contact requests. Active
conversations are conversations attached to pending or approved contact
requests. Per-listing performance and the six-month enquiry trend use existing
contact-request timestamps; listing views are not tracked and are not shown as
a fabricated metric.

The account section edits the landlord's full name and business name through
the existing authenticated `PATCH /api/v1/users/me` profile API. Email remains
read-only. The section also links to messaging and WhatsApp preferences.

The landlord overview now prioritizes room filling: Open, Upcoming, Paused,
and Filled vacancy counts; scheduled availability with rent; recent fills;
outstanding contact requests; and lead-pipeline stages. Existing rooms without
an active vacancy can start a vacancy from the overview. Open vacancy matches
reuse the Phase 3 matching endpoint and only show eligible Ready-to-Move
profiles and preferences permitted by the tenant's participation settings.
Vacancy actions are owner-scoped and use the existing lifecycle; editing is
available only while the vacancy is Upcoming, Open, or Paused. Enquiry and
viewing counts use the existing contact-request and lead statuses.

Verification status links to the existing landlord trust centre. Subscription,
payment, and renewal records are not currently exposed by a platform API, so
the dashboard identifies that limitation instead of displaying invented
account data.

## API routes

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/api/v1/users/me/listings` | List the signed-in landlord's listings. |
| `POST` | `/api/v1/listings` | Create a draft listing. |
| `PATCH` | `/api/v1/listings/{listing_id}` | Update an owned listing. |
| `POST` | `/api/v1/listings/{listing_id}/submit` | Submit a draft for moderation. |
| `POST` | `/api/v1/listings/{listing_id}/withdraw` | Close an owned listing. |
| `POST` | `/api/v1/listings/{listing_id}/photos` | Upload an image for an owned listing. |
| `PATCH` | `/api/v1/listings/{listing_id}/availability` | Update availability for an active listing owned by the landlord. |
| `GET` | `/api/v1/users/me/business-dashboard` | Get owner-scoped business statistics and enquiry performance. |
| `GET` | `/api/v1/users/me/vacancies` | List vacancy records owned through the landlord's listings. |
| `GET` | `/api/v1/users/me/vacancies/summary` | Get owner-scoped vacancy lifecycle counts. |
| `GET` | `/api/v1/users/me/vacancies/{vacancy_id}/matches` | Get eligible tenant matches for an owned vacancy. |
| `PATCH` | `/api/v1/users/me/vacancies/{vacancy_id}` | Update an editable owned vacancy's availability date or rent. |
| `POST` | `/api/v1/users/me/vacancies/{vacancy_id}/open` | Open an Upcoming vacancy. |
| `POST` | `/api/v1/users/me/vacancies/{vacancy_id}/pause` | Pause an Open vacancy. |
| `POST` | `/api/v1/users/me/vacancies/{vacancy_id}/resume` | Resume a Paused vacancy. |
| `POST` | `/api/v1/users/me/vacancies/{vacancy_id}/fill` | Record occupancy and close the vacancy. |

Listing write endpoints require the landlord role. Ownership is checked in the
database query; clients cannot choose the listing owner ID.

## Cloudinary configuration

Photo uploads use Cloudinary from the backend. Set these values in
`backend/.env`; do not commit the file or send the API secret in chat:

```text
CLOUDINARY_CLOUD_NAME=
CLOUDINARY_API_KEY=
CLOUDINARY_API_SECRET=
```

Uploads accept JPEG, PNG, and WebP files up to 10 MB. The backend stores the
Cloudinary secure URL in `listing_photos`. If credentials are missing, the API
returns a service-unavailable response rather than pretending the upload
succeeded.

The database stores listing lifecycle statuses in the PostgreSQL
`listing_status_enum`. Migration `20261029_03` adds the `draft` and `closed`
values required by the Phase 5 workflow.

Migration `20261124_21` adds a separate constrained `availability_status`
column and an `updated_at` timestamp. Existing `taken` listings are backfilled
as occupied; other listings start as available. Existing `updated_at` values
are backfilled from `created_at`. No tables are added. Apply migrations only
after verifying the target database and backup.

## Remaining work

- Listing view tracking and profile editing require separate backend features.
- Photo uploads and previews are supported; deleting or reordering existing
  photos is not currently supported.
- Verify Cloudinary photo uploads and authenticated dashboard flows in a
  browser before production release.
- Admin invitations and two-step verification remain deferred.
