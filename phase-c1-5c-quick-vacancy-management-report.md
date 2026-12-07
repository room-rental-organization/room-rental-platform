# Phase C1.5c — Quick Vacancy Management

## 1. Executive summary

Room cards now suggest one primary action based on inventory membership, archive state, listing status and recorded rental state. A landlord can create an upcoming vacancy directly from an eligible room. An existing vacancy opens its specific card in the established vacancy workspace, where existing edit, open, pause, resume, cancel and completion actions remain available.

The phase reuses the C1.5c.0 room projection, the shared vacancy form and existing rental endpoints. The 17 inventory API endpoints and migration head **20261207_01** remain the baseline. Inventory archive and restore controls remain unavailable.

## 2. Files created and modified

| File | Change |
| --- | --- |
| [Room action rules](frontend/src/pages/inventoryVacancyActions.ts) | Determines the room's contextual action and maps vacancy errors |
| [Inventory page](frontend/src/pages/LandlordInventoryPage.tsx) | Renders the primary action and accessible feedback and refreshes room and property queries |
| [Landlord dashboard](frontend/src/pages/LandlordDashboardPage.tsx) | Opens the existing vacancy form for a checked room, verifies uncertain saves and opens existing listing drafts |
| [Landlord dashboard styles](frontend/src/pages/LandlordDashboardPage.css) | Keeps vacancy dialogs above the assistant launcher at mobile and desktop sizes |
| [Vacancy management panel](frontend/src/components/LandlordVacancyManagementPanel.tsx) | Focuses an owned vacancy, preserves the existing transitions and completion form, and verifies fresh records after results or errors |
| [Application routes](frontend/src/App.tsx) and [inventory routes](frontend/src/pages/inventoryRoutes.ts) | Adds landlord-protected entry points for draft continuation and focused vacancy management |
| [API client](frontend/src/api.ts) | Supports cancellable owner listing reads and no-store verification reads through existing endpoints |
| [Action tests](frontend/src/pages/inventoryVacancyActions.test.ts) and [inventory UI tests](frontend/src/pages/LandlordInventoryPage.test.tsx) | Covers eligibility and room-card actions |
| [Synthetic screenshots](docs/screenshots/c1-5c) and this report | Desktop and mobile verification evidence |

The working branch was **feature/listing-api** at **3b0fb14**. SHA-256 checks verified 68 unrelated pre-existing files.

## 3. Contextual action eligibility matrix

The first applicable row selects the primary action.

| Inventory and rental state | Suggested action |
| --- | --- |
| Property or room archived | **View listing** or **View listings**. |
| Active provisional room | **Assign to property** through the existing explicit review flow. |
| Rental state requires reconciliation | **Review rental records** through the existing owner listing workspace. |
| Confirmed active room with no listing or integrity blocker | **Create advertisement** through the existing selected-room draft editor. |
| Existing draft | **Continue draft** in the existing owner editor. |
| Existing pending, closed, removed, expired, taken or unknown listing state | **Review listing status** on the existing owner listing card. |
| Active listing with upcoming vacancy | **Manage upcoming vacancy** on the focused vacancy card. |
| Active listing with open vacancy | **Manage open vacancy** on the focused vacancy card, with the existing completion action. |
| Active listing with paused vacancy | **Review paused vacancy** on the focused vacancy card. |
| Confirmed active room, active listing, known occupancy indicators, no active vacancy and no reconciliation issue | **Create vacancy**. Current or future occupancy can coexist with an upcoming vacancy. |
| Active listing with unknown occupancy and no active vacancy | **Review rental records**. |

These suggestions guide navigation and are separate from mutation authorization. The selected-room form checks the owner room, parent and listing before entry and refreshes owner room and property state again before POSTing. An elapsed snapshot, a changed link or newly active vacancy may block the attempted action.

## 4. Vacancy creation integration

The room's primary **Create vacancy** button opens the existing vacancy dialog with its canonical listing, existing monthly rent and a valid date default. The landlord reviews and can change the availability date and monthly rent. The action sends the same fields to **POST /api/v1/listings/{listingId}/vacancies**. No additional listing or rentable-space record is needed.

Quick creation schedules an **Upcoming** vacancy. Occupancy remains governed by the existing rental records and the existing vacancy dates and ownership checks. The existing open action is accessible from the resulting focused vacancy card. The legacy form retains its existing opening option, and a partial create-then-open failure now triggers an authoritative refresh before the form can create again.

## 5. Existing vacancy management integration

The focused route **/landlord/vacancies/{vacancyId}/from-property/{propertyId}** opens the matching owned vacancy card. It brings the card into focus and provides **Back to property** and **View all vacancies**. The existing vacancy form edits date and rent. The panel's existing Open, Pause, Resume and Cancel handlers call the same endpoints as before. Cancellation requires the existing explicit confirmation. Pause and resume are labelled as vacancy actions.

The focused view uses the vacancy workspace's owner reads for its cards and summary. Inventory cards continue to use the bounded room projection from C1.5c.0. Focused navigation leaves the matching panel closed until the landlord opens it. The pre-existing notification entry still guides the landlord to its matching panel.

## 6. Rental completion protections

An open room's contextual link leads to the existing vacancy card and **Mark as filled** action. The completion form still checks for a valid interested lead, the associated enquiry and dispute state, and the move-in date. It displays the vacancy's rental terms and submits tenant, lead and date to **POST /api/v1/users/me/vacancies/{id}/fill** after explicit confirmation.

