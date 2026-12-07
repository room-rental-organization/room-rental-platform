# Phase C1.6b — Bulk Room Registration Interface

## 1. Executive summary

C1.6b adds **Add Multiple Rooms** to active property details in the landlord workspace. An authenticated owner can generate numbered rooms, enter individual rooms, or combine both methods. The landlord reviews the physical references and explicitly confirms that each declaration represents a different room. The form sends one atomic request for up to 30 rooms through the approved C1.6a endpoint.

The existing **Add Room** route is available alongside the bulk action. Registration creates inventory only. Advertisements, vacancies and occupancies continue through their existing workflows. No backend, schema, dependency or lifecycle configuration changes were required.

## 2. Files created and modified

| File | Change |
| --- | --- |
| [InventoryBulkRegistration.tsx](frontend/src/pages/InventoryBulkRegistration.tsx) | Created the generator, manual editor, review, submission, recovery and success views. |
| [inventoryBulkRegistrationFields.ts](frontend/src/pages/inventoryBulkRegistrationFields.ts) | Created pure helpers for generation, local validation, request assembly and API issue mapping. Reuses [inventoryRegistrationFields.ts](frontend/src/pages/inventoryRegistrationFields.ts). |
| [inventoryRoutes.ts](frontend/src/pages/inventoryRoutes.ts) | Added the property-scoped bulk route. |
| [LandlordInventoryPage.tsx](frontend/src/pages/LandlordInventoryPage.tsx) | Added the active-property action, protected property lookup and workspace rendering. |
| [LandlordInventoryPage.css](frontend/src/pages/LandlordInventoryPage.css) | Added responsive form layout and field and status styles using the workspace design system. |
| [api.ts](frontend/src/api.ts) | Added typed payload, response and error contracts and the authenticated bulk request. The shared API error carries server detail while preserving existing messages and status codes. |
| [inventoryBulkRegistration.test.ts](frontend/src/pages/inventoryBulkRegistration.test.ts) | Added generator, validation, stable request ID and recovery tests. |
| [LandlordInventoryPage.test.tsx](frontend/src/pages/LandlordInventoryPage.test.tsx) | Added entry action, route, archived property and owner lookup error tests. |
| [api.inventory.test.ts](frontend/src/api.inventory.test.ts) | Added authenticated POST, creation, replay and structured conflict tests. |
| [bulk-registration.chromium.cjs](frontend/tests/bulk-registration.chromium.cjs) | Created a repeatable Chromium smoke test for the production bundle with synthetic loopback responses. |
| [C1.6b screenshots](docs/screenshots/c1-6b) | Captured four Chromium screenshots with synthetic API data. |

The working branch was **feature/listing-api** at **3b0fb14**. File hashes taken before and after implementation matched for all 79 pre-existing modified and untracked files outside the six frontend files intentionally edited.

## 3. Bulk registration user flow

1. Open **My Properties**, select an active property and choose **Add Multiple Rooms**. The page fetches the property through the owner API before rendering the form. The URL is **/landlord/properties/{property_id}/rooms/bulk**.
2. Generate numbered rooms or select **Add a room manually**. Review and edit each room name and physical reference. Remove any room that should be excluded.
3. Confirm that every row represents a separate physical room, then register the batch. The form explains that a conflict prevents the batch from creating any rooms.
4. After success, the page shows requested, created and, where applicable, replayed counts and confirmed room records. Room links use the returned IDs to open the existing room management view. The landlord can start another batch or return to the property.
5. Returning to property details reloads the paginated room collection and property summary through the existing owner routes. Returning to **My Properties** reloads the portfolio summary and existing property-card counts. Room IDs and list order come from the server.

## 4. Room generation and editing rules

