# Phase C1.6c.1 — Single-Room Advertisement Duplication

## 1. Executive summary

Landlords can use **Duplicate Advertisement Details** from an eligible registered room or an eligible advertisement in the existing **Rooms** workspace. Both paths lead to the existing selected-room editor. The landlord selects the source, applies editable suggestions, enters the target's independent details and confirms the review before saving a draft. The source stays unchanged.

**Register Similar Room** opens the existing room registration form for an active property the landlord has selected. After confirming the new physical room, the landlord can prepare an advertisement for that room or return to the property. Room registration and draft creation have separate saves and outcomes.

The feature uses the existing inventory and listing APIs. The only backend runtime change adds private cache headers to the existing authenticated owner listing collection. No database schema, listing creation service, lifecycle switch or publication workflow was changed. [Approved design](phase-c1-6c-0-advertisement-duplication-design.md)

## 2. Files created and modified

| File | Change |
| --- | --- |
| [LandlordDashboardPage.tsx](frontend/src/pages/LandlordDashboardPage.tsx) | Integrated source selection and review into the existing selected-room editor and exposed the advertisement-first action. |
| [LandlordDashboardPage.css](frontend/src/pages/LandlordDashboardPage.css) | Added source picker, responsive form and recovery styles using the existing green workspace. |
| [LandlordInventoryPage.tsx](frontend/src/pages/LandlordInventoryPage.tsx) | Added the room-first duplication action, similar-room entry and owner target picker. |
| [LandlordInventoryRegistration.tsx](frontend/src/pages/LandlordInventoryRegistration.tsx) | Reused the existing room registration flow, with an optional follow-up duplication link for a newly registered room. |
| [inventoryRoutes.ts](frontend/src/pages/inventoryRoutes.ts) and [App.tsx](frontend/src/App.tsx) | Added protected entry routes, account-scoped remounting and sign-in return support. |
| [AdvertisementTargetPicker.tsx](frontend/src/pages/AdvertisementTargetPicker.tsx) | Added the advertisement-first picker using paginated owner property and room reads. |
| [advertisementDuplication.ts](frontend/src/pages/advertisementDuplication.ts) | Added the owner-source projection, field allowlist and eligibility helpers. Reuses the existing room type options. |
| [useDuplicateAdvertisementSave.ts](frontend/src/pages/useDuplicateAdvertisementSave.ts) and [AdvertisementSaveFeedback.tsx](frontend/src/pages/AdvertisementSaveFeedback.tsx) | Added the synchronous submission guard, same-room verification, exact-value retry and draft navigation. |
| [api.ts](frontend/src/api.ts) and [landlord_listings.py](backend/app/api/v1/endpoints/landlord_listings.py#L168) | Added cancellation support to the existing listing POST client and private no-store headers on the existing owner list success and service-error responses. |
| [advertisementDuplication.test.ts](frontend/src/pages/advertisementDuplication.test.ts), [api.inventory.test.ts](frontend/src/api.inventory.test.ts), [test_inventory_listing_integration.py](backend/tests/test_inventory_listing_integration.py) and [test_landlord_listing_endpoints.py](backend/tests/test_landlord_listing_endpoints.py) | Added regression coverage for the field projection, account boundaries, cache headers and independent draft creation. |
| [advertisement-duplication.chromium.cjs](frontend/tests/advertisement-duplication.chromium.cjs) and [C1.6c.1 screenshots](docs/screenshots/c1-6c-1) | Added repeatable synthetic browser coverage and six screenshots. |

Work ran on **feature/listing-api** at **3b0fb14**. Worktree hashes matched for all 85 pre-existing modified or untracked files outside the ten intentionally edited paths. The owner endpoint test was tracked and clean at baseline, then intentionally modified for this phase.

## 3. Source and target eligibility

- Source options come exclusively from authenticated **GET /api/v1/users/me/listings**. The filter allows owned **draft** and **active** advertisements. Legacy advertisements are eligible without a room association. Source status does not establish that the suggestions describe another room accurately.
- The room-first path checks the exact owned room and its property before loading sources. The advertisement-first path checks its source against the owner collection before displaying a paginated property selector and eligible rooms. The landlord selects a target explicitly. No name, address, map point or AI output is used to infer the target.
- A room must be confirmed and active under an active owned property. A linked room is excluded from the selectable targets. If the landlord lands on a linked room directly or it is linked during preparation, the UI offers an owner-authorized link to the existing advertisement.
- At save, the existing listing creation service independently rechecks owner, parent, room and canonical association under its existing lock protocol. A foreign source cannot be selected and a foreign target cannot be saved. The account-scoped route, abortable reads and component teardown prevent an earlier account's suggestions or pending UI state from carrying over. [Owner listing collection](backend/app/api/v1/endpoints/landlord_listings.py#L168) · [Canonical eligibility](backend/app/services/inventory_service.py#L489)

## 4. Field duplication policy

| Field | Policy |
| --- | --- |
| Description | Editable suggestion. The landlord confirms review for room-specific claims, personal information and unsuitable verification or approval claims. |
| Room type | Editable suggestion using the existing listing schema enum. |
| Monthly rent and deposit | Editable suggestions using the existing numeric inputs and service validation. A valid zero deposit is retained. |
| Amenities | Editable owner-selected values from the current supported catalogue. An empty list stays empty. |
| Title, area, advertised address and advertised date | Entered independently. The area is chosen from existing area search results, without creating a catalogue entry as part of duplication. The address is labelled as visible to renters after publication. |
| Exact pin and Google Place ID | Start empty. The landlord can open the optional map controls and specify the target location through the existing map workflow. The source pin and Place ID are never applied. |
| Source ID, photos, status, trust, moderation and rental history | Excluded from draft creation input. The owner source title is used to identify a choice in the picker. |

The advertised address remains distinct from the property's private inventory address. The advertised date is an advertisement field and creates no vacancy. [Listing inputs](backend/app/schemas/landlord_listing.py#L46) · [Public listing projection](backend/app/schemas/listing.py#L16)

## 5. Existing listing editor integration

| Entry | Destination |
| --- | --- |
| **Duplicate Advertisement Details** on an eligible inventory room | **/landlord/rooms/new/{roomId}/duplicate** |
| **Duplicate Advertisement Details** on an owned draft or active advertisement | **/landlord/properties/advertisements/{sourceId}/duplicate**, then **/landlord/rooms/new/{roomId}/duplicate/{sourceId}** after target selection |
| **Register Similar Room** on an active property | **/landlord/properties/{propertyId}/rooms/similar** |

The owner can edit the suggestions in the current listing form. Changing the source or a reviewed value clears the review confirmation. The existing publisher, photo upload and vacancy tools remain separate. A confirmed save shows **Open draft editor** and **Back to property**. It refreshes the room, the property summary and the owner advertisement collection after success. Navigation also reloads the relevant views.

## 6. Draft creation and privacy protections

The form uses **POST /api/v1/listings** with the current listing fields and the explicitly selected **rentable_space_id**. It sends neither a source listing ID nor imported metadata. The listing service generates a separate draft ID, preserves the existing internal initial availability value, claims the room and writes **listing.created** and **inventory.listing_linked** through the existing transaction.

The source owner response is requested with **cache: no-store** and the server returns **Cache-Control: private, no-store** for the listing response and its service failure. The editor keeps only the source ID, title label, status and allowed suggestions in source state. Full listing data, photo resources and property private addresses are excluded from that projection. A private inventory address is never applied as the advertised address.

The new draft has no photos, moderation decisions, inherited trust approval, vacancy or occupancy history, enquiries, leads, matching exposures, notifications, billing or promotion data. Adding photos uses the existing owned listing workflow in **Rooms**. Publication still requires explicit submission and the existing listing-level authorization and moderation steps. [Listing creation](backend/app/services/landlord_listing_service.py#L83) · [Photo upload](backend/app/api/v1/endpoints/landlord_listings.py#L362) · [Trust gate](backend/app/services/trust_verification_service.py#L1042)

## 7. Uncertain-response recovery

The save guard locks synchronously and the UI disables submission and edits during a write. The create request has a 30-second client deadline. A network failure, timeout, unexpected response, server error or canonical conflict triggers an exact owner read of the same room. If the room is unlinked, the workflow also rechecks the property before determining eligibility.

- If the room has an advertisement, the page offers **Verify existing advertisement**. It does not attribute the observed listing to the current request.
- If the same room is still eligible and unlinked, the page offers **Retry same details** with the unchanged in-memory payload. The landlord cannot submit edited values from an unresolved attempt.
- If verification fails, the page keeps the attempt locked and offers another room check or sign-in when appropriate. An ineligible room directs the landlord back to the property.
- A definitive validation rejection on the first attempt allows corrections. Retrying an already uncertain request does not remove the earlier ambiguity.
- After reload or sign-in, return to the selected property, open the room and verify its linked advertisement or unlinked state before preparing another draft. The submitted values are not persisted across navigation or reload. Canonical uniqueness prevents a second listing on the room and does not prove exact replay.

## 8. Similar-room registration workflow

1. Open the intended owned property and choose **Register Similar Room**. The form names the property and begins with blank name and reference inputs.
2. Enter a new physical room name and a valid reference. The reference helper can suggest a key from the new name. Review and confirm that this is a distinct physical room.
3. The existing registration POST and per-declaration UUID handling perform the save. **Room registered** confirms only inventory creation.
4. Choose **Duplicate Advertisement Details** or the ordinary **Create advertisement** action for the returned room ID, or return to the property. The first save remains committed if optional draft preparation is cancelled or rejected.

## 9. Desktop and mobile screenshots

Chromium captured a **1440 × 1100** desktop viewport and **390 × 1100** CSS pixel mobile viewport using synthetic ownership and listing records.

| Stage | Desktop | Mobile |
| --- | --- | --- |
| Owned source selection | [Desktop source selection](docs/screenshots/c1-6c-1/desktop-source-selection.png) | [Mobile source selection](docs/screenshots/c1-6c-1/mobile-source-selection.png) |
| Draft preparation | [Desktop draft preparation](docs/screenshots/c1-6c-1/desktop-draft-preparation.png) | [Mobile draft preparation](docs/screenshots/c1-6c-1/mobile-draft-preparation.png) |
| Similar-room registration | [Desktop similar-room registration](docs/screenshots/c1-6c-1/desktop-similar-room-registration.png) | [Mobile similar-room registration](docs/screenshots/c1-6c-1/mobile-similar-room-registration.png) |

## 10. Accessibility assessment

Source and property choices use native labelled selects. The form retains native required fields and exposes review confirmation as a labelled checkbox. The target heading and title receive focus when relevant choices advance. Feedback announces save, verification and error states. The confirmation and primary controls follow the existing touch-target treatment. Chromium verified keyboard activation of a target and the source suggestions, focus on the target title, a source control of at least 44 CSS pixels and no horizontal page overflow at 390 CSS pixels. Screen-reader sessions and physical-device testing remain outstanding.

## 11. Complete backend and frontend test results

| Verification | Actual result |
| --- | --- |
| Complete backend regression | **962 passed, 19 subtests passed, 8 existing warnings** in 74.21 seconds. Covered manual and AI listing creation, listing association, moderation, property authorization, photographs and vacancy workflows. |
| Complete frontend regression | **167 passed across 24 files**, including 21 new tests. |
| Frontend production build | **Passed**. Vite retained its main chunk size warning, approximately 707 kB minified and 177 kB gzipped. |
| Isolated Chromium smoke | **Passed**. Verified both entry paths, draft and active source eligibility, protected room selection, independent fields, source preservation, repeat submission guard, refresh on success, response interruption after a synthetic commit, unchanged retry after a 503, a competing link, account isolation and successful registration followed by a rejected advertisement. Six captures saved. No uncaught browser or fixture exceptions. |

The backend runner disabled dotenv loading and verified the database target with **PRAGMA database_list** before execution. The application default pointed to SQLite in memory. Test fixture engines were restricted to local memory or OS-temporary SQLite and non-loopback socket connections were blocked. The browser built against a same-origin API and used only synthetic loopback responses. External browser requests were blocked.

To reproduce the browser smoke test after a same-origin production build, set **CHROMIUM_EXECUTABLE** to an installed Chromium executable and run **node frontend/tests/advertisement-duplication.chromium.cjs** from the repository root with Node.js 22 or newer. Set **INVENTORY_SMOKE_SCREENSHOT_DIR** only when capturing screenshots.

## 12. Known limitations and deployment requirements

- Cross-reload save attribution is unavailable. The owner room read can identify the linked advertisement. A durable request identity would be a separate architecture decision.
- The existing owner listing collection is unpaginated. This increment makes no endpoint or caching changes to address volume beyond the private no-store response.
- The source status filter uses the current owner projection. An owned draft that was previously rejected can still appear as a source because moderation history is absent from the projection. Suggestions remain subject to review and the target follows its own approval workflow.
- The migration head remains **20261207_01**, the inventory API count remains 18, and inventory lifecycle writes remain disabled. The mandatory disposable PostgreSQL rehearsal is outstanding. Concurrency and recovery evidence from SQLite and synthetic Chromium does not replace PostgreSQL validation. No live database was accessed and no migration, backfill or deployment was performed. [PostgreSQL release gate](phase-c1-3a-postgresql-validation-report.md)

## 13. Recommended C1.6c.2 bulk draft backend scope

After architectural approval, implement a bounded, single-property atomic draft service with an explicit reviewed target set, per-room overrides, live ownership and room-version checks, deterministic room locking and the existing draft validation and audit path. Design a durable, owner-scoped receipt for exact batch replay and approve its schema and retention policy before migration. Confirm expected batch sizes, native conflict diagnostics, lock duration and connection-loss recovery in the deferred PostgreSQL rehearsal. Keep media, publication, vacancy operations and commercial features in their existing workflows. [Atomic batch design](phase-c1-6c-0-advertisement-duplication-design.md#7-transaction-and-locking-design)

C1.6c.1 is ready for architectural and UI review.