The backend continues to own occupancy creation, enquiry and lead transitions, dispute enforcement, billing eligibility, matching and outbox events. The UI shows success after a server confirmation and refreshes related records. An uncertain completion closes the stale tenant selection and refreshes the workspace before another attempt can be made.

The existing SQLite sibling-room integration test fills one room, checks that its sibling's open vacancy, pending enquiry and listing availability remain intact, and verifies separate matching exposure and event history. The Chromium check independently confirmed that filling or editing one room refreshed only its relevant state, while sibling cards retained their rental state.

## 7. State refresh and conflict handling

- The create/edit dialog and vacancy panel use synchronous in-flight guards in addition to disabled controls. This protects even against a repeated form submit before React rerenders.
- A room-card save refreshes the displayed room page and property summary, and the portfolio summary loads fresh on return. The vacancy panel refreshes owner vacancy records and totals and reloads related listing and enquiry records. Returning from focused vacancy management reads a fresh room page and property summary.
- A conflict or uncertain response initiates a current-state read before another submission becomes available. Quick creation checks the bounded room detail. Legacy form recovery uses the listing-scoped vacancy history. If the read finds an existing active vacancy or changed eligibility, the dialog keeps submit disabled and links to management.
- Failed verification keeps controls disabled and offers an explicit refresh. The focused panel also withholds mutation controls while its fresh records are unavailable.
- The existing endpoints remain authoritative for permissions, input validation and invalid transitions. Authentication expiry and ownership errors show recovery or safe unavailable messages. Network and temporary errors distinguish an uncertain result from a confirmed save.

## 8. Desktop and mobile screenshots

Captured from the production build in Chromium using synthetic room, vacancy and tenant data.

| View | Screenshot |
| --- | --- |
| Desktop selected-room vacancy form | [Quick create](docs/screenshots/c1-5c/quick-create-desktop.png) |
| Mobile contextual inventory actions | [Room cards](docs/screenshots/c1-5c/room-actions-mobile.png) |
| Mobile existing completion confirmation | [Record occupancy](docs/screenshots/c1-5c/completion-mobile.png) |
| Mobile uncertain save and authoritative recovery | [Review vacancy after recovery](docs/screenshots/c1-5c/uncertain-save-mobile.png) |

## 9. Accessibility assessment

Room cards use a labelled primary link or button and separate visible vacancy and occupancy indicators. The vacancy dialog opens with focus on the date field and supports Escape before submission. The focused vacancy route moves keyboard focus to its card, and the completion form focuses the tenant selector when it becomes available. Loading feedback and confirmed saves use a status region. Failures are announced as alerts. Chromium verified keyboard activation and a single-column layout at 390 CSS pixels. Assistive-technology user testing remains part of UI review.

## 10. Backend and frontend test results

| Check | Result |
| --- | --- |
| Relevant backend inventory, vacancy, occupancy, enquiry, lead and matching regression tests | **229 tests and 8 subtests passed** in 31.15 seconds on verified isolated SQLite. One existing deprecation warning. |
| Complete frontend regression suite | **118 tests passed across 22 files**, Vitest v5.1.2, exit 0. |
| Production build | **Passed**, TypeScript and Vite v8.3.5. Vite reported its bundle advisory for the 678.44 kB minified application chunk (170.23 kB gzip). |
| Chromium | **Passed** at desktop and 390 CSS pixels using synthetic API data. Covered keyboard entry, selected-room creation, duplicate prevention, stale transition recovery, open/edit/resume/cancel, existing completion, sibling-room isolation, property and portfolio refresh, cross-account isolation and four screenshots. |
| Repository checks | **git diff --check passed**. The Alembic graph was inspected offline. |

The backend runner checked **PRAGMA database_list** before tests, restricted engines to memory or OS-temporary SQLite, bypassed dotenv configuration and blocked non-loopback connections. Browser requests used a loopback fixture server. The synthetic failure scenarios covered duplicate submission, a request that succeeded before its response was lost, a stale transition conflict, a failed recheck and refresh of the affected room and summaries.

## 11. Known limitations and deployment requirements

- The available owner listing client reads a collection, so quick creation loads that existing collection once on entry for listing details and rent defaults. Property and room-state reads remain scoped to the requested resource. A future owner listing detail endpoint could reduce this action-entry payload.
- Vacancy creation does not expose a client idempotency key. After an uncertain response the UI verifies the latest owned state and relies on the existing server uniqueness constraint and workflow validations for races that overlap that check.
- The focused vacancy route uses the existing vacancy management data loads. Availability and occupancy remain independent, including rooms where physical occupancy is unknown.
- Deploy the C1.5c.0 room projection before relying on quick vacancy suggestions. Keep lifecycle writes disabled. PostgreSQL migration rehearsal and concurrency validation are still required before deployment approval. [C1.5c.0 report](phase-c1-5c-0-room-rental-state-report.md) · [C1.4c lifecycle report](phase-c1-4c-inventory-lifecycle-report.md)

## 12. Recommended C1.6 scope

Review the desktop and mobile flows with landlords, especially creating upcoming vacancies for occupied rooms, recording occupancy and recovering from an uncertain save. Use the review to set priorities for focused owner listing reads and clearer reconciliation guidance. Rehearse the inventory migrations and concurrent rental writes on the approved disposable PostgreSQL target before expanding production use.