- The generator defaults to **Room**, five rooms and a starting number of **1**. Numbers are padded to at least two digits. A start of **8** produces **Room 08**, **Room 09** and **Room 10** for the first three declarations.
- Room names and references remain editable. The existing reference suggestion helper turns **Garden Room** into **garden-room**. A name edit updates the suggestion until the landlord directly edits that row's reference.
- The editor accepts 1–30 rows per request. An explicit replacement decision is required before generation discards any manual edits. Adding, removing or editing a row clears the physical-room confirmation.
- Names are trimmed and validated against the backend's 150-character and NUL rules. References are trimmed, checked for ASCII and lowercased for validation and submission. The existing 64-character grammar allows letters and numbers with single hyphens between groups.
- Duplicate normalized references are shown on every affected row. Resolution requires a deliberate edit or removal. Suggestions derive from text the landlord enters and the numbering inputs.

## 5. API integration

The form makes one authenticated, no-store request to **POST /api/v1/users/me/properties/{property_id}/rentable-spaces/bulk**. The request contains **confirmed: true** and the approved **rooms** array, with **name**, **space_key** and **client_request_id** on every declaration.

An HTTP **201** returns a newly registered batch. An HTTP **200** returns an exact replay and the current confirmed records. The UI uses **property_id**, **requested_count**, **created_count**, **replayed_count** and **rooms** from the server. It checks the property, response counts and unique confirmed room IDs before it displays success. Individual rooms are never presented as registered while the request is outstanding.

The implementation uses the 18-endpoint inventory baseline described in the [C1.6a report](phase-c1-6a-bulk-room-registration-report.md).

## 6. Idempotency and uncertain-response recovery

- A row gets a UUID when first submitted. The same normalized declaration retains its UUID for the lifetime of that draft, including after other rows change or are removed. A deliberate correction that changes a declaration's normalized payload gets its own UUID.
- When the 30-second client timeout elapses, or on a transient service failure, lost connection or unexpected response, the editor locks the submitted rows and offers **Retry same batch**. The request uses the original payload and UUIDs. A synchronous in-flight guard prevents two requests even if activation occurs again before React updates the disabled controls.
- A definitive validation or inventory conflict permits correction and requires renewed confirmation. A mixed replay blocks the draft and directs the landlord to check existing inventory before starting a fresh batch. It never drops the replayed rows or sends the remaining rows automatically.
- If a retry of an uncertain request returns a definitive rejection, the first outcome may still be unknown. The screen directs the landlord to inspect inventory and keeps the previous declarations locked. Leaving, reloading or signing back in clears the in-memory attempt. The form warns before unloading during a pending or unresolved save and provides the **Check property rooms** path. The landlord should check for the submitted physical references before making another declaration.

## 7. Validation and conflict handling

| Outcome | Interface behavior |
| --- | --- |
| Local duplicate or invalid data | Associates feedback with the exact field and blocks submission. |
| HTTP 401 | Shows session expiry and the existing sign-in action. |
| HTTP 403 or 404 | Explains that access is restricted or the property is unavailable. An owner lookup failure never renders the bulk form. |
| HTTP 409 physical-reference or UUID conflict | Uses structured zero-based indices to flag the submitted rows. A correction requires the landlord to reconfirm. |
| HTTP 409 mixed replay | Identifies affected rows and directs the landlord to verify the saved inventory. The existing attempt cannot be edited or partially resubmitted. |
| HTTP 422 | Maps recognized bulk issue indices and FastAPI field locations to declarations. Non-row errors appear in the summary. |
| HTTP 503, server error or network failure | Preserves the exact draft and prevents edited submission while the original outcome is uncertain. |

## 8. Desktop and mobile screenshots

Screenshots use a 1440 × 1120 desktop viewport and a 390 × 1100 CSS pixel mobile viewport. All captured records are synthetic.

| Scenario | Desktop | Mobile |
| --- | --- | --- |
| 30-room batch | [Desktop batch](docs/screenshots/c1-6b/desktop-30-room-batch.png) | [Mobile batch](docs/screenshots/c1-6b/mobile-30-room-batch.png) |
| Conflicting physical reference | [Desktop conflict](docs/screenshots/c1-6b/desktop-reference-conflict.png) | [Mobile conflict](docs/screenshots/c1-6b/mobile-reference-conflict.png) |

## 9. Accessibility assessment

The form uses visible labels, row-specific accessible names, live room counts and request statuses, field-level error descriptions and native controls. Generation moves focus to the review heading. Adding a manual row moves focus to its name. Removing a row moves focus to the next available row or to the add button. The conflict summary can move focus to the first affected input, and the success state focuses its heading.

