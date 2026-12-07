# Phase C1.6c.3 — Multi-Room Advertisement Preparation Interface

## 1. Executive summary

**Prepare Multiple Advertisements** is available from active property details. Landlords can explicitly select up to ten rooms, enter or reuse shared advertisement details, customise each room and confirm one atomic draft request. Every advertisement keeps its own listing ID, content and room association. The existing single-room editor and duplication flow remain available.

The interface uses the existing C1.6c.2 endpoint and receipt. It does not create physical inventory or publish advertisements. Draft preparation, photo upload, publication and vacancies remain separate actions. [Atomic backend report](phase-c1-6c-2-bulk-advertisement-backend-report.md)

## 2. Files created and modified

| File | Change |
| --- | --- |
| [InventoryBulkAdvertisements.tsx](frontend/src/pages/InventoryBulkAdvertisements.tsx) | Added room selection, shared suggestions, customisation, complete review, conflict recovery and confirmed results. |
| [InventoryBulkAdvertisements.css](frontend/src/pages/InventoryBulkAdvertisements.css) | Added responsive cards, accessible controls and review and error styling in the existing green workspace. |
| [BulkAdvertisementControls.tsx](frontend/src/pages/BulkAdvertisementControls.tsx) | Added focused shared and target field controls, individual override and reset actions, and reuse of the existing address search and map. |
| [bulkAdvertisementFields.ts](frontend/src/pages/bulkAdvertisementFields.ts) | Added target eligibility, local validation, payload assembly, receipt response validation and issue-to-room mapping. |
| [useBulkAdvertisementSave.ts](frontend/src/pages/useBulkAdvertisementSave.ts) | Added synchronous submission protection, exact-payload retry, account-scoped cancellation and successful-save refreshes. |
| [LandlordInventoryPage.tsx](frontend/src/pages/LandlordInventoryPage.tsx) and [inventoryRoutes.ts](frontend/src/pages/inventoryRoutes.ts) | Added the guarded property action and route while preserving single-room and bulk registration actions. |
| [api.ts](frontend/src/api.ts) and [advertisementDuplication.ts](frontend/src/pages/advertisementDuplication.ts) | Added the typed authenticated batch call and reused the existing owner-source projection and amenity allowlist. |
| [bulkAdvertisementFields.test.ts](frontend/src/pages/bulkAdvertisementFields.test.ts), [api.inventory.test.ts](frontend/src/api.inventory.test.ts) and [LandlordInventoryPage.test.tsx](frontend/src/pages/LandlordInventoryPage.test.tsx) | Added selection, validation, wire contract, result verification, route and recovery regression tests. |
| [bulk-advertisements.chromium.cjs](frontend/tests/bulk-advertisements.chromium.cjs) and [C1.6c.3 screenshots](docs/screenshots/c1-6c-3) | Added repeatable Chromium smoke checks and five desktop and mobile captures. |

The worktree was on **feature/listing-api** at **3b0fb14**. Hash checks confirmed that all 110 pre-existing modified or untracked files outside the six intentionally edited paths were preserved. No backend application or migration files changed.

## 3. Room selection workflow

The new property route is **/landlord/properties/{propertyId}/advertisements/prepare**. The workspace loads the owner's property before rendering the wizard. Archived properties and resources unavailable to the signed-in owner cannot open the workflow.

Room choices come from a paginated owner inventory read scoped to the chosen property. The interface excludes linked, archived and provisional rooms and shows a cross-page list of explicitly chosen rooms. It keeps the selection order and each room's observed row version. At ten selected rooms, the remaining unchecked choices are disabled. A landlord can remove a selected room from the cross-page list or deselect it on its original page. No room is selected because it happened to appear in a page result. The backend independently rechecks all ownership and eligibility in the creation transaction.

## 4. Shared defaults and individual overrides

Shared defaults include description, room type, monthly rent, deposit and amenities. Landlords can enter them directly or apply suggestions from an owned draft or active advertisement. Suggestions use the existing restricted projection. The source title identifies the choice, but the source ID, address, map data, media, approval and rental history stay out of the new request. The wizard calls out the need to review copied descriptions for room-specific claims, personal details and verification claims.

Every room has independently editable title, existing area, public-facing advertised address and advertised availability date. The title, address, area and date begin empty. There is an explicit convenience action to apply a landlord-entered area, address or date to the selected rooms. It only applies the values entered in that panel. Each room still appears in the final review. Changing an advertised address clears any previous map selection for that room. Optional location controls open on request and use the existing Google address search and map picker.

