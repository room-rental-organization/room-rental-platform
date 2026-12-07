# Phase C1.5b — Guided Property and Room Registration

## 1. Executive summary

Landlords can register a property, add independent rooms one at a time, and decide when to advertise each room. A property saves before room registration begins, so a room failure leaves the property available for retry. The same workspace supports property metadata edits, room renames and explicit assignment of provisional rooms. The implementation uses the existing owner endpoints and listing draft editor. Lifecycle write controls remain unavailable.

## 2. Files created and modified

| File | Change |
| --- | --- |
| [Authenticated API client](frontend/src/api.ts) | Added property, room and membership mutations, room detail, strong version preconditions and the optional selected room on listing creation |
| [Application routes](frontend/src/App.tsx) and [inventory routes](frontend/src/pages/inventoryRoutes.ts) | Protected registration, edit, assignment and selected-room advertisement entry points, with sign-in return paths |
| [Inventory dashboard](frontend/src/pages/LandlordInventoryPage.tsx) and [styles](frontend/src/pages/LandlordInventoryPage.css) | Add, edit, assign and advertise entry points, plus responsive review forms and confirmation states |
| [Registration forms](frontend/src/pages/LandlordInventoryRegistration.tsx) and [validation and retry helpers](frontend/src/pages/inventoryRegistrationFields.ts) | Review steps, validation, explicit physical-room confirmation, save outcomes and retry handling |
| [Cursor navigation](frontend/src/pages/InventoryPagination.tsx) | Shared the existing inventory cursor UI with the active-property selector |
| [Existing listing editor](frontend/src/pages/LandlordDashboardPage.tsx) | Validates the selected room and property, sends the explicit room ID on draft creation and opens the listing card |
| [Frontend regression tests](frontend/src/pages/inventoryRegistration.test.ts) | Requested fields, routes, normalized references, replay IDs, version handling, ownership errors and listing compatibility |
| [Synthetic screenshots](docs/screenshots/c1-5b) and this report | Desktop and mobile evidence |

The working branch was **feature/listing-api** at **3b0fb14**. SHA-256 checks verified 55 unrelated pre-existing files. Unrelated work was preserved. All C1.5b runtime edits are in the frontend.

## 3. Property registration flow

**My Properties → Add Property → Review details → Save property.** The form collects a required name, an optional existing area and an optional private address. It shows those values before POSTing to **/api/v1/users/me/properties**. The server must confirm the save before the success screen offers **Add the first room** with the saved property ID or **Back to My Properties**.

**Edit property** loads the owner detail and enables only name, area and private address. The PATCH contains only changed fields. Clearing the area or address sends an explicit null. The active portfolio and its summaries are loaded again when the landlord returns.

## 4. Room registration flow

**Property details → Add Room → Review details → Save room.** The form collects a room name or number and suggests an editable room reference, such as **garden-room**. It accepts lower-case ASCII letters, numbers and single hyphens between groups with a length limit of 64. The landlord explicitly confirms that the reference identifies the physical room at the selected property. A deliberate duplicate returns a conflict and the landlord chooses how to correct it.

The room POST targets **/api/v1/users/me/properties/{id}/rentable-spaces**. Success offers **Add another room**, **Create advertisement**, or **Back to property**. Each room has its own save and request UUID. A failed room POST leaves the earlier property intact. Returning to its dashboard reloads the property summary and room list. **Edit room name** uses a PATCH containing only the display name. The physical reference, membership, ownership and listing relationship stay attached to the same room.

## 5. Listing creation integration

An eligible room opens **/landlord/rooms/new/{roomId}**. Before showing the existing listing form, the frontend reads the owner room and parent and checks confirmed membership and active inventory. It adds **rentable_space_id** only to the existing POST **/api/v1/listings** contract for that explicit selection. The listing service remains authoritative if the room changes or is linked while the form is open. A room that already has a listing opens the existing listing card. A successful creation opens the saved draft in Rooms. Publication continues through existing validation and moderation. The private property address is a separate input from the listing address.

## 6. Legacy membership confirmation

**Rooms needing review → Assign to property** loads the provisional room and a paginated selector of active owned properties. The landlord reviews the selected property and room reference, checks confirmation and saves with the room's current strong ETag at **POST /api/v1/users/me/rentable-spaces/{id}/confirm-membership**. This uses the server's existing ownership and physical-key rules. The browser test verified the same room ID and listing ID after confirmation and a fresh review list with the assigned room removed. Property choice is explicit. Addresses, titles and place or assistant data do not determine membership.