Chromium confirmed Enter activation, Tab navigation from the room name to its physical reference, field focus after local and server validation, a touch target of at least 44 CSS pixels on the generator button, and no horizontal page overflow at 390 CSS pixels. The last row in a 30-room batch was reachable by scrolling. Screen-reader and physical-device testing remain outstanding.

## 10. Backend and frontend test results

| Verification | Actual result |
| --- | --- |
| Complete frontend regression suite | **146 passed across 23 files**, including 28 new tests. |
| Frontend production build | **Passed**. Vite emitted a bundle-size advisory for the main JavaScript chunk, about 693 kB minified and 174 kB gzipped. |
| Isolated backend bulk and inventory suite | **99 passed, 1 warning** in 18.16 seconds. The warning is the existing duplicate FastAPI operation ID for a vacancy-match WhatsApp preference. |
| Isolated Chromium smoke test against the production bundle | **Passed**. Exercised the single-room link, manual and numbered editing, replacement confirmation, 30-room mobile scrolling, duplicate prevention, structured 409 and 422 mapping, exact retries after a client timeout, a 503 and a dropped response, atomic 201 and 200 replay outcomes, refresh on return, and archived, cross-owner, tenant and second-account access. No uncaught browser exceptions. |
| Repository whitespace and preservation checks | **Passed**. The six intentional frontend changes were the only modified files among the 85 captured before implementation. |

To repeat the Chromium test, build the frontend with a same-origin API base, set **CHROMIUM_EXECUTABLE** to an installed local Chromium executable, and run **node frontend/tests/bulk-registration.chromium.cjs** from the repository root using Node.js 22 or newer. Set **INVENTORY_SMOKE_SCREENSHOT_DIR** only when capturing screenshots.

The backend run covered [bulk registration](backend/tests/test_bulk_room_registration.py), [core inventory API](backend/tests/test_core_inventory_api.py), [inventory lifecycle](backend/tests/test_inventory_lifecycle.py) and [bounded room rental state](backend/tests/test_room_rental_state.py). Before testing, **PRAGMA database_list** confirmed an in-memory SQLite database with no hostname or database file. The runner disabled dotenv loading, restricted fixture database engines to local SQLite in memory or the OS temporary directory, and blocked non-loopback socket connections. The Chromium run used loopback with synthetic responses and blocked browser requests to other origins.

## 11. Known limitations and deployment requirements

- Drafts and UUIDs are scoped to the mounted form and account. Persistent cross-reload retry recovery is outside the current architecture. After leaving an uncertain attempt, the recovery path is to sign in if necessary and verify the saved room references before preparing another batch.
- Large batches use page scrolling on mobile. A screened desktop and emulated mobile viewport represent this review. Touch behavior on physical devices and assistive-technology announcements need separate review.
- The migration baseline remains **20261207_01**, with parent **20261203_04**. Inventory lifecycle mutations remain disabled under existing configuration.
- The mandatory disposable PostgreSQL rehearsal remains open. It must verify DDL, predecessor schema, native constraints, locking and recovery, including cross-session exact replay, overlapping batches, bulk versus single-room races, UUID contention, archive or membership races and connection loss. Review the [C1.3a validation report](phase-c1-3a-postgresql-validation-report.md) and the [C1.6a PostgreSQL test matrix](phase-c1-6a-bulk-room-registration-report.md) before deployment. SQLite and synthetic Chromium evidence do not establish PostgreSQL behavior.
- All database testing was isolated SQLite. No live migrations, backfill or deployment were run.

## 12. Recommended C1.6c scope

Review the 30-room mobile flow, conflict correction and the handoff from confirmed room records to the existing advertisement workflow. If C1.6c is approved for multi-room advertisement preparation, specify a separate opt-in flow for registered rooms with editable per-room details and an explicit decision about which defaults can be shared. Keep room registration independent of advertisement creation and publication, and preserve per-room availability and moderation rules. Resolve the outstanding PostgreSQL release gate before deployment.

C1.6b is complete for architectural and UI review.