The room editor labels shared values and overrides. A landlord can restore one field or all fields to shared defaults. A zero deposit and an empty amenity array are explicit override values. Resetting an override removes it from the request. The guided flow asks for a complete valid set of shared fields before customising rooms. The backend validates every effective draft independently.

## 5. Review and confirmation experience

The guided flow covers room selection, shared details, room customisation and confirmation. Review cards show the named room, title, area, advertised address and date, description, room type, rent, deposit, amenities and selected map information. Shared and overridden values are marked in each card. The review explains that all drafts are created together, that drafting does not publish or open a vacancy, and that photos can be added in **Rooms** afterwards.

Saving requires an explicit review checkbox. Changes to values, selection or a reviewed room version invalidate confirmation. The landlord must confirm again after reviewing the corrected draft set.

## 6. API integration

The authenticated client sends one no-store **POST /api/v1/users/me/properties/{propertyId}/listing-drafts/bulk**. The typed request includes one **client_request_id**, literal **confirmed: true**, shared **defaults** and an ordered array of **targets**. Each target contains **rentable_space_id**, **expected_room_version** and its own **details**. The UI only sends explicitly enabled per-room overrides. Shared fields are never sent as null.

The interface checks the HTTP status, outcome, property, UUID, requested and result counts, target set, initial status and distinct returned listing IDs. It accepts **201** creation or **200** exact replay. Confirmed results display named rooms and link to the existing editor using the returned listing IDs. The interface does not correlate listing IDs by position. A replay description identifies the mapping as historical creation information and directs the landlord to the current advertisement.

After a confirmed result, the client reloads the property room collection, property summary, portfolio summary and owner advertisement collection. Navigation opens fresh owner views if any refresh is interrupted.

## 7. Request identity and exact replay recovery

A UUID is generated when the landlord submits a confirmed new batch. A synchronous guard prevents a second activation while that request is in flight. The save uses a 30-second client deadline. The submitted payload remains in memory, including room order, expected versions, defaults, overrides and UUID.

A timeout, network interruption, temporary database failure or unexpected successful response locks the reviewed batch and offers **Retry exact batch**. It sends the same serialized payload and does not refresh room versions or reorder the targets. A later rejection, including 401 or 422, does not erase an earlier unresolved attempt. If the new response stops exact retry on the page, the verification link and recovery guidance remain available.

The page cannot restore the full request after leaving or reloading. No private payload is written to browser storage. To recover, sign in if necessary, open the property and review the selected rooms and their advertisements before starting another batch. Room links alone do not prove that the original batch created them. Only a validated response for the submitted UUID is presented as confirmed creation or replay.

## 8. Validation and conflict handling

| Outcome | Interface behavior |
| --- | --- |
| Local validation | Checks independently required fields, supported room types and amenities, money precision and date values. Shows field errors with accessible descriptions. |
| 401, 403 or generic 404 | Shows session, role or resource feedback without exposing another account's inventory. For expiry, uses the existing sign-in path. |
| 409 with stale version | Flags the exact room using the submitted row order. **Reload room details** fetches that same owner-scoped room. The landlord must choose **Use updated room** before its version changes in the draft and confirm the whole set again. |
| 409 with an existing advertisement | The same owner room read can reveal its current canonical listing. The interface offers **Open existing advertisement** and allows deliberate removal. It does not remove the room or submit the remainder automatically. |
| 409 request identity conflict | Preserves the attempt and directs the landlord to verify property inventory. It does not generate a replacement UUID. |
| Confirmed 422 | Maps structured issues to submitted room identities and recognised fields. The affected draft remains editable after a definitive first-attempt rejection. |
| 503, timeout, network loss or unverified success body | Preserves exact retry identity and blocks edits. A subsequent 422 remains visible at the affected room while the earlier attempt stays unresolved. |

The summary links to the affected review card. Checks for stale or conflicting rooms remain unresolved until the landlord reviews the owner lookup or explicitly removes the room.

## 9. Security and account isolation

The wizard reuses the authenticated landlord workspace and bearer-based, no-store property, room, source and listing reads. It receives only the property ID and display name from the owner property check. Its suggestion state contains only the existing allowlisted advertisement fields. Catalogue reads use the existing general area and amenity APIs. No address is taken from private property metadata, and no provider is used during suggestion copying. Map selection is opt-in for each target.

Changing account or property remounts the wizard, clears unsaved values and aborts pending owner reads and response handlers. Requests and errors do not disclose tenant details, evidence, photographs from the source or internal receipt contents. The existing listing moderation and publication requirements are unchanged.

