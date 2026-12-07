# Phase C1.5a — Landlord Inventory Dashboard

## 1. Executive summary

Landlords can open **My Properties** in the existing workspace to review their portfolio totals, browse active and archived properties, and open a property's rooms. Rooms awaiting property confirmation have a separate review view. The dashboard displays vacancy and occupancy separately. It uses open vacancies for the **Available** count and occupancy records for the **Occupied** count. The UI shows per-room occupancy as unavailable because the current read APIs provide occupancy totals only at property and portfolio level.

Existing listing and vacancy screens remain the management destinations for rental work. C1.5a uses read endpoints and omits lifecycle mutation controls.

## 2. Existing frontend architecture assessment

The frontend uses React 19, TypeScript, Vite, Vitest and CSS. The application manages same-origin URLs through browser history and the existing AppLink component. It restores a session from session storage, then checks the profile and roles before rendering landlord pages. The landlord shell already includes workspace navigation, listing management, vacancy management, enquiries and account views. C1.5a reuses that shell, its green palette and shared focus styles, and the authenticated API client. Existing dashboard tests use React server rendering, and API tests use mocked fetch responses. The frontend dependency manifests were preserved. [Application entry and navigation](frontend/src/App.tsx) · [AppLink](frontend/src/components/AppLink.tsx) · [Frontend package](frontend/package.json)

## 3. Files created and modified

| File | Change |
| --- | --- |
| [App.tsx](frontend/src/App.tsx) | Protected inventory URLs, links into existing landlord workspaces, and sign-in return paths |
| [api.ts](frontend/src/api.ts) | Typed inventory reads, cursor filters, abort signals, no-store and detail ETag capture |
| [LandlordDashboardPage.tsx](frontend/src/pages/LandlordDashboardPage.tsx) | My Properties entry, inventory content in the existing shell and focus for deep-linked listing cards |
| [LandlordInventoryPage.tsx](frontend/src/pages/LandlordInventoryPage.tsx) | New portfolio, property details, provisional review, summary, cards and pagination |
| [LandlordInventoryPage.css](frontend/src/pages/LandlordInventoryPage.css) | New responsive inventory styling |
| [useInventoryQuery.ts](frontend/src/pages/useInventoryQuery.ts) | New local query state, cancellation and retry |
| [api.inventory.test.ts](frontend/src/api.inventory.test.ts), [LandlordInventoryPage.test.tsx](frontend/src/pages/LandlordInventoryPage.test.tsx) and [LandlordDashboardPage.test.tsx](frontend/src/pages/LandlordDashboardPage.test.tsx) | API and inventory view tests and dashboard navigation coverage |
| [Screen captures](docs/screenshots/c1-5a) and this report | Synthetic desktop and mobile evidence |

The two shared dashboard files were edited on top of their existing work. SHA-256 checks verified 13 other pre-existing frontend paths, including the dashboard stylesheet, conversations, tenant pipeline and notification changes.

## 4. Routes and components implemented

| Route | What the landlord sees |
| --- | --- |
| **/landlord/properties** | Six portfolio indicators, active/archived filter, property cards and cursor navigation. Cards show the name, owner-facing location when available, active rooms, available rooms and current occupancies. |
| **/landlord/properties/{propertyId}** | Property metadata and archive state, property summary, and a paginated room list with membership, archive and vacancy status. |
| **/landlord/properties/review** | Paginated rooms awaiting property confirmation, with the same read-only room cards. |
| **/landlord/rooms** and **/landlord/vacancies** | Direct entry points into the existing Rooms and Vacancies workspace sections. A linked room can focus its specific listing card in Rooms. |

Returning from property details to My Properties within the inventory workspace preserves the current archive filter and cursor page. A different authenticated account gets a fresh workspace.

## 5. API integration details

| Read endpoint | Use |
| --- | --- |
| **GET /api/v1/users/me/inventory/summary** | Active properties, active managed rooms, open and upcoming vacancies, current occupancies and review counts. The provisional count provides the review entry point. |
| **GET /api/v1/users/me/properties?archived&limit&cursor** | Cursor pages of six properties for the selected archive filter. Up to six property summary requests are issued for each visible property page. |
| **GET /api/v1/users/me/properties/{id}** and **GET /api/v1/users/me/properties/{id}/summary** | Owner property details, row version and response ETag, and independently loaded rental and inventory counts. Property details must load before the room list is requested. |
| **GET /api/v1/users/me/rentable-spaces?property_id&limit&cursor** and **?provisional=true&limit&cursor** | Pages of 12 rooms, scoped to a selected property or the provisional review view. Room rows retain their row versions in the typed response. |
| **GET /api/v1/users/me/vacancies** | One owner vacancy collection per mounted room view, joined by linked listing to show open, upcoming or paused vacancies. A room with a known listing and a successful read can display No active vacancy. |
| **GET /api/v1/areas** | One area name lookup for the portfolio or property view. An owner-provided property address can be displayed independently if the lookup is unavailable. |