## 7. Idempotency and error recovery

- Create retries reuse a client UUID for the same normalized validated payload within the current form. An edited payload gets a separate UUID. An explicit **Add another room** starts a new set of attempts.
- A synchronous submit guard and disabled fieldset prevent duplicate requests in flight. Inventory updates and success screens follow server confirmation.
- Property edits, room renames and membership confirmation retain **row_version** and send the exact strong ETag in **If-Match**. A missing, weak or mismatched ETag stops the write and offers reload.
- **412** and **428** require loading the latest version and reviewing again. Untouched property fields refresh from the server while entered edits remain in the form. **409** makes a duplicate or conflicting condition actionable without selecting a different property or room reference.
- **401** offers sign-in again with an inventory return path. **403** and **404** show safe permission or unavailable messages. **422** directs the landlord to review their entries. **503** and network failures keep the mounted form and allow retry.
- The browser exercised a property save that committed before a synthetic **503** response. Retrying with the same ID recovered the saved property. A separate failing room save was retried against that property, keeping each stage independent.

## 8. Desktop and mobile screenshots

All screenshots came from the production build in Chromium using a same-origin synthetic API.

| Desktop, 1440 CSS pixels wide | Mobile, 390 CSS pixels wide |
| --- | --- |
| [Property review](docs/screenshots/c1-5b/property-review-desktop.png) | [Room identity review](docs/screenshots/c1-5b/room-review-mobile.png) |
| [Provisional membership review](docs/screenshots/c1-5b/membership-review-desktop.png) | [Room registered and advertisement options](docs/screenshots/c1-5b/room-saved-mobile.png) |

## 9. Accessibility assessment

Forms use visible labels, native inputs and checkboxes, and separate headings for details, review and success. The review and success headings receive focus when the step changes. Errors use an alert and save confirmations use a status region. Buttons and links provide explicit navigation and preserve the distinction between inventory and advertisements. Browser checks covered Enter navigation, a disabled submit until room identity was confirmed, 44 CSS pixel input targets and a 390-pixel layout within the viewport. Assistive-technology user testing remains an item for UI review.

## 10. Test and build results

| Check | Result |
| --- | --- |
| Complete frontend suite | **102 passed across 21 files**, Vitest v5.1.2, exit 0. |
| Production build | **Passed**, TypeScript and Vite v8.3.5, exit 0. Vite reported its 500 kB chunk advisory for the 668.62 kB (167.28 kB gzip) minified application chunk. |
| Backend inventory and listing integration | **73 passed** in 25.83 seconds. The SQLite in-memory target was verified before running. Other fixture engines were restricted to isolated memory or OS-temporary SQLite and non-loopback connections were blocked. |
| Chromium | **Passed** using mocked same-origin data. Covered both registration stages, lost-response replay, duplicate submission and physical-reference conflicts, multiple rooms, refreshed counts, editing and version recovery, membership confirmation, draft creation, linked navigation, draft-session expiry, cross-owner access, and desktop/mobile screenshots. |
| Repository review | **git diff --check passed** and required screenshots and report sections were verified. |

The established inventory API count is **17** and the migration head is **20261207_01**. The frontend consumes those contracts. PostgreSQL migration and concurrency validation remain mandatory before deployment decisions that depend on them.

## 11. Known limitations and API gaps

- Creation attempt IDs and unsaved form data live in the current account's mounted form. A full reload, sign-out, reauthentication or leaving that form discards the local attempt. An already-saved property or room remains available from inventory. Recovery from an uncertain save after leaving the form starts by checking the inventory list.
- Conditional mutations need the backend's strong ETag to reach the browser. Verify the existing CORS exposure in the deployment topology. If an ETag is missing the form asks for a new version and the mutation stays blocked.
- Room-level occupancy remains unavailable in the existing read model. The backend provides property and portfolio totals. The fixed property page size continues to bound the per-property summary requests.
- A physical reference prevents reuse of the same normalized reference within the property. Determining whether different references describe the same physical room requires landlord review.
- Review and validation used synthetic fixtures. Native PostgreSQL locking and recovery remain covered by the deferred pre-deployment rehearsal.

## 12. Recommended C1.5c scope

Review the guided flows and address findings from the desktop and mobile walkthrough. Consider approved quick links into existing vacancy actions for confirmed rooms with listings, with clearer eligibility and recovery feedback. Review a bounded per-room rental-state contract separately if the workspace needs current occupancy on room cards. Keep lifecycle enablement subject to the PostgreSQL rehearsal and architectural approval.