## 10. Desktop and mobile screenshots

Captured in local Chromium using synthetic owner inventory and advertisement data. Desktop was **1440 × 1120** and mobile was **390 × 1100** CSS pixels.

| Scenario | Capture |
| --- | --- |
| Cross-page selection at the ten-room limit | [Desktop room selection](docs/screenshots/c1-6c-3/desktop-room-selection.png) |
| Ten-room review with different room rents | [Desktop review](docs/screenshots/c1-6c-3/desktop-draft-review.png) · [Mobile review](docs/screenshots/c1-6c-3/mobile-draft-review.png) |
| Stale room and reload action | [Mobile stale room](docs/screenshots/c1-6c-3/mobile-stale-room.png) |
| Original committed drafts recovered by replay | [Mobile confirmed replay](docs/screenshots/c1-6c-3/mobile-replayed-batch.png) |

## 11. Accessibility assessment

Room selection uses native checkboxes with visible labels and a live selection count. The workspace focuses the next step heading, focuses invalid fields when possible, and provides a keyboard-accessible jump from the error summary to the affected room. The editor expands one room at a time. The review uses labelled cards and definition lists rather than a wide table. Form controls and primary actions use a minimum 44 CSS pixel target, with clear descriptions for field errors and pending states.

Chromium verified keyboard room selection, focus on the conflicted room, use of the review controls and no horizontal overflow at 390 CSS pixels. Manual screen-reader sessions and physical-device testing were outside the isolated run.

## 12. Backend and frontend test results

| Verification | Actual result |
| --- | --- |
| Complete frontend suite | **187 passed across 25 files**, including 20 new tests. |
| Frontend production build | **Passed**. Vite emitted the existing bundle-size advisory for the main JavaScript chunk, about 739 kB minified and 185 kB gzipped. |
| Focused batch, migration, inventory and listing backend regression | **185 passed** in 35.91 seconds. The two existing warnings were the Alembic path separator advisory and a duplicate operation ID in vacancy-match WhatsApp preferences. |
| Isolated Chromium | **Passed**. Verified a paginated ten-room set, different room prices, source restrictions, manual defaults, duplicate activation, stale-room reload and reconfirmation, a response interrupted after commit, a byte-identical replay, malformed response recovery, 422 after uncertainty, canonical links, request identity conflict, account switching during a delayed read and compatibility with single-room duplication. |

Before the backend run, **PRAGMA database_list** verified the application pointed to in-memory SQLite with no hostname or database file. Dotenv loading was disabled, fixture engines were restricted to local SQLite memory or the OS temporary directory, and non-loopback socket connections were blocked. The earlier 1,016-test full backend baseline was not rerun for this frontend-only phase.

To reproduce Chromium after a same-origin API production build, supply a local Chromium executable via **CHROMIUM_EXECUTABLE** and run **node frontend/tests/bulk-advertisements.chromium.cjs** from the repository root with Node.js 22 or newer. Use **INVENTORY_SMOKE_SCREENSHOT_DIR** only when capturing screenshots. The test serves synthetic API responses over loopback and blocks browser requests to other origins.

## 13. Known limitations and deployment requirements

- Exact replay requires the original live page's request. Reload recovery uses owner inventory verification because this phase has no persistent client payload or receipt lookup interface.
- The owner source collection retains its existing unpaginated behavior. Results are restricted in memory and the source collection is only fetched for suggestions when requested.
- Optional Google Maps controls use the existing integration. Offline browser checks validated the privacy defaults and local behavior without calling Google Maps.
- The migration head remains **20261207_02**, the inventory API count remains **19**, and lifecycle mutations remain disabled. PostgreSQL validation of the receipt DDL, native constraints, concurrent commits, lock behavior and rollback remains mandatory before deployment. No live database, migration or backfill was run. [PostgreSQL rehearsal requirements](phase-c1-6c-2-bulk-advertisement-backend-report.md#12-postgresql-validation-requirements)

## 14. Recommended C1.6d bulk vacancy management scope

Start with a separate vacancy-management design using real owner room and vacancy state. Define which existing transitions can safely share parameters and which require individual review. Specify how multiple availability dates, prices, occupied rooms, stale changes, moderation and notification side effects affect eligibility and the outcome. Decide whether actions are atomic or individually committed before building an interface, and define replay and reconciliation for any permitted bulk operation. Preserve historic vacancies and occupancy records and rehearse the approved lock order and notification effects on disposable PostgreSQL.

C1.6c.3 is ready for architectural and UI review.