Inventory reads use the existing bearer-authenticated JSON client and request no-store. The view keeps results in component state, cancels superseded requests, and only renders results for the current request. The protected workspace remounts on account or token changes. Authenticated property metadata is rendered in landlord inventory routes, while tenant and public routing retain their existing data projections. ETags from property detail are retained verbatim for a future mutation client.

## 6. Desktop and mobile screenshots

Captured from the production build in local Chromium with synthetic properties and rental data.

| View | Desktop, 1440 CSS pixels wide | Mobile, 390 CSS pixels wide |
| --- | --- | --- |
| My Properties | [Portfolio desktop](docs/screenshots/c1-5a/portfolio-desktop.png) | [Portfolio mobile](docs/screenshots/c1-5a/portfolio-mobile.png) |
| Property details | [Property desktop](docs/screenshots/c1-5a/property-desktop.png) | [Property mobile](docs/screenshots/c1-5a/property-mobile.png) |

## 7. Loading, empty and error states

- A portfolio, property list, card summary, details and room list each have a loading message while their own request is pending.
- Empty active, archived and room views give a specific message. An empty active portfolio can still open Rooms needing review.
- **401** offers sign-in again and preserves the inventory return path. **403** explains the access restriction. **404** shows an owner-safe unavailable message before starting dependent reads.
- **409** and **412** offer a fresh read after a stale or conflicting state. **503** and network failures provide a retry that keeps the current filter or page. If the vacancy read fails, the room list can still show inventory state with vacancy status unavailable.

## 8. Accessibility assessment

Inventory sections use headings and named pagination/filter groups. The archive filter uses aria-pressed, counts use term/value markup, and inventory badges use text as well as colour. Loading feedback uses a status region, failures use an alert, and pagination announces the page number. The route places focus on the view heading. The linked-listing action focuses the relevant existing listing card. Browser checks confirmed Enter navigation, retention of scope and pagination controls, a single-column mobile layout, 44 CSS pixel filter targets and absence of horizontal document overflow at 390 pixels. Assistive-technology user testing remains a review item.

## 9. Frontend test and build results

| Check | Result |
| --- | --- |
| Complete frontend suite | **72 passed across 20 test files** using Vitest v5.1.2, exit 0. |
| Production build | **Passed** using TypeScript and Vite v8.3.5, exit 0. Vite reported an advisory for the 649.59 kB minified JS chunk (162.23 kB gzip), above its 500 kB warning threshold. |
| Chromium smoke checks | **Passed** on the production build with synthetic responses. Verified the six-request card bound, both pagers, archive filter and return state, a 503 retry, keyboard and linked-listing focus, occupancy separation, guest and tenant access, 401 sign-in return, cross-account isolation, and four desktop/mobile captures. |
| Existing backend inventory API tests | **61 passed** in 10.71 seconds. The connection was verified as SQLite in memory before testing. Fixture engines were restricted to in-memory or OS-temporary SQLite and external connections were blocked. |
| Repository checks | git diff --check passed. The 13 unrelated pre-existing frontend paths retained their original SHA-256 hashes. |

The browser used a local static server and same-origin synthetic API responses. The backend check reused the isolated C1.4c runner. No live migration or backfill was part of either run.

## 10. API gaps and known limitations

- Current occupancy is available as a property and portfolio count. The room APIs provide no linked current occupancy record. A filled vacancy is historical evidence and cannot determine whether a room is occupied today.
- The property list supplies metadata without counts. The fixed page size bounds summary fan-out. A batch or embedded counts contract would reduce the number of requests for larger portfolios.
- The owner vacancy collection is currently unpaginated. An owner-scoped rental state read for just the visible room IDs would reduce history transfer while providing a suitable place for current occupancy when approved.
- Lifecycle capability is absent from the inventory read contracts. C1.5a omits those actions. A future UI should expose actions only after the server can advertise the capability and PostgreSQL validation is complete.

## 11. Outstanding deployment requirements

The established migration head is **20261207_01**. The mandatory PostgreSQL rehearsal and C1.4c concurrency tests remain deployment prerequisites, and the lifecycle flag must remain off until review approves enabling it. The frontend host must serve the SPA shell for direct inventory URLs and use the configured API origin. Verify the existing CORS exposure of ETag in the deployment topology, along with landlord-only reads and direct-link session restoration. [C1.3a validation report](phase-c1-3a-postgresql-validation-report.md) · [C1.4c lifecycle report](phase-c1-4c-inventory-lifecycle-report.md)

## 12. Recommended C1.5b scope

Add guided single-property creation, single-room registration and explicit property selection for provisional rooms using the approved owner APIs. Reuse the existing room and vacancy workflows after registration. Carry the server row version and strong ETag through edits and membership confirmation, and show a refresh path on version conflicts. Review the room-state and bounded summary contracts separately before expanding operational actions. C1.5b awaits architectural and UI review.

